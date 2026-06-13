# RepoExplainer

An agent, built on the **Claude Agent SDK** (Python), that explores a local
codebase and answers "how does this work?" questions -- with an eval harness
to measure answer quality, and an optimizer harness that improves the
agent's system prompt using those evals.

## Results

Real run against `sample_repo/` using `claude-haiku-4-5-20251001` for both the agent under test and the eval judge/optimizer.

### Baseline (DEFAULT_SYSTEM_PROMPT)

| case | overall | correctness | grounded | turns |
|---|---|---|---|---|
| architecture_overview | 0.00 | 0.00 | 0.00 | 16 |
| dependency_enforcement | 0.50 | 0.00 | 1.00 | 12 |
| next_up_ordering | 0.64 | 0.95 | 0.00 | 10 |
| notification_wiring | 0.00 | 0.00 | 0.00 | 5 |
| nonexistent_feature | 1.00 | 1.00 | 1.00 | 20 |
| cli_demo_flow | 0.00 | 0.00 | 0.00 | 10 |
| **mean** | **0.357** | **0.325** | **0.333** | **12.17** |

submission rate: 0.500 (3 of 6 cases never called `submit_answer`)

### After Optimization (iteration 1 accepted, iterations 2–3 rejected)

| case | overall | correctness | grounded | turns |
|---|---|---|---|---|
| architecture_overview | 0.97 | 0.95 | 1.00 | 13 |
| dependency_enforcement | 0.97 | 0.95 | 1.00 | 8 |
| next_up_ordering | 0.67 | 1.00 | 0.00 | 8 |
| notification_wiring | 0.64 | 0.95 | 0.00 | 11 |
| nonexistent_feature | 0.50 | 1.00 | 0.00 | 17 |
| cli_demo_flow | 0.64 | 0.95 | 0.00 | 12 |
| **mean** | **0.733** | **0.967** | **0.333** | **11.50** |

submission rate: 1.000 (all 6 cases called `submit_answer`)

### Summary

```
Baseline mean_overall: 0.357
Final mean_overall:    0.733
Delta:                 +0.376 (+105.4%)
```

**What the optimizer fixed:** The baseline prompt's biggest failure was that the agent would exhaust its turn budget exploring the repo and then *stop without calling `submit_answer`* — giving a score of 0 for those cases regardless of the quality of its reasoning. The winning prompt (iter 1) added an explicit instruction: *"Always call `submit_answer` before ending your response, even if the answer is that the feature does not exist."* That alone lifted submission rate from 50% → 100% and mean correctness from 0.325 → 0.967. Iterations 2 and 3 produced prompts that over-corrected (adding verbosity that caused the agent to lose track of the grounding requirement) and were rejected by the hill-climber.

The best prompt is saved at `eval_results/best_prompt.txt`. Full per-iteration JSON at `eval_results/`.

## Why a Repo Explainer

It's a clean, measurable task for an agentic system: the agent has to
*decide what to look at* (Glob/Grep to find relevant files), *read enough
to be right* (Read), and *commit to a grounded answer* (a custom
`submit_answer` tool with required citations). Each of those steps is
independently checkable, which makes the eval harness meaningful rather
than just "does it produce plausible-sounding text."

## Architecture

```
repo-explainer-agent/
├── src/
│   ├── agent.py     # RepoExplainerAgent: wraps ClaudeSDKClient/query()
│   ├── tools.py     # Custom SDK tool: submit_answer (in-process MCP server)
│   └── cli.py       # Interactive CLI: point it at any repo + ask questions
├── eval/
│   ├── cases.py     # 6 eval cases against sample_repo/ (see below)
│   ├── scorer.py    # Deterministic + LLM-judge scoring
│   └── run_eval.py  # Runs all cases, prints a summary table, writes JSON
├── optimizer/
│   └── optimize_prompt.py  # Hill-climbing loop over the system prompt
├── sample_repo/     # Small bundled Python project the agent explores
└── eval_results/    # JSON output from eval/optimizer runs (generated)
```

