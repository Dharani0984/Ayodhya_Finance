# Personal / Employee Loan UAT execution report

**Branch:** `development`  
**Execution date:** 2026-12-12  
**Decision:** **UAT sign-off is not ready.** Automated backend, component, build, and isolated SQLite migration checks passed. The full UI journey, manual paths, fresh seeded login, and target MySQL migration remain unverified.

## What was run

| Suite | Result | Evidence |
|---|---:|---|
| Backend/API pytest | PASS — 70 passed, 0 failed, 6 subtests passed, 6 warnings | `python -m pytest -q` |
| Frontend component tests | PASS — 23 passed in 6 files | `npm test` |
| Production frontend build | PASS | `npm run build`; Vite reported existing chunk-size and upstream `use client` warnings |
| Alembic head resolution | PASS — 9 configs | Individual Alembic configuration head checks |
| Fresh isolated SQLite migration smoke | PASS — 10 roots | identity, customer, LOS, identity_org, audit, masters, notification, documents, insurance, product_policy |
| Playwright UI suite | BLOCKED / UNVERIFIED — 11 launch failures, 0 test bodies executed | Every spec failed before its body because Playwright Chromium was missing at `/home/agent/.cache/ms-playwright/chromium_headless_shell-1259/chrome-headless-shell-linux64/chrome-headless-shell`; the alternate system Chromium wrapper also points to a missing binary. These are runner launch failures, not product-test results. |
| Fresh seed and login | UNVERIFIED | No database URL variables were configured in this runner |
| Full live Lead-to-Payout UAT | UNVERIFIED | No live UAT credentials/database or complete browser flow was available here |

Automated runs total **93 passing backend/component checks** (70 + 23), plus the passing production build and migration checks. This does not mean all 87 planned UAT cases passed: **50 manual cases were not run**, and UI cases are not counted as passes.

### Results by stage

Counts below are workbook test cases grouped by their last execution result. “NOT RUN” cases are planned manual execution rows.

| Stage | Cases | PASS | UNVERIFIED | NOT RUN |
|---|---:|---:|---:|---:|
| Lead | 9 | 5 | 1 | 3 |
| Application | 10 | 3 | 1 | 6 |
| Pre-Ops | 9 | 2 | 0 | 7 |
| Credit | 10 | 4 | 1 | 5 |
| Pre-Sanction | 5 | 2 | 0 | 3 |
| Sanction | 14 | 6 | 1 | 7 |
| Post-Ops | 13 | 6 | 0 | 7 |
| QC | 5 | 1 | 0 | 4 |
| Disbursal | 12 | 3 | 1 | 8 |
| **Total** | **87** | **32** | **5** | **50** |

The stage PASS labels reflect evidence from mapped tests where present, not completion of every scenario in that stage. A stage containing NOT RUN cases is not stage-certified.

### Results by module

| Module / check group | Result |
|---|---|
| LOS / application, credit and post-sanction backend tests | 70 passed, 0 failed |
| Frontend component suite | 23 passed, 0 failed |
| Frontend production build | Passed |
| Database migration roots | 10 isolated SQLite roots passed; 9 configured Alembic heads resolved |
| Playwright/browser | 11 specs discovered; 11 failed to launch, 0 executed; unverified |
| Fresh seed/login | Unverified |
| Live end-to-end LOS / provider callbacks | Unverified |

## Stale test corrections

Two failing assertions were stale relative to current migration and validation behavior. The implementation rules were left intact.

| Test | Evidence | Correction |
|---|---|---|
| `tests/test_phase1_migrations.py` | Migration `0028_disbursal_fee_model.py` archives the legacy `login_fee` row; the resulting `SUPERSEDED` total is 7 and exactly one archived row has code `login_fee`. | Updated the expected count and added an explicit archived-login-fee assertion. |
| `tests/test_product_masters_api.py` | `ChargeInput` accepts `DISBURSAL_DEDUCTION`, `EVENT`, and `CLOSURE`; migration `0028` maps legacy `DISBURSAL` to `DISBURSAL_DEDUCTION`. | Updated fixture to use the supported `DISBURSAL_DEDUCTION` value. No validator was relaxed. |

## Traceability and coverage gaps

The workbook has **114 trace rows** covering completion configuration, application and employment fields, product/policy limits, fee and APR checks, workflow transitions, maker-checker/authority controls, document pack, insurance, security, and migration rules. Repository search did not find a dedicated machine-readable rule registry; rules are distributed among service rule modules, policy engine, workflow/migration configuration, and API guards. The matrix records those source locations and mapped test IDs.

There are **79 rows marked Gap or Partial**. The complete before/after matrix is in the workbook’s **Traceability** and **Open gaps** sheets. A “Gap” means the required automated or UAT evidence is absent; a mapped planned case ID alone does not make it tested. A “Partial” means only a narrower unit, migration, or mock path has evidence.

Highest impact untested or partially tested areas:

