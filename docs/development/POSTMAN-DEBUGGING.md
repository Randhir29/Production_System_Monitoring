# ProDash API: Postman Debugging Guide

Generated from `postman/collections/ProDash API`. Import that folder (or run it with the Postman CLI) and use `postman/environments/ProDash Local.environment.yaml`.

## Quick start

1. Set `base_url`, `plant`, `username`, `password` in the environment (secrets stay out of Git).
2. Run **00 Health > Health live**, then **Health ready**.
3. Run **01 Auth > Login**. Tokens are stored automatically.
4. Run **02 Plants > Plant connectivity** before any plant-data request.
5. Open the Postman **Console**: every request prints a `[DEBUG]` line.

```bash
postman collection run "postman/collections/ProDash API" -e "postman/environments/ProDash Local.environment.yaml" -i "00 Health"
```

## What every request logs

- `[DEBUG] METHOD path -> status in N ms | X-Request-ID=... | N bytes`
- On 4xx/5xx: `error.code`, `message`, `details`, each failing 422 field, and a hint for the status code.
- On 200 with a legacy failure marker (`exception_type`, `status: failure`): a warning, since legacy routes hide errors inside 200s.
- Always search the server log for the printed `X-Request-ID` to find the traceback.

## Status code cheat sheet

| Status | Usual cause | First action |
|---|---|---|
| 401 | Token missing, expired or invalid | Run Login or Refresh token |
| 403 | Role not allowed (read needs viewer/officer/admin; mailer needs admin or `X-API-Key`) | Check roles from Current user |
| 404 | Wrong path, or `LEGACY_API_ENABLED=false` | Check the URL and the setting |
| 409 | `PLANT_CONFIG_INCOMPLETE`: no `carousal_config` for the plant (D-06) | Expected for unconfigured plants |
| 422 | Validation: bad plant, units or ranges | Read the printed field list |
| 500 | Unhandled error (legacy V2 plant errors are generic by design, D-19) | Use `X-Request-ID` in the server log |
| 503 | `SERVICE_BUSY` (see `Retry-After`) or DB unreachable | Check pool settings and DB reachability |

## Units that cause most 422s

- Scales (v1 query, legacy path): epoch **seconds** (`from_ts`, `to_ts`).
- Tables, reports V1, legacy POST forms: epoch **milliseconds** (`from_ms`, `to_ms`, form `from`/`to`).
- Accuracy trend: local datetime `YYYY-MM-DD HH:MM[:SS]`.
- Report V2 and mailer: dates `YYYY-MM-DD`.
- Legacy POST routes take **form-urlencoded** bodies (note `carousal` and `cylType`), not JSON. The mailer feed is the JSON exception.

## Endpoint debugging steps

### 00 Health

#### Health live

`GET /api/v1/health/live`: auth: none

1. Fails -> process is down or base_url/port is wrong: curl {{base_url}}/api/v1/health/live.
2. No DB is touched, so a pass proves only that the app booted.

#### Health ready

`GET /api/v1/health/ready`: auth: none

1. 503 -> central DB unreachable: check CENTRAL_DATABASE_URL, DB host/firewall, pool settings.
2. Compare latency in the [DEBUG] line with CENTRAL_DB_CONNECT_TIMEOUT_S.

### 01 Auth

#### Login

`POST /api/v1/auth/login`: auth: none

Body (JSON): `username_or_email`, `password`

1. 401 -> wrong credentials OR inactive/banned/deleted/locked account (all answer 401 by design).
2. 422 -> body must be JSON with username_or_email and password.
3. 503 -> central DB pool exhausted or down (see Health ready).
4. Legacy myth/auth hashes: bcrypt(base64(sha384(password))), agent.md 7.8.

#### Refresh token

`POST /api/v1/auth/refresh`: auth: none

Body (JSON): `refresh_token`

1. The old refresh token is revoked on success. Re-sending it revokes EVERY token of the user (replay protection) - run Login again.
2. 401 -> token revoked/expired; 422 -> refresh_token missing.

#### Current user

`GET /api/v1/auth/me`: auth: Bearer token

1. 401 -> access token missing/expired: run Refresh token or Login.
2. Use the printed roles to explain a 403 on other endpoints (viewer/officer/admin).

### 02 Plants

#### List static plants

`GET /api/v1/plants`: auth: Bearer token

1. Empty -> STATIC_PLANT_CONFIG_PATH wrong or config/static_plant_config.yaml has no `plants` map.
2. Pick a `value` from here for the {{plant}} variable.

#### List registered plants

`GET /api/v1/plants/registry`: auth: Bearer token

1. Reads the central `plants` table. Compare with List static plants: a static plant missing here has no DB host/credentials.
2. 503 -> central DB unreachable.

#### Plant to zone map

`GET /api/v1/plants/zone-map`: auth: Bearer token

1. Empty/short map -> zone data missing in central DB; compare with legacy zone-maps (parity).

