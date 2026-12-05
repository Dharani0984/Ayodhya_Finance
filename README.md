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

## Run the first LAP flow locally

Provision three MySQL 8 databases, copy backend/.env.example to backend/.env,
and enter your local database credentials and a SESSION_SECRET of at least 32
random bytes. Set DEMO_EMPLOYEE_PASSWORD to a local-only password of at least
12 characters. The API, migrations and seed load these values from backend/.env.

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

The seed can be rerun on the same local databases to fill missing sample rows. Existing records and employee passwords are preserved. Set RESET_DEMO_PASSWORDS=1 in backend/.env only when you want to reset demo employee passwords. In a separate terminal:

```sh
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open the Vite URL and sign in with employee code `SM001`, email
`sm@example.test`, or mobile `+910000000001` and the password you set. Create a
LAP draft, open its application ID in a new tab and submit it to Pre-Ops.
Refresh the register to see the application in the Pre-Ops count.

The initial API runs in one FastAPI process and uses separate Identity,
Customer and LOS databases. The sample user and product are local-only.

### Sample employees

New sample accounts use the password supplied via DEMO_EMPLOYEE_PASSWORD.

| Employee code | Role | Branch IDs |
| --- | --- | --- |
| SM001 | Sales Manager | 1 |
| SUPER01 | Super Admin | 1, 2 |
| BM001 | Branch Manager | 1, 2 |
| PREOPS001 | Pre-Ops | 1, 2 |
| SM002 | Sales Manager | 2 |

The seed adds three customers, two LAP sub-products and five sample cases.
Run it against local development databases.

Open Employee access as SUPER01 to assign or revoke existing employees' branch
roles and view the audit log. Sign in again as the employee to reload their
assigned branches. APIs enforce branch access separately on every request.

Sign in as PREOPS001 and open a submitted case. Enter review remarks and send
it to Credit. The application records the transition and elapsed stage time.
Provider checks and sanction approval remain separate stages of implementation.
