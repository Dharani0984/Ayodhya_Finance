"""Celery worker entry point for the modular monolith."""
import os

from celery import Celery


celery_app = Celery(
    "ayodhya",
    broker=os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0"),
    backend=os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/1"),
)
celery_app.conf.update(task_serializer="json", accept_content=["json"], result_serializer="json")


@celery_app.task(name="ayodhya.healthcheck")
def healthcheck() -> str:
    """Basic worker readiness task; business tasks are added by their owning modules."""
    return "ok"
