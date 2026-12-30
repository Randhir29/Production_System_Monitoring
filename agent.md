# agent.md — ProDash

> The single source of truth for ProDash: what the system does, how it is built, and in which order it is delivered.
> For every person or AI agent that writes, reviews or tests ProDash code.
> **A rule changes here first, then in code, in the same pull request.**

---

## 0. How to use this file

| You are asked to… | Read first |
|---|---|
| Start any work | §0, §2, §21 (your phase), §23 |
| Read data from a plant | §4, §6 |
| Add or change a table | §7 |
| Calculate a KPI, chart, table or report | §3, §8 |
| Build head timer, ticket, spares or mail features | §9, §10, §11, §12 |
| Touch login, roles, scopes or menus | §13 |
| Add an endpoint or a screen | §14, §15 |
| Add a setting | §22 |

**Words used in this file**

| Mark | Meaning |
|---|---|
| **Owner** | Value or rule given by the product owner. |
| **Carried over** | Value from the earlier ProDash specification, kept unchanged. |
| **Design** | Technical choice made in this specification. It is not a business value and may be tuned in the settings. |
| **Not set** | The owner has not given a value. The setting is empty and the feature that needs it stays off until an admin fills it in. |
| **[CONFIRM-nn]** | A question for the owner, listed in §0.1. The text states what the code does until it is answered. |
| **[pending OEM]** | The OEM document of this variant is silent or contradicts itself on this code. Stored as `needs_confirmation = true` and shown on every affected screen and report (§4.7). |

**Prompt recipe for coding tasks**

```
Context: follow CLAUDE.md and agent.md. Phase: P<n> (§21). Feature: <name>.
Rules: business rule §8.<n>; tables §7; API §14; permission §13.5; settings §22.
Deliver: migration + service + API + screen + tests + agent.md update if a rule changed.
Do not invent business values. An unspecified value becomes a setting with no default.
```

### 0.1 Open questions for the owner

| Id | Question | What the code does until answered |
|---|---|---|
| CONFIRM-20 | A plant's variant is changed on a day that already has stored rows. The first-load rule reads that day again from 00:00 in the new layout, so cylinders present in both layouts would count twice for that day. How should this day be treated? | The Super Admin sees a warning with the number of rows already stored for the day and must confirm. Nothing is deleted (§5.1). |
| CONFIRM-21 | In the CSV, 69 of 96 carousels have a rated productivity above their maximum productivity. | The CSV values are used. Such a carousel gets the "data anomaly" flag when it runs at its rated output (§8.13). |
| CONFIRM-22 | How do Late Start and Early Stop count when a shift has no cylinder at all on an operating day? | The shift is shown as "no production". Its Available Hours count, it is a full stoppage, and it adds nothing to Late Start, Early Stop or Intervening Gaps (§8.8). |
| CONFIRM-23 | How is the value of an issued part calculated? An issue has no agreement item, and one part can have several rates (one per state). | Quantity × the rate of the latest linked receipt of the same part at the same plant, up to the issue date. Without such a receipt the value is "not available"; it is never estimated (§11.4). |
| CONFIRM-24 | The high-usage thresholds are one value for all parts. Should they differ per part or usage area, for example for gaskets and gearboxes? | One quantity and one value threshold for all parts (§11.5). |

Questions 01 to 19 are answered and built into the text. Their numbers are not used again.

---

## 1. Summary

**ProDash** is the production analytics and maintenance application for HPCL LPG bottling plants.

| Item | Value |
|---|---|
| Plants | about 60; the plant workbook lists 55 in 40 regions and 7 zones |
| Load | about 2,500 records per hour per plant |
| Users | about 10,000 |
| Plant databases | external, read-only, in three layouts (§4) |
| Central database | PostgreSQL, owned by ProDash |
| Time zone | Asia/Kolkata (IST) |

ProDash does the following:

1. **Collects** new rows from each plant through one sync worker and stores them centrally.
2. **Shows** production, productivity, check-scale rejection, valve-leak (GD/ELD) and O-ring (PT/OLD) rejection, scale performance and reports by plant, zone and carousel.
3. **Detects** GD/PT tests done faster than the set timer, and GD/PT heads or vision units that do not work, and mails the right people.
4. **Tracks** maintenance tickets with escalation.
5. **Tracks** spare parts stock, receipts and issues across plants.

The former PHP application is permanently shut down. Only its business rules are kept, in §8. There is no comparison with it.

**Core acceptance rule: more users must never cause more plant queries.**

**Out of scope:** HAProxy and load balancing (Data Centre team); Data Centre link statistics; writing anything to a plant database; creating purchase or release orders.

---

## 2. Architecture

### 2.1 Data flow

```mermaid
flowchart LR
  subgraph Plants["Plant databases (external, read-only)"]
    K1["kosan_old<br/>PostgreSQL"]
    K2["kosan_new<br/>PostgreSQL"]
    M1["mysql_old<br/>MySQL"]
  end
  subgraph Server["One ProDash server (Docker Compose)"]
    W["prodash-sync worker<br/>adapters, summaries, alerts,<br/>escalation, mail, archival"]
    DB[("Central PostgreSQL")]
    R[("Redis")]
    API["ProDash API (FastAPI)<br/>serves the React app"]
    P["Prometheus + Grafana"]
  end
  K1 -- "new rows only" --> W
  K2 -- "new rows only" --> W
  M1 -- "new rows only" --> W
  W --> DB
  W <--> R
  API <--> DB
  API <--> R
  W -- mail --> S["SMTP server"]
  API -- "AUTH_MODE=ldap" --> L["HPCL LDAP API"]
  U["Users' browsers"] --> LB["Load balancer<br/>(Data Centre team)"] --> API
  P -. metrics .-> API
  P -. metrics .-> W
```

### 2.2 Fixed architecture rules

| # | Rule |
|---|---|
| 1 | Loosely coupled modular monolith. One code base, two processes: **API** and **sync worker**. No microservices. |
| 2 | Only the sync worker connects to plant databases. The API image does not contain the plant adapters or the MySQL driver. |
| 3 | The sync worker is its own container. It never runs inside a Uvicorn worker. |
| 4 | User requests read only the central database and Redis. "Refresh" re-reads central data. |
| 5 | Plant databases are read-only: no INSERT, UPDATE, DELETE, DDL or functions. |
| 6 | All calculations run on central data. |
| 7 | A module reads and writes only its own tables. It uses another module only through that module's `service.py`. Database foreign keys between modules are allowed. |
| 8 | Central database = PostgreSQL, everywhere, in every environment. |

### 2.3 Stack

| Layer | Choice |
|---|---|
| Front end | React, TypeScript, Vite, Ant Design, Apache ECharts, Zustand; Playwright for end-to-end tests |
| Back end | Python 3.12, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.x async, Alembic, argon2-cffi |
| Data | PostgreSQL (central), Redis (cache, locks, rate limits, single-flight) |
| Drivers | psycopg for the central database and PostgreSQL plants; aiomysql for MySQL plants (worker only) |
| Tests | Pytest, Playwright |
| Operations | Docker, Docker Compose, Prometheus, Grafana, Sentry, JSON logs, GitHub Actions |

### 2.4 Repository tree

```
prodash-backend/                     # repository root
├── CLAUDE.md  agent.md  README.md  pyproject.toml  alembic.ini
├── .env.example                     # variable names only
├── app/                             # API process and all business modules
│   ├── main.py                      # create_app(): routers, middleware, lifespan
│   ├── cli.py                       # create-super-admin, seed-test-users, import, rewind-watermark
│   ├── core/                        # shared technical code, no business rules
│   │   ├── config.py                # environment + prodash.toml; refuses unsafe start
│   │   ├── db.py                    # central engine and session
│   │   ├── redis.py                 # cache, lock, single-flight, rate limit
│   │   ├── errors.py                # error envelope
│   │   ├── logging.py               # JSON logs, request id
│   │   ├── security.py              # JWT, Argon2id, Fernet
│   │   ├── timeutils.py             # IST helpers
│   │   └── rounding.py              # php_round
│   ├── modules/                     # one folder per module
│   │   ├── auth/  audit/  masters/  settings/  sync/  events/
│   │   ├── dashboard/  scales/  reports/          # read events only through events/service.py
│   │   ├── head_timer/  tickets/  spares/  notifications/  alerts/
│   │   └── <module>/{api.py, schemas.py, service.py, queries.py, models.py, rules.py}
│   └── legacy/router.py             # /prodash — transitional, to be removed later
├── migrations/                      # Alembic, central database only
├── prodash-sync/                    # sync worker package
│   ├── pyproject.toml
│   └── prodash_sync/
│       ├── main.py                  # job loop, signals, metrics port
│       ├── cycle.py                 # one plant sync cycle
│       ├── jobs.py                  # probe, summaries, breaches, reconcile, escalation, mail, archive
│       └── adapters/{kosan_old.py, kosan_new.py, mysql_old.py}
├── prodash-frontend/
│   ├── package.json  vite.config.ts  playwright.config.ts
│   ├── src/{api, components, features, layout, stores, theme}/
│   └── e2e/
├── tests/{unit, integration, fixtures}/   # fixtures: PostgreSQL and MySQL plant seeds
├── deploy/
│   ├── compose.yaml  compose.test.yaml  Dockerfile.api  Dockerfile.sync
│   ├── config/prodash.toml          # non-secret technical settings
│   └── prometheus/  grafana/
└── .github/workflows/{ci.yml, release.yml}
```

A module folder holds only the files it needs. `rules.py` holds pure calculations and imports no database or web code. The worker installs `app` as a package and calls module services; it does not call the API over HTTP.

### 2.5 Coding style

- Use the simplest production-quality Python that works. No class, wrapper, base class or design pattern without a present need.
- Functions first. Classes only for Pydantic schemas and SQLAlchemy models.
- One clear purpose per module and per function. Type hints everywhere.
- Routers: validate, check permission, call one service function. No SQL, no calculations.
- SQL: bound parameters only. Never build SQL from input text.
- Use `php_round()` for business rounding, never `round()`.
- No `print`, no commented-out code, no bare `except`.

---

## 3. Glossary

| Term | Meaning |
|---|---|
| `sap_id` | SAP plant code. The only plant key in APIs, URLs and tables. |
| Zone / region | A zone contains regions (LPG regional offices); a region contains plants. |
| Carousel (`carousal`, `system_id`, `MODULE_ID`) | One rotary filling line of a plant, numbered 1, 2, 3 … |
| Head / scale | One filling position on a carousel, or one test position of the GD or PT station. |
| `heads` | Number of filling heads of a carousel. **Head class:** 12H, 24H, 48H, 72H. |
| Check scale (CS) | Weighing station after filling. |
| Filling scale (FS) | kosan_new only: rows written by the filling heads themselves. |
| GD = ELD = Valve Leak | Gas detector / electronic leak detector. Screen label "Valve Leak" or "ELD". |
| PT = OLD = ORT = O-Ring | Pressure / O-ring leak test. Screen label "O-Ring Leak" or "OLD". |
| Cylinder type | `1` = 14.2 kg, nominal net 14,200 g. `2` = 19 kg, nominal net 19,000 g. |
| 19 kg equivalence | In productivity a 19 kg cylinder counts as 1.25 cylinders. |
| Variation `d` | `check_net − nominal net` of the cylinder's own type, in grams. |
| Sort-out | Cylinder rejected by a station. |
| Rated productivity | Rated output of a carousel, cylinders per hour. |
| Production day | §8.2. |
| Phase | Normal, break or overtime (§8.7). |
| Gap / stoppage | Time between two consecutive cylinders above a threshold. |
| Breach | GD/PT gap **shorter** than the set timer (§9). |
| OEM | Equipment supplier who serves the plants of a region. Has no login. |
| Watermark | Last source row stored for a plant and stream. |
| Freshness | How old the central data of a plant is. |

---

## 4. Schema variants and code tables

Every plant has exactly one variant. Each variant has one read-only adapter and its **own** code lists. The lists below are copied from the query documents and stored as versioned rows in `code_table_versions`, `station_codes` and `status_codes`. Administrators can view them. Never copy a code from one variant to another.

**OEM rule (Owner).** The OEM-provided schema document of a variant is the only authority for its status codes, station codes, production-excluded codes, drill-down codes and rejection categories. ProDash never derives, merges or guesses a code. What the document leaves open is marked [pending OEM] (§4.7).

### 4.1 Comparison

| Topic | kosan_old | kosan_new | mysql_old |
|---|---|---|---|
| Database | PostgreSQL | PostgreSQL | MySQL |
| Production table | `production_log` | `DATA_BASIC` + `DATA_PRODUCTION` + `DATA_PROCESSES`, joined on `ENTRY_ID` | `production_data` |
| GD/PT table | `event_log` | same three tables | `gd_pt_data` |
| Row id | `production_log_id`, `event_log_id` | `ENTRY_ID` | `production_log_id`, `event_log_id` |
| Event time | `process_date` | `ENTRY_TIME` | `process_date` |
| Carousel | `system_id` | `MODULE_ID` | `system_id` |
| Station found by | `process_id` | `EQUIPMENT_ID`, or `MODULE_ID` + `PROCESS01_ADDRESS_ID` | `process_id` |
| Status | `process_status` | `EQUIPMENT_PROCESS_RESULT` | `process_status` |
| Head | `device_id` | `POSITION_ID` | `device_id` |
| Net weight | `check_net` | `PRODUCTION_CHECK_NET` | `check_net` |
| Cylinder owner filter | none | `CYL_OWNER IN (0,1)` | none |
| Scale analytics read | check-scale rows | filling-scale rows (FS) | check-scale rows |
| Check-scale rejection, cylinder types | all | 14.2 kg and 19 kg | all |
| Source document | Kosan Old DB Schema Prodash Queries | Kosan New DB Schema Prodash Queries | MySQL Old DB Schema ProDash Queries |

`machine_id` is stored for trace only. The earlier list of "plants with device id" is gone: the head is always the column in this table.

### 4.2 Where the documents and this specification differ

| Topic | In the query documents | Rule here |
|---|---|---|
| Time interval | Kosan documents use `>= from AND < to`; MySQL uses `BETWEEN` | Inclusive `BETWEEN` for all (Owner) |
| Rows after midnight | Kosan documents move rows before a "day boundary" to the previous day | They belong to the same calendar date (Owner, §8.2) |
| Start of the normal phase | Kosan documents mention shifting it to the first cylinder | Not used; the phase starts at the shift start (§8.7) |
| GD query, kosan_old | The printed query has no `process_id` filter | The filter 3, 23 applies, as the document's own table says |
| 19 kg accuracy | Upper and lower bound mix 14,200 and 19,000 | 19,000 for both bounds (D-01) |
| Average and deviation of 19 kg | Two documents use 14,200 for both types | Own nominal weight of each type (D-02) |
| Check-scale ids, MySQL | Some queries use 2, others 2 and 22 | One setting per plant, used by all calculations (§4.3) |
| Pre- and post-shift overtime, MySQL | Joined so that totals can multiply or vanish | Summed separately (§8.7.4) |
| Check-scale rejection, kosan_new | The query counts 14.2 kg only | Both cylinder types (Owner) |
| ELD and OLD drill-down, kosan_new | The queries also match module 1 / address 3 (check scale) rows | Equipment 29 (GD) and 30 (PT) only [pending OEM] |
| Per-scale first and last time, kosan_new | Per `EQUIPMENT_ID` | Per carousel, as in the other variants |

### 4.3 Station identification

| Station | kosan_old | kosan_new | mysql_old |
|---|---|---|---|
| CS (check scale) | `process_id` 2, 22 | `EQUIPMENT_ID = 2`, **or** `MODULE_ID = 1 AND PROCESS01_ADDRESS_ID = 3` | `process_id` 2, 22 |
| FS (filling scale) | — | `EQUIPMENT_ID = 11`, **or** `MODULE_ID = 1 AND PROCESS01_ADDRESS_ID BETWEEN 32 AND 55` | — |
| GD | `process_id` 3, 23 | `EQUIPMENT_ID = 29` [pending OEM] | `process_id` 3 |
| PT | `process_id` 4, 24 | `EQUIPMENT_ID = 30` [pending OEM] | `process_id` 4 |
| OP (operation, only for non-operating days) | `process_id` 1 | not defined; CS rows are used [pending OEM] | `process_id` 1 |
| VISION | not defined [pending OEM] | not defined [pending OEM] | not defined [pending OEM] |

**Check-scale ids per plant.** `plants.check_scale_process_ids` overrides the default 2, 22 for one plant. A MySQL plant may be set to 2 only. It does not apply to kosan_new.

One kosan_new row can match both CS and FS. It is then stored twice, once per station, with different `source_stream` values (§6.3).

### 4.4 Status codes

**Check scale (CS)**

| Category | kosan_old | kosan_new | mysql_old | Counts as sort-out |
|---|---|---|---|---|
| accepted | 0 | 0, 128 | 0 | no |
| underfilled | 1040 | 1040, 1042, 1298, 17424 | 1 | yes |
| overfilled | 2064 | 2064, 2072, 4120 | 2 | yes |
| negative_tare | 1296, 5392 | 1296 | 1296, 5392 [pending OEM] | yes; mysql_old: no |
| positive_tare | 17424 | 16384, 20496 | 17424 [pending OEM] | yes; mysql_old: no |
| timeout | 1048, 4120 | 4112 | 1048, 4120 [pending OEM] | yes; mysql_old: no |
| other_error | 1041, 1042, 2192, 4112, 4113, 5136, 6160 | 1, 2, 8, 16, 17, 32, 1041, 1044, 1048, 1168, 2192, 4114, 18448 [pending OEM] | 3 | yes |
| comm_error | below 0, or 4096 | not mapped [pending OEM] | not mapped [pending OEM] | no |
| uncategorised | any other code | any other code | any other code, including 1040 and 2064 | no; it is still in the total |

For kosan_new, the document lists these codes as rejected but names no category for them. They count in total rejection and are shown under "Other Errors" until the OEM names the category.

For mysql_old, tare and timeout codes are shown but not added to total rejection until the OEM list says so.

**Code sets that are not categories**

| Set | Used by | kosan_old | kosan_new | mysql_old |
|---|---|---|---|---|
| Excluded from production | production, productivity, phases, scale counts | 1296, 5392, 17424 | 1296, 16384, 20496 [pending OEM] | 1296, 5392, 17424 |
| Accepted for filling accuracy | §8.4.2 | 0, 1040, 2064 | 0, 128, 1040, 1042, 1298, 2064, 2072, 4120, 17424 | 0, 1040, 2064 [pending OEM] |
| Accepted for filling statistics | §8.5.5 | 0, 1040, 2064 (Carried over) [pending OEM] | not defined; the accuracy list is used [pending OEM] | 0 |
| Accepted for FS scale counts | §8.5.1, §8.5.3 | — | 0, 128, 1040, 1042, 1298, 2064, 2072, 4120, 17424 | — |
| Excluded from activity test | non-operating days | 16 | 16 | 16 |

The kosan_new production list comes from the document's bottling and productivity queries. The same document also names 1296, 5392, 17424 in two notes; that is why it is pending.

**GD and PT**

| Station | Category | kosan_old | kosan_new | mysql_old |
|---|---|---|---|---|
| GD | accepted | 0 | 0 [pending OEM] | 0 |
| GD | leak | 272 [pending OEM] | not mapped [pending OEM] | 1 |
| PT | accepted | 0 | 0 [pending OEM] | 0 |
| PT | leak | 8208 [pending OEM] | not mapped [pending OEM] | 1 |
| PT | no_connect | 16400 [pending OEM] | not mapped [pending OEM] | 16400 |
| PT | timeout | 18 [pending OEM] | not mapped [pending OEM] | 18 |
| GD, PT | others | any other code | any code except 0 | any other code |

For GD and PT every code other than "accepted" is a rejection. The kosan_old drill-down codes are Carried over; its query document does not list them, so they are pending.

### 4.5 Row filters per variant

| Filter | kosan_old | kosan_new | mysql_old |
|---|---|---|---|
| Rows read from the plant | CS, OP, GD, PT ids | stations CS, FS, GD, PT with `CYL_TYPE IN (1,2) AND CYL_OWNER IN (0,1)` | CS, OP, GD, PT ids |
| `cs_rejection_cyl_types` | none (null) | none (null) | none (null) |

### 4.6 Changing a code table

1. A user with `code_table.manage` uploads or enters a new version in state `draft`.
2. The preview shows how many stored rows of the last full day would change category.
3. Activation retires the old version, writes `audit_log`, re-categorises stored rows in monthly batches and queues their days for a summary rebuild.
4. Every event row keeps its raw `status_code` and the `code_version_id` used, so no plant re-read is needed. Rows that were never read, because a station rule did not match them, need a watermark rewind (§6.6).

### 4.7 Codes pending from the OEM

| Topic | Rule |
|---|---|
| Mark | `needs_confirmation = true` on the `status_codes` or `station_codes` row |
| Where shown | A "Codes pending from OEM" note on every screen, report and export whose figures use such a row. The API sends the list in `pending_oem` (§14.1). |
| Code missing altogether | The variant's version notes name the missing item, for example "communication error, kosan_new"; it is shown the same way |
| How it ends | Super Admin loads the corrected OEM list as a new code-table version (§4.6). Rows confirmed by the new list have `needs_confirmation = false`. |
| Vision station | The owner supplies the code from the OEM. Until then vision units are not checked (§9.5). |

---

## 5. Plant and carousel master

### 5.1 Plant master

Administrators add, edit and deactivate plants while the system runs. The fields are in `plants` (§7.5).

| Rule | Detail |
|---|---|
| Key | `sap_id`. No short names. |
| Region and zone | A plant has a region; the region has one zone. |
| Password | Encrypted with Fernet, key from `FERNET_KEY`. Never stored, logged, exported or returned in plain text. The API returns only `password_set: true/false`. |
| Account | The plant account should be a dedicated read-only database user. The accounts in the attached workbook are administrative ones; ask each plant to replace them. |
| Schema variant | Set and changed **only by Super Admin** (`plant.schema_variant.manage`), on the plant master screen or by bulk upload. An Admin sees it read-only. |
| Variant and `db_type` | They must match. A composite foreign key enforces it: `mysql` allows only `mysql_old`; `postgres` allows `kosan_old` or `kosan_new`. The `db_type` of a plant with a variant can therefore change only together with the variant. |
| Variant names | Screens show `display_name`, for example "Kosan Old" or "Kosan New (Makeen)". Super Admin can edit it. The codes never change. |
| Activation | Needs a schema variant and complete connection details. A database CHECK enforces this. After a variant was set or changed, it also needs a successful probe made after that time. |
| Test connection | Queues a probe for the worker and shows its result. The API never opens the connection. |
| Deactivation | Sync stops; history stays visible. |

**Changing a plant's schema variant.** All steps run in one transaction.

1. The plant must be inactive; otherwise 409 `PLANT_ACTIVE`.
2. The plant's current watermarks are retired (`retired_at`). They are kept and never used again.
3. New watermarks are created for the read streams of the new variant (§6.3), starting at id 0. The first-load rule of §6.6 applies: the current day only, counted from the day of activation.
4. All stored central rows stay. Each keeps its own `source_stream` and code version.
5. If rows are already stored for the current day, the Super Admin sees their number and must confirm [CONFIRM-20].
6. `audit_log` records the old and the new value.
7. A probe must succeed before the plant can be activated again; otherwise 409 `PROBE_REQUIRED`. The probe also checks that the tables of the new variant exist and reports `SCHEMA_MISMATCH` if not.

The first setting of a variant follows the same steps; there is nothing to retire then.

### 5.2 Seeding plants

| Source | `LPG_Master_Dataf.xlsx`, sheet "LPG Plant Details", 55 rows |
|---|---|
| Used columns | sap_id, host address, port, user name, password, db_name, db_type, plant_name, region, zone |
| `db_type` | 2 plants are MySQL and 53 are PostgreSQL |
| `schema_variant` | Not in the workbook. The importer leaves it empty; Super Admin sets it per plant, on screen or with an added `schema_variant` column. If any other user uploads a row with a value in that column, the row is rejected with the reason "schema_variant can be set only by Super Admin". |
| Passwords | The cells hold already-encrypted text with a prefix. Import them only if the same Fernet key is available; otherwise leave the password empty and have an admin enter it. |
| File handling | Upload through the import screen or CLI. Never commit the file to the repository. |

### 5.3 Carousel configuration

The database is the only source (D-11, D-12). There is no YAML file and no constant for these values.

| Field | Editable by |
|---|---|
| heads, rated_productivity, max_productivity, min_productivity, shifts, breaks | Super Admin, Admin |
| gd_heads, pt_heads, vision_units | Super Admin, Admin; Maintenance Officer for the own plant |

- A carousel has 0 to n shifts and 0 to n breaks. Each has a start and a stop, which may both be empty.
- A zero-length break is stored and ignored.
- A shift must stop after it starts, because a production day ends at 23:59:59.999 (§8.2). **Shifts crossing midnight are not supported in this version.** The service and a database CHECK refuse them.
- Breaks are sorted by start time before use. Shifts must not overlap. The service checks both.
- An edit creates a new `carousel_config_versions` row with `valid_from`. The default is today. An earlier date is allowed and rebuilds the summaries of the affected days.
- Every report uses, for each production day, the version valid on that day.

### 5.4 Seeding carousels

| Source | Used for | Size |
|---|---|---|
| `lpg_carousal_details_corrected.csv` — **authoritative** | heads, rated_productivity, max_productivity, min_productivity, shifts (`production_hrs`), breaks | 96 carousels in 55 plants |
| `LPG_Master_Dataf.xlsx`, sheet "Carousel Details" | **only** gd_heads, pt_heads, Vision_units, which the CSV does not have | 94 carousels in 55 plants |

**Finding.** The workbook sheet is row-misaligned against the CSV: 93 of the 94 shared carousels differ in at least one of heads, rated output, shifts or breaks. Only 2314 / 2 agrees.

| sap_id / carousel | CSV (used) | Workbook (not used) |
|---|---|---|
| 2707 / 1 | 72 heads, 4,200 per hour, shift 06:00–22:00 | 24 heads, 1,660, 06:00–22:30 |
| 2121 / 1 | 48 heads, 3,200, 06:30–23:00 | 24 heads, 1,720, 09:00–16:00 |
| 2935 / 1 (Ananthpur) | 24 heads, 1,660, 14:00–22:30 | 48 heads, 3,200, 06:30–23:00 |
| 2117 / 1 | 24 heads, 1,600, 09:00–17:30 | 24 heads, 1,650, 09:00–05:30 |
| 2126 / 3 | 24 heads, 1,635, 06:00–22:30 | missing |

