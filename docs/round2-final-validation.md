# Round 2 Final Validation

## Validation executed

- Backend tests: `python -m pytest backend/tests -q` — 14 passed.
- Frontend evaluation wrapper: `npm run test:evals` — 14 passed.
- Frontend production build: `npm run build` — passed.
- Docker Compose parsing: `docker compose config` — passed.
- Source LOC validation: `python scripts/count_source_lines.py` — 1,734 meaningful lines.
- Local backend health: `/health` — returned database `ok`.
- Local backend orders and menu endpoints responded successfully.
- Local text command `Show delayed orders` executed successfully.

## Docker limitation

Docker Compose startup was not executed successfully because Docker Desktop/Linux Engine is not running and is not installed at the current Windows Docker socket location. The Docker CLI is present, but the daemon returned:

`failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`

Therefore fresh-clone Docker startup, container persistence, container networking, and WebSocket-over-proxy validation remain environmental checks to execute on a machine with Docker Desktop/Engine running.

## Not claimed

- Microphone hardware and browser speech recognition were not validated in an evaluator browser.
- Supabase and OpenAI/Groq/Picovoice integrations were not validated with real credentials.
- Container health and restart persistence were not executed without a Docker daemon.
