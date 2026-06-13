"""Eval harness for RepoExplainer.

Runs every case in `eval/cases.py` against a RepoExplainer agent
configured with a given system prompt, scores each result, prints a
summary table, and (optionally) writes a JSON report.

Usage:
    python -m eval.run_eval
    python -m eval.run_eval --model claude-haiku-4-5-20251001
    python -m eval.run_eval --system-prompt-file optimizer/prompts/v2.txt \\
        --out eval_results/v2.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import anthropic

from eval.cases import EVAL_CASES
from eval.scorer import EvalSummary, score_case
from src.agent import DEFAULT_SYSTEM_PROMPT, RepoExplainerAgent

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_REPO = str(REPO_ROOT / "sample_repo")


async def run_eval(
    system_prompt: str,
    repo_path: str = SAMPLE_REPO,
    model: str | None = None,
    cases=EVAL_CASES,
) -> EvalSummary:
    agent = RepoExplainerAgent(repo_path=repo_path, system_prompt=system_prompt, model=model)
    client = anthropic.Anthropic()

    summary = EvalSummary()
    for case in cases:
        result = await agent.ask(case.question)
        case_score = score_case(case, result, repo_path, client)
        summary.case_scores.append(case_score)
    return summary


def print_summary(summary: EvalSummary, label: str = "") -> None:
    header = f"Eval results{f' ({label})' if label else ''}"
    print(f"\n{header}")
    print("=" * len(header))
    print(f"{'case':<28} {'overall':>8} {'correct':>8} {'grounded':>9} {'turns':>6}")
    for cs in summary.case_scores:
        print(
            f"{cs.case_id:<28} {cs.overall:>8.2f} {cs.correctness:>8.2f} "
            f"{cs.grounded_citations:>9.2f} {cs.result.num_turns:>6}"
        )
    print("-" * 65)
    print(f"mean overall:        {summary.mean_overall:.3f}")
    print(f"mean correctness:    {summary.mean_correctness:.3f}")
    print(f"submission rate:     {summary.submission_rate:.3f}")
    print(f"mean grounded cites: {summary.mean_grounded_citations:.3f}")
    print(f"mean turns:          {summary.mean_turns:.2f}")
    print(f"mean cost (usd):     ${summary.mean_cost_usd:.4f}")


async def _main_async() -> int:
    parser = argparse.ArgumentParser(description="Run the RepoExplainer eval suite.")
    parser.add_argument("--repo-path", default=SAMPLE_REPO, help="Repo to explore.")
    parser.add_argument("--model", default=None, help="Agent model override (e.g. claude-haiku-4-5-20251001).")
    parser.add_argument(
        "--system-prompt-file",
        default=None,
        help="Path to a text file containing the system prompt to use (default: built-in DEFAULT_SYSTEM_PROMPT).",
    )
    parser.add_argument("--out", default=None, help="Path to write JSON results.")
    parser.add_argument("--label", default="", help="Label for the printed summary.")
    args = parser.parse_args()

    if args.system_prompt_file:
        system_prompt = Path(args.system_prompt_file).read_text()
    else:
        system_prompt = DEFAULT_SYSTEM_PROMPT

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        return 1

    summary = await run_eval(system_prompt=system_prompt, repo_path=args.repo_path, model=args.model)
    print_summary(summary, label=args.label)

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w") as f:
            json.dump(summary.to_dict(), f, indent=2)
        print(f"\nWrote results to {args.out}")

    return 0


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    raise SystemExit(main())
