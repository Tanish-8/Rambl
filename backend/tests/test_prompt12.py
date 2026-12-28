"""Mocked tests for Prompt 12: Render single-service deploy prep, static SPA, PORT/CORS env."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import (
    ALLOWED_CORS_ORIGINS,
    DEFAULT_PORT,
    REPO_ROOT,
    Settings,
    parse_cors_origins_env,
    parse_port_env,
)
from backend.data_fetchers import BriefingDataFetcher
from backend.main import create_app
from backend.sarvam_service import SarvamPipeline


class _MinimalSarvamClient:
    """Minimal stub client so tests never touch live Sarvam APIs."""

    def __init__(self) -> None:
        self.speech_to_text = SimpleNamespace(transcribe=self._noop)
        self.chat = SimpleNamespace(completions=self._noop)
        self.text_to_speech = SimpleNamespace(convert=self._noop)
        self.decisions = SimpleNamespace(create=self._noop)

    async def _noop(self, **_kwargs: Any) -> Any:
        return SimpleNamespace(choices=[], audios=[])


def _mock_fetcher() -> BriefingDataFetcher:
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, json={"hits": []}))
    return BriefingDataFetcher(http_client=httpx.AsyncClient(transport=transport))


def _create_fake_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body><div id='root'>Rambl SPA</div></body></html>",
        encoding="utf-8",
    )
    (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    (assets / "index-demo.js").write_text("console.log('rambl');", encoding="utf-8")
    (assets / "index-demo.css").write_text("body { margin: 0; }", encoding="utf-8")
    # Place a sibling file outside dist to test traversal guard
    (tmp_path / "outside-secret.txt").write_text("do-not-serve", encoding="utf-8")
    return dist


def test_static_dist_serving_spa_fallback_api_isolation_and_csp(tmp_path: Path) -> None:
    """FastAPI serves frontend/dist, SPA fallback /join/<token>, and keeps /api isolated."""
    dist_dir = _create_fake_dist(tmp_path)
    settings = Settings(
        sarvam_api_key="test-key-not-real",
        db_path=tmp_path / "rambl_p12.db",
        frontend_dist_dir=dist_dir,
        rate_limit="200/minute",
    )
    pipeline = SarvamPipeline(settings, client=_MinimalSarvamClient())
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_mock_fetcher())

    with TestClient(app) as client:
        # 1. Root serves index.html with SPA-compatible CSP
        root = client.get("/")
        assert root.status_code == 200
        assert "Rambl SPA" in root.text
        assert "text/html" in root.headers.get("content-type", "")
        spa_csp = root.headers.get("content-security-policy", "")
        assert "default-src 'self'" in spa_csp
        assert "media-src 'self' blob:" in spa_csp
        assert root.headers.get("x-content-type-options") == "nosniff"
        assert root.headers.get("x-frame-options") == "DENY"

        # 2. SPA fallback handles deep routes like /join/<token>
        join_page = client.get("/join/valid-looking-token-1234567890abcdef")
        assert join_page.status_code == 200
        assert "Rambl SPA" in join_page.text

        # 3. Static assets & root files are served directly
        js = client.get("/assets/index-demo.js")
        assert js.status_code == 200
        assert "console.log('rambl')" in js.text

        css = client.get("/assets/index-demo.css")
        assert css.status_code == 200
        assert "margin: 0" in css.text

        icon = client.get("/favicon.svg")
        assert icon.status_code == 200
        assert "<svg>" in icon.text

        # 4. Path traversal never reads outside dist
        trav = client.get("/..%2Foutside-secret.txt")
        assert "do-not-serve" not in trav.text

        # 5. Unauthenticated /api/health works for Render checks with strict API CSP
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["demo_mode"] is False
        assert "default-src 'none'" in health.headers.get("content-security-policy", "")

        # 6. Unknown /api/* routes return 404 JSON, NEVER index.html
        missing_api = client.get("/api/nonexistent-endpoint")
        assert missing_api.status_code == 404
        assert "Rambl SPA" not in missing_api.text

        # 7. Demo reset stays 404 by default (production safe)
        demo_reset = client.post("/api/admin/demo-reset")
        assert demo_reset.status_code == 404


def test_missing_dist_dir_keeps_local_dev_api_unchanged(tmp_path: Path) -> None:
    """When frontend/dist does not exist, API routes work and / is not mounted."""
    settings = Settings(
        sarvam_api_key="test-key-not-real",
        db_path=tmp_path / "rambl_nodist.db",
        frontend_dist_dir=tmp_path / "does-not-exist",
        rate_limit="200/minute",
    )
    pipeline = SarvamPipeline(settings, client=_MinimalSarvamClient())
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_mock_fetcher())

    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/profiles").status_code == 200
        assert client.get("/").status_code == 404


def test_port_cors_and_db_path_env_parsing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """PORT, RAMBL_CORS_ORIGINS, and RAMBL_DB_PATH parse safely with wildcard rejection."""
    # PORT parsing
    assert parse_port_env(None) == DEFAULT_PORT
    assert parse_port_env("") == DEFAULT_PORT
    assert parse_port_env("not-a-number") == DEFAULT_PORT
    assert parse_port_env("0") == DEFAULT_PORT
    assert parse_port_env("70000") == DEFAULT_PORT
    assert parse_port_env("10000") == 10000

    # CORS parsing: default, custom list, trailing slash trim, wildcard rejection
    assert parse_cors_origins_env(None) == ALLOWED_CORS_ORIGINS
    assert parse_cors_origins_env("   ") == ALLOWED_CORS_ORIGINS
    assert parse_cors_origins_env("*") == ALLOWED_CORS_ORIGINS
    assert parse_cors_origins_env(
        "https://rambl.onrender.com/, *, http://localhost:5173, ftp://bad.example"
    ) == ("https://rambl.onrender.com", "http://localhost:5173")

    # Settings.from_env integration
    custom_db = tmp_path / "custom.db"
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("RAMBL_CORS_ORIGINS", "https://rambl.onrender.com,http://localhost:5173")
    monkeypatch.setenv("RAMBL_DB_PATH", str(custom_db))
    monkeypatch.delenv("RAMBL_DEMO_MODE", raising=False)

    loaded = Settings.from_env()
    assert loaded.port == 10000
    assert loaded.cors_origins == ("https://rambl.onrender.com", "http://localhost:5173")
    assert loaded.db_path == custom_db
    assert loaded.demo_mode is False

    # Verify custom CORS allowlist works on live app while rejecting untrusted origins
    pipeline = SarvamPipeline(loaded, client=_MinimalSarvamClient())
    app = create_app(settings=loaded, pipeline=pipeline, fetcher=_mock_fetcher())
    with TestClient(app) as client:
        ok = client.get("/api/health", headers={"Origin": "https://rambl.onrender.com"})
        assert ok.headers.get("access-control-allow-origin") == "https://rambl.onrender.com"
        blocked = client.get("/api/health", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in blocked.headers


def test_render_yaml_blueprint_is_present_and_safe() -> None:
    """render.yaml declares Render single-service build/start, health check, and safe env vars."""
    blueprint = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "runtime: python" in blueprint
    assert "plan: free" in blueprint
    assert "healthCheckPath: /api/health" in blueprint
    assert "uv sync --frozen --no-dev" in blueprint
    assert "npm --prefix frontend ci" in blueprint
    assert "npm --prefix frontend run build" in blueprint
    assert "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8010}" in blueprint
    assert "SARVAM_API_KEY" in blueprint
    assert "SARVAM_TTS_MODEL" in blueprint
    assert "SARVAM_TTS_SPEAKER" in blueprint
    assert "sync: false" in blueprint
    assert 'value: "false"' in blueprint
    assert "RAMBL_DEMO_MODE" in blueprint
