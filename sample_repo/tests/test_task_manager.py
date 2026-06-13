"""Tests for TaskManager dependency enforcement and queries."""

import pytest

from src.models import Priority, TaskStatus
from src.storage import Storage
from src.task_manager import DependencyError, TaskManager


@pytest.fixture
def manager():
    return TaskManager(Storage())


def test_create_task_defaults(manager):
    task = manager.create_task("t1", "Write docs", project_id="p1")
    assert task.status == TaskStatus.TODO
    assert task.priority == Priority.MEDIUM


def test_start_task_blocked_by_dependency(manager):
    manager.create_task("t1", "Design API", project_id="p1")
    manager.create_task("t2", "Implement API", project_id="p1", depends_on=["t1"])

    with pytest.raises(DependencyError):
        manager.start_task("t2")


def test_start_task_after_dependency_done(manager):
    manager.create_task("t1", "Design API", project_id="p1")
    manager.create_task("t2", "Implement API", project_id="p1", depends_on=["t1"])

    manager.start_task("t1")
    manager.complete_task("t1")

    started = manager.start_task("t2")
    assert started.status == TaskStatus.IN_PROGRESS


def test_next_up_excludes_blocked_tasks(manager):
    manager.create_task("t1", "Design API", project_id="p1", assignee="alice")
    manager.create_task(
        "t2", "Implement API", project_id="p1", assignee="alice",
        depends_on=["t1"], priority=Priority.HIGH,
    )
    manager.create_task("t3", "Write tests", project_id="p1", assignee="alice", priority=Priority.LOW)

    next_up = manager.next_up_for("alice")
    next_ids = [t.id for t in next_up]

    assert "t2" not in next_ids  # blocked by t1
    # t1 (MEDIUM) and t3 (LOW) are both unblocked TODOs, ordered by priority
    assert next_ids == ["t1", "t3"]


def test_next_up_orders_by_priority(manager):
    manager.create_task("t1", "Low prio", project_id="p1", assignee="bob", priority=Priority.LOW)
    manager.create_task("t2", "Urgent fix", project_id="p1", assignee="bob", priority=Priority.URGENT)
    manager.create_task("t3", "Medium task", project_id="p1", assignee="bob", priority=Priority.MEDIUM)

    next_up = manager.next_up_for("bob")
    assert [t.id for t in next_up] == ["t2", "t3", "t1"]