**Import rules**

- The CSV value is always used for its fields. The workbook never fills or replaces them.
- gd_heads, pt_heads and vision_units come from the misaligned sheet and are 3 / 3 / 1 on every row. Each carousel is therefore marked **"needs admin check"** (`units_need_confirmation = true`). The mark shows on the carousel screens and with every head figure, and is cleared only when a Super Admin or Admin confirms the values. An edit by a Maintenance Officer keeps it.
- Carousels in only one file are listed in the import report. Today these are 2126 / 3 and 2539 / 2, both only in the CSV. They are created with gd_heads, pt_heads and vision_units empty. Their head timer and non-functional features stay off until the values are filled.
- The CSV columns `id`, `created_at`, `updated_at`, `entity_id` and `skip_zero_performance_score` are ignored.
- `value_source` records the file for each field. Administrators correct values in the UI.

### 5.5 Carousel data that needs an administrator's check

From the CSV:

| sap_id / carousel | Finding | Import behaviour |
|---|---|---|
| 2173 / 2 and 2779 / 1 | No breaks | Valid (D-06) |
| 2779 / 2 | Two breaks, both named "Break 1" (10:00–10:30 and 18:00–18:30) | Both stored; `break_no` tells them apart |
| 2126 / 3 and 2539 / 2 | Not in the workbook | gd_heads, pt_heads and vision_units empty; fill them before P5 |
| 69 of 96 carousels | rated_productivity is above max_productivity, for example 2935 / 2: 1,820 against 1,600 | Values used as given [CONFIRM-21] |
| All others | gd_heads 3, pt_heads 3, vision_units 1 from the misaligned sheet | "Needs admin check"; confirm before P5 |

Every carousel in the CSV has exactly one shift. Breaks are sorted by start time on use.

### 5.6 Bulk upload

Every configuration list can be uploaded as CSV or XLSX: plants, regions, carousels, shifts and breaks, code tables, settings, escalation matrix, OEM contacts, recipients, ticket categories, equipment types, parts, rate contracts, agreement items, opening stock and users.

1. Download the template of the entity.
2. Upload as **dry run**. The result lists accepted rows and rejected rows with row number, column and reason.
3. Upload as **apply**. All rows are saved in one transaction, or none.
4. `config_imports` and `audit_log` record the upload. Password columns are never written to either.

The uploader needs `import.run` and the edit permission of that entity. The column `schema_variant` in a plant file needs `plant.schema_variant.manage`; for any other uploader a row with a value in it is rejected with a clear reason, and the downloaded template does not contain the column.

---

## 6. Sync worker

### 6.1 Jobs

The `prodash-sync` container is the only process that runs background jobs. Every job takes a Redis lock, so a second container started by mistake does no harm.

| Job | Runs | Does |
|---|---|---|
| Plant sync | every `sync.interval_seconds`, per active plant, start times spread over the interval | reads new rows (§6.2) |
| Probe | at the start of each plant cycle and on request | writes `plant_probes` |
| Summary refresh | after each plant cycle | rebuilds the queued carousel days (§6.5) |
| Head timer check | after each plant cycle | §9 |
| Reconciliation | every `sync.reconcile_interval_minutes` | §6.4 |
| Non-functional report | daily at the set time | §9.5 |
| Ticket escalation | every minute | §10.4 |
| Spares warnings and alert rules | every `alerts.evaluation_interval_minutes` | §11.7, §11.8, §12.1; central data only |
| Mail sender | every minute | §12 |
| Partitions and archival | daily | §6.8 |

### 6.2 One plant cycle

1. Take the Redis lock `lock:sync:<sap_id>` with a random token. If it is taken, record `skipped`. Renew it while running; release it only if the token matches.
2. Open **one** plant connection for this cycle, with the limits of §6.9. Measure latency and clock offset; write the probe.
3. For each read stream, read rows with an id above the watermark, ordered by id, at most `sync.batch_rows` per query. The first query of a cycle starts `sync.overlap_rows` ids earlier, to catch rows that were committed out of order.
4. Map each row to the normalised shape (§6.3) with the active code table.
5. In **one central transaction**: upsert the rows, move the watermark, and queue the affected carousel days.
6. Repeat 3–5 until a batch is not full or the cycle time limit is reached. The next cycle continues from the watermark.
7. Close the plant connection in every case: success, error or cancellation.
8. Write `sync_runs`, `transfer_metrics` and `plant_freshness`.

At most `sync.global_concurrency` plants run at the same time, and never two cycles of one plant.

**Failure.** The wait before the next attempt doubles from `sync.retry_backoff_min_seconds` up to `sync.retry_backoff_max_seconds`. A success resets it. One plant's failure never delays another plant.

**Why one connection per cycle.** One connection per plant per minute costs little, and it removes connection caches, credential rotation and eviction logic. A changed password is used from the next cycle.

### 6.3 Normalised record and streams

Every adapter returns the same shape: `sap_id, source_stream, source_id, event_ts, station, carousel_no, head_no, source_machine_id, cyl_type, check_net_g, status_code`.

| Variant | Read stream (one watermark each) | Id column | Record streams written to `source_stream` |
|---|---|---|---|
| kosan_old | `production_log` | production_log_id | `production_log` |
| kosan_old | `event_log` | event_log_id | `event_log` |
| kosan_new | `data_basic` | ENTRY_ID | `data_basic_cs`, `data_basic_fs`, `data_basic_gdpt` |
| mysql_old | `production_data` | production_log_id | `production_data` |
| mysql_old | `gd_pt_data` | event_log_id | `gd_pt_data` |

**Read queries** (names in `:colon` are bound parameters)

```sql
-- kosan_old, stream production_log   (mysql_old: production_data, same columns)
SELECT production_log_id, process_date, system_id, process_id, process_status,
       cyl_type, machine_id, device_id, check_net
FROM production_log
WHERE production_log_id > :after_id AND process_date >= :first_day
  AND process_id IN (:cs_ids, :op_ids)
ORDER BY production_log_id LIMIT :batch;

-- kosan_old, stream event_log        (mysql_old: gd_pt_data, same columns)
SELECT event_log_id, process_date, system_id, process_id, process_status, device_id
FROM event_log
WHERE event_log_id > :after_id AND process_date >= :first_day
  AND process_id IN (:gd_ids, :pt_ids)
ORDER BY event_log_id LIMIT :batch;

-- kosan_new, stream data_basic
SELECT b.ENTRY_ID, b.ENTRY_TIME, b.MODULE_ID, b.EQUIPMENT_ID, b.POSITION_ID, b.CYL_TYPE,
       b.EQUIPMENT_PROCESS_RESULT, p.PRODUCTION_CHECK_NET, r.PROCESS01_ADDRESS_ID
FROM DATA_BASIC b
LEFT JOIN DATA_PRODUCTION p ON p.ENTRY_ID = b.ENTRY_ID
LEFT JOIN DATA_PROCESSES  r ON r.ENTRY_ID = b.ENTRY_ID
WHERE b.ENTRY_ID > :after_id AND b.ENTRY_TIME >= :first_day
  AND b.CYL_TYPE IN (1,2) AND b.CYL_OWNER IN (0,1)
  AND ( b.EQUIPMENT_ID IN (2,11,29,30)
        OR (b.MODULE_ID = 1 AND (r.PROCESS01_ADDRESS_ID = 3
                                 OR r.PROCESS01_ADDRESS_ID BETWEEN 32 AND 55)) )
ORDER BY b.ENTRY_ID LIMIT :batch;
```

The station numbers in the third query come from `station_codes` and are bound at run time. They are written out here for reading.

Each cycle uses the plant's watermarks that are not retired. Together they are exactly the read streams of the plant's current variant.

The watermark is the highest id returned. The event timestamp is stored next to the watermark for checking only; the id decides what is new.

**Upsert key.** The business key is `(sap_id, source_stream, source_id)`. PostgreSQL requires the partition column in every unique constraint of a partitioned table, so the constraint is `(sap_id, source_stream, source_id, event_ts)`. Before the upsert the worker looks up the batch's ids in the stored rows; an id that is already stored with a different time is recorded as `DUPLICATE_ID_CONFLICT` and not stored again.

### 6.4 Reconciliation

For each plant and stream, compare the row count per finished hour in the plant with the central count.

- **Limit:** only the current and the previous production day, and at most once per plant per `sync.reconcile_interval_minutes`. One run sends one grouped count query per read stream. An on-demand run respects the same limit.
- **Index:** the count filters on the time column (`process_date` or `ENTRY_TIME`). The plant tables need an index on it, otherwise each count reads the whole table. Ask each plant to confirm the index before activation. ProDash never creates it.
- If the count reaches the statement timeout, the run ends as `QUERY_TIMEOUT`; it is not repeated before the next interval.

| Result | Action |
|---|---|
| Equal | `match` |
| Plant has more | Read that hour again by time range, in batches, and upsert. Then `repaired`, or `mismatch` if it still differs. |
| Central has more | `mismatch`. Nothing is deleted; an administrator checks it. |

### 6.5 Summaries

The refresh rebuilds a whole `(sap_id, carousel_no, production_day)` from the raw rows and replaces the summary rows in one transaction. It never adds to old numbers, so running it twice gives the same result. A row is removed from `summary_refresh_queue` only when the rebuild has succeeded and no newer request arrived.

### 6.6 First load, edge cases and tests

The first load of a plant covers the **current day only**, from 00:00 IST. Day-on-day comparison therefore starts on the second day; on the first day the comparison is 0.

| Case | Expected behaviour | Test |
|---|---|---|
| Worker stops in the middle of a batch | The transaction rolls back; the next cycle reads the same rows; no loss, no duplicates | kill between upsert and commit |
| Plant offline at day start | Probe is down and backoff runs. On return, all rows since the watermark are loaded | start the plant fixture late |
| Plant offline for several days | Same; nothing is skipped | gap of two days |
| Late row: new id, old time | Stored in its real hour; that day is queued as `late_rows` | insert an old timestamp |
| Row committed late with a lower id | Caught by the id overlap, else by reconciliation | commit ids out of order |
| Clock skew | Event times are never changed. The offset is recorded and `CLOCK_SKEW` is raised above the setting | shift the fixture clock |
| Duplicate id | Same row: upsert changes nothing. Different time: `DUPLICATE_ID_CONFLICT` | both forms |
| Plant database reinstalled, ids start again | Highest plant id is below the watermark: `SOURCE_ID_RESET`, the stream stops until an administrator rewinds it | recreate the fixture |
| Watermark rollback | `rewind-watermark` (CLI or admin UI) sets an earlier point; upserts make the re-read safe; audited | rewind and compare counts |
| Schema variant changed | Old watermarks retired, new ones start with the first-load rule, stored rows kept, activation only after a successful probe (§5.1) | change kosan_old to kosan_new and back |
| Lock expires during a slow cycle | Two cycles may overlap, but upserts and the transactional watermark keep the data correct. The watermark never moves back in a normal cycle | short lock time |

### 6.7 Error codes

`CONNECT_FAILED`, `AUTH_FAILED`, `QUERY_TIMEOUT`, `QUERY_FAILED`, `READ_ONLY_VIOLATION`, `SCHEMA_MISMATCH`, `DUPLICATE_ID_CONFLICT`, `SOURCE_ID_RESET`, `CLOCK_SKEW`, `UNKNOWN_CAROUSEL`, `RECONCILE_MISMATCH`.

Messages are sanitised: no host, user name, password or connection string.

### 6.8 Retention and archival

- `retention.raw_years` and `retention.summary_years`, both 5 by default (Owner).
- The daily job creates partitions for the next two months. When a partition is older than the limit, the job exports it to a compressed file with a checksum, verifies the row count, then drops it.
- If the export fails, the partition stays and an error is raised.

### 6.9 Plant connection limits

| Limit | PostgreSQL | MySQL |
|---|---|---|
| Read-only | `default_transaction_read_only = on` | `SET SESSION TRANSACTION READ ONLY` |
| Statement timeout | `statement_timeout` | `max_execution_time` |
| Connect timeout | `connect_timeout` | `connect_timeout` |
| Allowed statements | `SELECT` only | `SELECT` only |

### 6.10 Freshness

`plant_freshness.status`: `fresh` when the last successful sync is within `freshness.target_minutes`; `stale` when older; `down` when the latest probe failed; `never_synced` before the first success. Every analytics response carries `data_as_of` and `freshness`.

**Staged target (Owner):** 15 minutes at start → 5 minutes → 1 minute. Each step is taken only after latency has been observed at the current step.

### 6.11 WAN use

The adapter counts rows, queries and bytes received per plant, stream and cycle. The numbers go to `transfer_metrics` and Prometheus (§16). Data Centre link statistics are out of scope.

---
## 7. Central database schema

PostgreSQL, owned by ProDash, changed only through Alembic. Plant databases are external and are never migrated.

### 7.1 Conventions

| Topic | Rule |
|---|---|
| Version | PostgreSQL 17 or later is needed **only** for identity columns on partitioned tables (`check_scale_events`, `gdpt_events`). Nothing else here depends on it. |
| Fallback below 17 | If the Data Centre cannot provide 17: leave out `event_id` in these two tables and use `(sap_id, source_stream, source_id, event_ts)` as the primary key. The business key is enough; no other table refers to `event_id`. |
| Names | snake_case, plural table names |
| Surrogate keys | `bigint GENERATED BY DEFAULT AS IDENTITY` |
| Plant data times | `timestamp` without time zone, IST, exactly as the plant sent them |
| System times | `timestamptz` |
| Audit columns | Where a table shows *audit columns*: `created_at timestamptz NOT NULL DEFAULT now()`, `updated_at timestamptz NOT NULL DEFAULT now()`, `updated_by bigint NULL` FK → users.user_id ON DELETE SET NULL |
| Lists of codes | text with a CHECK, not PostgreSQL ENUM types |
| Deleting | Master data is deactivated, never deleted. "Delete user" is a soft delete. |
| Ownership | "Module" names the only module that may read or write the table in code |
| Retention | Names in code format are settings in §22 |
| Check wording | Every CHECK, FK, unique rule and index below is part of the migration |

### 7.2 Overview diagram

```mermaid
erDiagram
  zones ||--o{ regions : contains
  regions ||--o{ plants : contains
  schema_variants ||--o{ plants : "layout of"
  schema_variants ||--o{ code_table_versions : has
  code_table_versions ||--o{ station_codes : has
  code_table_versions ||--o{ status_codes : has
  plants ||--o{ carousels : has
  carousels ||--o{ carousel_config_versions : "valid from/to"
  carousel_config_versions ||--o{ carousel_shifts : has
  carousel_config_versions ||--o{ carousel_breaks : has
  plants ||--o{ sync_watermarks : has
  schema_variants ||--o{ sync_watermarks : "streams of"
  plants ||--o{ sync_runs : has
  sync_runs ||--o{ transfer_metrics : measures
  sync_runs ||--o{ sync_errors : raises
  plants ||--o{ plant_probes : has
  plants ||--|| plant_freshness : has
  plants ||--o{ reconciliation_results : has
  plants ||--o{ check_scale_events : sends
  plants ||--o{ gdpt_events : sends
  plants ||--o{ summary_cs_15min : has
  plants ||--o{ summary_cs_hourly : has
  plants ||--o{ summary_production_daily : has
  plants ||--o{ summary_phase_daily : has
  plants ||--o{ summary_gdpt_head_hourly : has
  plants ||--o{ summary_scale_hourly : has
  plants ||--o{ timer_breaches : has
  timer_breaches ||--o{ alert_mail_log : "mailed in"
  plants ||--o{ nonfunctional_unit_reports : has
  mail_templates ||--o{ mail_outbox : renders
  mail_outbox ||--o{ alert_mail_log : records
  regions ||--o{ oem_contacts : "served by"
  plants ||--o{ tickets : raises
  ticket_categories ||--o{ tickets : classifies
  tickets ||--o{ ticket_status_history : has
  tickets ||--o{ ticket_comments : has
  tickets ||--o{ ticket_attachments : has
  tickets ||--o{ ticket_links : has
  timer_breaches ||--o{ ticket_links : "linked by"
  parts ||--o{ plant_stock : "stocked as"
  plants ||--o{ plant_stock : holds
  parts ||--o{ stock_transactions : moves
  tickets ||--o{ stock_transactions : "issued for"
  rate_contracts ||--o{ part_agreement_items : has
  parts ||--o{ part_agreement_items : "named by"
  part_agreement_items ||--o{ stock_transactions : "received under"
  parts ||--o{ spares_warnings : "warned about"
  plants ||--o{ spares_warnings : "warned about"
  equipment_types ||--o{ tickets : "concerns"
  alert_metrics ||--o{ alert_rules : "measured by"
  alert_rules ||--o{ alert_rule_events : raises
  mail_outbox ||--o{ alert_rule_events : records
  users ||--o{ user_roles : has
  roles ||--o{ user_roles : "given by"
  roles ||--o{ role_permissions : has
  permissions ||--o{ role_permissions : "granted by"
  roles ||--o{ role_menus : has
  menus ||--o{ role_menus : "shown by"
  users ||--o{ user_scopes : has
  users ||--o{ refresh_tokens : has
  users ||--o{ audit_log : acts
  app_settings ||--o{ app_setting_history : has
```

`escalation_matrix`, `alert_recipients`, `timer_settings`, `config_imports`, `login_attempts` and `summary_refresh_queue` stand alone or only point to masters.

### 7.3 Migration order

The order respects every foreign key.

| Migration | Phase | Creates | Seeds |
|---|---|---|---|
| `0001_auth` | P0 | users, roles, permissions, role_permissions, user_roles, menus, role_menus, refresh_tokens, login_attempts, audit_log | roles, permissions, menus, role_permissions, role_menus |
| `0002_masters` | P0 | zones, regions, schema_variants, plants, user_scopes | three schema variants with display names; zones and regions through the plant import |
| `0003_settings` | P0 | app_settings, app_setting_history, config_imports | all settings of §22.1 |
| `0004_codes_carousels` | P1 | code_table_versions, station_codes, status_codes, carousels, carousel_config_versions, carousel_shifts, carousel_breaks | code tables of §4 as version 1 per variant |
| `0005_sync` | P1 | sync_watermarks, sync_runs, sync_errors, plant_probes, plant_freshness, reconciliation_results, transfer_metrics | — |
| `0006_events` | P1 | check_scale_events, gdpt_events, summary_refresh_queue | first partitions |
| `0007_summaries_dashboard` | P2 | summary_cs_15min, summary_cs_hourly, summary_production_daily, summary_gdpt_head_hourly | — |
| `0008_summaries_scales` | P3 | summary_scale_hourly | — |
| `0009_summaries_phases` | P4 | summary_phase_daily | — |
| `0010_notifications` | P5 | mail_templates, mail_outbox, oem_contacts, alert_recipients | templates of §12 |
| `0011_head_timer` | P5 | timer_settings, timer_breaches, nonfunctional_unit_reports, alert_mail_log | — |
| `0012_tickets` | P6 | equipment_types, ticket_categories, escalation_matrix, tickets, ticket_status_history, ticket_comments, ticket_attachments, ticket_links | — |
| `0013_spares` | P7 | parts, rate_contracts, part_agreement_items, plant_stock, stock_transactions, spares_warnings | — |
| `0014_alert_rules` | P7 | alert_metrics, alert_rules, alert_rule_events | alert_metrics only (§12.1); no alert rule |

Migrations only add in normal releases. A column is removed one release after the code stops using it.

### 7.4 Partitions

- Raw events and hourly tables: one partition per month. Daily tables: one per year.
- The worker creates partitions two periods ahead. There is no default partition; a row outside all partitions is an error, so a wrong plant clock is noticed.
- Every query on a partitioned table must filter on the partition column.

### 7.5 Masters and configuration

#### `zones`

Zones from the plant master workbook.

Module: `masters` · Migration: 0002 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| zone_code | varchar(10) | no | PK | — |
| zone_name | varchar(80) | no | UNIQUE | seeded equal to the code until an admin enters the full name |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Indexes:** primary key and unique constraints only

#### `regions`

Regional offices. Each region belongs to exactly one zone.

Module: `masters` · Migration: 0002 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| region_id | bigint | no | PK identity | — |
| region_name | varchar(100) | no | UNIQUE | — |
| zone_code | varchar(10) | no | FK → zones.zone_code, ON DELETE RESTRICT | — |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Indexes:** `(zone_code)`

#### `schema_variants`

The three plant database layouts and their variant-level constants (§4).

Module: `masters` · Migration: 0002 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| variant_code | varchar(20) | no | PK | `kosan_old`, `kosan_new`, `mysql_old` |
| display_name | varchar(80) | no | UNIQUE | name shown on screens; editable by Super Admin only |
| db_type | varchar(10) | no | — | — |
| description | varchar(200) | no | — | — |
| head_column | varchar(30) | no | — | `device_id` or `position_id` |
| scale_station | varchar(10) | no | — | station whose rows feed the scale analytics: `CS` or `FS` |
| default_check_scale_process_ids | integer[] | yes | — | null for kosan_new, which does not use process_id |
| cyl_owner_filter | integer[] | yes | — | null means no filter |
| cs_rejection_cyl_types | smallint[] | yes | — | null means no cylinder-type filter; null for all three variants |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Unique:** `(db_type, variant_code)`
- **Check:** `variant_code IN ('kosan_old','kosan_new','mysql_old')`; `db_type IN ('postgres','mysql')`; `head_column IN ('device_id','position_id')`; `scale_station IN ('CS','FS')`
- **Indexes:** primary key and unique constraints only

#### `plants`

Plant master with the connection details. Rows are managed in the UI or by bulk upload.

Module: `masters` · Migration: 0002 · Phase: P0 · Partitioning: none · Retention: permanent; deactivate, never delete

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK | the only plant key in ProDash |
| plant_name | varchar(120) | no | UNIQUE | — |
| region_id | bigint | no | FK → regions.region_id, ON DELETE RESTRICT | the zone comes from the region |
| db_type | varchar(10) | no | — | — |
| schema_variant | varchar(20) | yes | — | set by Super Admin only; must be set before activation; see the composite foreign key |
| schema_variant_changed_at | timestamptz | yes | — | activation needs a successful probe later than this time |
| host | varchar(255) | yes | — | — |
| port | integer | yes | — | — |
| db_name | varchar(100) | yes | — | — |
| db_username | varchar(100) | yes | — | — |
| db_password_encrypted | text | yes | — | Fernet token; write-only in the API |
| check_scale_process_ids | integer[] | yes | — | null means the variant default |
| is_active | boolean | no | default `false` | true means the worker syncs this plant |
| is_pilot | boolean | no | default `false` | used for rollout waves |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Composite foreign key:** `(db_type, schema_variant)` → `schema_variants(db_type, variant_code)`, ON DELETE RESTRICT
- **Check:** `sap_id ~ '^[0-9A-Za-z]{1,10}$'`; `db_type IN ('postgres','mysql')`; `port IS NULL OR port BETWEEN 1 AND 65535`; `NOT is_active OR (schema_variant IS NOT NULL AND host IS NOT NULL AND port IS NOT NULL AND db_name IS NOT NULL AND db_username IS NOT NULL AND db_password_encrypted IS NOT NULL)`
- **Indexes:** `(region_id)`; `(is_active)`

#### `code_table_versions`

Versions of the code lists of one variant. Exactly one version per variant is active.

Module: `masters` · Migration: 0004 · Phase: P1 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| version_id | bigint | no | PK identity | — |
| variant_code | varchar(20) | no | FK → schema_variants.variant_code, ON DELETE RESTRICT | — |
| version_no | integer | no | — | — |
| state | varchar(10) | no | default `'draft'` | — |
| source_document | varchar(200) | no | — | file the codes were copied from |
| notes | text | yes | — | — |
| activated_at | timestamptz | yes | — | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Unique:** `(variant_code, version_no)`
- **Unique index:** `(variant_code) WHERE state = 'active'`
- **Check:** `state IN ('draft','active','retired')`
- **Indexes:** primary key and unique constraints only

#### `station_codes`

How a source row is recognised as belonging to a station (§4.3).

Module: `masters` · Migration: 0004 · Phase: P1 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| station_code_id | bigint | no | PK identity | — |
| version_id | bigint | no | FK → code_table_versions.version_id, ON DELETE CASCADE | — |
| station | varchar(10) | no | — | — |
| rule_no | smallint | no | — | rules of one station are joined with OR |
| process_ids | integer[] | yes | — | kosan_old, mysql_old |
| equipment_id | integer | yes | — | kosan_new |
| module_id | integer | yes | — | kosan_new |
| address_from | integer | yes | — | kosan_new, PROCESS01_ADDRESS_ID |
| address_to | integer | yes | — | kosan_new |
| needs_confirmation | boolean | no | default `false` | — |

- **Unique:** `(version_id, station, rule_no)`
- **Check:** `station IN ('CS','FS','GD','PT','OP','VISION')`; `process_ids IS NOT NULL OR equipment_id IS NOT NULL OR module_id IS NOT NULL`; `(address_from IS NULL) = (address_to IS NULL) AND (address_from IS NULL OR address_from <= address_to)`
- **Indexes:** primary key and unique constraints only

#### `status_codes`

Status code to common category, per variant and station (§4.4).

Module: `masters` · Migration: 0004 · Phase: P1 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| status_code_id | bigint | no | PK identity | — |
| version_id | bigint | no | FK → code_table_versions.version_id, ON DELETE CASCADE | — |
| station | varchar(10) | no | — | — |
| code_min | integer | no | — | equal to code_max for a single code |
| code_max | integer | no | — | a range is used only for "below 0" |
| category | varchar(20) | no | — | — |
| is_sortout | boolean | no | default `false` | counts in total rejection |
| is_production_excluded | boolean | no | default `false` | tare codes left out of production counts |
| is_fill_accuracy_accepted | boolean | no | default `false` | — |
| is_fill_stats_accepted | boolean | no | default `false` | — |
| is_scale_count_accepted | boolean | no | default `false` | used only by kosan_new FS rows |
| is_nonop_excluded | boolean | no | default `false` | status 16 |
| needs_confirmation | boolean | no | default `false` | — |

