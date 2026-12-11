# POKÉBIO v1.0 — Deployment

## Option A — Docker Compose (recommended)

```bash
cp .env.example .env   # set APP_SECRET_KEY for production
docker compose up --build
```

Services: frontend :5173 (Nginx serving the Vite build), backend :8000,
worker, postgres :5432, redis :6379. Ollama is an optional profile:

```bash
docker compose --profile ai up --build   # adds ollama :11434
```

Set `ENABLE_AI=true` and `AI_PROVIDER=ollama` to enable live local inference.
The platform works fully without it.

## Option B — Local development

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
cd ../frontend && npm install && npm run dev   # :5173, proxies /api → :8000
```

## Option C — Single server / VPS

Same as Option A on any Linux host with Docker. Put a reverse proxy
(Caddy/Nginx) in front for HTTPS; this repo ships no TLS by default for
local development. Example Caddyfile:

```
pokebio.example.com {
  reverse_proxy localhost:5173
  reverse_proxy /api/* localhost:8000
}
```

## Notes

- **GitHub Pages alone is not sufficient** for the full platform: the
  frontend can be served statically, but persistence, ingestion, AI
  orchestration, and simulation require the backend.
- Production secrets must not be committed; use `.env` (gitignored).
- Backups: `pg_dump` for Postgres; `backend/data/` holds the SQLite cache
  and user profiles in local mode.
- Database: SQLite by default (`DATABASE_URL`); set
  `DATABASE_URL=postgresql://...` for Postgres (schema in `backend/db/init.sql`).
