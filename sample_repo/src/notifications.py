"""Notification hooks fired on task lifecycle events.

This module is intentionally decoupled from TaskManager: callers that
want notifications must explicitly wire a NotificationDispatcher into
their workflow and call its methods (e.g. after task_manager.complete_task()
succeeds). TaskManager itself never imports this module, to keep the
core dependency-free of any notification backend (email, Slack, etc).
"""

from __future__ import annotations

from typing import Callable

from .models import Task

Notifier = Callable[[str, Task], None]


class NotificationDispatcher:
    """Registers callbacks and fans out task events to them."""

    def __init__(self):
        self._listeners: dict[str, list[Notifier]] = {
            "task_completed": [],
            "task_started": [],
            "task_blocked": [],
        }

    def on(self, event: str, callback: Notifier) -> None:
        if event not in self._listeners:
            raise ValueError(f"Unknown event type: {event}")
        self._listeners[event].append(callback)

    def emit(self, event: str, task: Task) -> None:
        for callback in self._listeners.get(event, []):
            callback(event, task)


def console_notifier(event: str, task: Task) -> None:
    """A trivial notifier used in examples/tests: prints to stdout."""
    print(f"[notify] {event}: task {task.id!r} ({task.title!r})")
