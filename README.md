# Loud-Kitchen

Loud-Kitchen is a voice-first kitchen operating system for restaurant teams. It validates natural-language commands, updates persisted kitchen orders, records activity, and synchronizes connected screens through WebSockets.

## Features

- Live order board and station workload views
- Menu management and availability controls
- Preparing, ready, collected, priority, cancellation, and item workflows
- Browser speech recognition and MediaRecorder audio input
- Text command fallback
- Deterministic English, Hindi, and Telugu-aware command aliases
- SQLite persistence and real-time WebSocket updates
- Local demo authentication and optional Supabase authentication

## Technology

- React 18 and Vite
- FastAPI
- SQLAlchemy and SQLite
- WebSockets
- Docker Compose

## Fresh-clone startup

Prerequisites: Docker Desktop or Docker Engine with Docker Compose.

```bash
git clone https://github.com/1702Hemanth/LOUD-KITCHEN-AI.git
cd LOUD-KITCHEN-AI
docker compose up --build
```

Open `http://localhost:3000`.

The backend health endpoint is available through `http://localhost:3000/api/health`. No `.env` file or API key is required.

## Optional integrations

Copy `.env.example` only if optional integrations are needed. Missing credentials do not prevent startup.

- OpenAI or Groq: server-side recorded-audio transcription
- Supabase: hosted authentication
- Picovoice: optional dedicated “Hey LOUD” wake-word detection
- Browser SpeechRecognition: no-key hands-free and push-to-talk fallback

Never place server-side secrets in `VITE_*` variables.

### Supabase email confirmation

When using Supabase authentication, keep email confirmation enabled in the Supabase Auth email provider settings. The backend associates authenticated Supabase accounts with local restaurant users using the email returned by Supabase, but it does not independently check the email-confirmation status. Therefore, whether an email is verified is controlled by the Supabase project configuration, not enforced by this application.

## Voice commands

- `Add two chicken biryanis to order 104`
- `Add one paneer butter masala to order 108`
- `Mark order 104 ready`
- `Mark order 104 as preparing`
- `Order 104 collected`
- `Show delayed orders`
- `Cancel paneer butter masala from order 108`
- `Set order 104 as urgent`
- `Make order 105 high priority`
- `Show biryani station orders`
- `Show beverage station orders`

Destructive cancellations require confirmation. The text command field remains available when microphone access is denied or unsupported.

## Database and persistence

Local SQLite default: `backend/loud_kitchen.db`.

Docker SQLite: `sqlite:////data/loud_kitchen.db` in the `loud-kitchen-data` named volume.

```bash
docker compose down
docker compose up -d
```

Do not use `docker compose down -v` unless the database should be deleted.

## Tests

Backend:

```bash
python -m pytest backend/tests -q
```

Frontend evaluation runner:

```bash
cd frontend
npm run test:evals
npm run build
```

Docker configuration:

```bash
docker compose config
```

## API documentation

With the containers running, open `http://localhost:8001/docs` only if the backend port is published. The default Docker setup exposes the API through the frontend proxy.

## Repository guide

- `backend/app/main.py`: FastAPI routes, authentication, voice commands, WebSockets
- `backend/app/services.py`: deterministic parser and serialization
- `backend/app/database.py`: models, seed data, database configuration
- `frontend/src/App.jsx`: dashboard and kitchen workflows
- `frontend/src/api.js`: same-origin API/WebSocket client
- `docs/`: architecture and validation guides

See [docs/docker-setup.md](docs/docker-setup.md), [docs/testing.md](docs/testing.md), [docs/voice-command-reference.md](docs/voice-command-reference.md), and [docs/architecture.md](docs/architecture.md).
