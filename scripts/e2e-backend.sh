#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
db_prefix="ayodhya_e2e_$(python -c 'import uuid; print(uuid.uuid4().hex[:10])')"
db_password="${MYSQL_ROOT_PASSWORD:-local_dev_root_change_me}"
demo_password="${DEMO_EMPLOYEE_PASSWORD:-LocalDevPassword123!}"
export MYSQL_ROOT_PASSWORD="$db_password"
export DEMO_EMPLOYEE_PASSWORD="$demo_password"
export RESET_DEMO_PASSWORDS=1
export SESSION_SECRET="e2e-session-secret-that-is-long-enough-2026"
export SESSION_COOKIE_SECURE=0
export INTEGRATION_ADAPTER_ENCRYPTION_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"

docker compose -f "$repo_root/infra/compose/docker-compose.yml" up -d mysql redis
for attempt in $(seq 1 60); do
  if docker compose -f "$repo_root/infra/compose/docker-compose.yml" exec -T mysql mysqladmin ping -h 127.0.0.1 -uroot "-p$db_password" >/dev/null 2>&1; then break; fi
  if [ "$attempt" -eq 60 ]; then echo "MySQL did not start" >&2; exit 1; fi
  sleep 2
done
for module in identity customer los audit product_policy documents insurance integration_adapter; do
  docker compose -f "$repo_root/infra/compose/docker-compose.yml" exec -T mysql mysql -uroot "-p$db_password" -e "CREATE DATABASE IF NOT EXISTS \`${db_prefix}_${module}\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
done
encoded_password="$(python -c 'import os,urllib.parse; print(urllib.parse.quote(os.environ["MYSQL_ROOT_PASSWORD"], safe=""))')"
export IDENTITY_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_identity"
export CUSTOMER_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_customer"
export LOS_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_los"
export AUDIT_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_audit"
export PRODUCT_POLICY_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_product_policy"
export DOCUMENTS_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_documents"
export INSURANCE_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_insurance"
export INTEGRATION_ADAPTER_DATABASE_URL="mysql+pymysql://root:${encoded_password}@127.0.0.1:3306/${db_prefix}_integration_adapter"
export MASTERS_DATABASE_URL="$LOS_DATABASE_URL"
export NOTIFICATION_DATABASE_URL="$LOS_DATABASE_URL"
export PYTHONPATH="$repo_root/backend${PYTHONPATH:+:$PYTHONPATH}"
cd "$repo_root"
for config in backend/services/identity/alembic.ini backend/services/customer/alembic.ini backend/services/los/alembic.ini backend/app/modules/audit/alembic.ini backend/app/modules/masters/alembic.ini backend/app/modules/notification/alembic.ini backend/app/modules/product_policy/alembic.ini backend/app/modules/documents/alembic.ini backend/app/modules/insurance/alembic.ini backend/app/modules/integration_adapter/alembic.ini; do
  python -m alembic -c "$config" upgrade head
done
python -m ayodhya.seed
cd "$repo_root/backend"
exec python -m uvicorn ayodhya.api:app --host 127.0.0.1 --port 8000
