"""Optimizer harness for RepoExplainer's system prompt.

This is a small hill-climbing loop:

  1. Run the eval suite with the current-best system prompt -> baseline score.
  2. Ask a small model (Haiku by default) to propose a revised system
     prompt, given the current prompt and the specific failures from
     step 1 (low-correctness cases, missing citations, etc).
  3. Run the eval suite with the candidate prompt -> candidate score.
  4. If candidate score > best score, candidate becomes the new best.
     Otherwise, discard it and try again from the current best.
  5. Repeat for N iterations (default 3, configurable -- keep this small
     to control cost, per the challenge's guidance).

At the end, prints a before/after comparison and writes:
  - eval_results/baseline.json
  - eval_results/iter_<n>.json for each iteration
  - eval_results/best_prompt.txt -- the winning system prompt
  - eval_results/optimization_log.json -- summary of every iteration

Usage:
    python -m optimizer.optimize_prompt --iterations 3
    python -m optimizer.optimize_prompt --iterations 3 --agent-model claude-haiku-4-5-20251001
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import anthropic

from eval.run_eval import REPO_ROOT, SAMPLE_REPO, print_summary, run_eval
from eval.scorer import EvalSummary
from src.agent import DEFAULT_SYSTEM_PROMPT

OPTIMIZER_MODEL = os.environ.get("EXPLAINER_OPTIMIZER_MODEL", "claude-haiku-4-5-20251001")
RESULTS_DIR = REPO_ROOT / "eval_results"

_PROMPT_OPTIMIZER_SYSTEM = """\
You improve system prompts for a code-explanation agent ("RepoExplainer") \
built on the Claude Agent SDK. The agent has read-only tools (Read, Glob, \
Grep) and one custom tool, `submit_answer(answer, citations, confidence)`, \
which it must call exactly once to give its final answer.

You will be given:
- the CURRENT system prompt
- a per-case breakdown of an eval run against that prompt, including each \
case's correctness score, a judge rationale explaining what was \
missing/wrong, whether `submit_answer` was called, whether citations were \
grounded in files actually read, and (for some cases) which expected files \
were never read.

Your job: propose a REVISED system prompt that addresses the concrete \
failure patterns you see, while preserving what's working. Common fixes \
include: being more explicit about reading specific files before \
answering, instructing the agent to always call submit_answer even when \
something doesn't exist in the codebase (rather than ending without a \
tool call), being more careful about only citing files actually opened, \
or being more concise/avoiding speculation.

