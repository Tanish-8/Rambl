# Rambl

**Just rambl. We'll sort it.**

Rambl is a single-page, voice-first task capture, khata ledger, and morning briefing MVP built for multilingual Indian code-mixing across all 11 Sarvam TTS/Translate languages (Telugu, Hindi, English, Tamil, Kannada, Marathi, Bengali, Gujarati, Punjabi, Malayalam, and Odia). Speak naturally for up to 25 seconds, see your raw code-mixed transcript, manage multiple customizable spaces (business, student, family), track business sales/expenses/udhaar by voice, and listen to chunked spoken briefings and digests in each space's configured language and script.

## Stack

- **Backend:** FastAPI + Python + official `sarvamai` async SDK (`saaras:v4` codemix STT, `sarvam-105b-conversations` extraction/setup/digest/briefing, `sarvam-prism` Decisions intent routing, `mayura:v1` display translation with SQLite cache, Document AI `doc_ai.extract` bill/notice scanning, and chunked Bulbul TTS with `bulbul:v4-flash` fallback) + `httpx` allowlisted live data fetchers (IBJA bullion via India API with GoldPrice.earth fallback, Hacker News Algolia) + stdlib `sqlite3` (parameterized queries only) + `slowapi` rate limiting.
- **Frontend:** React + TypeScript + Vite (`strictPort: true` on `5173`) + `lucide-react` + `motion` (respecting `prefers-reduced-motion`).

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
- `RAMBL_ENABLE_TRANSLATE`, `RAMBL_ENABLE_DOC_AI`, `RAMBL_ENABLE_PRISM`, `RAMBL_ENABLE_FAMILY` (optional, default `true`) — feature flags for Mayura Translate, Document AI bill/notice scanning, Sarvam Prism intent routing, and Family space sharing, each with graceful fallback.
- `RAMBL_DEMO_MODE` (optional, default `false`) — when set to `true` locally, exposes an Admin **Reset demo data** button (with confirmation dialog) to wipe and re-seed clean demo spaces; returns HTTP 404 when off.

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

Terminal 1 — FastAPI backend (default port **8010**):

```bash
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8010 --reload
```

Terminal 2 — Vite frontend (locked to port **5173**):

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173`.

## Spaces, Admin Voice Setup & Khata

- **Seeded spaces:** **B.Tech Student** (`student`, AI news briefing) and **Jewellery Business** (`jewellery`, IBJA bullion briefing + Khata).
- **Admin view (header link):** Create or customize any space (business, student, or family) by **speaking** (with reviewable proposal & diff before saving) or using the manual form fallback.
- **Language customization per space (all 11 Sarvam codes):** Choose `te-en` (`te-IN`), `hi-en` / `hi` (`hi-IN`), `en` (`en-IN`), `ta-en` (`ta-IN`), `kn-en` (`kn-IN`), `mr-en` (`mr-IN`), `bn-en` (`bn-IN`), `gu-en` (`gu-IN`), `pa-en` (`pa-IN`), `ml-en` (`ml-IN`), or `od-en` (`od-IN`) with `native` or `roman` script, or switch by voice (e.g. *"naaku Hinglish lo cheppu"*, *"Gujarati ma bol"*, *"Malayalam lo"*, *"Punjabi vich"*, *"Odia re"*).
- **Voice Khata (business spaces):** Dictate sales, expenses, and udhaar (including repayments) alongside tasks in one rambl. Tasks save immediately while khata entries wait on a plain review card (`Confirm & save`, `Edit amount`, `Cancel`), followed by a 10-second **Undo** toast after saving; view today's totals and per-party balances, copy polite dues reminder drafts in the space language, and hear khata totals inside your Morning Briefing.
- **Language bridge (Mayura Translate):** Click **Translate** on any briefing card or task card to view original + space-language translation, cached in SQLite.
- **Paper to Khata / Task (Document AI):** Upload a PDF, PNG, JPEG, or TIFF bill/receipt/notice (up to 5 MB) in Business or Family spaces to review extracted vendor, amount, dates, and confidence/unclear markers before confirming. Unclear amounts propose a clarify task instead of guessing a ledger row.
- **Fast Intent Routing (Sarvam Prism):** Classifies each rambl (`task`, `reminder`, `goal`, `khata`, `grocery`, `khata + task` / `grocery + task` / `goal + task`, `setup change`) before extraction and falls back smoothly to the single extraction path when uncertain or unavailable.
- **Long-Term Goals (all spaces):** Long-horizon aspirations (e.g. *"by the end of the year"*, *"next year"*, *"before placements"*, *"in 6 months"*, *"someday"*) route into a dedicated **Goals** section below the board rather than cluttering Today, with deterministic `target_date` & days-left calculation, `Achieved` / `Drop` / `Delete` actions, and active-goal mentions in Morning Briefing and Speak my day (never inventing progress percentages).
- **Shared Family Space:** Manage up to 12 family members (via Admin, voice setup, or a 7-day SHA-256-hashed invite link `/join/<token>` with zero login and per-member claim guard + owner reset), confirm voice task assignments before saving (with an inline member picker for unknown names), act on tasks directly (`Done`, `Can't do`, `I'll do it`) with `Assigned by` attribution, share a deduplicated grocery checklist, schedule daily/weekly/monthly recurring medicine and bill reminders, hear per-member + grocery counts in Morning Briefing and Speak my day, and receive targeted assignment/reminder/completion notifications plus live board sync on every open family device *(honest scope note: notifications and board sync arrive via 20s polling while the browser tab is open; background web push is out of hackathon scope)*.

## Testing & Quality Checks

Backend unit & API tests (mocked Sarvam & external HTTP clients — no live calls):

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

Compare your configured env TTS model against `bulbul:v4-flash` locally on one sentence (saves WAV outputs into gitignored `scripts/ab_outputs/` and never prints the env model name):

```bash
uv run python scripts/ab_tts.py "2 tasks add అయ్యాయి, 1 today కి, 1 tomorrow కి."
```
