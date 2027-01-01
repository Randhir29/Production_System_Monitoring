# ProDash

Production analytics, head-timer alerts, ticketing and spares for HPCL LPG bottling plants.
`agent.md` is the single source of truth; `CLAUDE.md` holds the working rules.

## Run (Docker)

Set the variables named in `.env.example` in your shell (never commit values), then:

```bash
docker compose -f deploy/compose.yaml up -d --build
docker compose -f deploy/compose.yaml exec api python -m app.cli create-super-admin --ads-id <ADS_ID>
```

## Run (local, without Docker)

Needs PostgreSQL 16 and Redis. Set the variables of `.env.example`, then:

```bash
uv sync
alembic upgrade head
uvicorn app.main:create_app --factory --reload
npm --prefix prodash-frontend install && npm --prefix prodash-frontend run dev
```

## Checks

```bash
ruff check . && ruff format --check . && mypy app migrations tests prodash-sync/prodash_sync
pytest tests/unit
TEST_DATABASE_URL=postgresql+psycopg://... pytest tests/integration   # TEST_REDIS_URL optional (fakeredis otherwise)
npm --prefix prodash-frontend run build
```

`legacy_reference/` is reference only for porting business logic in P2 to P4. It is not imported, tested or deployed.