### The agent (`src/agent.py`, `src/tools.py`)

`RepoExplainerAgent` wraps the SDK's `query()` function. Key design choices:

- **Read-only by construction.** `allowed_tools=["Read", "Glob", "Grep", ...]`
  and `disallowed_tools=["Bash", "Write", "Edit", "WebFetch", "WebSearch"]`.
  The agent can map and explain a codebase but cannot modify it or reach the
  network -- safe to point at any repo, and keeps eval runs deterministic
  with respect to side effects.
- **One custom tool: `submit_answer(answer, citations, confidence)`**,
  defined with `@tool` and exposed via an in-process MCP server
  (`create_sdk_mcp_server`). This is the agentic-design centerpiece: instead
  of letting the agent end the turn with arbitrary prose, its final answer
  *is a tool call* with a required `citations` list. That gives the eval
  harness a structured signal ("did it answer? what does it claim supports
  that answer?") and gives the agent itself pressure to ground claims in
  files it actually opened.
- **Configurable `system_prompt`.** This isn't hardcoded -- it's a
  constructor argument specifically so the optimizer harness can swap in
  different prompt variants and re-run the same eval suite against each.
- **Multi-step reasoning is real, not scripted.** For a question like "how
  does dependency enforcement work," the agent has to: Grep for
  `is_blocked`/`DependencyError`, Read `task_manager.py` and `models.py`,
  synthesize how they interact, then call `submit_answer`. Nothing in the
  prompt tells it *which* files to read.

### The sample repo (`sample_repo/`)

A ~5-module in-memory task-management library (`Task`/`Project` models, a
`TaskManager` business-logic facade with dependency enforcement, an
in-memory `Storage`, a decoupled `NotificationDispatcher`, a CLI demo, and a
pytest suite -- all passing). Small enough to fully explore in a handful of
tool calls, but with enough real cross-module structure (dependency
enforcement spans two files; notifications are *deliberately* decoupled from
the manager) that surface-level pattern matching isn't enough to answer
correctly.

### The eval harness (`eval/`)

Six cases (`eval/cases.py`) covering four categories:

| Category | Example | What it tests |
|---|---|---|
| `architecture` | "Give me a high-level overview..." | Can it map the whole repo and describe module relationships? |
| `behavior` | "How does dependency enforcement work?" | Multi-file reasoning -- the answer requires reading `task_manager.py` *and* `models.py` |
| `behavior` | "If I call `next_up_for('alice')`..." | Can it trace exact filtering/sorting logic, not just describe the function name? |
| `behavior` | "Will notifications fire automatically on complete_task?" | Tests whether it notices `NotificationDispatcher` is *not* wired into `TaskManager` -- an easy thing to assume incorrectly |
| `behavior` | "Walk me through `python -m src.cli demo`" | Step-by-step trace through `cli.py` |
| `negative` | "How does authentication work?" | The repo has **no auth**. Tests whether the agent fabricates an answer or correctly says "this doesn't exist" |

**Scoring (`eval/scorer.py`)** combines:

- **Deterministic checks (no LLM call):**
  - `submitted`: did it call `submit_answer` at all? (if not, score = 0)
  - `cites_real_files`: do the cited paths actually exist in the repo?
  - `grounded_citations`: is every citation a file the agent actually
    `Read`? (catches hallucinated citations)
  - `cites_expected_files`: did it read/cite at least one of the files a
    correct answer should reference (skipped for the negative case)
- **LLM-judge correctness (Haiku by default):** given the question, a
  short fact-based rubric (`must_mention`), and the agent's answer, scores
  0.0-1.0 on whether the answer reflects those facts.

Per-case `overall` score = `0.5 * correctness + 0.5 * (avg of applicable
deterministic checks)`. A summary aggregates `mean_overall`,
`mean_correctness`, `submission_rate`, `mean_grounded_citations`, mean
turns, and mean cost across all cases.

### The optimizer harness (`optimizer/optimize_prompt.py`)

A small hill-climbing loop, intentionally simple and cheap:

1. Run the eval suite with the current-best system prompt -> baseline.
2. Feed the **full per-case breakdown** (correctness scores, judge
   rationales, grounding stats, answer previews) to Haiku and ask it to
   propose a revised system prompt addressing the specific failures.
3. Run the eval suite with the candidate prompt.
4. Keep the candidate only if `mean_overall` improved; otherwise discard
   and retry from the current best next iteration.
5. Repeat for `--iterations` rounds (default 3).

Outputs to `eval_results/`: `baseline.json`, `iter_N.json` for each
iteration, `optimization_log.json` (every prompt + score, with
accept/reject), and `best_prompt.txt` (the winning prompt).

This loop is deliberately **feedback-driven rather than blind** -- the
optimizer model sees *why* each case scored the way it did (e.g. "judge
said: the answer didn't mention that complete_task also checks
is_blocked") and can target that specific gap.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # then fill in ANTHROPIC_API_KEY
export $(grep -v '^#' .env | xargs)   # or use direnv/python-dotenv
```

The Agent SDK bundles the Claude Code CLI binary with the pip package, so
no separate Node/CLI install is required.

**Cost control:** pass `--model claude-haiku-4-5-20251001` to
`run_eval`/`optimize_prompt` to run the *agent under test* on Haiku. The
eval judge and optimizer already default to Haiku
(`EXPLAINER_JUDGE_MODEL` / `EXPLAINER_OPTIMIZER_MODEL` env vars to override).

## Running it

### Interactive: ask the agent about any repo

```bash
python -m src.cli ./sample_repo
> How does dependency enforcement work?
```

Or one-shot:

```bash
python -m src.cli ./sample_repo "How does dependency enforcement work?"
```

Point it at any other local repo -- it only needs `Read`/`Glob`/`Grep`
access to `cwd`.

### Run the eval suite

```bash
python -m eval.run_eval
python -m eval.run_eval --model claude-haiku-4-5-20251001 --out eval_results/haiku_baseline.json
```

Prints a per-case table (`overall`, `correctness`, `grounded`, `turns`) and
a summary of means.

### Run the optimizer

```bash
python -m optimizer.optimize_prompt --iterations 3 --agent-model claude-haiku-4-5-20251001
```

Prints a baseline summary, then each iteration's candidate summary and
accept/reject decision, then a final before/after comparison:

```
==================================================
OPTIMIZATION COMPLETE
==================================================
Baseline mean_overall: 0.XXX
Final mean_overall:    0.YYY
Delta:                 +0.ZZZ (+N.N%)

Best prompt written to eval_results/best_prompt.txt
Full log written to eval_results/optimization_log.json
```

## What "good" means here

A high-scoring run is one where the agent: (1) always calls
`submit_answer` (never just trails off in prose), (2) only cites files it
actually opened, (3) reads the specific files relevant to *this* question
rather than dumping the whole repo into context, (4) on the negative case,
clearly states the feature doesn't exist rather than inventing one, and (5)
the LLM judge agrees the answer covers the key facts. The optimizer's job is
to push the system prompt toward all five without inflating turn count/cost.

## Notes on running this yourself

- All eval/optimizer runs make real API calls and cost real (small) money.
  With Haiku as both the agent-under-test and the judge/optimizer, a full
  baseline + 3-iteration optimization run (6 cases x 5 runs = 30 agent
  calls + ~24 judge/optimizer calls) is inexpensive and fits comfortably
  within free starter credits.
- Eval cases are deliberately answerable from `sample_repo/` alone with
  Read/Glob/Grep -- a correctly-behaving agent never needs Bash or network
  access, which the agent doesn't have anyway.
