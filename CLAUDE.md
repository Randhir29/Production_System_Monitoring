```markdown
# CLAUDE.md — ProDash FastAPI Backend

## Prime directive
Read `agent.md` fully before writing any code. It is the single source of
truth for business rules, API contracts, legacy defects, and conventions.

## Stack
- Python 3.12
- FastAPI + Pydantic v2
- SQLAlchemy 2.x async (mysql+aiomysql for central DB, psycopg for plant DBs)
- Alembic for central-DB migrations (plant DBs are read-only, no migrations)
- JWT (python-jose), passlib[bcrypt] for auth
- pytest + pytest-asyncio for tests
- pydantic-settings for config

## Project layout (target)

prodash-api/  
├── app/  
│ ├── core/ # config, db engine factory, security helpers  
│ ├── models/ # SQLAlchemy ORM models (central DB only)  
│ ├── schemas/ # Pydantic request/response models  
│ ├── services/ # business logic (pure functions, no HTTP concerns)  
│ ├── repositories/ # SQL queries (central DB and plant DB)  
│ ├── api/  
│ │ ├── v1/ # clean typed router (/api/v1/...)  
│ │ └── legacy/ # parity router (/prodash/...) for transition testing  
│ └── main.py  
├── tests/  
│ ├── unit/  
│ └── parity/ # compare legacy PHP output vs new Python output  
├── alembic/  
├── agent.md  
├── CLAUDE.md  
├── pyproject.toml  
└── .env.example


## Critical rules (never break these)
- Business logic lives in `services/` only. Routers call services, never SQL.
- Plant DBs are READ-ONLY. No INSERT/UPDATE/DELETE against plant connections.
- PHP numeric compatibility: use `php_round()` (Decimal ROUND_HALF_UP), not Python built-in `round()`.
- Password hash: bcrypt(base64(sha384(password))) — see agent.md §7.8.
- SQL: always use bound parameters. No f-string SQL.
- Preserve all legacy defects (D-01..D-27) unless agent.md §11 says otherwise.
- Log every plant DB connection attempt with latency.

## Environment variables (never hardcode)
All secrets come from `.env` (gitignored). Use `.env.example` with placeholder values only.

## Definition of done (per feature)
1. Service layer function with full type annotations
2. Unit test (mocked DB)
3. Parity test comparing output to PHP baseline (where possible)
4. OpenAPI doc strings on every route
5. No linting errors (`ruff check .`)

## Engineering Workflow and Obsidian Knowledge Management

### Before Starting Work

- Read `agent.md` fully and follow its business rules.
- Review `docs/development/EXECUTION-ROADMAP.md` for the current execution phase.
- Inspect Git branch, working-tree status, recent changes, and relevant tests before modifying files.
- Verify the actual repository structure and current implementation before assuming anything about the code.
- Review relevant Obsidian notes using the configured MCP integration when available.

### Development Workflow

- Execute the roadmap one phase at a time.
- Before significant implementation, explain the objective, affected files, proposed changes, risks, and acceptance criteria.
- Preserve existing business logic, approved API contracts, and legacy behavior.
- Do not begin frontend development until backend testing, schema discovery, analytics requirements, and frontend scope have been reviewed and approved.
- Never modify production data or execute destructive operations without explicit authorization.
- Keep plant database connections read-only.
- Do not replace existing implementations merely to match the proposed project layout.

### Testing and Evidence

- Report actual commands executed, test results, failures, and limitations.
- Never claim that a test, database connection, or integration succeeded without evidence.
- Investigate failures instead of silently skipping, suppressing, or weakening tests.
- Distinguish verified facts, assumptions, proposed changes, and unresolved blockers.

### Obsidian Knowledge Management

- Reuse the existing Obsidian vault and MCP integration.
- Verify MCP connectivity and the approved vault location before attempting operations.
- Record meaningful architecture explanations, data dictionaries, SQL explanations, analytics definitions, testing evidence, decisions, and learning notes in the appropriate existing folders.
- Avoid creating duplicate notes or folders unnecessarily.
- Never store API keys, passwords, tokens, or unrestricted sensitive production data in notes.
- If Obsidian access fails, report the error. Do not claim that notes were created or updated unless the operation succeeded.

### Phase Completion

At the end of each phase, report:

1. Work completed.
2. Files created or modified.
3. Tests executed and actual results.
4. Obsidian notes actually created or updated.
5. Outstanding issues and blockers.
6. Recommended next steps.

Stop at the end of each phase and wait for explicit approval before proceeding.
```