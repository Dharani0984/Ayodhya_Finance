"""In-process event bus implementing the module event interface."""
from collections import defaultdict
from typing import Callable

from pydantic import BaseModel


EventKey = tuple[str, int]
EventHandler = Callable[[BaseModel], None]


class EventBus:
    def __init__(self):
        self._handlers: dict[EventKey, list[EventHandler]] = defaultdict(list)

    def subscribe(self, name: str, version: int, handler: EventHandler) -> None:
        self._handlers[(name, version)].append(handler)

    def publish(self, name: str, version: int, payload: BaseModel) -> None:
        for handler in tuple(self._handlers.get((name, version), ())):
            handler(payload)

    def clear(self) -> None:
        """Remove subscriptions, primarily for isolated test cases."""
        self._handlers.clear()


event_bus = EventBus()