- **Unique:** `(version_id, station, code_min, code_max)`
- **Check:** `station IN ('CS','FS','GD','PT','OP','VISION')`; `code_min <= code_max`; `category IN ('accepted','underfilled','overfilled','negative_tare','positive_tare','timeout','other_error','comm_error','leak','no_connect','others','uncategorised')`
- **Indexes:** primary key and unique constraints only

#### `carousels`

One row per carousel of a plant, any number per plant.

Module: `masters` · Migration: 0004 · Phase: P1 · Partitioning: none · Retention: permanent; deactivate, never delete

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| carousel_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | — | 1, 2, 3 … |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Unique:** `(sap_id, carousel_no)`
- **Check:** `carousel_no >= 1`
- **Indexes:** primary key and unique constraints only

#### `carousel_config_versions`

Carousel configuration with validity dates. An edit closes the open version and adds a new one.

Module: `masters` · Migration: 0004 · Phase: P1 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| config_version_id | bigint | no | PK identity | — |
| carousel_id | bigint | no | FK → carousels.carousel_id, ON DELETE CASCADE | — |
| valid_from | date | no | — | first production day this version applies to |
| valid_to | date | yes | — | last production day; null means current |
| heads | smallint | yes | — | — |
| gd_heads | smallint | yes | — | — |
| pt_heads | smallint | yes | — | — |
| vision_units | smallint | yes | — | column `Vision_units` in the workbook |
| units_need_confirmation | boolean | no | default `false` | true = gd_heads, pt_heads and vision_units need an admin check |
| rated_productivity | integer | yes | — | cylinders per hour |
| max_productivity | integer | yes | — | — |
| min_productivity | integer | yes | — | — |
| value_source | jsonb | no | default `'{}'` | source of each value, for example `{"heads": "lpg_carousal_details_corrected.csv"}` |
| change_reason | varchar(300) | yes | — | — |
| created_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| created_at | timestamptz | no | default `now()` | — |

- **Unique:** `(carousel_id, valid_from)`
- **Unique index:** `(carousel_id) WHERE valid_to IS NULL`
- **Check:** `valid_to IS NULL OR valid_to >= valid_from`; `heads IS NULL OR heads > 0`; `gd_heads IS NULL OR gd_heads >= 0`; `pt_heads IS NULL OR pt_heads >= 0`; `vision_units IS NULL OR vision_units >= 0`; `rated_productivity IS NULL OR rated_productivity > 0`; `min_productivity IS NULL OR max_productivity IS NULL OR min_productivity <= max_productivity`
- **Indexes:** primary key and unique constraints only

#### `carousel_shifts`

Shifts of one configuration version, 0 to n. Times may be null.

Module: `masters` · Migration: 0004 · Phase: P1 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| shift_id | bigint | no | PK identity | — |
| config_version_id | bigint | no | FK → carousel_config_versions.config_version_id, ON DELETE CASCADE | — |
| shift_no | smallint | no | — | — |
| shift_name | varchar(40) | yes | — | — |
| start_time | time(3) | yes | — | — |
| stop_time | time(3) | yes | — | — |

- **Unique:** `(config_version_id, shift_no)`
- **Check:** `shift_no >= 1`; `(start_time IS NULL) = (stop_time IS NULL)`; `start_time IS NULL OR stop_time > start_time`
- **Indexes:** primary key and unique constraints only

#### `carousel_breaks`

Breaks of one configuration version, 0 to n. A zero-length break is allowed and ignored in calculations.

Module: `masters` · Migration: 0004 · Phase: P1 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| break_id | bigint | no | PK identity | — |
| config_version_id | bigint | no | FK → carousel_config_versions.config_version_id, ON DELETE CASCADE | — |
| break_no | smallint | no | — | — |
| break_name | varchar(40) | yes | — | — |
| start_time | time(3) | yes | — | — |
| stop_time | time(3) | yes | — | — |

- **Unique:** `(config_version_id, break_no)`
- **Check:** `break_no >= 1`; `(start_time IS NULL) = (stop_time IS NULL)`; `start_time IS NULL OR stop_time >= start_time`
- **Indexes:** primary key and unique constraints only

#### `app_settings`

One row per setting in §22, with the current value.

Module: `settings` · Migration: 0003 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| setting_key | varchar(80) | no | PK | — |
| category | varchar(40) | no | — | — |
| value_type | varchar(12) | no | — | — |
| value | jsonb | yes | — | null means "not set"; the feature that needs it stays off |
| default_value | jsonb | yes | — | null when the owner has not given a value |
| min_value | numeric | yes | — | — |
| max_value | numeric | yes | — | — |
| allowed_values | jsonb | yes | — | list for enumerations |
| unit | varchar(20) | yes | — | — |
| description | varchar(300) | no | — | — |
| editable_by_roles | varchar(40)[] | no | default `'{super_admin,admin}'` | who may change this setting |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Check:** `value_type IN ('integer','decimal','boolean','string','time','enum','json')`; `min_value IS NULL OR max_value IS NULL OR min_value <= max_value`
- **Indexes:** `(category)`

#### `app_setting_history`

Every value a setting has had, so reports can use the value that was valid at that time.

Module: `settings` · Migration: 0003 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| history_id | bigint | no | PK identity | — |
| setting_key | varchar(80) | no | FK → app_settings.setting_key, ON DELETE CASCADE | — |
| value | jsonb | yes | — | — |
| valid_from | timestamptz | no | — | — |
| valid_to | timestamptz | yes | — | null means current |
| changed_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |

- **Unique index:** `(setting_key) WHERE valid_to IS NULL`
- **Check:** `valid_to IS NULL OR valid_to > valid_from`
- **Indexes:** `(setting_key, valid_from DESC)`

#### `config_imports`

One row per bulk upload of configuration data (§5.6).

Module: `settings` · Migration: 0003 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| import_id | bigint | no | PK identity | — |
| entity_type | varchar(40) | no | — | for example `plants`, `carousels`, `parts` |
| file_name | varchar(255) | no | — | — |
| file_checksum | char(64) | no | — | SHA-256 |
| mode | varchar(10) | no | — | — |
| rows_total | integer | no | default `0` | — |
| rows_applied | integer | no | default `0` | — |
| rows_rejected | integer | no | default `0` | — |
| error_report | jsonb | yes | — | row number, column and reason; never contains passwords |
| uploaded_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| uploaded_at | timestamptz | no | default `now()` | — |

- **Check:** `mode IN ('dry_run','apply')`; `rows_total >= 0 AND rows_applied >= 0 AND rows_rejected >= 0`
- **Indexes:** `(entity_type, uploaded_at DESC)`

### 7.6 Sync

#### `sync_watermarks`

Last source row stored, per plant and read stream. Updated in the same transaction as the events. A change of the plant's schema variant retires the old rows and adds new ones.

Module: `sync` · Migration: 0005 · Phase: P1 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| watermark_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE CASCADE | — |
| variant_code | varchar(20) | no | FK → schema_variants.variant_code, ON DELETE RESTRICT | — |
| read_stream | varchar(30) | no | — | `production_log`, `event_log`, `data_basic`, `production_data` or `gd_pt_data` |
| last_source_id | bigint | no | default `0` | — |
| last_source_ts | timestamp(3) | yes | — | plant local time of that row; used to verify and to reconcile |
| initial_load_day | date | yes | — | first day loaded; set when the plant is activated |
| retired_at | timestamptz | yes | — | set when the plant's variant changed; null means in use |
| updated_at | timestamptz | no | default `now()` | — |

- **Unique index:** `(sap_id, read_stream) WHERE retired_at IS NULL`
- **Check:** `read_stream IN ('production_log','event_log','data_basic','production_data','gd_pt_data')`; `last_source_id >= 0`
- **Indexes:** primary key and unique constraints only

#### `sync_runs`

One row per sync cycle of one plant.

Module: `sync` · Migration: 0005 · Phase: P1 · Partitioning: none · Retention: `retention.operational_log_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| run_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE CASCADE | — |
| started_at | timestamptz | no | default `now()` | — |
| finished_at | timestamptz | yes | — | — |
| status | varchar(12) | no | default `'running'` | — |
| batches | integer | no | default `0` | — |
| rows_read | integer | no | default `0` | — |
| rows_written | integer | no | default `0` | — |
| attempt_no | smallint | no | default `1` | — |

- **Check:** `status IN ('running','success','failed','skipped','abandoned')`
- **Indexes:** `(sap_id, started_at DESC)`; `(status, started_at DESC)`

#### `sync_errors`

Errors and data warnings raised by the worker. Never holds host, user or password.

Module: `sync` · Migration: 0005 · Phase: P1 · Partitioning: none · Retention: `retention.operational_log_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| error_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE CASCADE | — |
| run_id | bigint | yes | FK → sync_runs.run_id, ON DELETE SET NULL | — |
| occurred_at | timestamptz | no | default `now()` | — |
| error_code | varchar(40) | no | — | see §6.7 |
| message | varchar(500) | no | — | sanitised text |
| source_id | bigint | yes | — | — |
| details | jsonb | yes | — | — |
| resolved_at | timestamptz | yes | — | — |

- **Indexes:** `(sap_id, occurred_at DESC)`; `(error_code, occurred_at DESC)`

#### `plant_probes`

Result of each connectivity probe. The Connection Status page reads the newest row per plant.

Module: `sync` · Migration: 0005 · Phase: P1 · Partitioning: none · Retention: `retention.operational_log_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| probe_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE CASCADE | — |
| probed_at | timestamptz | no | default `now()` | — |
| is_live | boolean | no | — | — |
| latency_ms | integer | yes | — | null when down |
| clock_offset_ms | bigint | yes | — | plant clock minus server clock |
| error_code | varchar(40) | yes | — | — |

- **Check:** `latency_ms IS NULL OR latency_ms >= 0`; `NOT is_live OR latency_ms IS NOT NULL`
- **Indexes:** `(sap_id, probed_at DESC)`

#### `plant_freshness`

How recent the central data of a plant is. Shown on every screen.

Module: `sync` · Migration: 0005 · Phase: P1 · Partitioning: none · Retention: permanent; one row per plant

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE CASCADE | — |
| last_success_at | timestamptz | yes | — | end of the last successful sync cycle |
| last_event_ts | timestamp(3) | yes | — | newest event stored, plant local time |
| last_summary_at | timestamptz | yes | — | end of the last summary refresh |
| consecutive_failures | integer | no | default `0` | — |
| next_attempt_at | timestamptz | yes | — | set during backoff |
| status | varchar(12) | no | default `'never_synced'` | — |

- **Check:** `status IN ('fresh','stale','down','never_synced')`; `consecutive_failures >= 0`
- **Indexes:** primary key only

#### `reconciliation_results`

Row count per plant, stream and hour, source against central.

Module: `sync` · Migration: 0005 · Phase: P1 · Partitioning: none · Retention: `retention.operational_log_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| reconciliation_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE CASCADE | — |
| read_stream | varchar(30) | no | — | — |
| hour_start | timestamp(0) | no | — | — |
| source_count | integer | no | — | — |
| central_count | integer | no | — | — |
| outcome | varchar(12) | no | — | — |
| checked_at | timestamptz | no | default `now()` | — |

- **Unique:** `(sap_id, read_stream, hour_start, checked_at)`
- **Check:** `outcome IN ('match','repaired','mismatch')`; `source_count >= 0 AND central_count >= 0`
- **Indexes:** `(outcome, checked_at DESC)`

#### `transfer_metrics`

Rows and bytes moved over the WAN per plant and cycle.

Module: `sync` · Migration: 0005 · Phase: P1 · Partitioning: none · Retention: `retention.operational_log_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| run_id | bigint | no | PK; FK → sync_runs.run_id, ON DELETE CASCADE | — |
| read_stream | varchar(30) | no | PK | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE CASCADE | — |
| rows_transferred | integer | no | default `0` | — |
| bytes_transferred | bigint | no | default `0` | size of the row values received, measured in the adapter |
| queries | integer | no | default `0` | — |
| duration_ms | integer | no | default `0` | — |
| recorded_at | timestamptz | no | default `now()` | — |

- **Check:** `rows_transferred >= 0 AND bytes_transferred >= 0`
- **Indexes:** `(sap_id, recorded_at DESC)`

### 7.7 Events and summaries

#### `check_scale_events`

Normalised check-scale rows (CS), kosan_new filling-scale rows (FS) and operation rows (OP).

Module: `events` · Migration: 0006 · Phase: P1 · Partitioning: RANGE (event_ts), one partition per month · Retention: `retention.raw_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| event_id | bigint | no | PK identity | — |
| event_ts | timestamp(3) | no | PK | plant local time (IST), exactly as received |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| source_stream | varchar(30) | no | — | record stream, see §6.3 |
| source_id | bigint | no | — | source primary key |
| station | varchar(4) | no | — | `CS`, `FS` or `OP` |
| carousel_no | smallint | no | — | — |
| head_no | integer | yes | — | device_id or POSITION_ID |
| source_machine_id | integer | yes | — | machine_id (kosan_old, mysql_old) or PROCESS01_ADDRESS_ID (kosan_new); trace only |
| cyl_type | smallint | yes | — | 1 = 14.2 kg, 2 = 19 kg |
| check_net_g | integer | yes | — | grams |
| status_code | integer | yes | — | raw code |
| status_category | varchar(20) | no | — | from the active code table |
| code_version_id | bigint | no | FK → code_table_versions.version_id, ON DELETE RESTRICT | — |
| synced_at | timestamptz | no | default `now()` | — |

- **Unique:** `(sap_id, source_stream, source_id, event_ts)`
- **Check:** `station IN ('CS','FS','OP')`
- **Indexes:** `(sap_id, carousel_no, event_ts)`; `(sap_id, carousel_no, station, head_no, event_ts)`

#### `gdpt_events`

Normalised GD and PT test rows.

Module: `events` · Migration: 0006 · Phase: P1 · Partitioning: RANGE (event_ts), one partition per month · Retention: `retention.raw_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| event_id | bigint | no | PK identity | — |
| event_ts | timestamp(3) | no | PK | plant local time (IST) |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| source_stream | varchar(30) | no | — | — |
| source_id | bigint | no | — | — |
| station | varchar(4) | no | — | `GD` or `PT` |
| carousel_no | smallint | no | — | — |
| head_no | integer | yes | — | — |
| status_code | integer | yes | — | — |
| status_category | varchar(20) | no | — | — |
| code_version_id | bigint | no | FK → code_table_versions.version_id, ON DELETE RESTRICT | — |
| synced_at | timestamptz | no | default `now()` | — |

- **Unique:** `(sap_id, source_stream, source_id, event_ts)`
- **Check:** `station IN ('GD','PT')`
- **Indexes:** `(sap_id, carousel_no, event_ts)`; `(sap_id, carousel_no, station, head_no, event_ts)`

#### `summary_refresh_queue`

Carousel days whose summaries must be rebuilt: new rows, late rows, configuration or code-table change.

Module: `events` · Migration: 0006 · Phase: P1 · Partitioning: none · Retention: rows removed when processed

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE CASCADE | — |
| carousel_no | smallint | no | PK | — |
| production_day | date | no | PK | — |
| reason | varchar(20) | no | — | — |
| queued_at | timestamptz | no | default `now()` | — |

- **Check:** `reason IN ('new_rows','late_rows','reconciled','config_change','code_change')`
- **Indexes:** `(queued_at)`

#### `summary_cs_15min`

Check-scale production per 15 minutes. Feeds the productivity history.

Module: `events` · Migration: 0007 · Phase: P2 · Partitioning: RANGE (bucket_start), one partition per month · Retention: `retention.summary_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | PK | — |
| bucket_start | timestamp(0) | no | PK | — |
| count_14_2 | integer | no | default `0` | tare statuses excluded |
| count_19 | integer | no | default `0` | tare statuses excluded |

- **Check:** `count_14_2 >= 0 AND count_19 >= 0`
- **Indexes:** primary key only

#### `summary_cs_hourly`

Check-scale rows per hour, cylinder type and status category. Feeds hourly production and CS rejection.

Module: `events` · Migration: 0007 · Phase: P2 · Partitioning: RANGE (hour_start), one partition per month · Retention: `retention.summary_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | PK | — |
| hour_start | timestamp(0) | no | PK | — |
| cyl_type | smallint | no | PK | 0 when the source value is missing |
| status_category | varchar(20) | no | PK | — |
| row_count | integer | no | default `0` | all rows |
| production_count | integer | no | default `0` | rows not excluded from production |
| sortout_count | integer | no | default `0` | rows counted as rejection |

- **Check:** `row_count >= 0 AND production_count BETWEEN 0 AND row_count AND sortout_count BETWEEN 0 AND row_count`
- **Indexes:** primary key only

#### `summary_production_daily`

One row per carousel and production day.

Module: `events` · Migration: 0007 · Phase: P2 · Partitioning: RANGE (production_day), one partition per year · Retention: `retention.summary_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | PK | — |
| production_day | date | no | PK | — |
| config_version_id | bigint | yes | FK → carousel_config_versions.config_version_id, ON DELETE SET NULL | configuration used |
| count_14_2 | integer | no | default `0` | — |
| count_19 | integer | no | default `0` | — |
| production_mt | numeric(12,4) | no | default `0` | §8.12 |
| first_cyl_ts | timestamp(3) | yes | — | first production row (KPI definition, §8.3.2) |
| last_cyl_ts | timestamp(3) | yes | — | — |
| kpi_interruption_s | integer | no | default `0` | Σ gaps over the KPI threshold |
| late_start_s | integer | yes | — | sum over the shifts (§8.8); null when no shift is configured |
| early_stop_s | integer | yes | — | sum over the shifts |
| intervening_gap_s | integer | yes | — | sum over the shifts |
| pre_shift_s | integer | yes | — | overtime span before the first shift |
| post_shift_s | integer | yes | — | overtime span after the last shift and between shifts |
| has_activity | boolean | no | default `false` | false means a non-operating day |
| productivity_flag | varchar(12) | yes | — | `below_min`, `above_max` or null |
| refreshed_at | timestamptz | no | default `now()` | — |

- **Check:** `productivity_flag IS NULL OR productivity_flag IN ('below_min','above_max')`
- **Indexes:** `(production_day, sap_id)`

#### `summary_phase_daily`

Production and hours per carousel, production day and phase.

Module: `events` · Migration: 0009 · Phase: P4 · Partitioning: RANGE (production_day), one partition per year · Retention: `retention.summary_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | PK | — |
| production_day | date | no | PK | — |
| phase | varchar(10) | no | PK | — |
| config_version_id | bigint | yes | FK → carousel_config_versions.config_version_id, ON DELETE SET NULL | — |
| count_14_2 | integer | no | default `0` | — |
| count_19 | integer | no | default `0` | — |
| available_s | integer | yes | — | sum over the shifts; null for overtime and for "not configured" |
| stoppage_s | integer | yes | — | phase gap total (§8.7.3) |
| net_s | integer | yes | — | §8.7.5 |
| refreshed_at | timestamptz | no | default `now()` | — |

- **Check:** `phase IN ('normal','break','overtime')`
- **Indexes:** `(production_day, sap_id)`

#### `summary_gdpt_head_hourly`

GD and PT tests per head, hour and category. Feeds rejection rates and the per-head drill-down.

Module: `events` · Migration: 0007 · Phase: P2 · Partitioning: RANGE (hour_start), one partition per month · Retention: `retention.summary_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | PK | — |
| station | varchar(4) | no | PK | — |
| head_no | integer | no | PK | 0 when the source value is missing |
| hour_start | timestamp(0) | no | PK | — |
| status_category | varchar(20) | no | PK | — |
| row_count | integer | no | default `0` | — |

- **Check:** `station IN ('GD','PT')`; `row_count >= 0`
- **Indexes:** primary key only

#### `summary_scale_hourly`

Per-scale counters and weight-variation figures per hour.

Module: `events` · Migration: 0008 · Phase: P3 · Partitioning: RANGE (hour_start), one partition per month · Retention: `retention.summary_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | PK | — |
| station | varchar(4) | no | PK | `CS` or `FS`, from schema_variants.scale_station; filling accuracy always uses `CS` |
| head_no | integer | no | PK | 0 when the source value is missing |
| cyl_type | smallint | no | PK | — |
| hour_start | timestamp(0) | no | PK | — |
| fill_count | integer | no | default `0` | rows counted for efficiency (§8.5.1) |
| first_ts | timestamp(3) | yes | — | — |
| last_ts | timestamp(3) | yes | — | — |
| variation_total | integer | no | default `0` | rows for the accuracy ranking (§8.5.3) |
| variation_over_100 | integer | no | default `0` | — |
| acc_nil | integer | no | default `0` | filling accuracy, d = 0 |
| acc_0_50 | integer | no | default `0` | — |
| acc_50_100 | integer | no | default `0` | — |
| acc_100_200 | integer | no | default `0` | — |
| st_n200 | integer | no | default `0` | filling statistics, d ≤ −200 |
| st_n150 | integer | no | default `0` | — |
| st_n100 | integer | no | default `0` | — |
| st_n50 | integer | no | default `0` | — |
| st_nil | integer | no | default `0` | — |
| st_p50 | integer | no | default `0` | — |
| st_p100 | integer | no | default `0` | — |
| st_p150 | integer | no | default `0` | — |
| st_p200 | integer | no | default `0` | d ≥ 200 |
| st_count | integer | no | default `0` | — |
| st_sum | bigint | no | default `0` | Σ clamped d, for the mean |
| st_sum_sq | bigint | no | default `0` | Σ clamped d², for the standard deviation |

- **Check:** `station IN ('CS','FS')`
- **Indexes:** primary key only

### 7.8 Alerts

#### `timer_settings`

The global GD timer and PT timer, with history.

Module: `head_timer` · Migration: 0011 · Phase: P5 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| timer_setting_id | bigint | no | PK identity | — |
| station | varchar(4) | no | — | — |
| timer_seconds | numeric(8,3) | no | — | — |
| valid_from | timestamptz | no | default `now()` | — |
| valid_to | timestamptz | yes | — | null means current |
| changed_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |

- **Unique index:** `(station) WHERE valid_to IS NULL`
- **Check:** `station IN ('GD','PT')`; `timer_seconds > 0`; `valid_to IS NULL OR valid_to > valid_from`
- **Indexes:** primary key and unique constraints only

#### `timer_breaches`

GD/PT gaps shorter than the timer.

Module: `head_timer` · Migration: 0011 · Phase: P5 · Partitioning: none · Retention: `retention.raw_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| breach_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | — | — |
| station | varchar(4) | no | — | — |
| head_no | integer | no | — | — |
| event_ts | timestamp(3) | no | — | time of the later test |
| prev_event_ts | timestamp(3) | no | — | — |
| source_stream | varchar(30) | no | — | — |
| source_id | bigint | no | — | later test |
| gap_seconds | numeric(12,3) | no | — | — |
| timer_seconds | numeric(8,3) | no | — | value used for the decision |
| production_day | date | no | — | — |
| shift_no | smallint | no | default `0` | 0 means outside all shifts |
| state | varchar(12) | no | default `'valid'` | `superseded` when late rows changed the gap |
| detected_at | timestamptz | no | default `now()` | — |

- **Unique:** `(sap_id, source_stream, source_id)`
- **Check:** `station IN ('GD','PT')`; `gap_seconds >= 0 AND gap_seconds < timer_seconds`; `state IN ('valid','superseded')`
- **Indexes:** `(sap_id, carousel_no, station, head_no, event_ts DESC)`; `(production_day, sap_id)`

#### `nonfunctional_unit_reports`

Units without any event in the check window. One row per unit and report day.

Module: `head_timer` · Migration: 0011 · Phase: P5 · Partitioning: none · Retention: `retention.raw_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| report_row_id | bigint | no | PK identity | — |
| report_day | date | no | — | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | no | — | — |
| unit_type | varchar(10) | no | — | — |
| unit_no | integer | no | — | — |
| window_start | timestamp(0) | no | — | — |
| window_end | timestamp(0) | no | — | — |
| last_event_ts | timestamp(3) | yes | — | last event ever seen for this unit in the retained data |
| carousel_had_production | boolean | no | — | information only; does not change the rule |
| created_at | timestamptz | no | default `now()` | — |

- **Unique:** `(report_day, sap_id, carousel_no, unit_type, unit_no)`
- **Check:** `unit_type IN ('GD','PT','VISION')`; `window_end > window_start`
- **Indexes:** `(sap_id, report_day DESC)`

#### `alert_mail_log`

Which alert was mailed for which period. Enforces the "once per shift" or "once per hour" rule.

Module: `head_timer` · Migration: 0011 · Phase: P5 · Partitioning: none · Retention: `retention.raw_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| alert_mail_id | bigint | no | PK identity | — |
| alert_type | varchar(20) | no | — | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| carousel_no | smallint | yes | — | — |
| station | varchar(4) | yes | — | — |
| head_no | integer | yes | — | — |
| period_key | varchar(40) | no | — | production day + shift number, or production day + hour, or report day |
| breach_id | bigint | yes | FK → timer_breaches.breach_id, ON DELETE SET NULL | — |
| mail_id | bigint | yes | FK → mail_outbox.mail_id, ON DELETE SET NULL | — |
| created_at | timestamptz | no | default `now()` | — |

- **Unique index:** `(alert_type, sap_id, (COALESCE(carousel_no, 0)), (COALESCE(station, '')), (COALESCE(head_no, 0)), period_key)`
- **Check:** `alert_type IN ('timer_breach','nonfunctional')`
- **Indexes:** `(sap_id, created_at DESC)`

### 7.9 Notifications and alert rules

#### `mail_templates`

Admin-editable mail templates.

Module: `notifications` · Migration: 0010 · Phase: P5 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| template_code | varchar(40) | no | PK | — |
| subject | varchar(200) | no | — | may contain placeholders |
| body_html | text | no | — | may contain placeholders |
| placeholders | varchar(40)[] | no | default `'{}'` | allowed placeholders; saving fails if the text uses any other |
| is_active | boolean | no | default `true` | — |
| version_no | integer | no | default `1` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Indexes:** primary key only

#### `mail_outbox`

Every mail to send. Written in the same transaction as the business change.

