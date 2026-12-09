"""Ayodhya Finance modular monolith application package."""
import sys

# The service is launched from ``backend`` (``app``) while tests may import via
# the repository package path (``backend.app``). Keep both names bound to one
# package instance so module singletons such as the in-process event bus agree.
sys.modules.setdefault("app", sys.modules[__name__])
