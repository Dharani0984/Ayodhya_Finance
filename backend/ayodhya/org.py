"""Backward-compatible import path for the modular identity_org router."""
try:  # Runtime launch from the backend directory.
    from app.modules.identity_org.api.org import create_org_router
except ModuleNotFoundError:  # Repository-root test imports.
    from backend.app.modules.identity_org.api.org import create_org_router

__all__ = ["create_org_router"]
