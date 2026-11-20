# LOUD-KITCHEN

LOUD-KITCHEN is a voice-first kitchen operating system for restaurant teams. It turns natural-language kitchen commands into validated, auditable order updates and synchronizes every station in real time.

## What is included

- Dark, responsive React/Vite operations dashboard.
- Four routed stations: Biryani, Starters, Curries, and Beverages.
- 25 seeded Indian menu items and 10 sample kitchen orders.
- FastAPI + SQLite local-first backend (Supabase PostgreSQL can replace the database URL).
- Deterministic English/Hindi/Telugu-aware demo parser with structured Pydantic commands.
- Confirmation gate for cancellations, item state-transition validation, activity audit trail, idempotent command IDs, analytics, and WebSockets.
- Browser Web Speech API when available, with an honest text-command fallback in Demo Mode.
- Hands-free “Hey LOUD” wake phrase mode while the browser tab is active, plus a microphone-button fallback.
- Persisted Ready for Pickup → Collected lifecycle, cancellation reasons/audit records, menu CRUD, and a live station workload map.

## Quick start on Windows PowerShell

```powershell
cd H:\loud-kitchen
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
$env:PYTHONPATH = "backend"
python -m app.seed
uvicorn app.main:app --app-dir backend --reload --port 8001
```

In another PowerShell window:

```powershell
cd H:\loud-kitchen\frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The backend API is documented at http://127.0.0.1:8001/docs.

## Configuration

Copy `.env.example` to `.env`. No paid credentials are required for Demo Mode. `LLM_PROVIDER=demo` uses the deterministic parser; a future provider can implement the same structured `ParsedCommand` contract without receiving database access.

### Voice and hands-free mode

The backend has a real multipart transcription adapter for `openai` and `groq` Whisper-compatible endpoints. Set `TRANSCRIPTION_PROVIDER=openai` or `groq`, provide the matching backend API key, and keep the key server-side. The browser uploads only the captured command clip; the backend returns the transcript and the frontend sends it through the same validated command pipeline.

Hands-free mode requests microphone permission and uses Porcupine/WebVoiceProcessor when `VITE_PICOVOICE_ACCESS_KEY` and a custom `VITE_PICOVOICE_KEYWORD_PATH` are configured. The custom `.ppn` model should contain “Hey LOUD” and be served from `frontend/public`; detection runs locally in the active tab. Without those assets, the UI falls back to the browser speech engine and labels that status explicitly. Chrome, Edge, and Brave are the supported path; Firefox may not expose the required continuous recognition API. A normal browser tab cannot guarantee listening after suspension, close, or OS-level microphone revocation, so the UI reports permission/error status and the push-to-talk button remains available.

### Authentication providers

The frontend supports Supabase Auth when `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` are set. Configure the matching `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` for the FastAPI process so protected role checks can validate Supabase access tokens through `/auth/v1/user`. Use only the publishable/anon key; never expose a service-role key in the browser or commit credentials. If these variables are blank, the existing local SQLite/in-memory session flow remains active for local Demo Mode.

Supabase sign-up stores the staff `name` and requested `role` in user metadata. Backend authorization reads roles from the admin-controlled Supabase `app_metadata` field and defaults new users to `STATION_COOK`; promote managers/head chefs from a trusted server-side workflow. If email confirmation is enabled in the Supabase project, the sign-up screen asks the user to confirm their email before signing in.

For PostgreSQL/Supabase, replace the database URL in `backend\app\database.py` with the SQLAlchemy URL supplied by your deployment environment and apply RLS policies in the hosted database. Never put service-role or LLM credentials in the frontend.

## Demo commands

- `Add two chicken biryanis to order 104`
- `Mark order 102 ready`
- `Cancel paneer butter masala from order 108` (requires confirmation)
- `Order 106 collected`
- `Show delayed orders`
- `ऑर्डर 104 में दो चिकन बिरयानी जोड़ो`
- `ఆర్డర్ 104 లో రెండు చికెన్ బిర్యానీలు యాడ్ చేయి`

## Tests

```powershell
cd H:\loud-kitchen
$env:PYTHONPATH = "backend"
python -m pytest backend\tests -q
cd frontend
npm run test:evals
cd frontend
npm run build
```

## Architecture

The browser sends text or browser-transcribed text to `/api/voice/command`. The backend parses it into a structured command, independently resolves menu/order records, applies permitted state transitions in SQLite, writes an activity log, and broadcasts an event over `/ws`. The frontend refreshes from persisted records after each event rather than trusting event payloads as state.

See [docs\architecture.md](docs/architecture.md), [docs\api_documentation.md](docs/api_documentation.md), and [docs\testing.md](docs/testing.md).

## Two-minute hackathon demo

1. Open Overview and point out live queue, real database statistics, spatial station map, and Demo Mode status.
2. Run “Add two chicken biryanis to order 104”; show the ticket and Biryani Station update.
3. Run “Mark order 104 ready”; show the item transition and updated metrics.
4. Run “Cancel paneer butter masala from order 108”; pause at the confirmation gate, then confirm.
5. Open Kitchen Stations to show routing and delayed indicators.
6. Open Analytics and Activity History to show operational impact and auditability.
7. Enable hands-free mode in Settings, say “Hey LOUD”, and issue a command; use the microphone button or text input when browser speech is unavailable.

## Limitations and roadmap

The demo parser is intentionally deterministic and does not claim to be an LLM. A production deployment should add a server-side provider adapter (Google Speech-to-Text and an LLM with JSON schema output), PostgreSQL migrations, stronger station-level authorization, and production observability. Browser speech support varies by browser and microphone permission.
