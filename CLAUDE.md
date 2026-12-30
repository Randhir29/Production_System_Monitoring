# CLAUDE.md — ProDash

## Prime directive

Read `agent.md` before writing any code. It is the single source of truth for business rules, schema,
APIs, permissions and phases. If code and `agent.md` differ, `agent.md` is right. If something is not
specified, do not guess: make it an admin setting with no value, and ask.

## What ProDash is

Production analytics, head-timer alerts, ticketing and spares for HPCL LPG bottling plants
(about 60 plants, about 2,500 records per hour each, about 10,000 users).
A sync worker copies new plant rows to a central database. Users see central data only.

## Stack

- **Front end:** React, TypeScript, Vite, Ant Design, Apache ECharts, Zustand, Playwright
- **Back end:** Python 3.12, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.x async, Alembic,
  argon2-cffi, Pytest
- **Data:** PostgreSQL (central database), Redis (cache, locks, rate limits, single-flight)
- **Plant drivers, read-only, sync worker only:** psycopg (PostgreSQL plants), aiomysql (MySQL plants)
- **Operations:** Docker Compose on one server, Prometheus, Grafana, Sentry, JSON logs, GitHub Actions

## Repository

```
prodash-backend/
├── app/                 # API: core/, modules/<name>/{api,schemas,service,queries,models,rules}.py, legacy/
├── migrations/          # Alembic, central database only
├── prodash-sync/        # sync worker: cycle.py, jobs.py, adapters/{kosan_old,kosan_new,mysql_old}.py
├── prodash-frontend/    # React app and e2e/
├── tests/               # unit/, integration/, fixtures/
├── deploy/              # Compose files, Dockerfiles, prodash.toml, prometheus/, grafana/
└── .github/workflows/   # ci.yml, release.yml
```

Full tree: agent.md §2.4.

## Rules you must never break

1. **Plant databases are read-only.** SELECT only. No DDL, no functions, no writes, no migrations.
2. **Users never reach a plant database.** Only the sync worker connects to plants. More users must not
   cause more plant queries.
3. **The sync worker is a separate container.** Never run it, or any background job, in Uvicorn.
4. **One adapter per schema variant** (`kosan_old`, `kosan_new`, `mysql_old`), each with its own code
   lists from agent.md §4. Never share or mix codes.
5. **Bound parameters only.** Never put a value into SQL text.
6. **No secrets, IP addresses or user names** in code, tests, logs, documents or commits. Use the
   environment variable names of agent.md §17.2. Plant passwords are Fernet-encrypted.
7. **`AUTH_MODE=local` never runs in production.** The app must refuse to start.
   Both modes share the same tokens and RBAC.
8. **The central database is PostgreSQL.** No other central database is supported.
9. **Plant key = `sap_id`.** No short names.
10. **Use `php_round()`** (half away from zero) for business rounding, never `round()`.
11. **Every endpoint checks permission and scope on the server.** Hiding a menu is not a check.
12. **Do not invent business values or codes.** Codes marked "pending OEM" (agent.md §4.7) stay marked until
    the OEM list arrives.

## Coding style

- Write the simplest production-quality Python that works.
- Loosely coupled modular monolith. No unnecessary classes, wrappers or design patterns.
- One clear purpose per module and per function. Full type hints.
- Modules talk only through service functions, never through each other's tables.
- Routers validate, check permission and call one service function. No SQL and no calculations there.
- Calculations live in `rules.py`: no database, no web code.
- No `print`, no commented-out code, no bare `except`.
- `/prodash` is a thin, transitional router, to be removed later. Do not add features to it.

## How to work

1. Build phase by phase, in the order of agent.md §21. Do not start a phase before the owner has
   accepted the previous one.
2. Before coding, look at the branch, the working tree and the existing code. State the goal, files,
   risks and exit criteria in a few lines.
3. One feature per pull request: migration, service, API, screen and tests together.
4. A changed rule is updated in `agent.md` in the same pull request.
5. Work out expected test values by hand from agent.md §8. Never copy program output or screenshot
   numbers into a test.
6. Report what was really run and what happened. Never claim a test or connection that you did not see
   succeed. Do not skip or weaken a failing test.
7. Never change production data or run a destructive command without clear permission.
8. At the end of a phase, report: work done, files, tests with results, open points, next step.
   Then stop and wait for approval.

## Definition of Done

- [ ] Types complete; `ruff` and `mypy` clean
- [ ] Unit tests, and integration tests on the PostgreSQL and MySQL plant fixtures
- [ ] Allowed and refused tests for permission and scope
- [ ] Migration runs up, down and up
- [ ] OpenAPI documentation with rule number and error codes
- [ ] Metrics and JSON logs for new jobs, errors and slow paths
- [ ] `agent.md` updated

Full list: agent.md §23.

## Commands

```bash
# Start and stop
docker compose -f deploy/compose.yaml up -d --build
docker compose -f deploy/compose.yaml down

# Local development
uvicorn app.main:create_app --factory --reload     # API
python -m prodash_sync.main                         # sync worker
npm --prefix prodash-frontend run dev               # front end

# Database
alembic upgrade head
alembic revision -m "describe the change"

# First users (password from a hidden prompt or stdin, never as an argument)
python -m app.cli create-super-admin --ads-id <ADS_ID>
python -m app.cli seed-test-users                   # AUTH_MODE=local only, one user per role

# Tests and checks
pytest tests/unit
docker compose -f deploy/compose.test.yaml up -d && pytest tests/integration
npm --prefix prodash-frontend run e2e
ruff check . && ruff format --check . && mypy app prodash-sync
```
