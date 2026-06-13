"""Custom SDK tools for the Repo Explainer agent.

The agent gets Claude Code's built-in read-only tools (Read, Glob, Grep)
for exploration, plus one custom tool defined here: `submit_answer`.

`submit_answer` exists to force a structured, citable final answer.
Without it, the agent might just emit prose at the end of a turn with no
guarantee it references real files. By making the "final answer" itself
a tool call with a required `citations` field, we get:

  1. A deterministic signal for the eval harness to grab the answer +
     its citations without parsing free text.
  2. Light pressure on the model to ground claims in files it actually
     opened (citations referencing a path the agent never Read are a
     red flag the eval harness checks for).
"""

from __future__ import annotations

from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool


@tool(
    "submit_answer",
    (
        "Submit your final answer to the user's question about the codebase. "
        "Call this exactly once, after you have explored enough of the "
        "repository to answer confidently. `citations` must list the "
        "specific files (and ideally line ranges) that support your answer."
    ),
    {
        "answer": str,
        "citations": list,
        "confidence": str,
    },
)
async def submit_answer(args: dict[str, Any]) -> dict[str, Any]:
    answer = args.get("answer", "")
    citations = args.get("citations", [])
    confidence = args.get("confidence", "medium")

    citation_lines = "\n".join(f"  - {c}" for c in citations) or "  (none provided)"

    summary = (
        f"Answer recorded.\n\n{answer}\n\nCitations:\n{citation_lines}\n\n"
        f"Confidence: {confidence}"
    )
    return {"content": [{"type": "text", "text": summary}]}


def build_explainer_mcp_server():
    """Build the in-process MCP server exposing the explainer's custom tools."""
    return create_sdk_mcp_server(
        name="repo_explainer_tools",
        version="1.0.0",
        tools=[submit_answer],
    )


# Fully-qualified tool name as it appears in allowed_tools / tool_use blocks.
SUBMIT_ANSWER_TOOL = "mcp__repo_explainer_tools__submit_answer"
