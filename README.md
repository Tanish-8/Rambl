# Rambl

**Just rambl. We'll sort it.**

Rambl is a single-page, voice-first task capture MVP built for multilingual Indian code-mixing (Telugu, Hindi, and English). Speak naturally for up to 25 seconds, see your raw code-mixed transcript, watch your tasks sort themselves into **Today**, **Tomorrow**, and **Later**, and hear a spoken confirmation or a full-day voice digest back.

## Stack

- **Backend:** FastAPI + Python + official `sarvamai` async SDK (`saaras:v4` codemix STT, `sarvam-105b-conversations` extraction & digest, Bulbul TTS) + stdlib `sqlite3` (parameterized queries only) + `slowapi` rate limiting.
- **Frontend:** React + TypeScript + Vite + `lucide-react` + `motion` (respecting `prefers-reduced-motion`).

## Setup

### 1. Backend environment variables

Copy `backend/.env.example` to `backend/.env` and set your backend-only keys:

```bash
cp backend/.env.example backend/.env
```

Required / optional variables in `backend/.env`:

- `SARVAM_API_KEY` (required) — your Sarvam AI subscription key.
- `SARVAM_TTS_MODEL` (optional) — leave blank to default to `bulbul:v4-flash`.
- `SARVAM_TTS_SPEAKER` (optional) — leave blank to use `kavitha_te_conversation` on `bulbul:v4-flash` (`te-IN`).

Never place API keys or backend env vars in `frontend/`.

### 2. Install dependencies

Python (using `uv`):

```bash
uv sync
```

Frontend:

```bash
cd frontend
npm install
```

### 3. Run locally

Terminal 1 — FastAPI backend:

```bash
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Terminal 2 — Vite frontend:

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173`.

## Testing & Quality Checks

Backend unit & API tests (mocked Sarvam client — no credits spent):

```bash
uv run pytest -v
```

Lint & format:

```bash
uv run ruff check .
uv run ruff format --check .
```

Frontend lint, typecheck & build:

```bash
cd frontend
npm run lint
npm run build
```

Pre-commit hooks (Gitleaks + Ruff):

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

## Private TTS A/B Comparison Script

Compare your configured `SARVAM_TTS_MODEL` against `bulbul:v4-flash` locally on one sentence (saves WAV outputs into gitignored `scripts/ab_outputs/` and never prints the env model name):

```bash
uv run python scripts/ab_tts.py "2 tasks add అయ్యాయి, 1 today కి, 1 tomorrow కి."
```
