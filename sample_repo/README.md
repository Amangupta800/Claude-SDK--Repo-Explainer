# taskflow (sample project)

A tiny in-memory task management library. This exists purely as a
**target codebase** for the Repo Explainer agent in the parent
project -- it is intentionally small (5 modules) but has enough real
structure (data models, a business-logic layer, storage, notifications,
a CLI, and tests) to exercise an agent's ability to map architecture
and answer "how does X work?" questions.

## Layout

- `src/models.py` -- `Task`, `Project`, `TaskStatus`, `Priority` dataclasses/enums.
- `src/storage.py` -- in-memory `Storage` class (save/get/list tasks & projects).
- `src/task_manager.py` -- `TaskManager`, the business-logic facade. Enforces
  dependency rules (a task can't start or complete while its dependencies
  aren't `DONE`).
- `src/notifications.py` -- `NotificationDispatcher`, a simple pub/sub for
  task lifecycle events. Decoupled from `TaskManager` on purpose.
- `src/cli.py` -- a `demo` command that seeds a small project and prints
  each assignee's "next up" queue.
- `tests/test_task_manager.py` -- pytest suite covering dependency
  enforcement and the `next_up_for` ordering logic.

## Running

```bash
python -m src.cli demo
python -m pytest tests/
```
