# Docker Setup

From a fresh clone:

```bash
git clone https://github.com/1702Hemanth/LOUD-KITCHEN-AI.git
cd LOUD-KITCHEN-AI
docker compose up --build
```

Open `http://localhost:3000`. The backend listens on port `8001` inside the Compose network and is not published to the host.

## Persistence

SQLite is stored at `sqlite:////data/loud_kitchen.db` inside the backend. Docker Compose mounts the `loud-kitchen-data` named volume at `/data`.

```bash
docker compose down
docker compose up -d
```

Do not use `docker compose down -v` for normal restarts; that removes the database volume.

## Health checks

- Frontend: `http://localhost:3000`
- Backend: `http://localhost:3000/api/health` through the Vite proxy
- WebSocket: `ws://localhost:3000/ws`

No `.env` or API key is required for core functionality.