- Complete role-driven UI flow from fresh lead through payout and one negative path per stage.
- Active employee filtering by branch, sourcing officer snapshot/name/role, sourcing reassignment audit, and cross-branch case isolation.
- Stage readiness “Go to” paths and field-level validation behavior through the actual UI.
- Pre-Ops reject/query/response/clear loop, KYC override, negative list, consent, TAT pause, and bureau reuse window.
- Credit reallocation, FOIR/score boundaries, approval matrix, maker != checker across all actions, authority limits, send-back, and final approval lock.
- Sanction expiry and re-approval; fee lock and re-issued KFS after change; APR and approved rate corridor alignment across KFS, sanction, agreement, and payout.
- Full document language/conditional-template/signature lifecycle, signed-pack immutability, customer-confirmed health declaration, and insurer callback/remittance.
- QC rework routing, bank mismatch override, payout timeout/retry idempotency, no duplicate payout/events, and post-payout read-only behavior.
- Hold/reject/cancel reason codes at every stage; concurrency and parallel application-number uniqueness.
- Endpoint-by-endpoint RBAC allow/deny, Aadhaar/PII log masking, upload validation, and secrets scan.
- Fresh seed/login, target MySQL fresh migration, and existing production-like database upgrade preserving all rows.

## Defects and fixes

### Fixed

- Updated the two stale test expectations above, with migration and current API schema evidence. The backend suite then ran green at 70 passed, 0 failed.
- Added `scripts/test.ps1` and `scripts/e2e.ps1` to provide Windows PowerShell entry points. `scripts/test.ps1` runs pytest, frontend tests, and build; `scripts/e2e.ps1` runs the Playwright suite and supports an explicit Chromium path.
- Added workbook and README guidance with stage sheets, manual execution fields, traceability, current limitations, and sign-off steps.

### Open defects / release blockers

| Severity | Defect / gap | Status |
|---|---|---|
| Blocker | Full Lead-to-Payout browser happy path and stage-specific negative flows have not been executed. | Open; Playwright browser unavailable and current suite lacks complete flow coverage. |
| Blocker | Fresh environment seed/login and target MySQL migration have not been verified. | Open; database environment not configured. Isolated SQLite migration smoke is not a substitute. |
| Major | 79 rule rows remain Gap or Partial; key workflow, security, branch-isolation, payout, and provider callback evidence is incomplete. | Open; see workbook Traceability/Open gaps sheets. |
| Major | Human happy path and negative paths for every stage are not signed off. | Open; 50 manual cases remain NOT RUN. |
| Minor | Frontend build emits chunk-size and upstream `use client` warnings. | Open; build succeeds. |
| Minor | Six backend test warnings remain. | Open; tests pass. |

## Mock-only behavior and limitations

- E-stamp, e-sign, insurer submission, and payout/provider interactions exercised in this repository are mock or adapter-level behavior unless a deployment has separately configured a real provider. No provider credentials or callbacks were exercised in this run.
- The migration smoke used isolated SQLite databases. It does not establish MySQL compatibility or production data preservation.
- No business validation or completion rule was removed or weakened to make tests pass.
- Browser test failures to launch are reported as **UNVERIFIED**, not product passes or product failures.

## UAT sign-off checklist

### Entry criteria

- [ ] Promote the reviewed `development` commit to a UAT environment with approved configuration and masked test data.
- [ ] Configure isolated UAT databases and provider adapters in mock mode; run every module database migration to head.
- [ ] Seed deterministic branch, active SM/BM, roles, product/policy/fee masters, workflow, templates, and test users through supported seed/admin paths.
- [ ] Confirm login, branch access, audit events, and safe test payout destination before execution.
- [ ] Install a supported Playwright Chromium browser in CI/runner and run `scripts/test.ps1` and `scripts/e2e.ps1` from Windows PowerShell.

### Exit criteria

- [ ] Zero Blocker defects and approved disposition for each Major/Minor defect.
- [ ] All automated backend, component, build, architecture, migration, and Playwright tests green in the target UAT configuration.
- [ ] Human tester completes the happy path and a negative path at each stage, recording result, actual behavior, tester, date, and evidence in each workbook stage sheet.
- [ ] Fee breakup, net disbursal, APR, schedule, KFS, sanction, agreement, and payout reconcile for the same application.
- [ ] RBAC, branch isolation, maker-checker, PII masking, idempotent retry, terminal read-only, audit/event uniqueness, and cancellation/exit checks are evidenced.
- [ ] Product owner and operations approve the completed workbook and known limitations.

### Promote-to-UAT steps

1. Review the `development` commit and the workbook/report; resolve conflicts and confirm the exact commit SHA.
2. Deploy that SHA to the isolated UAT environment and apply module database migrations using the UAT database URLs.
3. Run deterministic seed/setup using the supported application setup flow; verify user login and branch/role assignments.
4. Run `scripts/test.ps1` and `scripts/e2e.ps1`; attach logs and the browser report to the workbook.
5. Execute the remaining manual positive and negative cases; do not mark a case passed without observed evidence.
6. Obtain business/operations sign-off after all exit criteria are met; then promote using the organization’s approved release process.

## Artifacts

- `personal-employee-loan-uat-pack.xlsx` — one sheet per stage, execution summary, rule-to-test traceability, open gaps, and sign-off checklist.
- `execution-summary.json` — machine-readable test run totals and environment limitations.
- `scripts/test.ps1`, `scripts/e2e.ps1` — Windows PowerShell entry points.