Respond with ONLY the revised system prompt text -- no preamble, no \
markdown fences, no explanation. The revised prompt must still instruct \
the agent to use Read/Glob/Grep for exploration and to call \
`submit_answer` exactly once with answer/citations/confidence.
"""


def _build_feedback(summary: EvalSummary) -> str:
    lines = []
    for cs in summary.case_scores:
        lines.append(f"- case '{cs.case_id}' (category={cs.category}):")
        lines.append(f"  correctness={cs.correctness:.2f}, submitted={cs.submitted}")
        lines.append(f"  grounded_citations={cs.grounded_citations:.2f}, "
                      f"cites_expected_files={cs.cites_expected_files}")
        lines.append(f"  judge said: {cs.judge_rationale}")
        if cs.result.submitted_answer:
            preview = cs.result.submitted_answer[:200].replace("\n", " ")
            lines.append(f"  answer preview: {preview!r}")
        else:
            preview = cs.result.final_text[:200].replace("\n", " ")
            lines.append(f"  (no submit_answer call; final text: {preview!r})")
    return "\n".join(lines)


def propose_revised_prompt(current_prompt: str, summary: EvalSummary, client: anthropic.Anthropic) -> str:
    feedback = _build_feedback(summary)
    user_content = (
        f"CURRENT SYSTEM PROMPT:\n{current_prompt}\n\n"
        f"EVAL RESULTS (mean_overall={summary.mean_overall:.3f}, "
        f"mean_correctness={summary.mean_correctness:.3f}, "
        f"submission_rate={summary.submission_rate:.3f}, "
        f"mean_grounded_citations={summary.mean_grounded_citations:.3f}):\n{feedback}"
    )

    response = client.messages.create(
        model=OPTIMIZER_MODEL,
        max_tokens=1500,
        system=_PROMPT_OPTIMIZER_SYSTEM,
        messages=[{"role": "user", "content": user_content}],
    )
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if "\n" in text:
            text = text.split("\n", 1)[1]
        text = text.rsplit("```", 1)[0]
    return text.strip()


async def _main_async() -> int:
    parser = argparse.ArgumentParser(description="Optimize RepoExplainer's system prompt via eval feedback.")
    parser.add_argument("--iterations", type=int, default=3, help="Number of optimization iterations.")
    parser.add_argument("--repo-path", default=SAMPLE_REPO, help="Repo to explore during evals.")
    parser.add_argument(
        "--agent-model", default=None,
        help="Model for the agent under test (e.g. claude-haiku-4-5-20251001 to keep costs low).",
    )
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        return 1

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    client = anthropic.Anthropic()

    print("Running baseline eval with DEFAULT_SYSTEM_PROMPT...")
    best_prompt = DEFAULT_SYSTEM_PROMPT
    best_summary = await run_eval(system_prompt=best_prompt, repo_path=args.repo_path, model=args.agent_model)
    print_summary(best_summary, label="baseline")
    with open(RESULTS_DIR / "baseline.json", "w") as f:
        json.dump(best_summary.to_dict(), f, indent=2)

    log = [
        {
            "iteration": 0,
            "label": "baseline",
            "mean_overall": best_summary.mean_overall,
            "mean_correctness": best_summary.mean_correctness,
            "submission_rate": best_summary.submission_rate,
            "mean_grounded_citations": best_summary.mean_grounded_citations,
            "accepted": True,
            "prompt": best_prompt,
        }
    ]

    for i in range(1, args.iterations + 1):
        print(f"\n--- Optimization iteration {i}/{args.iterations} ---")
        print("Proposing revised system prompt based on eval feedback...")
        candidate_prompt = propose_revised_prompt(best_prompt, best_summary, client)

        print("Running eval with candidate prompt...")
        candidate_summary = await run_eval(system_prompt=candidate_prompt, repo_path=args.repo_path, model=args.agent_model)
        print_summary(candidate_summary, label=f"iter {i} candidate")

        with open(RESULTS_DIR / f"iter_{i}.json", "w") as f:
            json.dump(candidate_summary.to_dict(), f, indent=2)

        accepted = candidate_summary.mean_overall > best_summary.mean_overall
        if accepted:
            print(f"Iteration {i}: candidate IMPROVED mean_overall "
                  f"({best_summary.mean_overall:.3f} -> {candidate_summary.mean_overall:.3f}). Accepting.")
            best_prompt = candidate_prompt
            best_summary = candidate_summary
        else:
            print(f"Iteration {i}: candidate did NOT improve mean_overall "
                  f"({candidate_summary.mean_overall:.3f} <= {best_summary.mean_overall:.3f}). Discarding.")

        log.append(
            {
                "iteration": i,
                "label": f"iter_{i}",
                "mean_overall": candidate_summary.mean_overall,
                "mean_correctness": candidate_summary.mean_correctness,
                "submission_rate": candidate_summary.submission_rate,
                "mean_grounded_citations": candidate_summary.mean_grounded_citations,
                "accepted": accepted,
                "prompt": candidate_prompt,
            }
        )

    with open(RESULTS_DIR / "optimization_log.json", "w") as f:
        json.dump(log, f, indent=2)
    with open(RESULTS_DIR / "best_prompt.txt", "w") as f:
        f.write(best_prompt)

    baseline_score = log[0]["mean_overall"]
    final_score = best_summary.mean_overall
    print("\n" + "=" * 50)
    print("OPTIMIZATION COMPLETE")
    print("=" * 50)
    print(f"Baseline mean_overall: {baseline_score:.3f}")
    print(f"Final mean_overall:    {final_score:.3f}")
    delta = final_score - baseline_score
    pct = (delta / baseline_score * 100) if baseline_score > 0 else float("inf")
    print(f"Delta:                 {delta:+.3f} ({pct:+.1f}%)")
    print(f"\nBest prompt written to {RESULTS_DIR / 'best_prompt.txt'}")
    print(f"Full log written to {RESULTS_DIR / 'optimization_log.json'}")

    return 0


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    raise SystemExit(main())
