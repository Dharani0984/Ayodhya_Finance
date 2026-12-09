# Ayodhya Finance

React, FastAPI services and MySQL. Each service owns its database and migration history.

## LOS schema

Set LOS_DATABASE_URL to a MySQL SQLAlchemy URL for a provisioned LOS database.
Install backend/services/los/requirements.txt and run Alembic from backend/services/los.

- Inspect planned SQL with `alembic upgrade head --sql`.
- Apply to an isolated development database with `alembic upgrade head`.
- Check the revision with `alembic current`.

The initial downgrade removes its tables and their data. Test it on a disposable database.

Employee, role, branch and customer identifiers reference records owned by their
respective services. The LOS write API will validate those references. Application
timestamps are stored as UTC. Each loan requirement references a product version so
subsequent configuration versions can be published independently.

Identity and Customer have independent Alembic configurations under
backend/services/identity and backend/services/customer. Use IDENTITY_DATABASE_URL and
CUSTOMER_DATABASE_URL respectively. All three use the same migration dependencies.

## Project layout

- `backend/` contains FastAPI services and their MySQL migrations.
- `frontend/` is the location for the React JS application.

## Run the LOS workflow locally

Provision three MySQL 8 databases, copy backend/.env.example to backend/.env,
and enter your local database credentials and a SESSION_SECRET of at least 32
random bytes. Set DEMO_EMPLOYEE_PASSWORD to a local-only password of at least
12 characters. The API, migrations and seed load these values from backend/.env.
URL-encode reserved characters in a MySQL password when placing it in a database
URL (`@` becomes `%40`, for example), or SQLAlchemy will parse part of it as the
host name.

From the repository root:

```sh
python -m pip install -r backend/requirements.txt
python -m alembic -c backend/services/identity/alembic.ini upgrade head
python -m alembic -c backend/services/customer/alembic.ini upgrade head
python -m alembic -c backend/services/los/alembic.ini upgrade head
cd backend
python -m ayodhya.seed
python -m uvicorn ayodhya.api:app --reload
```

The LOS migration also creates the persistent Project completion checklist. Run
`python -m ayodhya.seed` after migrations to add the initial LOS, product, LMS,
Accounts, integrations, operations and go-live steps. The checklist is available
from the left navigation after employee sign-in. Any signed-in employee can view
it; only a Super Admin can change status, owner or notes. Statuses are Pending,
In progress, Completed and Blocked. Re-running the seed preserves checklist
updates already saved in the database.

Checklist items marked Completed should have reviewable evidence and an owner
sign-off. Third-party API steps remain pending until provider access, credentials
and successful end-to-end validation are available. The checklist is a delivery
tracker; it does not itself approve a production launch or authorize a loan
disbursement.

The seed can be rerun on the same local databases to fill missing sample rows and refresh the sample product field definitions. Existing employee passwords are preserved. Set RESET_DEMO_PASSWORDS=1 in backend/.env only when you want to reset demo employee passwords. In a separate terminal:

```sh
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open the Vite URL and sign in with employee code `SM001`, email
`sm@example.test`, or mobile `+910000000001` and the password you set. Create a
LAP draft, open its application ID in a new tab and submit it to Pre-Ops.
Refresh the register to see the application in the Pre-Ops count.

The current API runs in one FastAPI process and uses separate Identity, Customer
and LOS databases. CIBIL and bank statement analysis are shown as provider-ready
sections; no bureau score, bank analysis or third-party response is fabricated.
Provider endpoints and credentials must be configured when Ayodhya supplies them.
Uploaded PSR photos and loan documents are saved under backend/storage by default;
set DOCUMENT_STORAGE_PATH to move that folder. Keep it outside source control and
back it up using the organization's approved storage policy.

### Sample employees

New sample accounts use the password supplied via DEMO_EMPLOYEE_PASSWORD.

| Employee code | Role | Branch IDs |
| --- | --- | --- |
| SM001 | Sales Manager | 1 |
| SUPER01 | Super Admin | 1, 2 |
| BM001 | Branch Manager | 1, 2 |
| PREOPS001 | Pre-Ops | 1, 2 |
| SM002 | Sales Manager | 2 |
| CREDIT001 | Credit | 1, 2 |
| PRESAN001 | Pre-Sanction | 1, 2 |
| SANCTION001 | Sanction | 1, 2 |
| POSTOPS001 | Post-Ops | 1, 2 |
| DISBURSEMENT001 | Disbursement | 1, 2 |
| QC001 | Quality Check | 1, 2 |

The seed adds synthetic customer and application records, LAP Standard and
Balance Transfer products, plus configurable starter records for Micro LAP,
Business Loan, Personal Loan and Secured OD Bullet Scheme. Confirm real product
names, sub-products and policy limits with the business before using those starter
configurations operationally.

Open Employee access as SUPER01 to assign or revoke existing employees' branch
roles and view the audit log. Sign in again as the employee to reload their
assigned branches. APIs enforce branch access separately on every request.

Super Admins can open **Workflow master** to assign the supported application
sections to each workflow stage, change their display labels/order, configure
PSR sub-menu labels, edit operational sub-stages, and create custom main menus,
sub-menus, and form fields. Custom values are stored in the LOS master and custom
form data is saved per application with the current stage role checks. The same
stage ribbon and section menu design is used from Pre-Ops through QC. Workflow
transitions, application filters and document stage selection read the saved LOS
master. A save is rejected if it would remove a sub-stage still used by a live
application. The supported main-stage/action codes remain fixed so role checks
and approval controls cannot be bypassed by configuration. On an application,
the ribbon quick actions show open-query/rejected-document notifications and an
audit timeline from stage movements, section saves and document events. The gear
menu links Super Admins to workflow, product and employee access/audit setup.

Super Admins can open **Product setup** to create a draft product/sub-product
version, enter approved amount/tenure limits, configure dynamic fields and set
required application sections/documents. A draft becomes available for new LOS
applications only after both business-approval confirmations are selected and
the version is published. Published versions are immutable; create a new draft
to change a product policy. Seeded product rules are explicitly unapproved
starter settings and cannot be used for application intake until reviewed.

Sign in as PREOPS001 and open a submitted case. Enter review remarks and send
it to Credit. Credit, Pre-Sanction and Sanction roles record their respective
decisions. Post-Ops, Disbursement and QC roles can complete downstream actions.
The application records transitions and elapsed stage time. Each uploaded file
is linked to a workflow stage and sub-stage and can be verified by the assigned
stage role.
