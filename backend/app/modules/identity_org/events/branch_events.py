"""Identity organization event names and versioned payloads."""
from app.shared.events.contracts import BranchChangedV1

BRANCH_CHANGED = "identity.branch.changed"
BRANCH_CHANGED_VERSION = 1

__all__ = ["BranchChangedV1", "BRANCH_CHANGED", "BRANCH_CHANGED_VERSION"]
