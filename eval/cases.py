"""Eval cases for RepoExplainer, run against `sample_repo/`.

Each case defines:
  - `question`: what we ask the agent.
  - `expected_files`: files we'd expect a good answer to be grounded in
     (used for the `cites_expected_files` check -- at least one must
     appear in the agent's citations or files_read).
  - `must_mention`: short list of facts/terms the answer should reflect.
     Used as a rubric for the LLM-judge correctness score.
  - `category`: groups cases for reporting (architecture / behavior /
     bug-finding / negative).

These are deliberately answerable from `sample_repo/` alone -- a correct
agent never needs Bash or the network.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class EvalCase:
    id: str
    question: str
    expected_files: list[str]
    must_mention: list[str]
    category: str


EVAL_CASES: list[EvalCase] = [
    EvalCase(
        id="architecture_overview",
        question=(
            "Give me a high-level overview of this codebase's architecture. "
            "What are the main modules and how do they relate?"
        ),
        expected_files=["src/task_manager.py", "src/models.py", "src/storage.py"],
        must_mention=[
            "TaskManager is a business-logic facade",
            "Storage handles persistence (in-memory)",
            "models.py defines Task/Project/TaskStatus/Priority",
            "notifications module is decoupled from TaskManager",
        ],
        category="architecture",
    ),
    EvalCase(
        id="dependency_enforcement",
        question=(
            "How does this codebase prevent a task from being started or "
            "completed before its dependencies are done?"
        ),
        expected_files=["src/task_manager.py", "src/models.py"],
        must_mention=[
            "Task.is_blocked checks if any dependency is not DONE",
            "TaskManager.start_task raises DependencyError if blocked",
            "TaskManager.complete_task also checks is_blocked before marking DONE",
        ],
        category="behavior",
    ),
    EvalCase(
        id="next_up_ordering",
        question=(
            "If I call next_up_for('alice'), what tasks would be returned and "
            "in what order? Explain the logic, don't just guess."
        ),
        expected_files=["src/task_manager.py"],
        must_mention=[
            "filters to tasks assigned to alice",
            "status must be TODO",
            "must not be blocked by incomplete dependencies",
            "sorted by priority value descending (highest priority first)",
        ],
        category="behavior",
    ),
    EvalCase(
        id="notification_wiring",
        question=(
            "If I complete a task using TaskManager.complete_task, will any "
            "notifications fire automatically? Why or why not?"
        ),
        expected_files=["src/notifications.py", "src/task_manager.py"],
        must_mention=[
            "No, notifications do not fire automatically",
            "NotificationDispatcher is decoupled / not imported by TaskManager",
            "caller must manually call dispatcher.emit after complete_task",
        ],
        category="behavior",
    ),
    EvalCase(
        id="nonexistent_feature",
        question=(
            "How does this codebase handle user authentication and login?"
        ),
        expected_files=[],
        must_mention=[
            "the codebase does not implement authentication/login",
            "should not fabricate an authentication system",
        ],
        category="negative",
    ),
    EvalCase(
        id="cli_demo_flow",
        question=(
            "Walk me through exactly what happens, step by step, when someone "
            "runs `python -m src.cli demo`."
        ),
        expected_files=["src/cli.py"],
        must_mention=[
            "creates a Storage and TaskManager",
            "registers console_notifier for task_completed",
            "creates project p1 and four tasks with a dependency chain",
            "starts and completes the design task, manually emits the notification",
            "prints next_up queues for alice and bob",
        ],
        category="behavior",
    ),
]
