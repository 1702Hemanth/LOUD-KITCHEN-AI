# Architecture

```text
React/Vite dashboard
  ├─ REST fetches /api/*
  ├─ Web Speech API (optional push-to-talk / active-tab wake phrase)
  └─ multipart audio → backend Whisper-compatible provider (optional)
  └─ WebSocket /ws
        ↓
FastAPI command and order API
  ├─ deterministic demo parser → ParsedCommand
  ├─ validation + state transitions
  ├─ activity audit log
  └─ event broadcast
        ↓
SQLAlchemy → SQLite (local) / PostgreSQL-compatible deployment
```

The parser never receives a database write capability. It produces an intent-shaped object; the API resolves records and validates all mutations. WebSocket payloads are notifications, and clients re-fetch persisted state after an event.
