FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
COPY backend/services/los/requirements.txt /app/backend/services/los/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt -r /app/backend/services/los/requirements.txt
COPY backend /app/backend
COPY gateway /app/gateway
COPY shared /app/shared
ENV PYTHONPATH=/app/backend:/app:/app/shared/python
CMD ["sh", "-c", "python -m alembic -c backend/services/identity/alembic.ini upgrade head && python -m alembic -c backend/services/customer/alembic.ini upgrade head && python -m alembic -c backend/services/los/alembic.ini upgrade head && python -m alembic -c backend/app/modules/audit/alembic.ini upgrade head && python -m alembic -c backend/app/modules/product_policy/alembic.ini upgrade head && python -m alembic -c backend/app/modules/masters/alembic.ini upgrade head && python -m alembic -c backend/app/modules/notification/alembic.ini upgrade head && python -m ayodhya.seed && python -m app.modules.masters.seed && uvicorn gateway.app.main:app --host 0.0.0.0 --port 8000"]
