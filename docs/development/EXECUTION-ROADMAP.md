# ProDash FastAPI Backend — Execution Roadmap

**Project:** ProDash LPG Plant Operations Application  
**Purpose:** Understand, test, validate, and complete the existing backend, then implement verified plant analytics and the approved frontend.

## 1. Objectives

1. Understand the existing application before changing code.
2. Preserve legacy PHP business logic and approved API behavior.
3. Identify and resolve outstanding test failures.
4. Document the existing architecture in beginner-friendly language.
5. Inspect the authorized sample LPG plant PostgreSQL database and build a verified data dictionary.
6. Develop and validate analytics based on actual available data.
7. Implement reliable dashboard refresh behavior with accurate freshness indicators.
8. Complete the approved frontend scope and production-readiness checks.
9. Maintain an accurate engineering knowledge base in the existing Obsidian vault.

## 2. Governing Instructions

- Follow the root `CLAUDE.md` and read `agent.md` fully before coding.
- Verify the current implementation instead of assuming the proposed project layout is already present.
- Preserve existing work, configuration, and approved business behavior.
- Do not expose secrets in source code, terminal output, reports, or Obsidian notes.
- Plant database connections must remain read-only.
- Do not modify production data or perform destructive operations without explicit authorization.
- Use parameterized SQL and preserve PHP-compatible rounding behavior.
- Do not weaken tests or alter legacy behavior merely to make tests pass.
- Do not begin frontend implementation until the required backend, testing, database, and analytics reviews have been completed and the frontend scope has been approved.
- Use the existing Obsidian integration and vault. Do not create duplicate integrations or vaults.
- If an essential dependency or authorization is missing, record the blocker and stop the affected task.

## 3. Execution Tracker

Maintain the status of each task using these values:

- **Not Started**
- **In Progress**
- **Blocked**
- **Completed**
- **Not Applicable**

A task may be marked Completed only when its acceptance criteria have been met and supporting evidence is recorded.

Do not mark a task complete simply because a command was attempted, code was generated, or documentation was written.

At the end of every phase, report the completed tasks, outstanding tasks, evidence, blockers, and next steps. Wait for explicit approval before proceeding to the next phase.

## Phase 0 — Preserve and Establish the Baseline

### Tasks

1. Inspect the Git branch, working-tree status, current commit, and recent history.
2. Identify existing uncommitted changes and preserve them.
3. Read `CLAUDE.md`, `agent.md`, the README, existing development documentation, and relevant configuration files.
4. Inventory the actual repository structure, application modules, tests, migrations, Docker configuration, and environment examples.
5. Review the current Claude Code session context and identify unfinished work and previously reported blockers.
6. Check the Obsidian MCP connection from Claude Code itself.
7. Confirm which vault and note operations the integration actually permits.
8. Inventory existing tests without changing application source code.
9. Prepare a baseline report distinguishing verified facts, assumptions, and proposed actions.

### Deliverables

- Baseline report.
- Repository and Git-state summary.
- Existing implementation and unfinished-work inventory.
- Initial test inventory.
- Obsidian connectivity and access report.
- Blocker register.

### Acceptance criteria

- The current Git state and existing changes are documented.
- No application source code, database schema, or production data has been modified.
- Obsidian access is reported accurately.
- Findings are evidence-based.
- The report is presented for review.

**Stop and request approval before Phase 1.**

## Phase 1 — Understand the Existing Backend

### Tasks

1. Identify the actual application entry point and startup sequence.
2. Trace environment configuration and settings validation.
3. Map authentication, authorization, JWT handling, and password verification.
4. Identify central database connection management and session lifecycle.
5. Identify plant database connection management, pooling, timeouts, and error handling.
6. Map API routers, request and response schemas, services, repositories, ORM models, and migrations.
7. Trace one representative API request from HTTP entry to database access and back to the response.
8. Identify legacy routes, PHP parity behavior, and existing compatibility helpers.
9. Review logging, exception handling, and connection cleanup.
10. Explain important modules and functions in beginner-friendly language.

### Deliverables

- Verified architecture diagram.
- Module and file responsibility map.
- API request lifecycle diagram.
- Central versus plant database connection explanation.
- Authentication and authorization flow.
- Glossary and linked Obsidian learning notes.
- Architecture issues and risks register.

### Acceptance criteria

- Diagrams reflect the actual implementation.
- Important dependencies and function calls are traced to real files.
- Unverified behavior is identified as unknown rather than assumed.
- No unnecessary redesign has been introduced.

**Stop and request approval before Phase 2.**

## Phase 2 — Establish and Complete Testing

### Tasks

