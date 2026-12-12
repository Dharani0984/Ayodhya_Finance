# Personal / Employee Loan execution report

**Branch:** `development`  
**Execution date:** 2026-12-12  
**Decision:** UAT sign-off is **not ready**. The readiness/registry fix and local automated suites passed. Full MySQL setup, login, browser flows, and manual UAT remain unverified.

## Current execution

| Check | Result | Evidence |
|---|---|---|
| Backend/API pytest | **PASS** — 93 passed, 0 failed, 6 subtests passed, 6 warnings | `PYTHONPATH=backend python -m pytest -q` (executed in this workspace) |
| Frontend component tests | **PASS** — 28 passed across 7 files | `npm test` (executed in `frontend`) |
| Production frontend build | **PASS** | `npm run build`; registry prebuild check reported 17 static rules and 4 templates. Existing chunk-size and upstream `use client` warnings remain. |
| Registry-to-UI/test build check | **PASS** | Build fails if a declared registry rule lacks a mapped frontend field or test ID. |
| Playwright E2E | **UNVERIFIED** — 11 tests discovered, 0 bodies executed | `npm run test:e2e` stopped before browser launch: `scripts/e2e-backend.sh: line 13: docker: command not found`; MySQL/backend webServer could not start. |
| Alembic head and isolated SQLite migration checks | **PASS (prior run)** — 9 heads resolved, 10 roots migrated | These are isolated SQLite checks only; they do not establish MySQL compatibility. |
| Fresh MySQL migrations / existing-row preservation | **UNVERIFIED** | Docker/MySQL is unavailable in this runner. |
| Deterministic seed and `SUPER01` login | **UNVERIFIED** | `scripts/setup.ps1` now runs migrations, seed, and login verification, but requires Windows PowerShell and Docker/MySQL; it was not run here. |
| Human Lead-to-Payout UAT | **NOT RUN** | The 50 manual workbook rows remain open. |

### Before and after counts

“Passed” and “failed” below refer to executed automated assertions. “Unverified” includes browser checks whose test bodies never ran.

| Measure | Before this work | After this work |
|---|---:|---:|
| Traceability rows marked Gap or Partial | 79 | **79** |
| Backend + frontend automated assertions passed | 93 (70 + 23) | **121 (93 + 28)** |
| Automated assertion failures | 0 | **0** |
| Playwright tests discovered / executed | 11 / 0 | **11 / 0** |
| Playwright status | Unverified (browser launch blocked) | **Unverified (Docker missing; backend did not start)** |
| Manual UAT cases not run | 50 | **50** |

The new registry tests cover 17 static rules and four rule templates. They do **not** close the remaining 79 traceability rows. The workbook carries the individual rule IDs, test mapping, evidence, status, and manual execution columns.

## Changes completed

- Added one machine-readable registry at `backend/app/shared/rules/rule_registry.json`, with executable check functions and label, field, tab, severity, workflow step, and test ID metadata. A compatibility import remains under LOS services.
- Wired Application readiness, Sales Submission, section completion, and selected product-policy checks through the registry evaluator/check functions. Added dynamic registry expansion from configured mandatory sections, product fields, and required documents.
- Added `/api/branches/{branch}/cases/{number}/readiness`. Submission uses the same evaluator and returns field-specific missing items. The UI uses this response; an empty, failed, or unavailable readiness response displays an error and disables submit instead of showing `0 / 0 complete`.
- Added a regression test where employment data is absent: **Employer name** appears as `Missing` and maps to the Financial tab field. The Financial section already has an employer-name input; actual browser focus behavior remains unverified because E2E could not start.
- Added summary fallbacks for requested amount, tenure, and product values when the case header fields are absent.
- Added the document-category options fix for Aadhaar, PAN, Address Proof, Photograph, Salary Slips, and Employment ID. This was already implemented in the earlier fix and has a UI test assertion in `frontend/e2e/case-detail-shell.spec.js`; its browser execution remains unverified in this runner.
- Added Windows PowerShell setup/migration and test/E2E entry points, deterministic E2E backend setup, and Playwright webServer configuration. The scripts have not been executed under PowerShell in this environment.
- Updated README and the UAT workbook/report artifacts.
- Corrected two stale test expectations without relaxing validation: legacy `login_fee` is archived as `SUPERSEDED`; the product fee fixture now uses supported `DISBURSAL_DEDUCTION`.

## Open gaps and defects

There are no failed assertions in the suites that ran. The following evidence gaps remain; the “79” count is the workbook’s count of rows marked Gap or Partial, not 79 confirmed production bugs.