Module: `notifications` · Migration: 0010 · Phase: P5 · Partitioning: none · Retention: `retention.mail_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| mail_id | bigint | no | PK identity | — |
| template_code | varchar(40) | yes | FK → mail_templates.template_code, ON DELETE SET NULL | — |
| dedup_key | varchar(200) | no | UNIQUE | — |
| to_addresses | varchar(254)[] | no | — | — |
| cc_addresses | varchar(254)[] | no | default `'{}'` | — |
| subject | varchar(300) | no | — | rendered |
| body_html | text | no | — | rendered |
| status | varchar(12) | no | default `'pending'` | — |
| attempts | smallint | no | default `0` | — |
| next_attempt_at | timestamptz | no | default `now()` | — |
| last_error | varchar(500) | yes | — | — |
| related_type | varchar(40) | yes | — | for example `ticket`, `timer_breach` |
| related_id | varchar(80) | yes | — | — |
| created_at | timestamptz | no | default `now()` | — |
| sent_at | timestamptz | yes | — | — |

- **Check:** `status IN ('pending','sending','sent','failed','suppressed')`; `cardinality(to_addresses) > 0`
- **Indexes:** `(status, next_attempt_at)`; `(related_type, related_id)`

#### `oem_contacts`

OEM mail contacts per region. OEMs never log in.

Module: `notifications` · Migration: 0010 · Phase: P5 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| oem_contact_id | bigint | no | PK identity | — |
| region_id | bigint | no | FK → regions.region_id, ON DELETE RESTRICT | — |
| oem_name | varchar(120) | no | — | — |
| team | varchar(120) | yes | — | — |
| emails | varchar(254)[] | no | — | — |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Unique index:** `(region_id, oem_name, (COALESCE(team, '')))`
- **Check:** `cardinality(emails) > 0`
- **Indexes:** primary key and unique constraints only

#### `alert_recipients`

Who receives alert, report and escalation mails, by event and by area.

Module: `notifications` · Migration: 0010 · Phase: P5 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| recipient_id | bigint | no | PK identity | — |
| event_type | varchar(30) | no | — | — |
| scope_type | varchar(10) | no | — | — |
| region_id | bigint | yes | FK → regions.region_id, ON DELETE CASCADE | — |
| zone_code | varchar(10) | yes | FK → zones.zone_code, ON DELETE CASCADE | — |
| sap_id | varchar(10) | yes | FK → plants.sap_id, ON DELETE CASCADE | — |
| email | varchar(254) | no | — | — |
| is_cc | boolean | no | default `false` | — |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Check:** `event_type IN ('timer_breach','nonfunctional_report','ticket','escalation_l1','escalation_l2','contract_limit','high_usage','repeat_failure')`; `(scope_type = 'all' AND num_nonnulls(region_id, zone_code, sap_id) = 0) OR (scope_type = 'region' AND region_id IS NOT NULL AND num_nonnulls(zone_code, sap_id) = 0) OR (scope_type = 'zone' AND zone_code IS NOT NULL AND num_nonnulls(region_id, sap_id) = 0) OR (scope_type = 'plant' AND sap_id IS NOT NULL AND num_nonnulls(region_id, zone_code) = 0)`
- **Indexes:** `(event_type, scope_type)`

#### `alert_metrics`

Figures that an alert rule may use. Each one is already defined in this file. The list holds no rule and no threshold.

Module: `alerts` · Migration: 0014 · Phase: P7 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| metric_code | varchar(60) | no | PK | — |
| name | varchar(120) | no | UNIQUE | — |
| unit | varchar(20) | yes | — | — |
| evaluated_per | varchar(10) | no | — | `plant` or `contract` |
| rule_section | varchar(20) | no | — | section of agent.md that defines the figure |
| is_active | boolean | no | default `true` | — |

- **Check:** `evaluated_per IN ('plant','contract')`
- **Indexes:** primary key and unique constraints only

#### `alert_rules`

User-configurable alert rules. Ships empty.

Module: `alerts` · Migration: 0014 · Phase: P7 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| rule_id | bigint | no | PK identity | — |
| name | varchar(120) | no | UNIQUE | — |
| metric_code | varchar(60) | no | FK → alert_metrics.metric_code, ON DELETE RESTRICT | — |
| scope_type | varchar(10) | no | — | — |
| sap_id | varchar(10) | yes | FK → plants.sap_id, ON DELETE RESTRICT | — |
| zone_code | varchar(10) | yes | FK → zones.zone_code, ON DELETE RESTRICT | — |
| condition | varchar(4) | no | — | `gt`, `gte`, `lt`, `lte` or `eq` |
| threshold | numeric(18,4) | no | — | no default; entered by the admin |
| period_count | smallint | no | — | no default; for example 1 with unit `day` |
| period_unit | varchar(10) | no | — | — |
| recipients | varchar(254)[] | no | default `'{}'` | mail addresses |
| channel_dashboard | boolean | no | default `false` | — |
| channel_mail | boolean | no | default `false` | — |
| is_active | boolean | no | default `false` | — |
| owner_user_id | bigint | yes | FK → users.user_id, ON DELETE SET NULL | person responsible for the rule |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Check:** `(scope_type = 'all' AND num_nonnulls(sap_id, zone_code) = 0) OR (scope_type = 'plant' AND sap_id IS NOT NULL AND zone_code IS NULL) OR (scope_type = 'zone' AND zone_code IS NOT NULL AND sap_id IS NULL)`; `condition IN ('gt','gte','lt','lte','eq')`; `period_unit IN ('hour','day','week','month')`; `period_count > 0`; `NOT is_active OR channel_dashboard OR channel_mail`; `NOT (is_active AND channel_mail) OR cardinality(recipients) > 0`
- **Indexes:** `(is_active)`

#### `alert_rule_events`

Each time a rule was met. One row per rule, item and period.

Module: `alerts` · Migration: 0014 · Phase: P7 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| event_id | bigint | no | PK identity | — |
| rule_id | bigint | no | FK → alert_rules.rule_id, ON DELETE RESTRICT | — |
| item_key | varchar(40) | no | — | sap_id or agreement number |
| sap_id | varchar(10) | yes | FK → plants.sap_id, ON DELETE RESTRICT | for scope filtering |
| period_start | timestamp(0) | no | — | IST |
| metric_value | numeric(18,4) | no | — | — |
| condition | varchar(4) | no | — | copied from the rule |
| threshold | numeric(18,4) | no | — | copied from the rule |
| show_on_dashboard | boolean | no | — | copied from the rule |
| mail_id | bigint | yes | FK → mail_outbox.mail_id, ON DELETE SET NULL | — |
| raised_at | timestamptz | no | default `now()` | — |

- **Unique:** `(rule_id, item_key, period_start)`
- **Indexes:** `(raised_at DESC)`; `(sap_id, raised_at DESC)`

### 7.10 Ticketing

#### `equipment_types`

Admin-managed list of stations and equipment for tickets. One spelling per item makes failure counts possible. Ships empty.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| equipment_code | varchar(40) | no | PK | — |
| name | varchar(120) | no | UNIQUE | — |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Indexes:** primary key and unique constraints only

#### `ticket_categories`

Categories and sub-categories. A sub-category has a parent.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| category_id | bigint | no | PK identity | — |
| parent_id | bigint | yes | FK → ticket_categories.category_id, ON DELETE RESTRICT | — |
| name | varchar(120) | no | — | — |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Unique index:** `((COALESCE(parent_id, 0)), (lower(name)))`
- **Indexes:** primary key and unique constraints only

#### `escalation_matrix`

Time allowed per severity and level. A missing row means no escalation for that pair.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| severity | varchar(10) | no | PK | — |
| level | smallint | no | PK | — |
| after_minutes | integer | no | — | time since the ticket was raised or last reopened |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Check:** `severity IN ('critical','high','medium','low')`; `level IN (1,2)`; `after_minutes > 0`
- **Indexes:** primary key only

#### `tickets`

One maintenance ticket.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| ticket_id | bigint | no | PK identity | — |
| ticket_no | varchar(30) | no | UNIQUE | `TKT-<sap_id>-<yymmdd>-<running number>` |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| zone_code | varchar(10) | no | FK → zones.zone_code, ON DELETE RESTRICT | copied from the plant when raised |
| carousel_no | smallint | yes | — | — |
| station | varchar(40) | yes | FK → equipment_types.equipment_code, ON DELETE RESTRICT | station or equipment, chosen from the list |
| head_no | integer | yes | — | — |
| category_id | bigint | no | FK → ticket_categories.category_id, ON DELETE RESTRICT | — |
| sub_category_id | bigint | yes | FK → ticket_categories.category_id, ON DELETE RESTRICT | — |
| summary | varchar(200) | no | — | — |
| description_html | text | no | — | sanitised on the server |
| severity | varchar(10) | no | — | — |
| state | varchar(10) | no | default `'open'` | — |
| escalation_level | smallint | no | default `0` | 0 none, 1 Zone, 2 HQO |
| end_date | date | yes | — | — |
| parent_ticket_id | bigint | yes | FK → tickets.ticket_id, ON DELETE SET NULL | — |
| oem_contact_id | bigint | yes | FK → oem_contacts.oem_contact_id, ON DELETE SET NULL | — |
| oem_ack_reference | varchar(200) | yes | — | entered when the acknowledgement is recorded |
| oem_ack_at | timestamptz | yes | — | — |
| clock_started_at | timestamptz | no | default `now()` | raised time, reset on reopen |
| raised_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| raised_at | timestamptz | no | default `now()` | — |
| resolved_at | timestamptz | yes | — | — |
| closed_at | timestamptz | yes | — | — |
| closed_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| updated_at | timestamptz | no | default `now()` | — |
| row_version | integer | no | default `1` | optimistic lock for concurrent edits |

- **Check:** `severity IN ('critical','high','medium','low')`; `state IN ('open','assigned','resolved','closed')`; `escalation_level IN (0,1,2)`; `parent_ticket_id IS NULL OR parent_ticket_id <> ticket_id`; `state <> 'closed' OR closed_at IS NOT NULL`
- **Indexes:** `(state, escalation_level, severity)`; `(sap_id, raised_at DESC)`; `(zone_code, state)`; `(parent_ticket_id)`; `(sap_id, carousel_no, station, head_no, raised_at DESC)`

#### `ticket_status_history`

Every state change, escalation and reopen.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| history_id | bigint | no | PK identity | — |
| ticket_id | bigint | no | FK → tickets.ticket_id, ON DELETE CASCADE | — |
| action | varchar(20) | no | — | — |
| from_state | varchar(10) | yes | — | — |
| to_state | varchar(10) | yes | — | — |
| escalation_level | smallint | yes | — | — |
| note | varchar(500) | yes | — | — |
| acted_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | null means the escalation job |
| acted_at | timestamptz | no | default `now()` | — |

- **Check:** `action IN ('raised','edited','assigned','resolved','closed','reopened','escalated')`
- **Indexes:** `(ticket_id, acted_at)`

#### `ticket_comments`

Comments on a ticket.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| comment_id | bigint | no | PK identity | — |
| ticket_id | bigint | no | FK → tickets.ticket_id, ON DELETE CASCADE | — |
| body_html | text | no | — | sanitised on the server |
| created_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| created_at | timestamptz | no | default `now()` | — |

- **Indexes:** `(ticket_id, created_at)`

#### `ticket_attachments`

Files on a ticket or comment. The file is on disk; this row describes it.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| attachment_id | bigint | no | PK identity | — |
| ticket_id | bigint | no | FK → tickets.ticket_id, ON DELETE CASCADE | — |
| comment_id | bigint | yes | FK → ticket_comments.comment_id, ON DELETE CASCADE | — |
| kind | varchar(20) | no | default `'general'` | — |
| original_name | varchar(255) | no | — | display only; never used as a path |
| storage_path | varchar(400) | no | UNIQUE | path relative to the attachment root, built from a UUID |
| mime_type | varchar(100) | no | — | checked against the file content |
| size_bytes | integer | no | — | — |
| checksum_sha256 | char(64) | no | — | — |
| uploaded_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| uploaded_at | timestamptz | no | default `now()` | — |

- **Check:** `kind IN ('general','resolution_report','oem_acknowledgement')`; `size_bytes > 0 AND size_bytes <= 5242880`
- **Indexes:** `(ticket_id)`

#### `ticket_links`

Links from a ticket to head timer breaches.

Module: `tickets` · Migration: 0012 · Phase: P6 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| ticket_id | bigint | no | PK; FK → tickets.ticket_id, ON DELETE CASCADE | — |
| breach_id | bigint | no | PK; FK → timer_breaches.breach_id, ON DELETE CASCADE | — |
| linked_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| linked_at | timestamptz | no | default `now()` | — |

- **Indexes:** `(breach_id)`

### 7.11 Spares

#### `parts`

Part master, seeded from Makeen_Spares_Masters.xlsx.

Module: `spares` · Migration: 0013 · Phase: P7 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| part_id | bigint | no | PK identity | — |
| part_no | varchar(40) | no | UNIQUE | text, because source numbers contain letters and dots |
| description | varchar(200) | no | — | — |
| usage_area | varchar(80) | yes | — | `Usage` in the source, spelling cleaned at import |
| unit | varchar(10) | no | default `'EAC'` | unit used in the supplier files |
| source_line_nos | varchar(100) | yes | — | `Line No.` values, for trace |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Indexes:** `(usage_area)`; `(lower(description))`

#### `rate_contracts`

Supplier rate contracts with their financial limit.

Module: `spares` · Migration: 0013 · Phase: P7 · Partitioning: none · Retention: permanent; deactivate

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| agreement_no | varchar(20) | no | PK | — |
| vendor_name | varchar(150) | no | — | — |
| valid_from | date | no | — | — |
| valid_to | date | no | — | — |
| financial_limit | numeric(16,2) | no | — | entered or uploaded by an admin; never derived from another file |
| currency | char(3) | no | default `'INR'` | — |
| is_active | boolean | no | default `true` | — |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Check:** `valid_to >= valid_from`; `financial_limit > 0`; `currency = 'INR'`
- **Indexes:** primary key only

#### `part_agreement_items`

Items of a rate contract, with rate and unit, linked to a part.

Module: `spares` · Migration: 0013 · Phase: P7 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| agreement_no | varchar(20) | no | PK; FK → rate_contracts.agreement_no, ON DELETE RESTRICT | — |
| agreement_item | varchar(10) | no | PK | — |
| state_code | varchar(10) | yes | — | `Reference State Code` in the upload template |
| source_description | varchar(200) | no | — | short text in the file |
| unit_rate | numeric(14,2) | yes | — | INR per unit; null until uploaded |
| unit_of_measure | varchar(10) | yes | — | null until uploaded |
| part_id | bigint | yes | FK → parts.part_id, ON DELETE SET NULL | null until matched by an admin |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Check:** `unit_rate IS NULL OR unit_rate >= 0`
- **Indexes:** `(part_id)`; `(state_code)`

#### `plant_stock`

Current stock per plant and part. Changed only together with a stock transaction.

Module: `spares` · Migration: 0013 · Phase: P7 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| sap_id | varchar(10) | no | PK; FK → plants.sap_id, ON DELETE RESTRICT | — |
| part_id | bigint | no | PK; FK → parts.part_id, ON DELETE RESTRICT | — |
| quantity | numeric(12,3) | no | default `0` | — |
| updated_at | timestamptz | no | default `now()` | — |

- **Check:** `quantity >= 0`
- **Indexes:** `(part_id, quantity)`

#### `stock_transactions`

Append-only receipts and issues. A mistake is corrected with a reversing entry.

Module: `spares` · Migration: 0013 · Phase: P7 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| transaction_id | bigint | no | PK identity | — |
| sap_id | varchar(10) | no | FK → plants.sap_id, ON DELETE RESTRICT | — |
| part_id | bigint | no | FK → parts.part_id, ON DELETE RESTRICT | — |
| txn_type | varchar(10) | no | — | — |
| quantity | numeric(12,3) | no | — | always positive |
| balance_after | numeric(12,3) | no | — | — |
| ticket_id | bigint | yes | FK → tickets.ticket_id, ON DELETE RESTRICT | — |
| agreement_no | varchar(20) | yes | — | receipts only; see the composite foreign key |
| agreement_item | varchar(10) | yes | — | receipts only |
| unit_rate | numeric(14,2) | yes | — | rate of the agreement item, copied when the receipt is saved, so a later rate change does not alter past consumption |
| reverses_transaction_id | bigint | yes | UNIQUE; FK → stock_transactions.transaction_id, ON DELETE RESTRICT | — |
| remarks | varchar(300) | yes | — | — |
| txn_date | date | no | — | — |
| created_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| created_at | timestamptz | no | default `now()` | — |

- **Composite foreign key:** `(agreement_no, agreement_item)` → `part_agreement_items(agreement_no, agreement_item)`, ON DELETE RESTRICT
- **Check:** `txn_type IN ('receipt','issue')`; `quantity > 0`; `balance_after >= 0`; `txn_type <> 'issue' OR ticket_id IS NOT NULL OR reverses_transaction_id IS NOT NULL`; `num_nonnulls(agreement_no, agreement_item, unit_rate) IN (0, 3)`; `agreement_no IS NULL OR (txn_type = 'receipt' AND reverses_transaction_id IS NULL)`
- **Indexes:** `(sap_id, part_id, created_at DESC)`; `(ticket_id)`; `(agreement_no, agreement_item)`; `(txn_type, txn_date, part_id)`

#### `spares_warnings`

Every spares warning raised by the worker: contract consumption, high usage and repeat failure. Feeds the dashboard and stops repeated mails.

Module: `spares` · Migration: 0013 · Phase: P7 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| warning_id | bigint | no | PK identity | — |
| warning_type | varchar(30) | no | — | — |
| item_key | varchar(200) | no | — | identifies the contract, part and plant, or equipment item (§11.7) |
| trigger_percent | numeric(6,2) | no | — | percentage of the threshold that was reached; 100 is the threshold itself |
| period_key | varchar(40) | no | — | financial limit, month or start date, see §11.7 |
| sap_id | varchar(10) | yes | FK → plants.sap_id, ON DELETE RESTRICT | null for a contract |
| part_id | bigint | yes | FK → parts.part_id, ON DELETE RESTRICT | — |
| measured_value | numeric(18,3) | no | — | — |
| threshold_value | numeric(18,3) | no | — | value of the setting at that time |
| details | jsonb | no | default `'{}'` | equipment, head, failure dates, ticket numbers, quantities |
| mail_id | bigint | yes | FK → mail_outbox.mail_id, ON DELETE SET NULL | — |
| raised_at | timestamptz | no | default `now()` | — |

- **Unique:** `(warning_type, item_key, trigger_percent, period_key)`
- **Check:** `warning_type IN ('contract_consumption','high_usage_quantity','high_usage_value','high_usage_deviation','repeat_failure_equipment','repeat_failure_part')`; `trigger_percent > 0`
- **Indexes:** `(raised_at DESC)`; `(sap_id, raised_at DESC)`

### 7.12 Authentication, RBAC and audit

#### `users`

User accounts for both login modes. A row is created by an administrator, by a Plant Incharge for the own plant, or on first LDAP login.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: permanent; soft delete only

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| user_id | bigint | no | PK identity | — |
| ads_id | varchar(100) | no | UNIQUE | stored lower-case; also the login name in local mode |
| auth_source | varchar(10) | no | — | `local` or `ldap` |
| password_hash | text | yes | — | Argon2id string; filled only when auth_source = `local` |
| full_name | varchar(150) | yes | — | — |
| email | varchar(254) | yes | — | — |
| is_active | boolean | no | default `true` | — |
| is_deleted | boolean | no | default `false` | "delete" sets this flag so that audit history stays valid |
| last_login_at | timestamptz | yes | — | — |
| created_at | timestamptz | no | default `now()` | — |
| updated_at | timestamptz | no | default `now()` | — |
| updated_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |

- **Check:** `auth_source IN ('local','ldap')`; `auth_source = 'local' OR password_hash IS NULL`; `ads_id = lower(ads_id)`
- **Indexes:** `(is_active, is_deleted)`

#### `roles`

Role list, seeded with the eight roles of §13.4.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| role_code | varchar(40) | no | PK | `super_admin`, `admin`, `hqo`, `zonal_operation`, `plant_incharge`, `maintenance_officer`, `planning_officer`, `viewer` |
| role_name | varchar(80) | no | UNIQUE | — |
| scope_level | varchar(10) | no | — | `all`, `zone`, `plant` or `assigned` |
| is_system | boolean | no | default `true` | system roles cannot be deleted |
| *audit columns* | | | | created_at, updated_at, updated_by (§7.1) |

- **Check:** `scope_level IN ('all','zone','plant','assigned')`
- **Indexes:** primary key and unique constraints only

#### `permissions`

Permission list, seeded from §13.5.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| permission_code | varchar(60) | no | PK | — |
| description | varchar(200) | no | — | — |

- **Indexes:** primary key only

#### `role_permissions`

Which role holds which permission.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| role_code | varchar(40) | no | PK; FK → roles.role_code, ON DELETE CASCADE | — |
| permission_code | varchar(60) | no | PK; FK → permissions.permission_code, ON DELETE CASCADE | — |

- **Indexes:** `(permission_code)`

#### `user_roles`

Roles given to a user.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: permanent; changes also in audit_log

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| user_id | bigint | no | PK; FK → users.user_id, ON DELETE CASCADE | — |
| role_code | varchar(40) | no | PK; FK → roles.role_code, ON DELETE RESTRICT | — |
| assigned_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| assigned_at | timestamptz | no | default `now()` | — |

- **Indexes:** `(role_code)`

#### `user_scopes`

Plants or zones a user may see. Not used for roles whose scope level is `all`.

Module: `auth` · Migration: 0002 · Phase: P0 · Partitioning: none · Retention: permanent; changes also in audit_log

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| user_scope_id | bigint | no | PK identity | — |
| user_id | bigint | no | FK → users.user_id, ON DELETE CASCADE | — |
| scope_type | varchar(10) | no | — | — |
| sap_id | varchar(10) | yes | FK → plants.sap_id, ON DELETE CASCADE | — |
| zone_code | varchar(10) | yes | FK → zones.zone_code, ON DELETE CASCADE | — |
| assigned_by | bigint | yes | FK → users.user_id, ON DELETE SET NULL | — |
| assigned_at | timestamptz | no | default `now()` | — |

- **Unique index:** `(user_id, sap_id) WHERE sap_id IS NOT NULL`; `(user_id, zone_code) WHERE zone_code IS NOT NULL`
- **Check:** `(scope_type = 'plant' AND sap_id IS NOT NULL AND zone_code IS NULL) OR (scope_type = 'zone' AND zone_code IS NOT NULL AND sap_id IS NULL)`
- **Indexes:** `(sap_id)`; `(zone_code)`

#### `menus`

Sidebar items. The front end renders only what the API returns.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| menu_code | varchar(60) | no | PK | — |
| parent_code | varchar(60) | yes | FK → menus.menu_code, ON DELETE CASCADE | — |
| label | varchar(80) | no | — | — |
| route | varchar(120) | yes | — | null for a group heading |
| icon | varchar(60) | yes | — | Ant Design icon name |
| sort_order | integer | no | default `0` | — |
| is_active | boolean | no | default `true` | — |

- **Indexes:** `(parent_code, sort_order)`

#### `role_menus`

Which role sees which menu item.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: permanent

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| role_code | varchar(40) | no | PK; FK → roles.role_code, ON DELETE CASCADE | — |
| menu_code | varchar(60) | no | PK; FK → menus.menu_code, ON DELETE CASCADE | — |

- **Indexes:** `(menu_code)`

#### `refresh_tokens`

Hashed refresh tokens. One login session is one `session_id`; every rotation adds a row.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: deleted after `retention.auth_record_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| token_id | uuid | no | PK | — |
| user_id | bigint | no | FK → users.user_id, ON DELETE CASCADE | — |
| session_id | uuid | no | — | — |
| token_hash | char(64) | no | UNIQUE | SHA-256 of the token |
| session_expires_at | timestamptz | no | — | login time + absolute session length; copied unchanged on rotation |
| issued_at | timestamptz | no | default `now()` | — |
| revoked_at | timestamptz | yes | — | — |
| replaced_by | uuid | yes | FK → refresh_tokens.token_id, ON DELETE SET NULL | — |

- **Indexes:** `(user_id, session_id)`; `(session_expires_at)`

#### `login_attempts`

Record of every login attempt. The live lockout counters are in Redis.

Module: `auth` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: deleted after `retention.auth_record_days`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| attempt_id | bigint | no | PK identity | — |
| ads_id | varchar(100) | no | — | as typed, lower-case; not a foreign key because the user may not exist |
| client_ip | inet | yes | — | — |
| auth_mode | varchar(10) | no | — | — |
| is_success | boolean | no | — | — |
| failure_reason | varchar(200) | yes | — | detail for administrators; never returned to the user |
| attempted_at | timestamptz | no | default `now()` | — |

- **Check:** `auth_mode IN ('local','ldap')`
- **Indexes:** `(ads_id, attempted_at DESC)`; `(client_ip, attempted_at DESC)`

#### `audit_log`

Append-only record of every change to users, roles, scopes, masters, settings, tickets and stock.

Module: `audit` · Migration: 0001 · Phase: P0 · Partitioning: none · Retention: `retention.audit_years`

| Column | Type | Null | Key / default | Notes |
|---|---|---|---|---|
| audit_id | bigint | no | PK identity | — |
| occurred_at | timestamptz | no | default `now()` | — |
| actor_user_id | bigint | yes | FK → users.user_id, ON DELETE SET NULL | null means a system job or the CLI |
| actor_label | varchar(120) | no | — | ADS ID, job name or `cli`; stays readable if the user row is anonymised |
| action | varchar(60) | no | — | for example `user.role.assign` |
| entity_type | varchar(60) | no | — | — |
| entity_id | varchar(80) | no | — | — |
| sap_id | varchar(10) | yes | — | plant affected, for scope filtering |
| before_data | jsonb | yes | — | secrets are never written here |
| after_data | jsonb | yes | — | secrets are never written here |
| request_id | varchar(64) | yes | — | — |

- **Indexes:** `(entity_type, entity_id, occurred_at DESC)`; `(actor_user_id, occurred_at DESC)`; `(sap_id, occurred_at DESC)`

---

## 8. Business rules

These are the retained rules of the former application, with the defects of §20 corrected. All calculations run on central data. Rounding uses `php_round(x, n)`: round half **away from zero**. Python's `round()` is not used for business figures.

### 8.1 Common definitions

