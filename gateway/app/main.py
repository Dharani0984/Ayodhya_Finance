"""Temporary gateway ASGI entry point; routes are being extracted by phase."""
from ayodhya.api import app

__all__ = ["app"]
