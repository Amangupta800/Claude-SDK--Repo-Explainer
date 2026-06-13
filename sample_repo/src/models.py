"""Data models for the task management system."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class TaskStatus(Enum):
    """Lifecycle states for a task."""

    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"


class Priority(Enum):
    """Priority levels, ordered low to high."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    URGENT = 4


@dataclass
class Task:
    """A single unit of work tracked by the system.

    Tasks belong to exactly one Project (via project_id) and may depend
    on other tasks via `depends_on`. A task cannot transition to DONE
    while any of its dependencies are not DONE -- this is enforced by
    TaskManager.complete_task, not by this class itself.
    """

    id: str
    title: str
    project_id: str
    status: TaskStatus = TaskStatus.TODO
    priority: Priority = Priority.MEDIUM
    assignee: Optional[str] = None
    depends_on: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    tags: set[str] = field(default_factory=set)

    def is_blocked(self, all_tasks: dict[str, "Task"]) -> bool:
        """Return True if any dependency is not yet DONE."""
        return any(
            all_tasks[dep_id].status != TaskStatus.DONE
            for dep_id in self.depends_on
            if dep_id in all_tasks
        )


@dataclass
class Project:
    """A collection of related tasks with an owner and a name."""

    id: str
    name: str
    owner: str
    description: str = ""
    archived: bool = False
