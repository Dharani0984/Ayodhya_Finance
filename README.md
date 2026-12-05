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

Provision three empty MySQL 8 databases and set IDENTITY_DATABASE_URL,
CUSTOMER_DATABASE_URL and LOS_DATABASE_URL to their respective
`mysql+pymysql://user:password@host/database` URLs. Set SESSION_SECRET to at
least 32 random bytes, and DEMO_EMPLOYEE_PASSWORD to a local-only password of
at least 12 characters. Configure those variables in the terminal running the API.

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

Run the seed once on empty local databases. In a separate terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open the Vite URL and sign in with employee code `SM001`, email
`sm@example.test`, or mobile `+910000000001` and the password you set. Create a
LAP draft, open its application ID in a new tab and submit it to Pre-Ops.
Refresh the register to see the application in the Pre-Ops count.

The initial API runs in one FastAPI process and uses separate Identity,
Customer and LOS databases. The sample user and product are local-only.