#### Plant connectivity

`GET /api/v1/plants/:plant/connectivity`: auth: Bearer token

1. This is the first thing to run when a plant endpoint fails: it proves the plant DB is reachable (read-only).
2. Latency is logged server-side for every plant DB connection attempt (CLAUDE.md rule) - grep by X-Request-ID.
3. 422 -> plant slug fails PLANT_PATTERN or is unknown.

### 03 Meta

#### Plant name

`GET /api/v1/meta/plant-name`: auth: none

1. Value comes from settings (env). Wrong value -> check the server .env, not the database.

#### Client device

`GET /api/v1/meta/client-device`: auth: none

1. Derived from the caller. Behind a proxy it may show the proxy: check forwarded headers handling.

### 04 Scales

#### Under-performing scales

`GET /api/v1/plants/:plant/scales/under-performing`: auth: Bearer token

Query: `from_ts` (Epoch seconds (0 = unset)), `to_ts` (Epoch seconds (0 = unset)), `period_hours` (Trailing hours when from/to unset; 0 = since local midnight), `row_count` (1..500)

1. rows empty -> window has no data: widen window_hours or set period_hours; confirm with Plant connectivity.
2. 422 -> to_ts < from_ts, row_count outside 1..500, or bad plant.
3. Timestamps are epoch SECONDS here (tables use milliseconds).

#### Inaccurate scales

`GET /api/v1/plants/:plant/scales/inaccurate`: auth: Bearer token

Query: `from_ts` (Epoch seconds (0 = unset)), `to_ts` (Epoch seconds (0 = unset)), `period_hours` (Trailing hours when from/to unset; 0 = since local midnight), `row_count` (1..500)

1. rows empty -> window has no data: widen window_hours or set period_hours; confirm with Plant connectivity.
2. 422 -> to_ts < from_ts, row_count outside 1..500, or bad plant.
3. Timestamps are epoch SECONDS here (tables use milliseconds).

### 05 Tables

#### Scale efficiency table

`GET /api/v1/plants/:plant/tables/scale-efficiency`: auth: Bearer token

Query: `from_ms` (Epoch milliseconds), `to_ms` (Epoch milliseconds), `carousel` (0 = both, 1 or 2)

1. Plants with no carousal_config are treated as unconfigured -> empty/failed result (agent.md 5.5.2).
2. carousel: 0 = both, 1 or 2. 422 -> to_ms < from_ms (milliseconds, not seconds).

#### Filling statistics

`GET /api/v1/plants/:plant/tables/filling-statistics`: auth: Bearer token

Query: `from_ms` (Epoch milliseconds), `to_ms` (Epoch milliseconds), `carousel` (1 or 2), `cyl_type` (1 or 2)

1. carousel and cyl_type are required and must be 1 or 2 (422 otherwise).
2. Empty result is a valid 200 in v1; the legacy twin returns {status: failure, errors: null} (D-18).

#### Accuracy trend

`GET /api/v1/plants/:plant/tables/accuracy-trend`: auth: Bearer token

Query: `from` (YYYY-MM-DD HH:MM[:SS]), `to` (YYYY-MM-DD HH:MM[:SS]), `carousel` (1 or 2), `cyl_type` (1 or 2)

1. from/to are local datetimes `YYYY-MM-DD HH:MM[:SS]` (NOT epoch). Other formats -> 422.
2. carousel and cyl_type required, 1 or 2.

#### Periodic production

`GET /api/v1/plants/:plant/tables/periodic-production`: auth: Bearer token

Query: `from_ms` (Epoch milliseconds), `to_ms` (Epoch milliseconds), `interval_min` (1..1440)

1. interval_min 1..1440 (default 60). 422 -> out of range or to_ms < from_ms.

### 06 Reports

#### Performance report V1

`GET /api/v1/plants/:plant/reports/performance`: auth: Bearer token

Query: `from_ms` (Epoch milliseconds), `to_ms` (Epoch milliseconds)

1. Heaviest queries: watch the response time in the [DEBUG] line against PLANT_DB_STATEMENT_TIMEOUT_MS.
2. 503 SERVICE_BUSY -> honour Retry-After; PLANT_MAX_CONCURRENCY limits parallel plant queries.

#### Performance report V2

`GET /api/v1/plants/:plant/reports/performance-v2`: auth: Bearer token

Query: `from_date` (YYYY-MM-DD), `to_date` (YYYY-MM-DD)

1. 409 PLANT_CONFIG_INCOMPLETE is the expected answer for plants missing carousal_config (D-06) - not a server bug.
2. from_date/to_date are dates YYYY-MM-DD.

#### Performance mail rows

`POST /api/v1/reports/performance-mail-rows`: auth: Bearer token

Body (JSON): `from`, `to`, `plant`

1. Body keys are `from`, `to`, `plant` (dates YYYY-MM-DD, from <= to).
2. 401/403 -> requires admin JWT; the legacy twin also accepts X-API-Key.

