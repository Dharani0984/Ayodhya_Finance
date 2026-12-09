"""Stable LOS interface for event consumers and other modules."""
from app.modules.los.services.branch_reference_service import handle_branch_changed_v1

__all__ = ["handle_branch_changed_v1"]