| Severity | Remaining gap | Current evidence / next action |
|---|---|---|
| **Blocker** | Complete Lead-to-Payout happy path and one negative browser flow for every stage | 11 specs are discoverable, but 0 test bodies ran. Add/finish real-user Playwright coverage and execute on a Windows runner with Docker/MySQL and Chromium. |
| **Blocker** | Fresh MySQL 8 migrations, seed/login, and upgrade preserving rows in an existing DB copy | Current migration evidence is SQLite-only. Run the exact PowerShell setup and upgrade scripts against fresh and copied MySQL 8 databases; record row counts and login output. |
| **Major** | Branch isolation, branch-filtered active SM/BM selector, sourcing snapshot and reassignment audit | Add API/UI tests for active staff of selected branch, immutable snapshot display, reasoned reassignment audit, and forbidden cross-branch reads/writes. |
| **Major** | Pre-Ops reject → query → customer response → clear; KYC override, consent, TAT pause and bureau reuse | Add API and UI tests for each transition and negative condition; record audit events and verify server errors map to the exact screen. |
| **Major** | Credit policy boundaries and workflow authority | Add FOIR/score just-below/at/above cases, allocation/reallocation, deviation/approval bands, maker-checker separation on each endpoint, send-back, rejection reason, and final approval lock. |
| **Major** | Sanction expiry/re-approval, fee lock/KFS reissue, APR and rate corridor across generated artifacts | Add boundary tests for expiry and approved corridor; reconcile accepted fee breakup, KFS, sanction, agreement, schedule, and payout values. |
| **Major** | Pack/e-stamp/e-sign full lifecycle, conditional guarantor/insurance, Telugu output and immutable signed pack | Existing mock unit tests cover selected paths. Add missing conditional/language/decline/expiry/retry/re-generation tests and run the UI workflows. |
| **Major** | QC rework routing, bank verification override, payout timeout/retry/idempotency, no duplicate events, terminal read-only | Add API tests with concurrent/retry requests and event counts, plus user-visible rework routing evidence. |
| **Major** | Hold/reject/cancel reason codes at every stage; concurrent creation and double submit | Current registry includes a reason-code check and payout idempotency check, but complete endpoint/runtime and concurrency coverage is open. |
| **Major** | Endpoint-wise RBAC allow/deny, Aadhaar/PII log masking, upload validation, secrets scan | Build a route permission inventory and test both allowed and denied roles; verify redaction in captured logs and run a secrets scan. |
| **Major** | Complete central registry migration | Registry now covers Application completion and selected scalar policy/workflow rules. Other policy/workflow/maker-checker/fee/adapter checks still need conversion or explicit registry references and generated tests. Build lint covers declared rules; it cannot yet prove every source rule has been migrated. |
| **Minor** | Frontend build and dependency warnings | Build passes; chunk-size and upstream `use client` warnings remain. |
| **Minor** | Six backend dependency/deprecation warnings | Tests pass; warning cleanup is separate from functional closure. |

## Test workbook and traceability

`personal-employee-loan-uat-pack.xlsx` contains one sheet per stage, an execution sheet, traceability, open gaps, and UAT sign-off. Stage rows include manual result, actual result, tester, date, and evidence columns. Registry-generated static/template tests and the updated run status are included. A mapped test ID is not counted as passed unless its assertion ran.

## Mock-only behavior

E-stamp, e-sign, insurer submission, eNACH, bank verification/penny-drop, and payout/provider interactions are mocked or adapter-level in this run. No real provider credentials, callbacks, bank transfer, or insurer remittance were exercised.

## Exact local commands

Run these from the repository root in **Windows PowerShell** (Docker Desktop and MySQL 8 container support required):

```powershell
.\scripts\setup.ps1
.\scripts\test.ps1
.\scripts\e2e.ps1
```

To apply migrations to an already-created copied database set, use a unique prefix after setting `MYSQL_ROOT_PASSWORD` in the current PowerShell session:

```powershell
$env:MYSQL_ROOT_PASSWORD = '<local test database root password>'
.\scripts\migrate.ps1 -DatabasePrefix 'ayodhya_existing_copy'
```

Use only a disposable local copy for the existing-database preservation check. Record pre/post row counts for the migration report. The scripts' execution is still **unverified** until run on the Windows/MySQL environment.

## UAT sign-off

### Entry criteria

- [ ] Review the `development` commit and use only synthetic or masked customer data.
- [ ] Provision isolated MySQL 8 databases, secrets, mock-provider configuration, deterministic test users, branches, product/policy/fee masters, workflow, and templates.
- [ ] Run all nine Alembic roots to head; capture migration output and existing-copy before/after row counts.
- [ ] Confirm seed and login, branch isolation, roles, audit events, and a safe mock payout destination.
- [ ] Install Playwright Chromium and run `scripts/test.ps1` and `scripts/e2e.ps1` from Windows PowerShell.

### Exit criteria

- [ ] Zero Blocker defects; Major/Minor defects have approved disposition.
- [ ] Backend, frontend, build/architecture, MySQL migration, and Playwright suites are green in the target configuration.
- [ ] Human users execute the happy path and a negative path at every stage and record workbook evidence, tester, and date.
- [ ] Fee breakup, net disbursal, APR, schedule, KFS, sanction, agreement, and payout reconcile for the same application.
- [ ] Branch isolation, maker-checker, RBAC, PII masking, upload validation, retry idempotency, read-only terminal state, audit/event uniqueness, and exit reason checks are evidenced.
- [ ] Business, Credit, Operations, Finance, and Admin approve the workbook and known limitations.

### Promote to UAT

1. Review the `development` commit SHA and confirm approved configuration.
2. Deploy that SHA to isolated UAT and apply each module migration to head after an approved backup.
3. Seed synthetic users/branches and have owners approve policy, fee, document, and workflow masters.
4. Run the PowerShell suites and attach raw logs and Playwright artifacts.
5. Execute all remaining manual positive/negative cases and record actual evidence in the workbook.
6. Promote only after all exit criteria are satisfied and release approval is recorded.