| Name | Definition |
|---|---|
| Production row | station CS, `cyl_type` 1 or 2, status **not** in "excluded from production" of the plant's variant |
| Handled CS row | station CS, any status, cylinder types per `cs_rejection_cyl_types` of the variant |
| Activity row | station CS or OP, status not in "excluded from activity test" |
| Gap row | station CS, `cyl_type` 1 or 2, any status |
| `count_14_2`, `count_19` | production rows of type 1, type 2 |
| Weighted production `W` | `count_14_2 + 1.25 × count_19` |
| Carousels of a plant | all active configured carousels **plus** any carousel that has rows in the window. An unconfigured one is shown and raises `UNKNOWN_CAROUSEL` once per day. |
| Scale row | station from `schema_variants.scale_station` (CS, or FS for kosan_new) |

**Fixed constants (Carried over):** `NOMINAL_NET_G = {1: 14200, 2: 19000}`, `EQUIV_19KG = 1.25`, `CAROUSEL_SPEED_S = {1: 50, 2: 48}`.

**Division by zero (D-05):** the result is 0 and a WARNING is logged with plant, carousel and formula name. No request fails because of it.

**Not configured:** when a needed configuration value is missing, the API returns `null` with `"reason": "not_configured"` and the screen shows "not configured".

**No data (D-18):** a query without rows returns success with an empty list and zero totals.

### 8.2 Time rules

| Topic | Rule |
|---|---|
| Time zone | IST. Plant times are compared as they are. |
| Interval | Inclusive `BETWEEN from AND to`. |
| Production day | First shift start to 23:59:59.999 of the calendar date. Rows from 00:00 to the first shift start of that date are **pre-shift overtime of the same date**. A production day is therefore always one calendar date. |
| Date range | `D1 00:00:00` to `D2 23:59:59.999` |
| Day chart | `date(from) 00:00:00` to `23:59:59.999` |
| KPI window | `from_ts` to `to_ts` in epoch seconds, converted to IST |
| Yesterday | the same window minus 24 hours |
| `/prodash` form times | milliseconds, truncated to whole seconds |
| Scale windows | If `from` and `to` are given, use them. Otherwise `to = now` and `from = now − period hours`; period 0 means today 00:00. |

### 8.3 KPI tiles

Every tile returns `{name, value, subvalue, today, yesterday}`. Productivity and production have a yesterday value; rejection tiles have none.

`subvalue` (day on day) = `today / yesterday − 1`, as a fraction; 0 when either is 0.

#### 8.3.1 Production

`value = Σ over carousels (count_14_2 + count_19)`. Both types count as 1 here.

#### 8.3.2 Productivity (cylinders per hour)

Per carousel, over the window:

1. `total = W`; `first = MIN(event_ts)` and `last = MAX(event_ts)` of the production rows.
2. Interruptions from the gap rows, in SQL: `gap = whole seconds of event_ts − whole seconds of LAG(event_ts) OVER (PARTITION BY sap_id, carousel_no ORDER BY event_ts, source_id)`. An interruption is a gap **greater than** `kpi.interruption_threshold_seconds` (300). This threshold is separate from `stoppage.threshold_seconds` (60) of §8.7 and §8.8; both stay (Owner).
3. `interval_h = (last − first − Σ interruptions) / 3600`.
4. `productivity = total / interval_h`. No adjustment factor is applied (Owner, matches Novex; R-01 in §20).

Plant value: `Σ total / Σ interval_h`.

A window over several days is calculated per production day; totals and intervals are then added. So nights without production never count, and daily summaries give the same result as raw rows.

v1 returns `{"overall": x, "carousels": {"1": {...}, "2": {...}}}` with real carousel numbers (D-17). Each carousel holds `total, first_cyl_time, last_cyl_time, interval, productivity`.

#### 8.3.3 Check-scale rejection

From the handled CS rows:

- `total = count`; `sortout = count where is_sortout`; `comm_error = count of category comm_error`; `filled = total − sortout`
- `value = sortout`; `subvalue = sortout / total` (fraction)

#### 8.3.4 GD and PT rejection

From the GD or PT rows: `handled = count`; `sortout = count where category ≠ accepted`; `value = sortout`; `subvalue = sortout / handled`.

Names: "ELD Rejection" (screen: Valve Leak Rejection) and "OLD Rejection" (screen: O-Ring Leak Rejection).

### 8.4 Dashboard charts

#### 8.4.1 Hourly production

Per hour and carousel: `count = php_round(count_14_2 + 1.25 × count_19)`. Label: `"HH00 - HH00"` with the next hour; the last is `"2300 - 0000"`. Totals are the sums of the rounded hourly values.

#### 8.4.2 Filling accuracy

CS rows with `cyl_type` 1 or 2 and a status in "accepted for filling accuracy". `d` uses the nominal weight of the row's own type.

| Bucket | Condition |
|---|---|
| nil | `d = 0` |
| 0–50 | `0 < abs(d) ≤ 50` |
| 50–100 | `50 < abs(d) ≤ 100` |
| 100–200 | `100 < abs(d) ≤ 200` |

`T` = sum of the four buckets. Each share = `php_round(bucket / T × 100)`. Rows with `abs(d) > 200` are in no bucket. If the mean or deviation is shown, it uses `d` limited to −200…200 with the row's own nominal weight.

#### 8.4.3 Check-scale rejection breakdown

Per carousel: counts of `underfilled`, `overfilled`, `negative_tare`, `positive_tare`, `timeout`, `other_error`, `comm_error`, plus `sortout / total`. v1 returns all seven. `/prodash` returns the former five values, where "Other Errors" = timeout + other_error.

#### 8.4.4 ELD and OLD rejection rates

Per carousel and station: `php_round(sortout / handled × 100, 2)`, plus the sort-out counts.

#### 8.4.5 ELD and OLD drill-down per head

Counts per carousel, head and category.

- Heads shown: 1 to `gd_heads` (GD) or `pt_heads` (PT) of the carousel configuration (D-03). A head outside that range that has rows is also shown, marked "outside configuration".
- GD categories: ok, leak, others, total, total-rejected. PT categories: ok, leak, no-connect, time-out, others, total, total-rejected.
- Unknown codes are **added** to "others" (D-04). For kosan_new every code except 0 is "others" [pending OEM]. `total` = all categories; `total-rejected` = all except ok.

#### 8.4.6 Productivity history (moving average)

- Buckets of 15 minutes by IST clock time; `c` = `W` of the bucket.
- For bucket `B`: `value = Σ c of the buckets in the 30 minutes before B, without B × 2`.
- Label: the IST time `HH:MM` of `B` (D-09).
- Average per carousel: `php_round(Σ values / number of non-zero values)`; 0 when all are zero.

### 8.5 Scale analytics

`scale` = `head_no` (§4.1).

#### 8.5.1 Scale count

Number of scale rows with `cyl_type` 1 or 2, per carousel and head. For CS rows, statuses excluded from production are left out. For FS rows, only "accepted for FS scale counts" are taken. Per carousel also the first and last time.

#### 8.5.2 Efficiency and under-performing scales

- `interval = min(to − from, last − first)` in seconds, per carousel.
- Configured carousel: `expected = rated_productivity × (interval / 3600) / heads`.
- `heads` or `rated_productivity` missing: `expected = interval / CAROUSEL_SPEED_S[carousel_no]`; for a carousel number without a speed the efficiency is 0 with a WARNING.
- `efficiency = count / expected`.
- Carousel figure: `Σ count / (expected × heads)`; 24 heads are assumed when `heads` is missing.
- Sort ascending by efficiency, then carousel, then scale; return the first `row_count` rows (default 10).
- Colour: ≤ 0.75 below average, ≤ 1 average, otherwise above average.

#### 8.5.3 Under- and over-filling scales

- CS variants: all statuses. FS rows: only "accepted for FS scale counts". `cyl_type` 1 or 2.
- `over_100 = count where 100 < abs(d) ≤ 200`, with the row's own nominal weight.
- `accuracy = 1 − over_100 / total`. Carousel figure: `1 − Σ over_100 / Σ total`.
- Sort ascending by accuracy, then carousel, then scale; first `row_count` rows (default 5 on `/prodash`; the screen asks for 10).
- Colour limits: 0.97 and 1.

#### 8.5.4 Scale efficiency table

Same calculation as §8.5.2, one row per scale: `scaleId`, and for each carousel `N` the values `carNCount` and `carNPercent = count / expected`. All carousels of the plant, or one chosen carousel.

#### 8.5.5 Filling statistics

For one carousel and one cylinder type: scale rows whose status is "accepted for filling statistics", per scale.

| Column | Condition on `d` |
|---|---|
| n200 / n150 / n100 / n50 | `d ≤ −200` / `d = −150` / `d = −100` / `d = −50` |
| nilVar | `d = 0` |
| p50 / p100 / p150 / p200 | `d = 50` / `d = 100` / `d = 150` / `d ≥ 200` |
| total | all rows |
| average | mean of `d` limited to −200…200 |
| stdDev | population standard deviation of the same limited `d` |

Rows are ordered by scale. A row is highlighted when `average ≤ −10` or `average ≥ 10`.

#### 8.5.6 Accuracy trend

CS rows of one carousel and one type with `−300 ≤ d ≤ 300`, in 15-minute buckets: `total_cylinders`, `variation_eq_0`, `variation_eq_0_percentage = round to 2 decimals (eq0 × 100 / total)`.

### 8.6 Periodic production table

- Bucket: the start of the hour plus `floor(minute / interval) × interval` minutes. An interval above 60 gives hourly buckets.
- CS rows with `cyl_type` 1 or 2, **all statuses** (kept from the former application).
- Per carousel: 14.2 kg count, 19 kg count, total. The date is shown when `from` and `to` are on different dates.

### 8.7 Phases, stoppages and productivity per phase

#### 8.7.1 Windows of one carousel and day

From the configuration valid on that production day:

- **Shift windows** = the shifts with both times set.
- **Break windows** = the breaks with both times set and `stop > start`.
- **Normal windows** = shift windows minus break windows.
- **Overtime windows** = 00:00 to the first shift start, the time between two shifts, and the last shift end to 23:59:59.999. The time between two shifts belongs to neither shift.
- **No shift defined** = one overtime window for the whole day; the normal and break figures are "not configured" (G5, D-06).
- A carousel without breaks has an empty break list, and break figures of 0.

**Per shift.** Every time value of §8.7 and §8.8 is calculated for each shift on its own, with that shift's start and stop. The day value is the sum over the shifts.

`available(normal)` of a shift = shift duration − duration of the breaks inside that shift; `available(break)` = duration of the breaks inside that shift.

#### 8.7.2 Production per phase

Each production row gets the first phase that matches its time: normal, then break, otherwise overtime. Window ends are inclusive. Result per phase: `count_14_2`, `count_19`.

#### 8.7.3 Stoppages per phase

**Normal and break, per shift.** Take the gap rows whose time lies inside the shift, ends included, ordered by `event_ts, source_id`. A row exactly on the border of two shifts belongs to the earlier one.

`overlap(a, b, window) = max(0, min(b, window end) − max(a, window start))` — this is the gap function.

- For two successive rows `prev` and `t` of the shift: `normal_gap = Σ overlap(prev, t, normal windows of the shift)`; `break_gap = Σ overlap(prev, t, breaks of the shift)`.
- The pair is a **stoppage** when `normal_gap + break_gap > stoppage.threshold_seconds` (60). Only stoppages are summed.
- Start of the shift: add `overlap(shift start, first row, …)`. End of the shift: add `overlap(last row, shift stop, …)`. Both for normal windows and for breaks, without a threshold.
- A shift without any row is a stoppage from start to stop [CONFIRM-22].

**Overtime.** For two successive rows of the carousel and day that lie in the same overtime window: `overtime_gap = t − prev`; it is a stoppage above the same threshold.

The gap function replaces the two database functions of the former application and gives the same result for every single gap (checked by brute force over all orderings of the four times). It runs in SQL on the central database; no function is created on a plant (D-21).

#### 8.7.4 Overtime span

Per day and overtime window: latest minus earliest gap row in that window. `pre_shift` is the window before the first shift; `post_shift` is the sum of the other overtime windows.

#### 8.7.5 Productivity per phase

| Phase | Net hours |
|---|---|
| normal, break | `available − stoppage` per shift, summed over the shifts and the operating days of the range |
| overtime | `pre_shift + post_shift − overtime stoppage` |

`productivity = W of the phase / net hours`; 0 with a WARNING when net hours are 0. Break and overtime use the same weighted production.

**Operating days.** A day without any activity row of a carousel is a non-operating day; its available hours are not counted. The response shows `intervening_days`, `non_op_days` and `net_op_days`.

### 8.8 Late start, early stop, gaps and breakdown

These explain the time that is not net bottling time. Gaps in breaks, outside shifts or above the stoppage threshold never count as net bottling hours.

**All values are calculated per shift**, with the gap function of §8.7.3 and that shift's own start and stop. The day value is the sum over the shifts. The gap between two shifts belongs to neither shift.

| Figure | Rule per carousel and shift |
|---|---|
| Available Hours | shift duration − duration of the breaks inside that shift |
| Late Start | `max(0, first cylinder in the shift − shift start)` |
| Early Stop | `max(0, shift stop − last cylinder in the shift)` |
| Intervening Gaps | sum of the gaps between successive cylinders of the shift that are longer than `stoppage.threshold_seconds` (60 s), counted only inside working time (shift minus breaks). Late Start and Early Stop are not part of it. |
| LPG Breakdown | `Intervening Gaps (hours) ÷ Available Hours` |

**LPG Breakdown**

- It is a ratio, shown as a decimal with 2 decimals (`php_round(x, 2)`, for example 0.10). It is not a percentage and not hours.
- Day, range or group value = `Σ Intervening Gaps ÷ Σ Available Hours`. Never average the ratios of shifts or days.
- Available Hours of 0 give 0 and a WARNING (D-05).

**Notes**

- "Cylinder" means a gap row (§8.1). The first and last cylinder of a shift are those inside that shift.
- Overtime is shown with its span and stoppages (§8.7.4).
- Without a shift all five figures are "not configured".
- A shift without any cylinder on an operating day is shown as "no production" [CONFIRM-22].
- Late Start + Intervening Gaps + Early Stop equals the normal stoppage of the shift, as long as the first and the last cylinder do not lie on the far side of a break.

### 8.9 Bottling summary, check-scale and leak summaries

- **Bottling summary:** per carousel `count_14_2`, `count_19` and their sum. Every carousel with data is returned (D-25).
- **Check-scale summary:** total checked, filled, each category of §8.4.3, total rejection, rejection % = `php_round(sortout / total × 100, 2)`.
- **ELD and O-ring summaries:** accepted, rejected, total, rejection %.

### 8.10 Reports

| Report | Content |
|---|---|
| Performance Report | Per carousel for a date range: bottling summary; normal, break and overtime tables (production `W`, available hours, stoppages, net bottling hours, productivity); Late Start, Early Stop, Intervening Gaps, LPG Breakdown (§8.8); check-scale, ELD and O-ring summaries. Print and export. |
| Time-range report (former V1) | For a time window: bottling summary; `total_hours = last − first`; `total_gap` = sum of gaps above 60 s, by `LAG … ORDER BY event_ts, source_id` (D-22); `net_hours = total_hours − total_gap`; `productivity = W / net_hours`; the three summaries. |
| Consolidated Report | The same parameters for all plants and carousels in the user's scope: parameters as rows, plant × carousel as columns. Search and export. |

### 8.11 Mail rows feed (removed)

The feed and its route were dropped. The notifications module (§12) replaces them.

### 8.12 Zone view, tonnes and head class

| Figure | Rule |
|---|---|
| Production (MT) | `(count_14_2 × 14.2 + count_19 × 19) / 1000` |
| Filled cylinders (lakhs) | `(count_14_2 + count_19) / 100000` |
| Productivity of a zone, plant group or head class | §8.3.2 over all its carousels: `Σ total / Σ interval_h` |
| Rejection % of a group | `Σ sortout / Σ total` |
| Head class | `heads` of the carousel: 12H, 24H, 48H, 72H |
| Total plants | active plants in the user's scope |
| Available plant data | of these, the plants with at least one event in the chosen window |

### 8.13 Productivity limits

Per carousel, for the productivity value being shown:

- `productivity < min_productivity` → flag "below par"
- `productivity > max_productivity` → flag "data anomaly"
- An empty limit switches its check off.
- In the seeded data the rated output of many carousels is above their maximum [CONFIRM-21].

The flag stored in `summary_production_daily` uses the value of §8.3.2.

### 8.14 Which data a query reads

| Request | Reads |
|---|---|
| Window made of whole hours, or whole days | summary tables |
| Window with partial hours; interruption figures of a free window | raw events, limited by the maximum raw range (§22) |

Both paths must give the same result for the same window. An integration test proves it.

### 8.15 Worked examples (for tests)

Both examples were calculated step by step from the rules above and checked with a separate script. Verify them by hand once before using them as a test fixture.

#### Example A: two shifts, one break

One carousel. Shift 1 is 06:00–10:00 with a break 08:00–08:30. Shift 2 is 14:00–16:00. All cylinders are 14.2 kg and accepted. While the carousel runs, there is one cylinder every 30 seconds, first and last time included.

| Shift | Run | Length (s) | Cylinders (`length / 30 + 1`) |
|---|---|---|---|
| 1 | 06:06:00–07:12:00 | 3,960 | 133 |
| 1 | 07:24:00–07:58:00 | 2,040 | 69 |
| 1 | 08:33:00–09:51:00 | 4,680 | 157 |
| 2 | 14:04:00–14:40:00 | 2,160 | 73 |
| 2 | 15:10:00–15:52:00 | 2,520 | 85 |

The gaps of 30 s inside a run are not longer than 60 s and do not count.

| Value | Shift 1 | Shift 2 | Day |
|---|---|---|---|
| Shift duration | 10:00 − 06:00 = 14,400 s | 16:00 − 14:00 = 7,200 s | — |
| Breaks inside the shift | 1,800 s | 0 s | — |
| **Available Hours** | 14,400 − 1,800 = 12,600 s = 3.50 h | 7,200 s = 2.00 h | 19,800 s = 5.50 h |
| **Late Start** | 06:06 − 06:00 = 360 s | 14:04 − 14:00 = 240 s | 600 s |
| **Early Stop** | 10:00 − 09:51 = 540 s | 16:00 − 15:52 = 480 s | 1,020 s |
| Gap 1 | 07:12–07:24 = 720 s, all working time | 14:40–15:10 = 1,800 s, all working time | — |
| Gap 2 | 07:58–08:33 = 2,100 s: 120 s before and 180 s after the break = 300 s working time; 1,800 s break | — | — |
| **Intervening Gaps** | 720 + 300 = 1,020 s | 1,800 s | 2,820 s |
| **LPG Breakdown** | 1,020 ÷ 12,600 = 0.081 → **0.08** | 1,800 ÷ 7,200 = **0.25** | 2,820 ÷ 19,800 = 0.142 → **0.14** |
| Normal stoppage | 360 + 1,020 + 540 = 1,920 s | 240 + 1,800 + 480 = 2,520 s | 4,440 s |
| Net bottling time | 12,600 − 1,920 = 10,680 s | 7,200 − 2,520 = 4,680 s | 15,360 s = 4.2667 h |
| Cylinders | 359 | 158 | 517 |
| Productivity, normal phase | 359 ÷ (10,680 / 3,600) = 121.01 | 158 ÷ (4,680 / 3,600) = 121.54 | 517 ÷ 4.2667 = 121.17 |

- The average of the two shift ratios would be 0.17. That is **wrong**; the day value is 0.14.
- The time from 09:51 to 14:04 is not one gap. 540 s are Early Stop of shift 1, 240 s are Late Start of shift 2, and 10:00–14:00 belongs to neither shift.
- Break phase: available 1,800 s, stoppage 1,800 s, no cylinder, net 0, productivity 0 with a WARNING.
- Production: 517 × 14.2 ÷ 1000 = 7.3414 MT.
- KPI productivity (§8.3.2): from 06:06:00 to 15:52:00 = 35,160 s. Interruptions above 300 s: 720 + 2,100 + 15,180 + 1,800 = 19,800 s. Interval 15,360 s. 517 ÷ (15,360 / 3,600) = 121.17.

#### Example B: one shift, single rows, overtime

One carousel, shift 06:00–08:00, break 07:00–07:10, all rows accepted. The gap columns hold the time since the previous row of the same shift; the first row of the shift shows Late Start.

| Time | Type | Phase | Normal gap (s) | Break gap (s) | Overtime gap (s) | Counted as |
|---|---|---|---|---|---|---|
| 06:05:00 | 14.2 | normal | 300 | 0 | 0 | Late Start |
| 06:05:30 | 14.2 | normal | 30 | 0 | 0 | — |
| 06:10:00 | 19 | normal | 270 | 0 | 0 | stoppage |
| 06:59:50 | 14.2 | normal | 2,990 | 0 | 0 | stoppage |
| 07:05:00 | 14.2 | break | 10 | 300 | 0 | stoppage |
| 07:12:00 | 14.2 | normal | 120 | 300 | 0 | stoppage |
| 07:12:40 | 19 | normal | 40 | 0 | 0 | — |
| 07:55:00 | 14.2 | normal | 2,540 | 0 | 0 | stoppage |
| shift stop 08:00 | — | — | 300 | 0 | 0 | Early Stop |
| 08:03:00 | 14.2 | overtime | 0 | 0 | 0 | — |
| 08:03:40 | 14.2 | overtime | 0 | 0 | 40 | — |

| Result | Value |
|---|---|
| Production | 8 × 14.2 kg + 2 × 19 kg = 10 cylinders, 0.1516 MT |
| Late Start / Early Stop / Intervening Gaps | 300 s / 300 s / 270 + 2,990 + 10 + 120 + 2,540 = 5,930 s |
| Normal | available 6,600 s; stoppage 300 + 5,930 + 300 = 6,530 s; net 70 s; `W` = 7.5; productivity 385.71 |
| LPG Breakdown | 5,930 ÷ 6,600 = 0.898 → 0.90 |
| Break | available 600 s; stoppage 600 s; net 0; `W` = 1; productivity 0 with a WARNING |
| Overtime | span 40 s; stoppage 0; `W` = 2; productivity 180 |
| KPI productivity | interruptions 310 + 420 + 480 + 2,540 + 2,990 = 6,740 s; interval 380 s; 10.5 ÷ (380 / 3600) = 99.47 |

---

## 9. Head timer analysis (GD and PT only)

### 9.1 Rule

- Per plant, carousel, station and head: `gap = event_ts − LAG(event_ts) OVER (PARTITION BY sap_id, carousel_no, station, head_no ORDER BY event_ts, source_id)`.
- **Breach = gap shorter than the timer.** It means the GD or PT test time was altered from the original.
- A gap equal to the timer is not a breach. The first event of a head has no gap.
- There is one timer for GD and one for PT, valid for all plants. Super Admin and Admin set them. Both are **not set** at start; without a timer the station is not checked.

### 9.2 Calculation

Runs after each plant cycle on central data. It covers, for each head with new rows, the time from the event before the earliest new row to the event after the latest one. So a late row also corrects its neighbours. A stored breach that no longer holds becomes `superseded`; it is not deleted.

The breach keeps the timer value used. A timer change applies to gaps found after the change; old breaches stay.

### 9.3 Breach mails

| `alerts.breach_mail_frequency` | One mail per head per … | Period key |
|---|---|---|
| `shift` (default) | production day and shift; outside all shifts counts as shift 0 | `2026-12-30/S1` |
| `hour` | production day and clock hour | `2026-12-30/H14` |

`alert_mail_log` holds the period keys and its unique index stops repeats. Later breaches of the same period are stored and visible on screen, but not mailed. Recipients come from `alert_recipients` with event `timer_breach` (all, region, zone or plant).

### 9.4 Mail template

Template `timer_breach`, editable by admins. Placeholders: `{plant_name}`, `{sap_id}`, `{zone}`, `{region}`, `{carousel}`, `{station}`, `{head}`, `{event_time}`, `{gap_seconds}`, `{timer_seconds}`, `{breach_count}`, `{shift}`, `{link}`.

### 9.5 Non-functional heads and units

- When a carousel's gd_heads or pt_heads is empty, its head timer check and its non-functional check are off. When the values are marked "needs admin check" (§5.4), the checks run and the mark is shown.
- A **GD/PT head** numbered 1 to `gd_heads` / `pt_heads`, or a **vision unit** numbered 1 to `vision_units`, with **no event in the check window**, is non-functional.
- The check window length and the daily mail time are settings, both not set. The report does not run until both are set.
- The mail goes to the OEM contacts of the plant's region and to the plant and zone recipients (`nonfunctional_report`). One mail per plant; none when all units work.
- `carousel_had_production` tells the reader whether the carousel produced at all in the window. It does not change the rule.
- The owner will supply the vision station code from the OEM. Until then vision units are excluded from the report and shown as "source not configured" [pending OEM].
- A plant that is `down` or `never_synced` is listed as "no data", not as having broken heads.

---

## 10. Ticketing

Layout follows the Novex ticketing screenshots, adapted to LPG.

### 10.1 Fields

| Field | Rule |
|---|---|
| Plant | `sap_id`; limited to the user's scope |
| Zone | derived from the plant, read-only |
| Carousel, station / equipment, head | optional. Station / equipment is chosen from an admin-managed list (`equipment_types`, ships empty). Tickets without it are left out of repeat-failure checks (§11.6). |
| Category, sub-category | category is mandatory; admin-managed list |
| Summary, description | mandatory; the description is rich text, sanitised on the server |
| Severity | Critical, High, Medium, Low |
| Attachments | images, PDF, Excel, CSV; at most 5 MB each |
| Parent ticket | optional; no loops |
| End date | optional |
| Linked breach alerts | optional; breaches of the same plant only |
| Comments, history | shown in the Activity area |

The Novex fields Business Unit, Alert Section, Assignee and "Close Ticket when alert closes" are not used: ProDash has one business unit and OEMs have no login.

### 10.2 States

```mermaid
stateDiagram-v2
  [*] --> Open: raised by a plant user
  Open --> Assigned: officer records the OEM acknowledgement
  Assigned --> Resolved: officer uploads the service or resolution report
  Resolved --> Closed: Plant Incharge accepts
  Resolved --> Open: Plant Incharge reopens
  Closed --> [*]
```

| Change | Needs | Permission |
|---|---|---|
| Raise | mandatory fields | `ticket.create` |
| Open → Assigned | acknowledgement reference or file, and the OEM contact | `ticket.progress` |
| Assigned → Resolved | at least one attachment of kind `resolution_report` | `ticket.progress` |
| Resolved → Closed | — | `ticket.close` |
| Resolved → Open (reopen) | a note | `ticket.close` |

