"""Tiny CLI for the task manager, used mainly for manual smoke-testing.

Usage:
    python -m src.cli demo

Running `demo` seeds a small project with a dependency chain and prints
out the resulting "next up" queue for each assignee -- a quick way to
sanity-check TaskManager + NotificationDispatcher wiring end to end.
"""

from __future__ import annotations

import sys

from .models import Priority
from .notifications import NotificationDispatcher, console_notifier
from .storage import Storage
from .task_manager import TaskManager


def run_demo() -> None:
    storage = Storage()
    manager = TaskManager(storage)
    dispatcher = NotificationDispatcher()
    dispatcher.on("task_completed", console_notifier)

    manager.create_project("p1", name="Launch Website", owner="alice")

    manager.create_task("design", "Design landing page", project_id="p1", assignee="alice", priority=Priority.HIGH)
    manager.create_task(
        "build", "Build landing page", project_id="p1", assignee="bob",
        priority=Priority.HIGH, depends_on=["design"],
    )
    manager.create_task(
        "deploy", "Deploy to production", project_id="p1", assignee="bob",
        priority=Priority.URGENT, depends_on=["build"],
    )
    manager.create_task("copywriting", "Write homepage copy", project_id="p1", assignee="alice", priority=Priority.MEDIUM)

    manager.start_task("design")
    manager.complete_task("design")
    dispatcher.emit("task_completed", storage.get_task("design"))

    for assignee in ("alice", "bob"):
        queue = manager.next_up_for(assignee)
        print(f"{assignee}'s next up: {[t.title for t in queue]}")


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv or argv[0] != "demo":
        print("Usage: python -m src.cli demo")
        return 1
    run_demo()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
