"""Persistence layer for tasks and projects.

The real project supports a SQLite-backed implementation, but this
sample repo only ships the in-memory version so the bundled example
stays dependency-free.
"""

from __future__ import annotations

from .models import Project, Task


class StorageError(Exception):
    """Raised when a requested entity does not exist."""


class Storage:
    """In-memory storage for tasks and projects.

    Not thread-safe. Intended for tests, demos, and as the default
    backend when no database is configured.
    """

    def __init__(self):
        self._tasks: dict[str, Task] = {}
        self._projects: dict[str, Project] = {}

    # -- Tasks ----------------------------------------------------------
    def save_task(self, task: Task) -> None:
        self._tasks[task.id] = task

    def get_task(self, task_id: str) -> Task:
        try:
            return self._tasks[task_id]
        except KeyError as exc:
            raise StorageError(f"No task with id {task_id!r}") from exc

    def all_tasks(self) -> dict[str, Task]:
        return dict(self._tasks)

    def delete_task(self, task_id: str) -> None:
        self._tasks.pop(task_id, None)

    # -- Projects ---------------------------------------------------------
    def save_project(self, project: Project) -> None:
        self._projects[project.id] = project

    def get_project(self, project_id: str) -> Project:
        try:
            return self._projects[project_id]
        except KeyError as exc:
            raise StorageError(f"No project with id {project_id!r}") from exc

    def all_projects(self) -> dict[str, Project]:
        return dict(self._projects)