1. Inventory unit, integration, API, and legacy parity tests.
2. Review test configuration, fixtures, environment requirements, and database dependencies.
3. Identify tests that require a disposable test database or approved external dependencies.
4. Establish a safe baseline using the appropriate existing test commands.
5. Classify failures as application defects, test defects, environment issues, unavailable dependencies, or unresolved behavior differences.
6. Prioritize confirmed defects and explain their root causes.
7. Propose fixes before making significant changes.
8. Fix approved defects individually.
9. Run affected tests after each change and the appropriate broader suite afterward.
10. Run linting and relevant static checks.
11. Record actual results, including tests that could not run.

### Deliverables

- Test inventory and test execution guide.
- Baseline test report.
- Defect register with severity and root cause.
- Fix and regression-test evidence.
- Remaining test gaps.

### Acceptance criteria

- Test outcomes are reproducible where the environment permits.
- Failures are not hidden or silently skipped.
- Business logic and parity behavior remain preserved.
- Any approved differences from legacy behavior are documented.
- Remaining failures and environment limitations are explicit.

**Stop and request approval before Phase 3.**

## Phase 3 — Discover the Sample Plant PostgreSQL Database

### Preconditions

- Confirm that the database is an authorized local sample or test database.
- Obtain connection details through the approved secret-management process.
- Confirm read-only access.
- Do not connect to production or modify plant schemas without separate explicit authorization.

### Tasks

1. Identify accessible schemas, tables, views, columns, and data types.
2. Inspect primary keys, foreign keys, unique constraints, and indexes.
3. Review existing application queries and KPI calculations.
4. Determine the grain of each relevant table: event, cylinder, reading, hourly aggregate, daily summary, or another unit.
5. Identify relevant timestamps, time zones, date boundaries, and historical coverage.
6. Profile null values, duplicate records, missing periods, unexpected values, and sequence anomalies.
7. Identify relationships between production, equipment, quality, downtime, inventory, and other relevant data where present.
8. Record query limitations and potential performance issues.
9. Create a data dictionary and relationship map.
10. Assess candidate analytics against the verified schema.

### Deliverables

- Sample Plant Database — Data Dictionary.
- Schema relationship diagram.
- Data quality and history report.
- Verified list of useful tables and columns.
- Analytics feasibility matrix.
- Missing-data and business-definition questions.

### Analytics feasibility classifications

- **Supported:** required data and metric definition are verified.
- **Partially Supported:** some required data or definitions are missing.
- **Not Supported:** necessary source data is unavailable.
- **Requires Approval:** targets, tolerances, financial assumptions, or business rules need confirmation.

### Acceptance criteria

- Table and column names come from actual schema inspection.
- Timestamp meaning and data grain are documented.
- Business assumptions are not presented as verified facts.
- Analytics feasibility is supported by evidence.
- No plant data has been changed.

**Stop and request approval before Phase 4.**

## Phase 4 — Build and Validate Analytics

### Prioritization

**P1 — Foundational analytics**

- Plant connectivity and data freshness.
- Production trends and daily or hourly production totals.
- Target achievement, if approved targets exist.
- Production startup delay, if shift start and first production timestamps are available.
- Hourly productivity using a verified definition.

**P2 — Operational diagnostics**

- Filling-weight deviation, if target and actual weights exist.
- Filling head rejection analysis, if inspection outcomes are recorded.
- Downtime Pareto and repeated stoppages, if equipment event data exists.
- Inventory reconciliation, if all necessary movements and balances exist.
- Cross-plant benchmarking using comparable definitions.

**P3 — Advanced analytics**

- Forecasting and anomaly detection.
- Maintenance effectiveness, MTBF, and MTTR.
- Energy intensity and cost-impact estimates, where data and approved assumptions support them.

This priority list is provisional. Revise it after Phase 3 and business review.

### Tasks

For each approved analytics feature:

1. Define the business question.
2. Identify the exact source tables and columns.
3. Define the calculation mathematically.
4. Confirm date boundaries, units, missing-data behavior, and aggregation rules.
5. Obtain approval for ambiguous KPI definitions, targets, tolerances, and financial assumptions.
6. Write parameterized PostgreSQL SQL.
7. Explain the SQL line by line.
8. Validate results against sample records or independent calculations.
9. Review query performance and appropriate indexes.
10. Implement the approved service, repository, API schema, and endpoint.
11. Add unit tests and relevant integration tests.
12. Record the metric definition, SQL, validation evidence, limitations, and API contract in Obsidian.

### Deliverables

- Approved analytics definitions.
- Reusable, reviewed SQL queries.
- Validation examples and evidence.
- Tested backend analytics endpoints.
- API request and response contracts.
- Performance findings and outstanding data gaps.
- Beginner-friendly SQL learning notes.

### Acceptance criteria

- Metrics use verified source data and approved formulas.
- SQL uses bound parameters.
- Results have been validated.
- Missing or stale data is handled explicitly.
- Tests cover expected results and important edge cases.
- Unsupported analytics are not implemented using invented data.

