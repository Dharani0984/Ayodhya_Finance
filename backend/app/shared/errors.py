"""Shared error helpers used by API modules."""
from fastapi import HTTPException


def not_found(message: str = "Not found") -> HTTPException:
    return HTTPException(status_code=404, detail=message)


def forbidden(message: str = "Access denied") -> HTTPException:
    return HTTPException(status_code=403, detail=message)