"Officer" = Plant Incharge, Maintenance Officer or Planning Officer of the plant. Any other change is refused with 409 `INVALID_TICKET_STATE`. Every change writes `ticket_status_history` and `audit_log`. Two people saving the same ticket: the second gets 409 `STALE_VERSION`.

### 10.3 Kanban dashboard

| Column | Holds |
|---|---|
| Open | state open, not escalated |
| Assigned | state assigned, not escalated |
| Escalated, with L1 and L2 filters | state open or assigned, escalation level 1 or 2 |
| Resolved | state resolved |
| Closed | state closed |

Each ticket appears in exactly one column. The page shows counts per column, total tickets, severity split in %, search, filters (zone, plant, carousel, category, severity, state, date) and CSV/XLSX export of the filtered list. "Overdue" is shown when the end date has passed and the ticket is not closed.

### 10.4 Escalation

- The matrix gives minutes per severity and level. Level 1 = Zone, Level 2 = HQO. All values are **not set** at start; a missing value means no escalation for that pair.
- The clock runs from the time the ticket was raised, while the state is open or assigned. A reopened ticket goes to Open and its clock restarts.
- A step raises `escalation_level`, writes history and queues one mail. A reopen sets the level back to 0.

### 10.5 Mails

| Event | To | Template |
|---|---|---|
| Raised, assigned, resolved, closed, reopened | OEM contacts of the plant's region; plant recipients | `ticket_event` |
| Escalation L1 | zone recipients (`escalation_l1`) | `ticket_escalation` |
| Escalation L2 | HQO recipients (`escalation_l2`) | `ticket_escalation` |

### 10.6 Attachments

Files are stored on a server volume under a random name; the database keeps path, size, type and SHA-256. The server checks size, extension **and** file content. Files are served only through the API after a scope check, as a download, never from a public folder.

---

## 11. Spares

### 11.1 Rules

| Topic | Rule |
|---|---|
| Part master | One row per part number. Managed by Super Admin and Admin. |
| Stock | One quantity per plant and part. It changes only through a transaction. |
| Receipt | Adds stock. May be linked to an agreement item of a rate contract (§11.2). |
| Issue | Takes stock and must be linked to a ticket of the same plant. |
| No negative stock | Refused with 409 `INSUFFICIENT_STOCK`; also enforced by a CHECK. |
| Correction | Transactions are never edited. A reversing entry restores the quantity. |
| Consistency | Stock row and transaction are written together under a row lock. A daily check compares stock with the sum of transactions. |
| Visibility | All logged-in users see the stock of **every** plant, for emergency sourcing, and all rates, financial limits and consumption. The analytics of §11.4–§11.9 are visible to all logged-in users for all plants as well. These are the only exceptions to plant scope. |
| Entry | Plant Incharge and Maintenance Officer for the own plant; Admin and Super Admin for all. |
| History | Full transaction list with filter and export; every entry is in `audit_log`. |

Opening stock is entered as receipts, by hand or by bulk upload.

### 11.2 Rate contracts and financial limit

| Topic | Rule |
|---|---|
| Contract | Agreement number, vendor, validity, financial limit in INR, active or not |
| Agreement item | Belongs to one contract; has state code, description, unit rate, unit of measure and the linked part |
| Who edits | Contracts, rates and limits: Super Admin and Admin only. All logged-in users can see them. |
| Linking a receipt | The receipt names the agreement number and item. The item must be linked to the received part and must have a rate. Issues can never carry an agreement item. |
| Consumption | `Σ (receipt quantity × unit rate)` of the receipts linked to an agreement item |
| Rate used | The rate at the time of the receipt is copied to the transaction. A later rate change does not alter past consumption. |
| Reversal | The reversing entry of a linked receipt reduces consumption by exactly the amount of that receipt |
| Contract not valid | A receipt is refused with 409 `CONTRACT_NOT_ACTIVE` when the contract is inactive, or its date is outside valid_from–valid_to |
| Limit | A receipt that would take consumption above the financial limit is refused with 409 `FINANCIAL_LIMIT_EXCEEDED`. Reaching the limit exactly is allowed. |
| Two receipts at once | The contract row is locked while a linked receipt is checked and saved, so the limit cannot be passed |
| Unlinked receipts | Opening stock and other receipts without an agreement item do not count as consumption |

**Contract view:** financial limit, consumed, balance and % consumed per contract, with a split per plant and per state. The plant is the receiving plant; the state is the `state_code` of the agreement item.

**Warnings:** `spares.contract_warning_percents` holds the percentages; it is **not set** at start, so no warning is sent. When consumption reaches one of them, the warning is shown on the dashboard and one mail goes to the recipients of the event `contract_limit`, with template `contract_limit_warning` (§11.7).

ProDash does not create, import or show purchase orders for spares.

### 11.3 Attached files

| File | Used for | Finding |
|---|---|---|
| `Makeen_Spares_Masters.xlsx` | `parts` (Part No, Item Description, Usage) | 465 parts lines and 9 note lines without a part number. 13 part numbers appear more than once; they become one part. `Usage` has spelling and case variants (for example "Vision" / "VISION"); the importer trims them and an admin merges the rest. |
| `Release_Order_Upload_Makeen_Template.XLS` | `part_agreement_items`: item, state code, description, `Contract_Rate`, `PO_Unit` | 9,765 agreement items of one agreement: 463 to 467 items for each of 21 state codes. Every item has a rate and a unit. It has no part number, only a shortened description. |

Agreement items are matched to parts by description. What does not match exactly stays unlinked until an admin links it; nothing is guessed.

Rates and financial limits come only from files the owner uploads or from an admin's entry. They are never inferred. The template has no financial limit, so an admin must create the contract with its limit and validity before the items are imported.

### 11.4 Spares analytics: common rules

The purpose is follow-up with the OEMs. All analytics read central data only.

| Term | Rule |
|---|---|
| Issue | a stock transaction of type `issue` that is not a reversing entry and has not been reversed. The reversal of a receipt is also stored as `issue`; it is **not** consumption. |
| Issue date | `txn_date` |
| Issue value | `quantity × unit_rate` of the latest linked receipt of the same part at the same plant, dated on or before the issue date [CONFIRM-23]. No such receipt = "not available"; the screen shows how many issues have no value. |
| Equipment item | plant + carousel + station / equipment + head, from the ticket. Without a head it is the equipment as a whole. |
| Failure of an equipment item | one ticket for it; the failure date is the day it was raised. A reopened ticket is still one failure. |
| Failure of a part | one ticket for an equipment item with at least one issue of that part |
| OEM | the OEM contact of the ticket. Tickets without one, and their issues, are shown under "OEM not recorded". |
| Month | calendar month, IST |

**Filters on every view:** date range, zone, plant, part, OEM.

**Visibility:** all logged-in users, all plants. The views show counts, dates, quantities, values and ticket numbers. Opening a ticket still needs `ticket.view` and the plant in scope.

### 11.5 Usage pattern and high usage

**Usage pattern:** issue quantity and value per part, plant, zone, OEM and month, as a table and as a trend over time.

**High usage:** per part and plant, and per calendar month. The list is ranked, highest first.

| Check | Marked as high when | Settings |
|---|---|---|
| Quantity | issue quantity of the month > threshold | `spares.high_usage_quantity` |
| Value | issue value of the month > threshold | `spares.high_usage_value` |
| Deviation | `(month − moving average) ÷ moving average × 100` > percentage | `spares.high_usage_deviation_percent`, `spares.moving_average_months` |

- The moving average is the mean of the previous full months of the same part and plant. Months without an issue count as 0.
- With fewer months of data than the setting asks for, or with an average of 0, the deviation shows "no history" and gives no warning.
- Totals per plant (all parts, by value) and per part (all plants) are ranked in the same view, without a threshold.
- The thresholds are one value for all parts [CONFIRM-24].
- All settings are **not set** at start. A check without its settings is off; the ranking still works.

### 11.6 Frequently failed equipment

- **Counts:** tickets, issues, quantity and value per equipment, station and head.
- **Repeat failure:** the same equipment item, or the same part on the same equipment item, has at least `spares.repeat_failure_count` failures within `spares.repeat_failure_days` days. Both settings are **not set** at start.
- **Top list:** the `spares.top_n_rows` items with the most failures in the selected period. It works without the two settings.
- Tickets without station / equipment are counted under "equipment not given" and are never a repeat failure.

### 11.7 Financial limit and warnings

**Contract forecast**, in addition to the contract view of §11.2:

| Figure | Rule |
|---|---|
| Consumed, balance, % consumed | §11.2, per contract |
| Per plant and per state | consumed amount and its share of the contract limit. There is no separate limit per plant or state. |
| Burn rate | consumption of the last `spares.burn_rate_days` days ÷ that number of days. When the setting is not set, or the contract is younger: consumption since `valid_from` ÷ days since `valid_from`. |
| Projected exhaustion date | today + balance ÷ burn rate. Burn rate 0 = no date. A date after `valid_to` is shown as "not before the contract ends". |

Receipts that would exceed the limit are blocked (§11.2).

**Warning levels.** Admins set a list of percentages for each topic. The first is level 1, the second level 2; more are possible. All lists are **not set** at start, so nothing is raised.

| Topic | Percentage of | Setting | Mail to event |
|---|---|---|---|
| Contract consumption | the financial limit | `spares.contract_warning_percents` | `contract_limit` |
| High usage, quantity and value | the threshold of §11.5 | `spares.high_usage_warning_percents` | `high_usage` |
| Repeat failure | `spares.repeat_failure_count`, rounded up to a whole failure | `spares.repeat_failure_warning_percents` | `repeat_failure` |

- Reaching a high-usage threshold itself, the deviation percentage, or the repeat-failure count always raises a warning at 100 %, once the thresholds are set.
- A warning is written to `spares_warnings`, shown on the dashboard and mailed to the recipients of its event (`alert_recipients`). Without recipients it is shown only.
- Each warning is raised once per item and level: per financial limit for a contract, per month for high usage. For a repeat failure it can be raised again only when `spares.repeat_failure_mail_period_days` days have passed since the last one; while that setting is empty, no repeat-failure warning is raised.
- Super Admin and Admin manage thresholds and recipients.

### 11.8 OEM repeat-failure mail

| Topic | Rule |
|---|---|
| Trigger | the same part, equipment or head reaches `spares.repeat_failure_count` failures within `spares.repeat_failure_days` days |
| To | all active OEM contacts of the plant's region (`oem_contacts`, the list also used for ticket mails, §10.5) and the plant recipients of the event `repeat_failure` |
| Template | `oem_repeat_failure`, editable by admins. Placeholders: `{plant_name}`, `{sap_id}`, `{region}`, `{carousel}`, `{equipment}`, `{head}`, `{part_no}`, `{part_description}`, `{failure_count}`, `{window_days}`, `{failure_dates}`, `{ticket_numbers}`, `{quantities}` |
| De-duplication | one mail per item in `spares.repeat_failure_mail_period_days` days |
| Off by default | no mail until count, days and mail period are **all** set. `mail.sending_enabled` also applies. |
| No OEM contact in the region | the warning is shown on the dashboard with "no OEM contact"; plant recipients still get the mail |

When an equipment item and a part on it reach the count together, one mail names both.

### 11.9 OEM follow-up report

For a selected period, per OEM and region: failures, parts consumed (quantity), value, open tickets at the end of the period, and repeat failures. Each figure opens the list behind it.

- "Open tickets" = tickets not closed at the end of the period.
- Repeat failures use the two settings of §11.6; while they are not set, the column shows "not configured".
- Export to Excel (XLSX) and PDF, with the filters and the time of creation on the first page.

---

## 12. Notifications

One module sends all mail. Other modules call `notifications.service.queue_mail(...)`.

| Topic | Rule |
|---|---|
| Outbox | The mail row is written in the same transaction as the business change. Nothing is sent from an API request. |
| Sending | The worker picks rows with `FOR UPDATE SKIP LOCKED`, sends over SMTP and stores the result. |
| Retry | Waiting time doubles after each failure; limits in §22. After the last attempt the status is `failed`; an admin can send it again. |
| De-duplication | `dedup_key` is unique, for example `breach/2935/1/GD/3/2026-12-30/S1`, `ticket/1042/assigned/<history id>` , `contract/<agreement_no>/<limit>/<percent>` or `rule/<rule_id>/<item>/<period start>`. |
| Settings | SMTP values only from the environment: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. |
| Templates | Editable by admins, with preview. Unknown placeholders are refused when saving. Values are HTML-escaped. |
| Switch | `mail.sending_enabled`. Default **off** in test. When off, mails are stored as `suppressed` and are not sent later. |
| Audit | Outbox rows show recipients, time, attempts and last error. |

Templates: `timer_breach`, `nonfunctional_report`, `ticket_event`, `ticket_escalation`, `contract_limit_warning`, `spares_warning` (high usage and repeat failure), `oem_repeat_failure`, `alert_rule`. The first text of each is written during its phase and approved by the owner.

### 12.1 User-configurable alert rules

This is a framework only. **It ships with no rules.** Which alerts are needed is decided later by the owner; nobody adds a rule or a value on their own.

| Part of a rule | Meaning |
|---|---|
| Metric | one entry of `alert_metrics` |
| Scope | one plant, one zone or all |
| Condition and threshold | greater, greater or equal, less, less or equal, equal; the threshold has no default |
| Period | number and unit: hour, day, week or month. The last completed period is checked. |
| Recipients | mail addresses |
| Channel | dashboard, mail or both |
| Active | off until an admin switches it on |
| Owner | the person responsible for the rule |

**Metrics that a rule may use.** Only figures already defined in this file:

| Metric code | Defined in | Checked per |
|---|---|---|
| `production_count`, `productivity` | §8.3 | plant |
| `cs_rejection_percent`, `gd_rejection_percent`, `pt_rejection_percent` | §8.3 | plant |
| `lpg_breakdown` | §8.8 | plant |
| `timer_breach_count` | §9 | plant |
| `open_ticket_count` | §10 | plant |
| `spares_issue_quantity`, `spares_issue_value` | §11.4 | plant |
| `repeat_failure_count` | §11.6 | plant |
| `contract_consumption_percent` | §11.7 | contract |

A new metric needs a definition in this file and code in the owning module. A formula cannot be typed in by a user.

**Evaluation**

- The sync worker checks active rules every `alerts.evaluation_interval_minutes`, on central data only, by calling the service function of the module that owns the metric.
- A rule for a zone or for all is checked for each plant in it, one by one. A contract metric allows only the scope "all".
- When the condition is met, one `alert_rule_events` row is written per rule, plant or contract, and period. Its unique key stops repeats. Mail uses template `alert_rule`.
- No value (not configured, no data) = no alert. A plant whose data does not yet cover the whole period is checked later, when the data has arrived.
- A changed rule applies to periods checked after the change. Old events keep their own threshold.

**Management:** Super Admin and Admin (`alert_rule.manage`). A rule with events is switched off, not deleted. Changes are audited. Users see dashboard alerts of plants in their scope; contract alerts are visible to all.

---

## 13. Authentication and RBAC

### 13.1 Two modes, one token and permission system

| Topic | `AUTH_MODE=local` | `AUTH_MODE=ldap` |
|---|---|---|
| Use | test and development only | target and production |
| Password check | Argon2id hash in `users` | HPCL LDAP API |
| Who creates users | Super Admin, Admin; Plant Incharge for the own plant; CLI | created at first login, or in advance by the same people |
| Default for a new user | role and scope given at creation | role Viewer, no scope: sees no plant until one is assigned |
| `APP_ENV=production` | **the app and the worker refuse to start** | allowed |
| JWT, refresh, roles, scopes, menus, audit | identical | identical |

`APP_ENV` is `development`, `test` or `production`. A missing or unknown `APP_ENV` or `AUTH_MODE` also stops the start.

### 13.2 Login

**Both modes**

1. Normalise the ADS ID to lower case.
2. Check the failed-login counters in Redis, per user ID and per client IP. Over the limit → 429 `TOO_MANY_ATTEMPTS`. If Redis is down, count `login_attempts` instead.
3. Check the password (below).
4. On failure: count it, write `login_attempts`, return **401 `INVALID_CREDENTIALS`** with one generic text. The reason goes only to the log.
5. On success: clear the user counter, issue tokens.

**local**

- Hash with `argon2-cffi`, Argon2id; memory, time and parallelism come from `prodash.toml`. Re-hash at login when the parameters changed.
- For an unknown user, verify a dummy hash so that the answer takes the same time.
- Hashing runs in a worker thread, so other requests are not blocked.
- Deleted or disabled users are refused.

**ldap** (as in the Authentication API document)

1. Get an OAuth2 token from `LDAP_TOKEN_URL` with grant type client credentials, `LDAP_CLIENT_ID` and `LDAP_CLIENT_SECRET`. Cache it in Redis until shortly before it expires.
2. `POST LDAP_AUTH_URL`, JSON body `{"user_id": "...", "password": "..."}`. Do **not** send `filter_by_field`; it is only for the STARTUP project.
3. `success` is the **string** `"true"` or `"false"`. Only the exact text `"true"` is a success. Never test it as a boolean: `"false"` is a non-empty string.
4. A 401 from the API with a cached token: get a new token once and repeat once.
5. Each documented failure (wrong password, missing parameter, user not found) gives the same generic 401.
6. API unreachable, timeout or unreadable answer → 503 `AUTH_SERVICE_UNAVAILABLE`. It does not count as a failed login.
7. The user must also be active in ProDash. The password is never stored or logged, and TLS certificates are always verified.

### 13.3 Tokens

| Item | Rule |
|---|---|
| Access token | JWT, HS256, key `JWT_SECRET_KEY`; claims `sub`, `sid`, `type`, `iat`, `exp`, `jti`; short life (§22) |
| Refresh token | random value in an `HttpOnly`, `Secure`, `SameSite=Strict` cookie; only its SHA-256 is stored |
| Rotation | each use issues a new one and revokes the old; using a revoked one again revokes the whole session |
| Session | at most **1 day** from login, never extended; then log in again |
| Revocation | logout, disable, delete or password change revokes all sessions of the user |
| Roles and scopes | not in the token; read from the database through a short Redis cache that is cleared on every change. A changed role works at once. |

The access token is kept in browser memory only.

### 13.4 Roles

| Role | Scope | Permissions |
|---|---|---|
| Super Admin | All plants | Everything, including assigning Super Admin |
| Admin | All plants | Everything except assigning or removing Super Admin, and setting a plant's schema variant |
| HQO | All plants | View analytics; read-only access to tickets |
| Zonal Operation | Own zone | View analytics of own-zone plants only; read-only access to their tickets |
| Plant Incharge | Own plant | View own plant; add/delete users of own plant; assign Maintenance Officer, Planning Officer and Viewer within own plant only; close tickets |
| Maintenance Officer | Own plant | View own plant; edit gd_heads, pt_heads and Vision_units of own plant only |
| Planning Officer | Own plant | View own plant analytics only |
| Viewer (default) | Assigned scope only | View only |

In addition: all plant roles (Plant Incharge, Maintenance Officer, Planning Officer) raise tickets; Plant Incharge and Maintenance Officer enter spare receipts and issues for the own plant.

A user may hold several roles. Permissions add up; scope is the union of the assigned plants and zones.

### 13.5 Permissions per role

SA Super Admin · AD Admin · HQ HQO · ZO Zonal Operation · PI Plant Incharge · MO Maintenance Officer · PO Planning Officer · VW Viewer.
Every "yes" applies only inside the role's scope.

| Permission | Allows | SA | AD | HQ | ZO | PI | MO | PO | VW |
|---|---|---|---|---|---|---|---|---|---|
| `analytics.view` | dashboards, scales, reports, export, connection status, breaches, non-functional units | yes | yes | yes | yes | yes | yes | yes | yes |
| `ticket.view` | see tickets; for HQO and Zonal Operation read-only within their scope | yes | yes | yes | yes | yes | yes | yes | yes |
| `ticket.create` | raise, comment, attach, edit an open ticket | yes | yes | — | — | yes | yes | yes | — |
| `ticket.progress` | record acknowledgement, resolve | yes | yes | — | — | yes | yes | yes | — |
| `ticket.close` | close, reopen | yes | yes | — | — | yes | — | — | — |
| `spares.view` | part master, stock, rates, financial limits, consumption and spares analytics of **all** plants | yes | yes | yes | yes | yes | yes | yes | yes |
| `spares.transact` | receipt, issue, reversal | yes | yes | — | — | yes | yes | — | — |
| `spares.manage` | part master, rate contracts, financial limits, agreement items and rates | yes | yes | — | — | — | — | — | — |
| `carousel.view` | see carousel configuration | yes | yes | — | — | yes | yes | — | — |
| `carousel.units.edit` | gd_heads, pt_heads, vision_units | yes | yes | — | — | — | yes | — | — |
| `carousel.manage` | all carousel configuration | yes | yes | — | — | — | — | — | — |
| `plant.manage` | plants, regions, zones, connections | yes | yes | — | — | — | — | — | — |
| `plant.schema_variant.manage` | set or change a plant's schema variant; edit variant display names | yes | — | — | — | — | — | — | — |
| `code_table.view` | see code tables | yes | yes | — | — | — | — | — | — |
| `code_table.manage` | new version, activate | yes | yes | — | — | — | — | — | — |
| `user.manage_plant` | users of the own plant, three officer roles | yes | yes | — | — | yes | — | — | — |
| `user.manage_all` | all users, roles and scopes | yes | yes | — | — | — | — | — | — |
| `role.assign_super_admin` | assign or remove Super Admin | yes | — | — | — | — | — | — | — |
| `role.manage` | role permissions and role menus | yes | yes | — | — | — | — | — | — |
| `settings.manage` | settings, timers, retention, who may edit a setting | yes | yes | — | — | — | — | — | — |
| `sync.manage` | probe now, rewind, resolve sync errors | yes | yes | — | — | — | — | — | — |
| `contact.manage` | OEM contacts, recipients, escalation matrix, ticket categories, equipment types | yes | yes | — | — | — | — | — | — |
| `alert_rule.manage` | create, edit and switch alert rules | yes | yes | — | — | — | — | — | — |
| `template.manage` | mail templates, outbox, resend | yes | yes | — | — | — | — | — | — |
| `import.run` | bulk upload, with the edit permission of the entity | yes | yes | — | — | — | — | — | — |
| `audit.view` | audit log | yes | yes | — | — | — | — | — | — |

### 13.6 Rules that protect the matrix

| # | Rule |
|---|---|
| 1 | Only Super Admin may assign or remove the role Super Admin, or edit, disable, delete or reset the password of a Super Admin, or change that role's permissions. |
| 2 | The last active Super Admin cannot be removed, disabled or deleted. |
| 3 | No one can change their own roles or scopes. |
| 4 | A Plant Incharge can manage a user only when **every** role of that user is Maintenance Officer, Planning Officer or Viewer **and** every scope is a plant of the Plant Incharge. |
| 5 | A new user created by a Plant Incharge gets that plant as scope automatically. An existing user without any scope can be added by exact ADS ID; there is no browsing of other users. |
| 6 | Zonal Operation has zone scopes. Plant Incharge, Maintenance Officer and Planning Officer have plant scopes. Viewer may have either. |
| 7 | A plant outside the scope answers 404 `PLANT_NOT_FOUND`, the same as a plant that does not exist. |
| 8 | List and multi-plant endpoints always filter by scope in SQL. |
| 9 | The API checks permission and scope on every call. Hidden menu items are not a protection. |
| 10 | Every change of user, role or scope is written to `audit_log` with old and new value. |
| 11 | `plant.schema_variant.manage` belongs to Super Admin only. It cannot be given to another role, not even through `role.manage`. The menu item "Admin: Schema Variants" follows the same rule. |

### 13.7 Menus per role

Menus come from `role_menus`. The table shows the seed; administrators can change it.

| Menu item | SA | AD | HQ | ZO | PI | MO | PO | VW |
|---|---|---|---|---|---|---|---|---|
| LPG Operations | yes | yes | yes | yes | yes | yes | yes | yes |
| Production Dashboard | yes | yes | yes | yes | yes | yes | yes | yes |
| Hourly Production | yes | yes | yes | yes | yes | yes | yes | yes |
| Scale Efficiency | yes | yes | yes | yes | yes | yes | yes | yes |
| Filling Statistics | yes | yes | yes | yes | yes | yes | yes | yes |
| Performance Report | yes | yes | yes | yes | yes | yes | yes | yes |
| Consolidated Report | yes | yes | yes | yes | yes | yes | yes | yes |
| Connection Status | yes | yes | yes | yes | yes | yes | yes | yes |
| Head Timer Breaches | yes | yes | yes | yes | yes | yes | yes | yes |
| Non-functional Units | yes | yes | yes | yes | yes | yes | yes | yes |
| Ticketing Dashboard | yes | yes | yes | yes | yes | yes | yes | yes |
| Create Ticket | yes | yes | — | — | yes | yes | yes | — |
| Spares: Stock and Parts | yes | yes | yes | yes | yes | yes | yes | yes |
| Spares: Rate Contracts | yes | yes | yes | yes | yes | yes | yes | yes |
| Spares: Analytics | yes | yes | yes | yes | yes | yes | yes | yes |
| Spares: OEM Follow-up Report | yes | yes | yes | yes | yes | yes | yes | yes |
| Spares: Receipt / Issue | yes | yes | — | — | yes | yes | — | — |
| My Plant: Carousel Units | yes | yes | — | — | — | yes | — | — |
| My Plant: Users | yes | yes | — | — | yes | — | — | — |
| Admin (all pages except the next one) | yes | yes | — | — | — | — | — | — |
| Admin: Schema Variants | yes | — | — | — | — | — | — | — |

### 13.8 First users

- `create-super-admin` creates the first Super Admin. The password comes from a hidden prompt or stdin, never from the command line.
- `seed-test-users` creates one test user per role. It works only with `AUTH_MODE=local`, asks for the password the same way, and refuses to run in production.

### 13.9 Switch-over from local to LDAP

1. Get the LDAP client ID, client secret and URLs from HPCL IS and set the `LDAP_*` variables.
2. In a test environment set `AUTH_MODE=ldap` and test login, wrong password, unknown user and an unreachable API.
3. Export the local users. Match each `ads_id` with the person's real ADS ID; correct it, or delete the test user.
4. Make sure that at least one active Super Admin has a real ADS ID.
5. Run `disable-local-passwords`: it sets `auth_source = 'ldap'`, empties `password_hash` and revokes all sessions. Roles and scopes stay.
6. Set `APP_ENV=production` and `AUTH_MODE=ldap`, then restart the API and the worker.
7. Check: a real user logs in; a former local password fails; a start with `AUTH_MODE=local` is refused.
8. To go back in test only: set `AUTH_MODE=local` and give new passwords. Old hashes no longer exist.

