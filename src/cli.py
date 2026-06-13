"""Interactive CLI for RepoExplainer.

Usage:
    python -m src.cli /path/to/repo
    python -m src.cli /path/to/repo "How does authentication work?"

If a question is given as a second argument, runs once and prints the
result. Otherwise, drops into an interactive loop where each question
is answered in a fresh session (read-only, isolated per question).
"""

from __future__ import annotations

import asyncio
import sys

from .agent import RepoExplainerAgent


def _print_result(result) -> None:
    print("\n" + "=" * 70)
    if result.submitted_answer:
        print(result.submitted_answer)
        if result.citations:
            print("\nCitations:")
            for c in result.citations:
                print(f"  - {c}")
        if result.confidence:
            print(f"\nConfidence: {result.confidence}")
    else:
        print("(no structured answer submitted)")
        print(result.final_text)

    print("-" * 70)
    print(
        f"turns={result.num_turns} tool_calls={len(result.tool_calls)} "
        f"files_read={len(result.files_read)} duration_ms={result.duration_ms} "
        f"cost_usd={result.total_cost_usd}"
    )
    print("=" * 70 + "\n")


async def main_async(argv: list[str]) -> int:
    if not argv:
        print("Usage: python -m src.cli /path/to/repo [\"question\"]")
        return 1

    repo_path = argv[0]
    agent = RepoExplainerAgent(repo_path=repo_path)

    if len(argv) >= 2:
        question = " ".join(argv[1:])
        result = await agent.ask(question)
        _print_result(result)
        return 0

    print(f"RepoExplainer ready. Exploring: {repo_path}")
    print("Type a question, or 'exit' to quit.\n")
    while True:
        try:
            question = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            continue
        if question.lower() in ("exit", "quit"):
            break
        result = await agent.ask(question)
        _print_result(result)

    return 0


def main() -> int:
    return asyncio.run(main_async(sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
