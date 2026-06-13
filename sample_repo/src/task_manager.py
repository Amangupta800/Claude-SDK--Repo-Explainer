"""Core orchestration logic for the task management system."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from .models import Priority, Project, Task, TaskStatus
from .storage import Storage


class DependencyError(Exception):
    """Raised when a task operation would violate a dependency constraint."""


class TaskManager:
    """Facade over Storage that enforces business rules.

    Responsibilities:
      - Create/update tasks and projects, delegating persistence to Storage.
      - Enforce that a task can only move to DONE if all of its
        dependencies are already DONE (see complete_task).
      - Provide derived views: tasks by project, overdue-style queries,
        and a simple priority-ordered "next up" queue per assignee.

    This class intentionally contains no I/O of its own; all reads and
    writes go through `self.storage`, which makes it straightforward to
    swap in an in-memory store for tests (see tests/test_task_manager.py
    in the real project) vs. a persistent one for production use.
    """

    def __init__(self, storage: Storage):
        self.storage = storage

    # ------------------------------------------------------------------
    # Project operations
    # ------------------------------------------------------------------
    def create_project(self, project_id: str, name: str, owner: str, description: str = "") -> Project:
        project = Project(id=project_id, name=name, owner=owner, description=description)
        self.storage.save_project(project)
        return project

    def archive_project(self, project_id: str) -> None:
        project = self.storage.get_project(project_id)
        project.archived = True
        self.storage.save_project(project)

    # ------------------------------------------------------------------
    # Task operations
    # ------------------------------------------------------------------
    def create_task(
        self,
        task_id: str,
        title: str,
        project_id: str,
        priority: Priority = Priority.MEDIUM,
        assignee: Optional[str] = None,
        depends_on: Optional[list[str]] = None,
    ) -> Task:
        task = Task(
            id=task_id,
            title=title,
            project_id=project_id,
            priority=priority,
            assignee=assignee,
            depends_on=depends_on or [],
        )
        self.storage.save_task(task)
        return task

    def start_task(self, task_id: str) -> Task:
        """Move a task to IN_PROGRESS.

        Raises DependencyError if the task is blocked by incomplete
        dependencies -- you can't start work that's waiting on something
        else.
        """
        task = self.storage.get_task(task_id)
        all_tasks = self.storage.all_tasks()
        if task.is_blocked(all_tasks):
            raise DependencyError(
                f"Task {task_id} is blocked by incomplete dependencies: {task.depends_on}"
            )
        task.status = TaskStatus.IN_PROGRESS
        self.storage.save_task(task)
        return task

    def complete_task(self, task_id: str) -> Task:
        """Mark a task DONE and stamp completed_at.

        This is the only place completed_at gets set. Dependents are
        NOT automatically unblocked/started -- callers must call
        start_task on dependents themselves once ready.
        """
        task = self.storage.get_task(task_id)
        all_tasks = self.storage.all_tasks()
        if task.is_blocked(all_tasks):
            raise DependencyError(
                f"Cannot complete {task_id}: blocked by {task.depends_on}"
            )
        task.status = TaskStatus.DONE
        task.completed_at = datetime.utcnow()
        self.storage.save_task(task)
        return task

    def reassign(self, task_id: str, new_assignee: str) -> Task:
        task = self.storage.get_task(task_id)
        task.assignee = new_assignee
        self.storage.save_task(task)
        return task

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def tasks_for_project(self, project_id: str) -> list[Task]:
        return [t for t in self.storage.all_tasks().values() if t.project_id == project_id]

    def next_up_for(self, assignee: str) -> list[Task]:
        """Return this assignee's unblocked TODO tasks, highest priority first.

        Tasks that are blocked by incomplete dependencies are excluded --
        they aren't actionable yet even if assigned.
        """
        all_tasks = self.storage.all_tasks()
        candidates = [
            t
            for t in all_tasks.values()
            if t.assignee == assignee
            and t.status == TaskStatus.TODO
            and not t.is_blocked(all_tasks)
        ]
        return sorted(candidates, key=lambda t: t.priority.value, reverse=True)