**Stop and request approval before Phase 5.**

## Phase 5 — Implement and Validate Dashboard Refresh Behavior

### Tasks

1. Confirm the approved frontend technology and dashboard requirements.
2. Define the backend API contract for data, status, and timestamps.
3. Distinguish the following timestamps:
   - `source_data_as_of`: latest trustworthy source-data timestamp.
   - `last_successful_update`: time of the last successful retrieval or refresh.
   - `last_refresh_attempt`: time of the latest refresh attempt, whether successful or not.
   - `generated_at`: time the current API response was generated.
4. Define per-plant freshness where applicable.
5. Implement a configurable five-minute default refresh interval.
6. Provide manual refresh.
7. Prevent overlapping refresh requests.
8. Preserve the last successful data when a refresh fails.
9. Show stale data and errors accurately.
10. Ensure refresh timers are cleaned up when the page or component is disposed.
11. Define consistent timezone handling.
12. Avoid uncontrolled polling of all plant databases from every browser.
13. Test successful refresh, failed refresh, partial plant availability, stale data, concurrency, and timestamp correctness.

### Deliverables

- Reviewed API refresh contract.
- Refresh and timestamp design.
- Verified automatic and manual refresh behavior.
- Error and stale-data handling.
- Test evidence and limitations.

### Acceptance criteria

- A failed refresh never appears as a successful data update.
- Response-generation time is not misrepresented as source-data freshness.
- The last successful result remains available when appropriate.
- Overlapping requests are prevented.
- Partial plant failures are handled according to the approved requirements.

**Stop and request approval before Phase 6.**

## Phase 6 — Complete the Approved Frontend and Production Hardening

### Preconditions

- Backend behavior, test status, data dictionary, analytics requirements, and API contracts have been reviewed.
- The frontend scope and technology have been explicitly approved.

### Tasks

1. Implement the approved frontend using the agreed technology.
2. Integrate authentication and authorization with the backend APIs.
3. Implement loading, empty, error, stale-data, and partial-availability states.
4. Implement the approved dashboard refresh behavior.
5. Validate navigation, input validation, and API error handling.
6. Test end-to-end workflows.
7. Run realistic performance tests against an approved environment.
8. Review database connection lifecycle, timeouts, pooling, logging, and resource cleanup.
9. Review environment configuration, secrets handling, and deployment settings.
10. Review Docker configuration and test dependencies where applicable.
11. Document deployment, monitoring, backup or recovery responsibilities, and troubleshooting.
12. Produce a release-readiness report with remaining risks.

### Deliverables

- Approved frontend scope.
- Verified end-to-end workflows.
- Performance and reliability test report.
- Deployment and operational documentation.
- Release-readiness and residual-risk report.
- Updated engineering knowledge base.

### Acceptance criteria

- Approved user workflows pass their agreed tests.
- Authorization and sensitive-data handling are verified.
- Refresh and stale-data behavior work as specified.
- Performance results include actual measurements and test conditions.
- Known limitations and outstanding risks are documented.

**Stop after Phase 6 and present the final report.**

## 4. Obsidian Knowledge Management

Use the existing approved vault and MCP integration throughout all phases.

Suggested note categories, adapted to the existing vault structure:

- Project Dashboard.
- Architecture and Module Map.
- Learning Notes.
- Testing and Defects.
- Database Data Dictionary.
- Analytics and SQL Library.
- Development Logs.
- Technical Decisions.
- Release Readiness.

For each significant note:

- State the purpose and date.
- Distinguish verified findings from assumptions.
- Reference relevant repository paths, test commands, and evidence.
- Record limitations and unresolved questions.
- Avoid secrets and unrestricted sensitive data.
- Link related notes where useful.
- Update existing notes instead of creating duplicates unnecessarily.

If Obsidian is unavailable, report the blocker. Do not claim an update succeeded when it did not.

## 5. Phase Completion Report Template

At the end of each phase, report:

1. **Phase and status**
2. **Objectives completed**
3. **Tasks completed, blocked, or outstanding**
4. **Files created or modified**
5. **Commands executed**
6. **Tests and actual results**
7. **Database operations performed, if any**
8. **Obsidian notes actually created or updated**
9. **Verified findings and assumptions**
10. **Risks, limitations, and blockers**
11. **Recommended next steps**
12. **Approval required to continue**

Never fabricate completion evidence or mark unverified work as complete.

## 6. Immediate Instruction

Begin with Phase 0 only.

Inspect the repository and current Git state, review existing instructions and tests, and verify the Obsidian MCP connection and approved vault access.

Do not modify application source code, database schemas, or production data during Phase 0.

Produce the baseline report, record verified findings where access is available, and wait for explicit approval before starting Phase 1.