---

## 14. API catalogue

### 14.1 Conventions

| Topic | Rule |
|---|---|
| Main API | `/api/v1`, JSON, snake_case, typed with Pydantic, documented in OpenAPI |
| Transitional API | `/prodash`, §14.6 |
| Login | every route except `/auth/login`, `/auth/refresh`, `/meta/client-config` and `/health/*` needs an access token |
| Units | in the parameter name: `from_ts`, `to_ts` = epoch seconds; `from_date`, `to_date` = ISO date |
| Date filter | mandatory on every event, analytics and history list; maximum range in §22; a longer range → 422 `DATE_RANGE_TOO_LARGE` |
| Pagination | every list: `page`, `page_size`; answer `{items, page, page_size, total}`; maximum page size in §22 |
| Sorting | `sort=field` or `sort=-field`, from a fixed list per endpoint |
| Analytics answers | also carry `data_as_of`, `freshness` (§6.10) and `pending_oem`, the list of codes pending from the OEM that affect the figures (§4.7; empty when none) |
| Cache | §14.3 |
| Write requests | audited; edits of tickets and configuration use a version number |

### 14.2 Error envelope

```json
{ "status": "failure",
  "error": { "code": "PLANT_NOT_FOUND", "message": "Plant not found", "details": {} },
  "request_id": "…" }
```

| HTTP | Codes |
|---|---|
| 401 | `INVALID_CREDENTIALS`, `UNAUTHENTICATED`, `SESSION_EXPIRED` |
| 403 | `FORBIDDEN` |
| 404 | `PLANT_NOT_FOUND`, `NOT_FOUND` |
| 409 | `INVALID_TICKET_STATE`, `STALE_VERSION`, `INSUFFICIENT_STOCK`, `FINANCIAL_LIMIT_EXCEEDED`, `CONTRACT_NOT_ACTIVE`, `PLANT_ACTIVE`, `PROBE_REQUIRED`, `CONFLICT` |
| 413 / 415 | `FILE_TOO_LARGE` / `FILE_TYPE_NOT_ALLOWED` |
| 422 | `VALIDATION_ERROR`, `DATE_RANGE_TOO_LARGE` |
| 429 | `TOO_MANY_ATTEMPTS` |
| 500 | `INTERNAL_ERROR` (generic text) |
| 503 | `PLANT_NEVER_SYNCED`, `SERVICE_BUSY`, `AUTH_SERVICE_UNAVAILABLE` |

- A plant that is down but has central data still answers 200 with its freshness. Only a plant without any sync answers 503 `PLANT_NEVER_SYNCED` (D-19).
- Stack traces, SQL, hosts and user names never leave the server.

### 14.3 Cache and single-flight

1. Key = endpoint + parameters + effective scope + time of the last summary refresh. Life = `cache.dashboard_ttl_seconds` (60).
2. On a miss, one request takes a short Redis lock and calculates; identical requests wait for its result.
3. If the wait is too long or Redis is down, the request calculates itself on the central database. It never goes to a plant.
4. Exports, tickets, spares and admin pages are not cached.

### 14.4 Analytics endpoints

All need `analytics.view` and the plant in scope. `{id}` = `sap_id`.

| Method and path | Parameters | Rule | Phase |
|---|---|---|---|
| GET `/plants` | zone, search | plants in scope with zone, carousels, freshness | P1 |
| GET `/plants/{id}` | | details without connection data | P1 |
| GET `/plants/connection-status` | zone, search | newest probe per plant: LIVE / down, latency, time | P1 |
| GET `/plants/{id}/kpis` | from_ts, to_ts, carousel | §8.3, all five tiles | P2 |
| GET `/plants/{id}/charts/hourly-production` | date, carousel | §8.4.1 | P2 |
| GET `/plants/{id}/charts/filling-accuracy` | from_ts, to_ts | §8.4.2 | P2 |
| GET `/plants/{id}/charts/cs-rejection` | from_ts, to_ts | §8.4.3 | P2 |
| GET `/plants/{id}/charts/leak-rejection` | from_ts, to_ts | §8.4.4 | P2 |
| GET `/plants/{id}/charts/leak-drilldown` | station = GD or PT, from_ts, to_ts | §8.4.5 | P2 |
| GET `/plants/{id}/charts/productivity-history` | from_ts, to_ts | §8.4.6 | P2 |
| GET `/plants/{id}/bottling-summary` | from_ts, to_ts | §8.9 | P2 |
| GET `/plants/{id}/scales/under-performing` | period or from_ts, to_ts; row_count | §8.5.2 | P3 |
| GET `/plants/{id}/scales/inaccurate` | period or from_ts, to_ts; row_count | §8.5.3 | P3 |
| GET `/plants/{id}/tables/scale-efficiency` | from_ts, to_ts, carousel | §8.5.4 | P3 |
| GET `/plants/{id}/tables/filling-statistics` | from_ts, to_ts, carousel, cyl_type | §8.5.5 | P3 |
| GET `/plants/{id}/tables/accuracy-trend` | from_ts, to_ts, carousel, cyl_type | §8.5.6 | P3 |
| GET `/plants/{id}/tables/periodic-production` | from_ts, to_ts, interval_min | §8.6 | P3 |
| GET `/plants/{id}/productivity-breakdown` | from_date, to_date, carousel | §8.7, §8.8 | P4 |
| GET `/plants/{id}/reports/performance` | from_date, to_date | §8.10 | P4 |
| GET `/plants/{id}/reports/time-range` | from_ts, to_ts | §8.10 | P4 |
| GET `/reports/consolidated` | from_date, to_date, zone, search | §8.10 | P4 |
| GET `/operations/summary` | from_date, to_date, zone, plant, carousel | §8.12 tiles | P4 |
| GET `/operations/charts` | metric, level = zone or plant, same filters | §8.12 | P4 |
| GET `/plants/{id}/events` | station, from_ts, to_ts, carousel, head, status; paged | single cylinder rows | P3 |
| GET `/head-timer/breaches` | zone, plant, carousel, station, head, dates; paged | §9 | P5 |
| GET `/head-timer/nonfunctional-units` | zone, plant, report_day; paged | §9.5 | P5 |

`period` accepts 0.5, 1, 2, 4, 8 hours or `day` (screen buttons 30m, 1h, 2h, 4h, 8h, 1d). Every table and report has `/export?format=csv` or `xlsx` with the same filters and scope. Print uses the browser.

### 14.5 Other endpoints

| Method and path | Permission | Phase |
|---|---|---|
| POST `/auth/login`, `/auth/refresh`, `/auth/logout` | — | P0 |
| GET `/auth/me` (user, permissions, scopes, menus) | logged in | P0 |
| POST `/auth/change-password` (local mode only) | logged in | P0 |
| GET `/meta/client-config` (auth mode label, front-end Sentry DSN, version) | — | P0 |
| GET `/health/live`, `/health/ready`; GET `/metrics` (internal network only) | — | P0 |
| GET, POST `/admin/users`; PATCH, DELETE `/admin/users/{user_id}` | `user.manage_all` or `user.manage_plant` | P0 |
| PUT `/admin/users/{user_id}/roles`, `/scopes` | same, with §13.6 | P0 |
| POST `/admin/users/{user_id}/reset-password` (local mode only) | same | P0 |
| GET `/admin/users/lookup?ads_id=` (exact match) | `user.manage_plant` | P0 |
| GET `/admin/roles`; PUT `/admin/roles/{role}/permissions`, `/menus` | `role.manage` | P0 |
| GET, PATCH `/admin/settings`; GET `/admin/settings/{key}/history` | `settings.manage` or a role in `editable_by_roles` | P0 |
| GET `/admin/audit-log` | `audit.view` | P0 |
| GET `/admin/imports/{entity}/template`; POST `/admin/imports/{entity}?mode=` | `import.run` + entity permission | P1 |
| GET, POST `/admin/plants`; PATCH `/admin/plants/{id}`; GET, POST `/admin/regions`, `/admin/zones` | `plant.manage`; a `schema_variant` in the body is refused with 403 | P1 |
| GET `/admin/schema-variants` | `plant.manage` | P1 |
| PATCH `/admin/schema-variants/{variant_code}` (display name only); PUT `/admin/plants/{id}/schema-variant` | `plant.schema_variant.manage` | P1 |
| POST `/admin/plants/{id}/activate`, `/deactivate` | `plant.manage` | P1 |
| POST `/admin/plants/{id}/probe` (queued for the worker) | `sync.manage` | P1 |
| GET `/admin/sync/status`, `/runs`, `/errors`, `/reconciliation`, `/transfer` | `sync.manage` | P1 |
| POST `/admin/sync/{id}/rewind` | `sync.manage` | P1 |
| GET `/plants/{id}/carousels` | `carousel.view` | P1 |
| POST `/admin/plants/{id}/carousels`; PUT `/admin/carousels/{carousel_id}/config` | `carousel.manage` | P1 |
| PATCH `/carousels/{carousel_id}/units` | `carousel.units.edit` | P1 |
| GET `/admin/code-tables`; POST `/admin/code-tables/{variant}/versions`, `/versions/{version_id}/activate` | `code_table.view` / `code_table.manage` | P1 |
| GET, PUT `/admin/timers/{station}` | `settings.manage` | P5 |
| GET, POST, PATCH `/admin/oem-contacts`, `/admin/recipients` | `contact.manage` | P5 |
| GET, PUT `/admin/mail-templates/{code}`; GET `/admin/mail-outbox`; POST `/admin/mail-outbox/{mail_id}/resend` | `template.manage` | P5 |
| GET `/tickets`, `/tickets/board`, `/tickets/{ticket_id}`, `/tickets/export` | `ticket.view` | P6 |
| POST `/tickets`; PATCH `/tickets/{ticket_id}`; POST `/tickets/{ticket_id}/comments`, `/attachments`, `/links` | `ticket.create` | P6 |
| POST `/tickets/{ticket_id}/assign`, `/resolve` | `ticket.progress` | P6 |
| POST `/tickets/{ticket_id}/close`, `/reopen` | `ticket.close` | P6 |
| GET `/tickets/{ticket_id}/attachments/{attachment_id}` | `ticket.view` | P6 |
| GET `/ticket-categories`, `/equipment-types` | `ticket.view` | P6 |
| GET, POST, PATCH `/admin/ticket-categories`, `/admin/equipment-types`; GET, PUT `/admin/escalation-matrix` | `contact.manage` | P6 |
| GET `/spares/parts`, `/spares/stock` (all plants), `/spares/stock/{part_id}` | `spares.view` | P7 |
| GET `/spares/transactions` (own scope) | `spares.view` | P7 |
| POST `/spares/receipts`, `/spares/issues`, `/spares/transactions/{transaction_id}/reverse` | `spares.transact` | P7 |
| GET `/spares/contracts`, `/spares/contracts/{agreement_no}` (limit, consumed, balance, %; split per plant and state), `/spares/contracts/{agreement_no}/items` | `spares.view` | P7 |
| GET `/spares/contracts/{agreement_no}/forecast` (burn rate, projected exhaustion date) | `spares.view` | P7 |
| GET `/spares/analytics/usage` (group = part, plant, zone, OEM or month), `/usage/trend`, `/high-usage`, `/failures`, `/repeat-failures` | `spares.view` | P7 |
| GET `/spares/warnings`; paged | `spares.view` | P7 |
| GET `/spares/reports/oem-follow-up`; `/export?format=xlsx` or `pdf` | `spares.view` | P7 |
| POST, PATCH `/admin/parts`, `/admin/rate-contracts`, `/admin/part-agreement-items` | `spares.manage` | P7 |
| GET `/admin/alert-metrics`; GET, POST `/admin/alert-rules`; PATCH `/admin/alert-rules/{rule_id}` | `alert_rule.manage` | P7 |
| GET `/alerts/events` (dashboard alerts in scope); paged | `analytics.view` | P7 |

The analytics routes under `/spares` take `from_date`, `to_date`, `zone`, `plant`, `part_id` and `oem`. They cover all plants (§11.4), and each table has a CSV and XLSX export. The PDF is created on the server.

### 14.6 Transitional router `/prodash`

**Transitional — to be removed later.** Same paths and success shapes as the former application, served by the same services as `/api/v1`. It holds no calculation. The switch `legacy.enabled` turns it off.

Differences from the past, all decided by the owner:

| Topic | Now |
|---|---|
| `{plant}` in a path or form | holds the `sap_id` |
| Login | a normal access token and scope |
| Data | central database only |
| Errors | standard error envelope (D-19); the former `exception_type` texts are gone |
| Empty result | success with `[]` (D-18) |
| Mail rows | `/performance-report` is dropped; the notifications module replaces it |
| Carousels | keys for every carousel: `"1"`, `"2"`, `"3"`, `carNData`, `totalN`, `cN_t1` … (D-10) |

| Path | Same service as | Success shape |
|---|---|---|
| GET `/getPlants`, `/getPlants2` | `/plants` | `{plants: [{value, text}]}`; the second adds `zone`, `carousals_count` |
| GET `/zone-maps` | `/plants` | `[{zone, plant}]` |
| GET `/getPlantName` | setting `legacy.plant_name` | `{name}` |
| GET `/getDeviceName` | client address name | `{client}`; null when unknown |
| GET `/getConnectivityStatus/{plant}` | `/plants/connection-status` | `{status, message, latency}` |
| GET `/getProductionStat/{plant}/{from}/{to}` | `/kpis` | `{name, value, subvalue, todayStat, yesterdayStat}` |
| GET `/getProductivityStat/…` | `/kpis` | same; `todayStat` keeps the former numbered keys `overall`, `0`, `1` |
| GET `/getCSRejectionStat/…`, `/getGDRejectionStat/…`, `/getPTRejectionStat/…` | `/kpis` | `{name, value, subvalue, todayStat}` |
| GET `/getHourlyProductionData/…` | hourly production | `{"1": [], "2": [], labels, total1, total2}` |
| GET `/getFillingAccuracyData/…` | filling accuracy | `{car1Data, car2Data}` |
| GET `/getCSRejectionData/…` | CS rejection | `{car1Data, car2Data, labels, total1, total2}` |
| GET `/getGDPTData/…` | leak rejection | `{labels, "1", "2", eld1, eld2, ort1, ort2}` |
| GET `/getGDDrillDownData/…`, `/getPTDrillDownData/…` | leak drill-down | `{category: {head: [per carousel]}}` |
| GET `/productivityMovingAverage/{plant}/{from}/{to}` | productivity history | `{"1", "2", labels, total1, total2}` |
| GET `/getUnderPerformingScales/{plant}/{rowCount}/{period}/{from}/{to}` | under-performing | `{rows, meta: {car1Eff, car2Eff}}` |
| GET `/getInaccurateScales/…` | inaccurate | `{rows, meta: {car1Acc, car2Acc}}` |
| POST `/getScaleEfficiencyDetailsTableData2` | scale efficiency | `{status, message, tabledata, tableparams}` |
| POST `/getFillingStatistics` | filling statistics | `{status, message, tabledata}` |
| POST `/getAccuracyTrend` | accuracy trend | `{status, data}` |
| POST `/getHourlyProductionTableData` | periodic production | `{status, message, tabledata}` |
| POST `/getPerformanceReport` | time-range report | `{status, message, data}` |
| POST `/getPerformanceReportV2`, `/getPerformanceReportV2Test2` | performance report | `{status, message, data}` |

`data` of the reports keeps the keys `carousals`, `bottlingData`, `bottlingData2`, `productionHoursData`, `productionHoursData2`, `checkScaleRejectionSummary`, `gdRejectionSummary`, `ptRejectionSummary`, `productivityData`, `productivityData2`.

---

## 15. Front-end screens

A standalone ProDash web app that looks like the Novex screenshots: white page, left sidebar with collapse, blue active menu item, KPI cards, ECharts, user initials and logout at the top right. Numbers in the screenshots are sample data; never use them as values or expected results. The Novex and HPCL logos need the owner's approval before use.

### 15.1 Common behaviour

- **Login page:** ADS ID and password. The same page for both modes; the server decides.
- **Menu:** rendered only from `/auth/me`. The front end has no fixed menu list.
- **Filters:** Zone, Plant, Carousel, limited to the user's scope. Date presets TDY, YDY, 1W, 15D, 1M, 3M and custom.
- **Refresh:** reads central data again. The header shows "Data as of …" and a stale or down mark.
- **No scope:** a user without a plant sees "No plant assigned. Contact your administrator."
- **States:** every panel has loading, empty, error and "not configured" states of its own.
- **Pending OEM:** a panel, report or export whose figures use a pending code shows "Codes pending from OEM" with the list (§4.7).
- **Alerts:** a bell in the header lists dashboard alerts (§12.1) and spares warnings (§11.7) that the user may see.
- **Carousels:** any number; never two fixed columns.
- **Auto-refresh:** not faster than the cache life, and paused in a hidden tab.

### 15.2 Screen map

| Screen | Content | Reference | APIs | Permission |
|---|---|---|---|---|
| LPG Operations | Tiles: total plants, available plant data, filled cylinders (lakhs), production MT, productivity, check-scale, valve-leak and O-ring rejection %. Charts: productivity by zone and head class, production MT by zone, cylinders by zone. Click a zone to see its plants. | Novex LPG Operations, Screenshot (594) | `/operations/*`, `/plants/connection-status` | `analytics.view` |
| Production Dashboard | KPI tiles; day's production; filling accuracy; bottling summary; productivity breakdown (first and last cylinder, late start, early stop, LPG breakdown as a ratio with 2 decimals, intervening gaps, normal / overtime / break table); CS rejection donut per carousel; ELD and OLD rejections and drill-down per head; under-performing and under/over-filling scales with 30m, 1h, 2h, 4h, 8h, 1d; productivity history | Novex Pro Dash, Screenshots (584)–(590); former dashboard, (566)–(571) | `/plants/{id}/kpis`, `/charts/*`, `/bottling-summary`, `/productivity-breakdown`, `/scales/*` | `analytics.view` |
| Hourly Production | from, to, interval; table and chart | Screenshots (572), (573) | `/tables/periodic-production` | `analytics.view` |
| Scale Efficiency | from, to, carousel or all | Screenshot (574) | `/tables/scale-efficiency` | `analytics.view` |
| Filling Statistics | from, to, carousel, cylinder type; accuracy trend | Screenshot (575) | `/tables/filling-statistics`, `/tables/accuracy-trend` | `analytics.view` |
| Performance Report | §8.10; print and export | Plant performance report images | `/reports/performance`, `/reports/time-range` | `analytics.view` |
| Consolidated Report | parameter rows × plant and carousel columns, fixed first columns, search, export | Novex Consolidated Report images | `/reports/consolidated` | `analytics.view` |
| Connection Status | number, plant, LIVE / down, latency (ms), last probe, last data | Connection status image | `/plants/connection-status` | `analytics.view` |
| Head Timer Breaches | list with filters; "Create ticket" from selected rows | — | `/head-timer/breaches` | `analytics.view`; button `ticket.create` |
| Non-functional Units | list per report day | — | `/head-timer/nonfunctional-units` | `analytics.view` |
| Ticketing Dashboard | Kanban, counts, severity split, search, filters, export | Novex Ticketing Dashboard photos | `/tickets/board`, `/tickets/export` | `ticket.view` |
| Create / Edit Ticket | §10.1 with rich text, attachments, linked breaches, comments and history | Novex Add New Ticket photos | `/tickets/*`, `/ticket-categories` | `ticket.create`; buttons `ticket.progress`, `ticket.close` |
| Spares: Stock and Parts | part search, stock per plant across all plants, transactions | — | `/spares/parts`, `/spares/stock`, `/spares/transactions` | `spares.view` |
| Spares: Rate Contracts | financial limit, consumed, balance, % consumed per contract, per plant and state; items with rates. Edit buttons for Super Admin and Admin only. | — | `/spares/contracts/*`, `/admin/rate-contracts`, `/admin/part-agreement-items` | `spares.view`; buttons `spares.manage` |
| Spares: Analytics | Tabs: usage pattern with trend; high usage, ranked; frequently failed equipment with top list and repeat failures; financial limit with burn rate and projected exhaustion date. Active warnings at the top. Filters: date, zone, plant, part, OEM. | — | `/spares/analytics/*`, `/spares/contracts/*`, `/spares/warnings` | `spares.view` |
| Spares: OEM Follow-up Report | §11.9, export to Excel and PDF | — | `/spares/reports/oem-follow-up` | `spares.view` |
| Spares: Receipt / Issue | entry forms with ticket (issue) or agreement item (receipt) | — | `/spares/receipts`, `/spares/issues`, `/spares/contracts/*` | `spares.transact` |
| My Plant: Carousel Units | gd_heads, pt_heads, vision_units | — | `/plants/{id}/carousels`, `/carousels/{id}/units` | `carousel.units.edit` |
| My Plant: Users | users of the own plant | — | `/admin/users`, `/admin/users/lookup` | `user.manage_plant` |
| Admin: Users | all users, including local test users; roles, scopes, reset, disable | — | `/admin/users/*` | `user.manage_all` |
| Admin: Roles and Menus | role permissions, role menus | — | `/admin/roles/*` | `role.manage` |
| Admin: Plant Master | plants, regions, zones, connection, probe, activation. The schema variant field can be edited by Super Admin only; others see its display name. | — | `/admin/plants`, `/admin/regions`, `/admin/zones`, `/admin/plants/{id}/schema-variant` | `plant.manage`; variant field `plant.schema_variant.manage` |
| Admin: Schema Variants | the three variants with editable display names; plants per variant and plants without one | — | `/admin/schema-variants`, `/admin/plants/{id}/schema-variant` | `plant.schema_variant.manage` |
| Admin: Carousel Config | heads, limits, shifts, breaks, validity, history | — | `/admin/carousels/*` | `carousel.manage` |
| Admin: Code Tables | view per variant, new version, preview, activate | — | `/admin/code-tables/*` | `code_table.view`, `code_table.manage` |
| Admin: Timers and Settings | GD and PT timers, sync, cache, retention, alerts, who may edit | — | `/admin/timers`, `/admin/settings` | `settings.manage` |
| Admin: Sync Monitor | freshness, runs, errors, reconciliation, transfer, rewind | — | `/admin/sync/*` | `sync.manage` |
| Admin: Escalation, OEM Contacts, Recipients, Categories, Equipment Types | lists with bulk upload | — | `/admin/escalation-matrix`, `/admin/oem-contacts`, `/admin/recipients`, `/admin/ticket-categories`, `/admin/equipment-types` | `contact.manage` |
| Admin: Alert Rules | list, create, edit, switch on and off; empty at start | — | `/admin/alert-rules`, `/admin/alert-metrics` | `alert_rule.manage` |
| Admin: Mail Templates and Outbox | edit, preview, resend | — | `/admin/mail-templates`, `/admin/mail-outbox` | `template.manage` |
| Admin: Bulk Upload | template, dry run, apply, history | — | `/admin/imports/*` | `import.run` |
| Admin: Audit Log | filter and export | — | `/admin/audit-log` | `audit.view` |

### 15.3 Front-end rules

- Server data stays in the component or a small fetch hook. Zustand holds only the user, menu and shared filters.
- API types are generated from OpenAPI.
- Colour is never the only sign of a state; texts and icons say it too.
- Rich text is cleaned on the server and again before display.

---

## 16. Observability

### 16.1 Prometheus metrics

Labels hold `sap_id` and stream, never user data.

| Metric | Type | Source |
|---|---|---|
| `prodash_http_requests_total`, `prodash_http_request_seconds` | counter, histogram | API |
| `prodash_cache_requests_total{result}`, `prodash_singleflight_waits_total` | counter | API |
| `prodash_logins_total{mode,result}` | counter | API |
| `prodash_db_pool_in_use{process}` | gauge | API, worker |
| `prodash_sync_cycle_seconds`, `prodash_sync_cycles_total{status}` | histogram, counter | worker |
| `prodash_plant_queries_total` | counter | worker |
| `prodash_sync_rows_total`, `prodash_sync_bytes_total` | counter | worker |
| `prodash_plant_up`, `prodash_plant_latency_ms`, `prodash_plant_clock_offset_ms` | gauge | worker |
| `prodash_data_age_seconds` | gauge | worker |
| `prodash_sync_failures_in_a_row` | gauge | worker |
| `prodash_reconcile_mismatch_total` | counter | worker |
| `prodash_summary_queue_length`, `prodash_summary_refresh_seconds` | gauge, histogram | worker |
| `prodash_timer_breaches_total{station}` | counter | worker |
| `prodash_mail_outbox{status}` | gauge | worker |
| `prodash_job_last_success_timestamp{job}` | gauge | worker |

With several Uvicorn workers the API uses the Prometheus multi-process mode, so that numbers are complete.

### 16.2 Grafana

| Dashboard | Panels |
|---|---|
| Plants | up/down, latency, data age per plant against the target, failures in a row |
| Sync and WAN | rows and bytes per plant per hour, cycle time, plant queries per minute, reconciliation |
| API | requests, error rate, p50 / p95 / p99, cache hit rate |
| **Core rule** | logged-in requests per minute against plant queries per minute; the second line must stay flat |
| Jobs and mail | last success per job, summary queue, outbox by status |
| Server | CPU, memory, disk, PostgreSQL connections, Redis memory |

Alert rules exist for: plant down, data older than the target, worker job not running, reconciliation mismatch, mails failing, disk filling. Their limits are set with the operations team.

### 16.3 Sentry and logs

- Sentry on both ends through `SENTRY_DSN`; off when empty. Request bodies, cookies, authorisation headers and passwords are removed before sending.
- JSON logs to stdout with `ts, level, logger, msg, request_id, user_id, sap_id, path, status, duration_ms`.
- `X-Request-ID` is accepted when it matches `^[A-Za-z0-9._-]{1,64}$`, otherwise created; it is returned in the response.
- Never logged: passwords, tokens, mail bodies, connection strings, plant hosts.
- WARNING for: guarded division, unknown carousel, slow query, Redis fallback.

---

## 17. Deployment

### 17.1 Services on one server

