# Round 2 Implementation Audit

## Existing architecture

- React 18 and Vite frontend.
- FastAPI and SQLAlchemy backend.
- SQLite with SQLAlchemy models for users, menu items, orders, order items, and activity logs.
- WebSocket `/ws` broadcasts order and menu changes.
- Browser SpeechRecognition, MediaRecorder, text commands, and an optional Picovoice wake-word path.
- Deterministic parser in `backend/app/services.py`.
- Optional OpenAI/Groq transcription and optional Supabase authentication.

## Existing functionality

The repository already provides a populated dashboard, live order cards, menu CRUD, station views, analytics, activity history, voice parsing, confirmation-gated cancellations, and local demo authentication.

## Identified problems

1. No root Docker Compose or container Dockerfiles existed.
2. Vite used fixed host URLs to `127.0.0.1:8001`, which is inaccessible for in-container browser requests.
3. SQLite used a source-tree database path instead of `DATABASE_URL`.
4. Public local signup accepted an arbitrary role.
5. CORS was limited to Vite's development port.
6. The WebSocket client had no bounded reconnection behavior.
7. Health reporting did not verify database access.
8. Root documentation and setup guides did not prioritize a fresh Docker clone.

## Implementation plan

1. Add Docker Compose and container definitions with a named SQLite volume.
2. Switch frontend API and WebSocket defaults to same-origin paths.
3. Configure Vite proxy routing for `/api` and `/ws`.
4. Read database configuration from `DATABASE_URL`.
5. Add database-backed health checks and enforce least-privilege signup.
6. Improve parser and test coverage.
7. Update setup, testing, architecture, voice, and final validation documentation.

## Risks and mitigations

- Docker Desktop availability varies: document Docker-free tests as a limitation.
- Browser microphone support varies: retain text and browser-recognition fallbacks.
- SQLite has one-writer constraints: keep short transactions and use SQLAlchemy sessions.
- Optional providers may be absent: missing credentials must produce honest unavailable states.