### 07 Legacy

#### Legacy getPlants (E01)

`GET /prodash/getPlants`: auth: none

1. 404 -> LEGACY_API_ENABLED=false.
2. Parity: compare with v1 List static plants (`value`/`text` shape).

#### Legacy getPlants2 (E02)

`GET /prodash/getPlants2`: auth: none

1. Compare with v1 registry endpoint.

#### Legacy zone-maps (E03)

`GET /prodash/zone-maps`: auth: none

1. Compare with v1 zone-map.

#### Legacy getPlantName (E04)

`GET /prodash/getPlantName`: auth: none

1. Compare with v1 meta/plant-name.

#### Legacy getDeviceName (E05)

`GET /prodash/getDeviceName`: auth: none

1. Compare with v1 meta/client-device.

#### Legacy getConnectivityStatus no plant (E06)

`GET /prodash/getConnectivityStatus`: auth: none

1. Without a plant the legacy route answers with a fixed shape; with a plant use the next request.

#### Legacy getConnectivityStatus plant (E06)

`GET /prodash/getConnectivityStatus/:plant`: auth: none

1. Failure comes back as 200 + failure payload (watch the [DEBUG] legacy failure line).
2. 422 -> plant fails PLANT_PATTERN.

#### Legacy getUnderPerformingScales (E19)

`GET /prodash/getUnderPerformingScales/:plant/:rowCount/:period/:from_ts/:to_ts`: auth: none

1. exception_type present -> plant DB error hidden behind 200 (legacy contract). Run Plant connectivity.
2. All five path segments are integers except plant: rowCount 0 -> default; period 0 -> since midnight.
3. Times are epoch seconds.

#### Legacy getInaccurateScales (E20)

`GET /prodash/getInaccurateScales/:plant/:rowCount/:period/:from_ts/:to_ts`: auth: none

1. exception_type present -> plant DB error hidden behind 200 (legacy contract). Run Plant connectivity.
2. All five path segments are integers except plant: rowCount 0 -> default; period 0 -> since midnight.
3. Times are epoch seconds.

#### Legacy scale efficiency (E21)

`POST /prodash/getScaleEfficiencyDetailsTableData2`: auth: none

Body (form-urlencoded): `plant`, `from`, `to`, `carousal`

1. Form-urlencoded (NOT JSON): plant, from (ms), to (ms), carousal (spelled with an a).
2. status=failure on 200 -> plant error or missing carousal_config.

#### Legacy filling statistics (E22)

`POST /prodash/getFillingStatistics`: auth: none

Body (form-urlencoded): `plant`, `from`, `to`, `carousal`, `cylType`

1. status=failure with errors:null means EMPTY result (D-18), not an error.
2. carousal and cylType must be 1 or 2 (cylType camelCase) else 422.

#### Legacy accuracy trend (E23)

`POST /prodash/getAccuracyTrend`: auth: none

Body (form-urlencoded): `plant`, `from`, `to`, `carousal`, `cylType`

1. from/to must be `YYYY-MM-DD HH:MM[:SS]` (or with T) else 422.
2. data:null means no rows.

#### Legacy periodic production (E24)

`POST /prodash/getHourlyProductionTableData`: auth: none

Body (form-urlencoded): `plant`, `from`, `to`, `interval`

1. interval is minutes 1..1440 (default 60); from/to epoch ms.

#### Legacy performance report V1 (E25)

`POST /prodash/getPerformanceReport`: auth: Bearer token

Body (form-urlencoded): `plant`, `from`, `to`

1. Needs read role (viewer/officer/admin) unless AUTH_ENABLED=false.
2. Any plant error -> 200 failure payload.

#### Legacy performance report V2 (E26)

`POST /prodash/getPerformanceReportV2`: auth: Bearer token

Body (form-urlencoded): `plant`, `from`, `to`

1. 409 -> PLANT_CONFIG_INCOMPLETE (D-06). 500 -> generic by design for plant errors (D-19): use X-Request-ID to find the real cause in the server log.
2. from/to are dates YYYY-MM-DD.

#### Legacy performance report V2 alias (E26)

`POST /prodash/getPerformanceReportV2Test2`: auth: Bearer token

Body (form-urlencoded): `plant`, `from`, `to`

1. 409 -> PLANT_CONFIG_INCOMPLETE (D-06). 500 -> generic by design for plant errors (D-19): use X-Request-ID to find the real cause in the server log.
2. from/to are dates YYYY-MM-DD.

#### Legacy mailer feed (E27)

`POST /prodash/performance-report`: auth: `X-API-Key` or admin Bearer token

Body (JSON): `from`, `to`, `plant`

1. Auth: X-API-Key (service key) OR admin JWT. 401/403 -> key not in SERVICE_API_KEYS and token not admin.
2. JSON body with from/to/plant (same as v1 mail rows).