| Compose service | Content | Published |
|---|---|---|
| `api` | FastAPI with several Uvicorn workers; also serves the built React files | to the load balancer only |
| `sync` | sync worker, exactly one container | no |
| `postgres` | central database, own volume | no |
| `redis` | cache, locks, limits | no |
| `prometheus`, `grafana` | monitoring | operations network only |

HAProxy, load balancing and TLS on the public side belong to the Data Centre team.

`compose.test.yaml` adds a PostgreSQL plant fixture and a MySQL plant fixture for development and CI.

### 17.2 Configuration

**Environment variables** (names only; values are never in the repository):

`LDAP_CLIENT_ID`, `LDAP_CLIENT_SECRET`, `LDAP_TOKEN_URL`, `LDAP_AUTH_URL`, `FERNET_KEY`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SENTRY_DSN`, `REDIS_URL`, `CENTRAL_DATABASE_URL`, `JWT_SECRET_KEY`, `AUTH_MODE`, `APP_ENV`.

**`deploy/config/prodash.toml`**: non-secret technical values that are needed before the database is read: log level, pool sizes, worker count, trusted proxies, attachment and archive folders, Argon2 parameters.

**`app_settings`**: everything an administrator may change while the system runs (§22).

Start-up passwords of the PostgreSQL and Grafana images are Docker secrets.

**The app refuses to start when:** `AUTH_MODE=local` with `APP_ENV=production`; a needed variable is missing; `JWT_SECRET_KEY` is shorter than 32 bytes; `FERNET_KEY` is not valid; or the database is not at the expected migration.

### 17.3 Several API workers

- No state in process memory that must be shared: locks, limits, cache and single-flight are in Redis; sessions are in PostgreSQL.
- No background job in the API.
- Total connections of all API workers and the sync worker stay below the PostgreSQL limit.
- Migrations run once, as a separate step before the new containers start.

### 17.4 Health

| Endpoint | Checks |
|---|---|
| `/health/live` | the process answers |
| `/health/ready` | PostgreSQL answers and the migration is current. Redis down = ready, but "degraded". Plants are not part of it. |
| Worker heartbeat | `prodash_job_last_success_timestamp`, and a file check for the container |

### 17.5 Trusted proxies

`X-Forwarded-For` and `X-Forwarded-Proto` are used only when the direct sender is in the trusted-proxy list. This matters for login limits per IP. The Data Centre team gives the addresses.

### 17.6 Stop, start and data safety

- On SIGTERM the API finishes open requests. The worker starts no new cycle, lets running batches finish within the stop time, cancels the rest (rolled back), and closes all connections.
- A failure during start closes everything that was already opened.
- PostgreSQL, attachments, archive and Grafana use named volumes.
- All services share one server, so its loss means loss of service. Backup is described in §17.7.

### 17.7 Backup and restore

The **Data Centre team** takes the backups and does the restore tests (Owner). ProDash needs these items backed up:

| Item | Why |
|---|---|
| Central PostgreSQL database | all data, users, configuration and audit |
| Attachment volume | ticket files; the database holds only their paths |
| Archive volume | exported old partitions, which no longer exist in the database |
| `FERNET_KEY` and the other environment values, stored separately and safely | without `FERNET_KEY` the plant passwords in a restored database cannot be read |
| `prodash.toml`, Compose files, Grafana volume | configuration and dashboards |

Redis needs no backup; it holds only cache, locks and counters. The database and the attachment volume should be from the same time.

**A successful restore test is required before rollout** (§21, P8). It restores all items on another machine, starts ProDash, logs in, opens a ticket attachment and runs a plant probe. Frequency and storage time of backups are agreed with the Data Centre team.

---

## 18. CI/CD (GitHub Actions)

| Workflow | Runs on | Steps |
|---|---|---|
| `ci.yml` | every push and pull request | ruff, format check, mypy → unit tests → integration tests with PostgreSQL, Redis and both plant fixtures → migrations up, down one step, up → OpenAPI diff → front-end lint, type check, build → Playwright against Compose → secret scan → image build |
| `release.yml` | version tag | same checks → build and push images with version and commit → deploy to test → manual approval → migrate → deploy to production → check `/health/ready` |

- The secret scan also rejects IP addresses and the attached plant workbook.
- Merging needs green checks and one review.
- Going back means deploying the previous image; migrations stay compatible with one version back (§7.3).
- Secrets live in GitHub environments. Whether hosted runners may reach the server is decided with the Data Centre team; otherwise a self-hosted runner is used.

---

## 19. Testing

There is no comparison with the former application.

| Level | Covers |
|---|---|
| Unit (Pytest) | `rules.py` of every module, `php_round` (0.5, 1.5, 2.5, −0.5, 2.675 with 2 decimals), time rules, windows and overlap, scope and permission rules, templates |
| Integration (Pytest) | adapters on **seeded PostgreSQL and MySQL plant fixtures**, sync edge cases of §6.6, summaries, every API with scope checks, migrations |
| End-to-end (Playwright) | login, menu per role, one main flow per screen |
| Load | P8: 10,000 users; plant queries must not rise |

### 19.1 Rules

- Expected values are worked out **by hand from §8** and written next to the test data with the calculation. Never copy the program's output into a test. Screenshot numbers are not expected values.
- Each of the three variants has its own fixture with every code of §4.4, plus one unknown code.
- Fixtures also hold: one, two and three carousels; both cylinder types; no breaks; no shift; two shifts; a zero-length break; gaps below, at and above 60 s and 300 s; rows before the first shift; a day without activity; weights at every bucket edge; a head outside the configuration.
- Every fixed defect in §20 has a test named after its id.
- Every permission in §13.5 has an allowed and a refused test. Every plant endpoint has an out-of-scope test.
- A test checks that no plant driver or adapter can be imported in the API image.
- LDAP tests use a fake API that returns the documented answers, including the string `"false"`.
- A failing test is investigated, never skipped or weakened.

Coverage: at least 90 % for `rules.py` and `app/core`, 80 % overall (Carried over).

---

## 20. Defect register (all fixed)

| Defect | Old behaviour | New rule |
|---|---|---|
| D-01 Weight variation above 100 g, 19 kg | The limits mixed 14,200 g and 19,000 g | 19,000 g for both bounds (§8.4.2, §8.5.3) |
| D-02 Mean and deviation of filling accuracy | Used 14,200 g for both types | Nominal weight of the row's own type |
| D-03 GD/PT heads | Always heads 1 to 6 | 1 to `gd_heads` / `pt_heads` of the carousel configuration (§8.4.5) |
| D-04 Unknown GD/PT status | The last unknown count replaced earlier ones | Unknown counts are added to "others" |
| D-05 Division by zero | Request failed | Every division is guarded: result 0 and a WARNING log |
| D-06 Carousel without breaks or shifts | Report failed | Supported: empty break list; no shift = all overtime, "not configured" (§8.7.1) |
| D-07 Values inside SQL text | SQL injection possible | Bound parameters only |
| D-09 Moving-average labels | Could be shifted by 5:30 hours | Correct IST time |
| D-10 Third carousel | Only carousels 1 and 2 shown | All carousels of a plant (1, 2, 3 …) |
| D-11 Two carousel configurations | YAML file and tables could differ | One configuration, in the database |
| D-12 Static configuration file | Duplicate keys, last one won | No static YAML |
| D-13 Connection data for the probe | Came from a static file | Plant master only; the worker probes |
| D-14 Interruptions | Calculated in application memory from all rows | Calculated in SQL on central data |
| D-15 Sorting of scales | Differences below 0.01 were treated as equal | Standard stable sort on the exact value |
| D-17 Carousel keys in the productivity answer | Keys renumbered to 0, 1 | v1 uses real carousel numbers |
| D-18 No filling data | Answered "failure" | Success with `[]` |
| D-19 Report when a plant is down | HTTP 500 or special texts | Standard error envelope (§14.2) |
| D-21 Database functions on plants | Created on the plant database | None. Gap logic runs on the central database |
| D-22 `LAG()` without order | Result depended on row order | Every `LAG()` has `ORDER BY event_ts, source_id` |
| D-23 Plant passwords | Stored in plain text | Fernet-encrypted; old passwords must be changed |
| D-24 Open endpoints | No login needed | JWT and RBAC on every endpoint |
| D-25 Bottling summary | Empty when the first carousel had no production | Returns all carousels with data |
| D-27 Incomplete GROUP BY | Depended on a loose database mode | Full GROUP BY |
| R-01 Productivity adjustment factor (rule change) | × 8.5/7.75 | No factor (owner decision, matches Novex) |

**Kept, not a defect:** D-16 rounding half away from zero (`php_round`) is a business convention.

**Dropped, because the code no longer exists:** D-08 (automatic routes), D-20 (query file written to disk), D-26 (unused day counter).

---

## 21. Phase-wise delivery plan

Each phase is a vertical slice: tables, APIs, screens and tests, deployable and testable on its own with Docker Compose. A phase starts after the owner has accepted the previous one. The tables per phase are also given in §7.3.

**Exit criteria for every phase:** §23 is met; migrations run on an empty database and on the previous phase; Compose starts from zero with the documented commands; the owner has seen the screens.

### P0 Foundation

| | |
|---|---|
| **Scope** | Repository tree; Compose with api, sync, postgres, redis, prometheus, grafana; configuration and start checks; JSON logs; error envelope; health; RBAC and menus; `AUTH_MODE=local` with Argon2id; CLI; React shell |
| **Tables** | users, roles, permissions, role_permissions, user_roles, user_scopes, menus, role_menus, refresh_tokens, login_attempts, audit_log, zones, regions, schema_variants, plants, app_settings, app_setting_history, config_imports |
| **APIs** | `/auth/*`, `/meta/client-config`, `/health/*`, `/metrics`, `/admin/users`, `/admin/roles`, `/admin/settings`, `/admin/audit-log` |
| **Screens** | Login, shell with role-based menu, Admin: Users, Roles and Menus, Settings, Audit Log; My Plant: Users |
| **Tests** | hashing, token rotation and reuse, 1-day session, lockout per user and IP, all rules of §13.6, start refused for local mode in production |
| **Exit** | A clean server starts with one command; `create-super-admin` and `seed-test-users` work; each of the eight test users sees exactly the menu of §13.7 (items of later phases stay inactive until delivered); CI is green |

### P1 Plants, carousels and sync

| | |
|---|---|
| **Scope** | Plant master, schema variant controlled by Super Admin, Fernet, carousel configuration with validity, code tables, bulk upload, sync worker for **2 pilot plants including Ananthpur (sap_id 2935)**, freshness, transfer metrics |
| **Tables** | code_table_versions, station_codes, status_codes, carousels, carousel_config_versions, carousel_shifts, carousel_breaks, sync_watermarks, sync_runs, sync_errors, plant_probes, plant_freshness, reconciliation_results, transfer_metrics, check_scale_events, gdpt_events, summary_refresh_queue |
| **APIs** | `/plants`, `/plants/connection-status`, `/plants/{id}/carousels`, `/carousels/{id}/units`, `/admin/plants`, `/admin/schema-variants`, `/admin/plants/{id}/schema-variant`, `/admin/carousels`, `/admin/code-tables`, `/admin/imports`, `/admin/sync/*`; `/prodash` plant and connection paths |
| **Screens** | Connection Status, Plant Master, Schema Variants, Carousel Config, Code Tables, Bulk Upload, Sync Monitor, My Plant: Carousel Units |
| **Tests** | all three adapters on fixtures, all cases of §6.6, no write possible on a plant, password never returned or logged, import dry run; variant set by Super Admin works, by Admin is refused on screen, API and upload; variant and `db_type` mismatch refused by the database; variant change on an active plant refused; watermarks retired and created; activation without a new probe refused; CSV and workbook import gives 96 carousels with the marks of §5.4 |
| **Exit** | Super Admin has set the variant of both pilots; both pilots run for the observation time agreed with the owner without missing or duplicate rows (reconciliation "match"); restart and network cut recover by themselves; opening the UI many times causes no plant query |

### P2 Production Dashboard

| | |
|---|---|
| **Scope** | KPI tiles, hourly production, filling accuracy, bottling summary, CS / ELD / OLD rejections, drill-down per head, productivity history; cache and single-flight |
| **Tables** | summary_cs_15min, summary_cs_hourly, summary_production_daily, summary_gdpt_head_hourly |
| **APIs** | `/plants/{id}/kpis`, `/charts/*`, `/bottling-summary`; matching `/prodash` paths |
| **Screens** | Production Dashboard without the scale lists and the productivity breakdown |
| **Tests** | §8.3 and §8.4 with hand-calculated values for each variant; D-01 to D-05, D-09, D-10, D-14, D-17, D-25; summary equals raw; single-flight |
| **Exit** | Owner checks one full day of both pilots against §8; day-on-day works from the second day; many identical requests cause one calculation |

### P3 Scales and tables

| | |
|---|---|
| **Scope** | Under-performing scales, under/over-filling scales, scale efficiency, filling statistics, accuracy trend, periodic production, event list |
| **Tables** | summary_scale_hourly |
| **APIs** | `/plants/{id}/scales/*`, `/tables/*`, `/events`; matching `/prodash` paths |
| **Screens** | scale lists on the dashboard, Hourly Production, Scale Efficiency, Filling Statistics |
| **Tests** | §8.5 and §8.6 by hand, bucket edges, kosan_new FS rows, missing rated output, D-15, D-18 |
| **Exit** | Owner accepts the figures for both pilots; exports equal the screens |

### P4 Reports

| | |
|---|---|
| **Scope** | Phases, late start, early stop, intervening gaps, performance report, LPG Breakdown, consolidated report, LPG Operations |
| **Tables** | summary_phase_daily |
| **APIs** | `/plants/{id}/productivity-breakdown`, `/reports/*`, `/operations/*`; matching `/prodash` paths |
| **Screens** | productivity breakdown on the dashboard, Performance Report, Consolidated Report, LPG Operations |
| **Tests** | both worked examples of §8.15; no break, no shift, two shifts, pre-shift rows, non-operating days, configuration changed inside the range; D-06, D-19, D-21, D-22 |
| **Exit** | Owner accepts a one-day and a multi-day report of both pilots; LPG Breakdown matches a hand calculation per shift and per day |

### P5 Head timer, breaches and non-functional units

| | |
|---|---|
| **Scope** | Timers, breach detection, mail module, breach mails, daily non-functional report |
| **Tables** | mail_templates, mail_outbox, oem_contacts, alert_recipients, timer_settings, timer_breaches, nonfunctional_unit_reports, alert_mail_log |
| **APIs** | `/head-timer/*`, `/admin/timers`, `/admin/oem-contacts`, `/admin/recipients`, `/admin/mail-templates`, `/admin/mail-outbox` |
| **Screens** | Head Timer Breaches, Non-functional Units, Admin: Timers, OEM Contacts, Recipients, Mail Templates and Outbox |
| **Tests** | gap below, equal to and above the timer; late row corrects a breach; one mail per shift and per hour; mail retry, no duplicates, sending off in test; report window |
| **Exit** | With values set by the owner, breaches of the pilots are found and mailed to test addresses once per period; gd_heads and pt_heads are confirmed for the pilots |

### P6 Ticketing

| | |
|---|---|
| **Scope** | Create, edit, states, Kanban, attachments, breach links, escalation, OEM mails, export |
| **Tables** | equipment_types, ticket_categories, escalation_matrix, tickets, ticket_status_history, ticket_comments, ticket_attachments, ticket_links |
| **APIs** | `/tickets/*`, `/ticket-categories`, `/equipment-types`, `/admin/ticket-categories`, `/admin/equipment-types`, `/admin/escalation-matrix` |
| **Screens** | Ticketing Dashboard, Create / Edit Ticket, Admin: Escalation Matrix, Categories, Equipment Types |
| **Tests** | every allowed and refused state change per role; 5 MB limit; false file type; unsafe rich text; escalation at the exact minute; reopen; scope |
| **Exit** | One ticket goes through all states with mails and history; an overdue test ticket reaches L1 and L2 once each |

### P7 Spares

| | |
|---|---|
| **Scope** | Part master, stock, receipts, issues linked to tickets, rate contracts with financial limit and consumption, visibility across plants; spares analytics, warnings, OEM repeat-failure mail, OEM follow-up report; alert rule framework without rules |
| **Tables** | parts, rate_contracts, part_agreement_items, plant_stock, stock_transactions, spares_warnings, alert_metrics, alert_rules, alert_rule_events |
| **APIs** | `/spares/*`, `/alerts/events`, `/admin/parts`, `/admin/rate-contracts`, `/admin/part-agreement-items`, `/admin/alert-rules`, `/admin/alert-metrics` |
| **Screens** | Spares: Stock and Parts, Rate Contracts, Receipt / Issue, Analytics, OEM Follow-up Report, part master administration, Admin: Alert Rules |
| **Tests** | two issues at the same time, no negative stock, reversal, issue without ticket refused, other plant's entry refused, import of the attached files with the counts of §11.3; receipt up to, at and above the limit; two receipts at the same time near the limit; expired and inactive contract; reversal lowers consumption; rate change leaves past consumption; one warning mail per percentage; a Viewer sees rates and limits but cannot edit; reversals not counted as usage; issue without a known rate shown as "not available"; every high-usage check below, at and above its value; repeat failures inside and outside the window; no warning and no OEM mail while any needed setting is empty; one OEM mail per item and period, only to the contacts of the plant's region; projected date with burn rate 0; alert rule per plant, zone and all, one event per period; a new installation has no alert rule; analytics cause no plant query |
| **Exit** | Stock equals the sum of transactions for all plants; the contract view and one month of analytics equal a hand calculation; with test values set by the owner one OEM mail reaches a test address, and with the settings empty none is sent; the alert rule list is empty at handover; a user of one plant sees the stock of another but cannot change it |

### P8 LDAP, hardening and rollout

| | |
|---|---|
| **Scope** | `AUTH_MODE=ldap` and switch-over (§13.9), hardening, load test with 10,000 users, retention and archival proven, rollout |
| **Tables** | none new; index and partition tuning only |
| **APIs** | none new; `/auth/login` in LDAP mode |
| **Screens** | none new; login checked in LDAP mode |
| **Tests** | all LDAP answers of the document, unreachable API, load test, worker and database failure, archive and drop of a partition, restore test by the Data Centre team (§17.7) |
| **Exit** | LDAP runs in production; response-time targets agreed with the owner are met; the restore test has succeeded before the rollout starts; all rollout steps are passed |

**Rollout: 2 → 10 → 30 → 60 plants.** Before each step, all of these are true for the current plants:

| # | Criterion | Shown by |
|---|---|---|
| 1 | No missing or duplicate rows | reconciliation results |
| 2 | Summaries verified | summary against raw, and an owner's sample |
| 3 | Stable sync | cycle time below the interval; recovery without help |
| 4 | Controlled WAN use | transfer metrics, agreed with the Data Centre team |
| 5 | Clean resource release on failure and shutdown | no open connections after a kill and a stop test |
| 6 | Plant master complete | variant, index on the time column, read-only account, carousel configuration checked |
| 7 | More users, same number of plant queries | "Core rule" panel |

---

## 22. Admin-configurable settings

"Origin": Owner, Carried over, Design or Not set (§0). Unless stated otherwise, Super Admin and Admin edit; `editable_by_roles` can change this per setting.

### 22.1 Settings in `app_settings`

| Key | Default | Unit | Min–max | Origin |
|---|---|---|---|---|
| `sync.interval_seconds` | 60 | s | 10–3600 | Owner |
| `sync.batch_rows` | 500 | rows | 50–10000 | Owner |
| `sync.global_concurrency` | 4 | plants | 1–60 | Owner |
| `sync.per_plant_concurrency` | 1 | cycles | 1–1 | Owner |
| `sync.retry_backoff_min_seconds` | 30 | s | 1–3600 | Owner |
| `sync.retry_backoff_max_seconds` | 300 | s | 1–86400 | Owner |
| `sync.cycle_time_limit_seconds` | 45 | s | 5–3600 | Design |
| `sync.overlap_rows` | 50 | rows | 0–5000 | Design |
| `sync.connect_timeout_seconds` | 10 | s | 1–60 | Carried over |
| `sync.statement_timeout_seconds` | 30 | s | 1–600 | Design |
| `sync.clock_skew_warning_seconds` | not set | s | 1–86400 | Not set |
| `sync.reconcile_interval_minutes` | 60 | min | 5–1440 | Design |
| `freshness.target_minutes` | 15 | min | 1–1440 | Owner; later 5, then 1 |
| `cache.dashboard_ttl_seconds` | 60 | s | 0–3600 | Owner |
| `retention.raw_years` | 5 | years | 1–20 | Owner |
| `retention.summary_years` | 5 | years | 1–20 | Owner |
| `retention.audit_years` | not set = keep | years | 1–20 | Not set |
| `retention.mail_days` | not set = keep | days | 1–3650 | Not set |
| `retention.operational_log_days` | 90 | days | 7–3650 | Design |
| `retention.auth_record_days` | 90 | days | 7–3650 | Design |
| `stoppage.threshold_seconds` | 60 | s | 1–3600 | Owner |
| `kpi.interruption_threshold_seconds` | 300 | s | 1–7200 | Carried over |
| `scales.under_performing_rows` | 10 | rows | 1–500 | Carried over |
| `scales.inaccurate_rows` | 5 | rows | 1–500 | Carried over |
| `alerts.breach_mail_frequency` | `shift` | — | `shift`, `hour` | Owner |
| `nonfunctional.check_window_hours` | not set | h | 1–720 | Not set |
| `nonfunctional.mail_time` | not set | time, IST | — | Not set |
| `mail.sending_enabled` | false | — | — | Owner (off in test) |
| `mail.max_attempts` | 5 | tries | 1–20 | Design |
| `mail.retry_backoff_min_seconds` | 60 | s | 10–3600 | Design |
| `mail.retry_backoff_max_seconds` | 3600 | s | 60–86400 | Design |
| `tickets.attachment_max_mb` | 5 | MB | 1–5 | Owner |
| `spares.contract_warning_percents` (level 1, level 2 …) | not set | list of % | 1–100 each | Not set |
| `spares.high_usage_quantity` | not set | units per month | above 0 | Not set |
| `spares.high_usage_value` | not set | INR per month | above 0 | Not set |
| `spares.high_usage_deviation_percent` | not set | % | above 0 | Not set |
| `spares.moving_average_months` | not set | months | 1–60 | Not set |
| `spares.high_usage_warning_percents` (level 1, level 2 …) | not set | list of % | 1–99 each | Not set |
| `spares.repeat_failure_count` | not set | failures | 2–1000 | Not set |
| `spares.repeat_failure_days` | not set | days | 1–1830 | Not set |
| `spares.repeat_failure_warning_percents` (level 1, level 2 …) | not set | list of % | 1–99 each | Not set |
| `spares.repeat_failure_mail_period_days` | not set | days | 1–1830 | Not set |
| `spares.burn_rate_days` | not set = since contract start | days | 1–1830 | Not set |
| `spares.top_n_rows` | 10 | rows | 1–500 | Design |
| `alerts.evaluation_interval_minutes` | 15 | min | 1–1440 | Design |
| `auth.min_password_length` (local) | 12 | characters | 8–128 | Carried over |
| `auth.lockout_user_attempts` | 5 | tries | 1–100 | Carried over |
| `auth.lockout_ip_attempts` | 50 | tries | 1–10000 | Design |
| `auth.lockout_minutes` | 15 | min | 1–1440 | Carried over |
| `auth.access_token_minutes` | 30 | min | 5–60 | Carried over |
| `auth.session_hours` | 24 | h | 1–24 | Owner |
| `api.page_size_default` | 50 | rows | 1–200 | Design |
| `api.page_size_max` | 200 | rows | 10–1000 | Design |
| `api.max_range_days` | 366 | days | 1–1830 | Design |
| `api.max_raw_range_days` | 31 | days | 1–366 | Design |
| `legacy.enabled` | true | — | — | Owner |
| `legacy.plant_name` | `Mysore LPG Plant` | — | — | Carried over |

### 22.2 Lists and masters edited on their own pages

| Item | Section | Edited by |
|---|---|---|
| Zones, regions, plants, connections, `check_scale_process_ids` | §5.1 | Super Admin, Admin |
| Schema variant of a plant; display name of a variant | §5.1 | Super Admin only |
| Carousel configuration, shifts, breaks, min / max / rated productivity | §5.3 | Super Admin, Admin |
| gd_heads, pt_heads, vision_units | §5.3 | also Maintenance Officer, own plant |
| Code tables per variant | §4.6 | Super Admin, Admin |
| GD timer, PT timer (**not set**) | §9.1 | Super Admin, Admin |
| Alert and escalation recipients (**empty**) | §9.3, §10.5 | Super Admin, Admin |
| OEM contacts per region (**empty**) | §10.5 | Super Admin, Admin |
| Escalation matrix (**not set**) | §10.4 | Super Admin, Admin |
| Ticket categories and sub-categories (**empty**) | §10.1 | Super Admin, Admin |
| Equipment types (**empty**) | §10.1 | Super Admin, Admin |
| Recipients of spares warnings (**empty**) | §11.7 | Super Admin, Admin |
| Alert rules (**empty**) | §12.1 | Super Admin, Admin |
| Mail templates | §12 | Super Admin, Admin |
| Part master, rate contracts, financial limits, agreement items, rates | §11 | Super Admin, Admin |
| Users, roles, scopes | §13 | Super Admin, Admin; Plant Incharge in part |
| Role permissions, menus | §13 | Super Admin, Admin |

### 22.3 Fixed, not settings

The constants of §8.1, the bucket limits of §8.4 and §8.5, `php_round`, the production-day rule, and the states of a ticket. Changing one needs a change of this file.

---

## 23. Definition of Done

- [ ] The behaviour matches the cited rule. A new or changed rule is in this file, in the same pull request.
- [ ] No invented business value. Missing values are settings marked "not set".
- [ ] Full type hints; `ruff` and `mypy` report nothing.
- [ ] Unit tests with hand-calculated values; integration tests on the PostgreSQL and MySQL fixtures; Playwright for a new screen.
- [ ] Permission and scope tests, allowed and refused.
- [ ] Migration runs up, down and up again; new tables match §7.
- [ ] OpenAPI has summary, description with the rule number, models and error codes.
- [ ] Metrics and JSON logs exist for new jobs, errors and slow paths.
- [ ] No secret, IP address or plant connection detail in code, tests, logs or documents.
- [ ] No plant query from a user request; nothing written to a plant database.
- [ ] The screen works for each role that has it, and shows loading, empty, error and "not configured" states.
