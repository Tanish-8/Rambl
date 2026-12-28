"""Allowlisted async live data fetchers (bullion + Hacker News) with SQLite caching."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from backend import db
from backend.time_utils import parse_iso_ist

logger = logging.getLogger("rambl.fetchers")

# Fixed allowlisted URLs only (SSRF guard — never accept user-supplied URLs or hosts).
DHARUN_BULLION_URL = "https://api.dharun.dev/v1/bullion"
DHARUN_HISTORY_URL = "https://api.dharun.dev/v1/bullion/history"
GOLDPRICE_EARTH_URL = "https://goldprice.earth/api/price/IND"
HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"

ALLOWED_URLS: frozenset[str] = frozenset(
    {
        DHARUN_BULLION_URL,
        DHARUN_HISTORY_URL,
        GOLDPRICE_EARTH_URL,
        HN_ALGOLIA_URL,
    }
)

USER_AGENT = "Rambl/0.3 (+https://github.com/rambl)"
EXTERNAL_TIMEOUT_SECONDS = 8.0
MAX_RESPONSE_BYTES = 512 * 1024  # 512 KB cap
RETRY_BACKOFF_SECONDS = 0.3

BULLION_CACHE_KEY = "bullion"
BULLION_TTL_SECONDS = 30 * 60  # 30 minutes

AI_NEWS_CACHE_KEY = "ai-news"
AI_NEWS_TTL_SECONDS = 60 * 60  # 60 minutes
AI_NEWS_QUERIES: tuple[str, ...] = ("AI model", "LLM", "AI agent")
AI_NEWS_WINDOW_SECONDS = 48 * 3600
TOPIC_NEWS_WINDOW_SECONDS = 7 * 86400  # 7-day window for niche business topics on HN
AI_NEWS_MIN_POINTS = 20
TOPIC_NEWS_MIN_POINTS = 5
AI_NEWS_HITS_PER_PAGE = 20
AI_NEWS_TOP_K = 3

_SAFE_QUERY_RE = re.compile(r"[^A-Za-z0-9\s-]")


class ExternalFetchError(RuntimeError):
    """Raised when a fixed allowlisted external API call fails."""


@dataclass(frozen=True)
class FetchResult:
    """Outcome of a cached external data lookup."""

    payload: dict[str, Any] | None
    fetched_at: str | None
    stale: bool
    unavailable: bool


def sanitize_topic_queries(business_type: str, topics: Sequence[str]) -> list[str]:
    """Build sanitized, length-capped HN query terms from business_type + briefing_topics."""
    raw_terms: list[str] = []
    if business_type.strip():
        raw_terms.append(business_type.replace("-", " "))
    raw_terms.extend(topics)

    cleaned: list[str] = []
    seen: set[str] = set()
    for term in raw_terms:
        if "://" in term:
            continue
        safe = " ".join(_SAFE_QUERY_RE.sub(" ", term).split()).strip()[:40]
        if not safe:
            continue
        key = safe.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(safe)
        if len(cleaned) >= 3:
            break
    return cleaned or ["small business"]


def _safe_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "").strip())
        except ValueError:
            return None
    return None


def _safe_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value.strip()))
        except ValueError:
            return 0
    return 0


def _sanitize_http_url(url: object, fallback_url: str) -> str:
    if isinstance(url, str):
        trimmed = url.strip()
        if trimmed.startswith(("https://", "http://")):
            return trimmed
    return fallback_url


def format_time_ago(created_at_i: int, reference_now: datetime | None = None) -> str:
    """Format a unix timestamp relative to reference_now (e.g. '4h ago', '1d ago')."""
    now_ts = int((reference_now or datetime.now(UTC)).timestamp())
    delta = max(0, now_ts - created_at_i)
    if delta < 3600:
        mins = max(1, delta // 60)
        return f"{mins}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


def compute_day_change_pct(history_rates: Sequence[dict[str, Any]] | None) -> float | None:
    """Compute deterministic day-over-day % change from IBJA AM/PM history entries."""
    if not history_rates:
        return None

    by_date: dict[str, tuple[int, float]] = {}
    for entry in history_rates:
        if not isinstance(entry, dict):
            continue
        date_str = entry.get("date")
        rupees = _safe_float(entry.get("rupees"))
        if not isinstance(date_str, str) or not date_str.strip() or rupees is None or rupees <= 0:
            continue
        session = str(entry.get("session") or "").strip().upper()
        session_rank = 2 if session == "PM" else 1 if session == "AM" else 0
        existing = by_date.get(date_str)
        if existing is None or session_rank >= existing[0]:
            by_date[date_str] = (session_rank, rupees)

    if len(by_date) < 2:
        return None

    sorted_dates = sorted(by_date.keys())
    prev_val = by_date[sorted_dates[-2]][1]
    latest_val = by_date[sorted_dates[-1]][1]
    if prev_val <= 0:
        return None
    return round(((latest_val - prev_val) / prev_val) * 100.0, 2)


def parse_dharun_bullion(
    spot_payload: dict[str, Any],
    *,
    gold916_history: Sequence[dict[str, Any]] | None = None,
    gold999_history: Sequence[dict[str, Any]] | None = None,
    silver999_history: Sequence[dict[str, Any]] | None = None,
    fetched_at: str,
) -> dict[str, Any]:
    """Parse real api.dharun.dev/v1/bullion {data, meta} shape defensively."""
    data = spot_payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("Missing data envelope in bullion response.")
    rates = data.get("rates")
    if not isinstance(rates, list) or not rates:
        raise ValueError("Missing rates list in bullion response.")

    rate_date = str(data.get("date") or "").strip() or None
    meta = spot_payload.get("meta") if isinstance(spot_payload.get("meta"), dict) else {}
    meta_source = meta.get("source") if isinstance(meta.get("source"), dict) else {}
    source_url = _sanitize_http_url(meta_source.get("url"), "https://ibjarates.com/")

    gold_22k: dict[str, Any] | None = None
    gold_24k: dict[str, Any] | None = None
    silver_999: dict[str, Any] | None = None

    for item in rates:
        if not isinstance(item, dict):
            continue
        metal = str(item.get("metal") or "").strip().lower()
        purity = str(item.get("purity") or "").strip()
        rupees = _safe_float(item.get("rupees"))
        per_gram = _safe_float(item.get("perGram"))
        if rupees is None or rupees <= 0:
            continue

        if metal == "gold" and purity == "916":
            gold_22k = {
                "per_10g": round(rupees, 2),
                "per_gram": round(per_gram if per_gram is not None else rupees / 10.0, 2),
                "change_pct": compute_day_change_pct(gold916_history),
                "session": str(item.get("session") or "").strip() or None,
            }
        elif metal == "gold" and purity == "999":
            gold_24k = {
                "per_10g": round(rupees, 2),
                "per_gram": round(per_gram if per_gram is not None else rupees / 10.0, 2),
                "change_pct": compute_day_change_pct(gold999_history),
                "session": str(item.get("session") or "").strip() or None,
            }
        elif metal == "silver" and purity == "999":
            silver_999 = {
                "per_kg": round(rupees, 2),
                "per_gram": round(per_gram if per_gram is not None else rupees / 1000.0, 2),
                "change_pct": compute_day_change_pct(silver999_history),
                "session": str(item.get("session") or "").strip() or None,
            }

    if gold_22k is None and gold_24k is None:
        raise ValueError("Bullion response contained neither 22K nor 24K gold rates.")

    return {
        "provider": "ibja",
        "source": "IBJA via India API",
        "source_url": source_url,
        "is_estimate": False,
        "rate_date": rate_date,
        "note": "Excl. GST & making charges",
        "fetched_at": fetched_at,
        "gold_22k": gold_22k,
        "gold_24k": gold_24k,
        "silver_999": silver_999,
    }


def parse_goldprice_earth(payload: dict[str, Any], *, fetched_at: str) -> dict[str, Any]:
    """Parse fallback goldprice.earth/api/price/IND shape (market/retail estimate, gold only)."""
    per_gram_24k_obj = payload.get("per_gram_24k")
    per_gram_24k = (
        _safe_float(per_gram_24k_obj.get("market"))
        if isinstance(per_gram_24k_obj, dict)
        else _safe_float(per_gram_24k_obj)
    )
    per_gram_22k = _safe_float(payload.get("per_gram_22k_market"))

    if per_gram_24k is None and per_gram_22k is None:
        raise ValueError("Fallback goldprice.earth response missing gold market rates.")

    gold_22k = (
        {
            "per_gram": round(per_gram_22k, 2),
            "per_10g": round(per_gram_22k * 10.0, 2),
            "change_pct": None,
            "session": None,
        }
        if per_gram_22k is not None
        else None
    )
    gold_24k = (
        {
            "per_gram": round(per_gram_24k, 2),
            "per_10g": round(per_gram_24k * 10.0, 2),
            "change_pct": None,
            "session": None,
        }
        if per_gram_24k is not None
        else None
    )

    updated = str(payload.get("updated") or "").strip() or None
    return {
        "provider": "goldprice_earth",
        "source": "GoldPrice.earth (market/retail estimate)",
        "source_url": "https://goldprice.earth",
        "is_estimate": True,
        "rate_date": updated,
        "note": (
            "Market/retail estimate (distinct from IBJA benchmark); silver & day change unavailable"
        ),
        "fetched_at": fetched_at,
        "gold_22k": gold_22k,
        "gold_24k": gold_24k,
        "silver_999": None,
    }


def merge_hn_stories(
    hit_lists: Sequence[Sequence[dict[str, Any]]],
    *,
    reference_now: datetime | None = None,
    limit: int = AI_NEWS_TOP_K,
) -> list[dict[str, Any]]:
    """Merge HN Algolia hit lists, dedupe by objectID, sort by points desc, return top K."""
    deduped: dict[str, dict[str, Any]] = {}

    for hits in hit_lists:
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            object_id = str(hit.get("objectID") or "").strip()
            title = " ".join(str(hit.get("title") or "").split()).strip()
            if not object_id or not title:
                continue

            points = _safe_int(hit.get("points"))
            created_at_i = _safe_int(hit.get("created_at_i"))
            hn_item_url = f"https://news.ycombinator.com/item?id={object_id}"
            story_url = _sanitize_http_url(hit.get("url"), hn_item_url)

            candidate = {
                "object_id": object_id,
                "title": title[:240],
                "points": points,
                "created_at_i": created_at_i,
                "time_ago": format_time_ago(created_at_i, reference_now=reference_now),
                "url": story_url,
            }
            existing = deduped.get(object_id)
            if existing is None or candidate["points"] > existing["points"]:
                deduped[object_id] = candidate

    ranked = sorted(
        deduped.values(),
        key=lambda item: (item["points"], item["created_at_i"]),
        reverse=True,
    )
    return ranked[:limit]


def _is_cache_fresh(fetched_at: str, ttl_seconds: int, reference_now: datetime) -> bool:
    try:
        fetched_dt = parse_iso_ist(fetched_at)
    except ValueError:
        return False
    age_seconds = (reference_now.astimezone(UTC) - fetched_dt.astimezone(UTC)).total_seconds()
    return 0 <= age_seconds < ttl_seconds


class BriefingDataFetcher:
    """Fetches allowlisted briefing data with timeouts, size cap, retry, and SQLite cache."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._injected_client = http_client
        self._owned_client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._injected_client is not None:
            return self._injected_client
        if self._owned_client is None:
            self._owned_client = httpx.AsyncClient(
                timeout=httpx.Timeout(EXTERNAL_TIMEOUT_SECONDS),
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                follow_redirects=False,
            )
        return self._owned_client

    async def close(self) -> None:
        if self._owned_client is not None:
            await self._owned_client.aclose()
            self._owned_client = None

    async def _fetch_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Fetch JSON from an allowlisted URL with 8s timeout, 512 KB cap, 1 retry on 5xx/net."""
        if url not in ALLOWED_URLS:
            raise ExternalFetchError("Blocked request to non-allowlisted URL.")

        client = self._get_client()
        for attempt in range(2):
            try:
                async with client.stream(
                    "GET",
                    url,
                    params=params,
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                    timeout=EXTERNAL_TIMEOUT_SECONDS,
                ) as response:
                    status_code = response.status_code
                    if 400 <= status_code < 500:
                        logger.warning(
                            "external_fetch_client_error url=%s status=%d",
                            url,
                            status_code,
                        )
                        raise ExternalFetchError(f"Client error {status_code}")

                    if status_code >= 500:
                        logger.warning(
                            "external_fetch_server_error url=%s status=%d attempt=%d",
                            url,
                            status_code,
                            attempt + 1,
                        )
                        if attempt == 0:
                            await asyncio.sleep(RETRY_BACKOFF_SECONDS)
                            continue
                        raise ExternalFetchError(f"Server error {status_code}")

                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > MAX_RESPONSE_BYTES:
                            raise ExternalFetchError("External response exceeded size cap.")
                        chunks.append(chunk)

                    raw_bytes = b"".join(chunks)
                    parsed = json.loads(raw_bytes.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        raise ExternalFetchError("External response was not a JSON object.")
                    return parsed
            except ExternalFetchError:
                raise
            except (httpx.TransportError, httpx.TimeoutException, TimeoutError, OSError) as exc:
                logger.warning(
                    "external_fetch_network_error url=%s error_type=%s attempt=%d",
                    url,
                    type(exc).__name__,
                    attempt + 1,
                )
                if attempt == 0:
                    await asyncio.sleep(RETRY_BACKOFF_SECONDS)
                    continue
                raise ExternalFetchError("External request timed out or failed.") from exc
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ExternalFetchError("External response contained invalid JSON.") from exc

        raise ExternalFetchError("External fetch failed after retry.")

    async def _fetch_history_rates(self, metal: str, purity: str) -> list[dict[str, Any]] | None:
        try:
            payload = await self._fetch_json(
                DHARUN_HISTORY_URL,
                params={"metal": metal, "purity": purity, "days": 7},
            )
            data = payload.get("data")
            if isinstance(data, dict) and isinstance(data.get("rates"), list):
                return data["rates"]
        except ExternalFetchError:
            logger.warning("bullion_history_unavailable metal=%s purity=%s", metal, purity)
        return None

    async def fetch_bullion(
        self,
        db_path: Path,
        *,
        reference_now: datetime | None = None,
    ) -> FetchResult:
        """Fetch IBJA bullion rates (30m cache, stale cache on error, goldprice.earth fallback)."""
        now_utc = (reference_now or datetime.now(UTC)).astimezone(UTC)
        cached = await asyncio.to_thread(db.get_briefing_cache, db_path, BULLION_CACHE_KEY)
        if cached is not None:
            cached_payload, cached_at = cached
            if _is_cache_fresh(cached_at, BULLION_TTL_SECONDS, now_utc):
                return FetchResult(
                    payload=cached_payload,
                    fetched_at=cached_at,
                    stale=False,
                    unavailable=False,
                )

        fetched_at = now_utc.isoformat(timespec="seconds")
        try:
            spot_payload = await self._fetch_json(DHARUN_BULLION_URL)
            g916_hist, g999_hist, s999_hist = await asyncio.gather(
                self._fetch_history_rates("gold", "916"),
                self._fetch_history_rates("gold", "999"),
                self._fetch_history_rates("silver", "999"),
            )
            parsed = parse_dharun_bullion(
                spot_payload,
                gold916_history=g916_hist,
                gold999_history=g999_hist,
                silver999_history=s999_hist,
                fetched_at=fetched_at,
            )
            await asyncio.to_thread(
                db.set_briefing_cache, db_path, BULLION_CACHE_KEY, parsed, fetched_at
            )
            return FetchResult(
                payload=parsed,
                fetched_at=fetched_at,
                stale=False,
                unavailable=False,
            )
        except (ExternalFetchError, ValueError) as exc:
            logger.warning("bullion_primary_failed error_type=%s", type(exc).__name__)

        if cached is not None:
            cached_payload, cached_at = cached
            return FetchResult(
                payload=cached_payload,
                fetched_at=cached_at,
                stale=True,
                unavailable=False,
            )

        try:
            fallback_raw = await self._fetch_json(GOLDPRICE_EARTH_URL)
            fallback_parsed = parse_goldprice_earth(fallback_raw, fetched_at=fetched_at)
            await asyncio.to_thread(
                db.set_briefing_cache,
                db_path,
                BULLION_CACHE_KEY,
                fallback_parsed,
                fetched_at,
            )
            return FetchResult(
                payload=fallback_parsed,
                fetched_at=fetched_at,
                stale=False,
                unavailable=False,
            )
        except (ExternalFetchError, ValueError) as exc:
            logger.warning("bullion_fallback_failed error_type=%s", type(exc).__name__)
            return FetchResult(
                payload=None,
                fetched_at=None,
                stale=False,
                unavailable=True,
            )

    async def _fetch_hn_queries(
        self,
        db_path: Path,
        *,
        cache_key: str,
        queries: Sequence[str],
        window_seconds: int,
        min_points: int,
        reference_now: datetime | None = None,
    ) -> FetchResult:
        now_utc = (reference_now or datetime.now(UTC)).astimezone(UTC)
        cached = await asyncio.to_thread(db.get_briefing_cache, db_path, cache_key)
        if cached is not None:
            cached_payload, cached_at = cached
            if _is_cache_fresh(cached_at, AI_NEWS_TTL_SECONDS, now_utc):
                return FetchResult(
                    payload=cached_payload,
                    fetched_at=cached_at,
                    stale=False,
                    unavailable=False,
                )

        since_ts = int(now_utc.timestamp()) - window_seconds
        numeric_filters = f"created_at_i>{since_ts},points>{min_points}"

        async def _query_one(query: str) -> list[dict[str, Any]] | None:
            try:
                resp = await self._fetch_json(
                    HN_ALGOLIA_URL,
                    params={
                        "query": query,
                        "tags": "story",
                        "numericFilters": numeric_filters,
                        "hitsPerPage": AI_NEWS_HITS_PER_PAGE,
                    },
                )
                hits = resp.get("hits")
                return hits if isinstance(hits, list) else []
            except ExternalFetchError:
                return None

        results = await asyncio.gather(*(_query_one(q) for q in queries))
        successful_lists = [r for r in results if r is not None]

        if successful_lists:
            stories = merge_hn_stories(
                successful_lists,
                reference_now=now_utc,
                limit=AI_NEWS_TOP_K,
            )
            fetched_at = now_utc.isoformat(timespec="seconds")
            payload = {
                "source": "Hacker News",
                "source_url": "https://news.ycombinator.com/",
                "fetched_at": fetched_at,
                "stories": stories,
            }
            await asyncio.to_thread(db.set_briefing_cache, db_path, cache_key, payload, fetched_at)
            return FetchResult(
                payload=payload,
                fetched_at=fetched_at,
                stale=False,
                unavailable=False,
            )

        if cached is not None:
            cached_payload, cached_at = cached
            return FetchResult(
                payload=cached_payload,
                fetched_at=cached_at,
                stale=True,
                unavailable=False,
            )

        return FetchResult(
            payload=None,
            fetched_at=None,
            stale=False,
            unavailable=True,
        )

    async def fetch_ai_news(
        self,
        db_path: Path,
        *,
        reference_now: datetime | None = None,
    ) -> FetchResult:
        """Fetch top 3 recent AI stories from Hacker News Algolia (60m SQLite cache)."""
        return await self._fetch_hn_queries(
            db_path,
            cache_key=AI_NEWS_CACHE_KEY,
            queries=AI_NEWS_QUERIES,
            window_seconds=AI_NEWS_WINDOW_SECONDS,
            min_points=AI_NEWS_MIN_POINTS,
            reference_now=reference_now,
        )

    async def fetch_topic_news(
        self,
        db_path: Path,
        *,
        business_type: str,
        briefing_topics: Sequence[str],
        reference_now: datetime | None = None,
    ) -> FetchResult:
        """Fetch top 3 Hacker News stories for a business space's sanitized topic queries."""
        queries = sanitize_topic_queries(business_type, briefing_topics)
        query_hash = hashlib.sha256("|".join(queries).encode("utf-8")).hexdigest()[:16]
        return await self._fetch_hn_queries(
            db_path,
            cache_key=f"hn-topics:{query_hash}",
            queries=queries,
            window_seconds=TOPIC_NEWS_WINDOW_SECONDS,
            min_points=TOPIC_NEWS_MIN_POINTS,
            reference_now=reference_now,
        )
