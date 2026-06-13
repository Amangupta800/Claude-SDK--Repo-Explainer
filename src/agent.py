"""RepoExplainer: an agent that maps a local codebase's architecture and
answers "how does this work?" questions, built on the Claude Agent SDK.

Design notes
------------
- The agent is read-only: it's restricted to Read, Glob, and Grep (plus
  its own `submit_answer` tool). It cannot Write, Edit, or run Bash. This
  makes it safe to point at any repo and keeps eval runs deterministic
  with respect to filesystem side effects.
- `system_prompt` is a constructor parameter (not hardcoded) specifically
  so the optimizer harness can swap in different prompt variants and
  re-run the same eval suite against each one.
- `ask()` runs one question to completion in a fresh session
  (via `query()`), which keeps eval runs independent of each other.
  `explore()` is a convenience for the open-ended "map this repo" task,
  used by the interactive CLI.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    query,
)

from .tools import SUBMIT_ANSWER_TOOL, build_explainer_mcp_server

DEFAULT_SYSTEM_PROMPT = """\
You are RepoExplainer, an expert software architect that explains local \
codebases to engineers.

You have read-only access to a codebase via Read, Glob, and Grep. You do \
NOT have Bash, Write, or Edit -- you can only inspect, not modify.

When asked a question about the codebase:
1. Use Glob and Grep to locate the relevant files before reading them in \
full. Don't guess at file contents.
2. Read the files needed to answer accurately. Prefer reading whole small \
files over many partial reads.
3. When you're confident in your answer, call `submit_answer` exactly \
once with:
   - `answer`: a clear, accurate explanation in your own words.
   - `citations`: a list of file paths (and line ranges if relevant) that \
support your answer. Only cite files you actually read.
   - `confidence`: "high", "medium", or "low".

Be concise and accurate. If the codebase doesn't contain something the \
user asks about, say so plainly rather than guessing.
"""


@dataclass
class ExplorationResult:
    """Structured outcome of a single agent run."""

    question: str
    final_text: str
    submitted_answer: str | None
    citations: list[str]
    confidence: str | None
    tool_calls: list[str] = field(default_factory=list)
    files_read: list[str] = field(default_factory=list)
    num_turns: int = 0
    duration_ms: int = 0
    total_cost_usd: float | None = None
    is_error: bool = False


class RepoExplainerAgent:
    """Wraps the Claude Agent SDK to explore and explain a local codebase."""

    def __init__(
        self,
        repo_path: str,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        model: str | None = None,
        max_turns: int = 12,
    ):
        self.repo_path = repo_path
        self.system_prompt = system_prompt
        self.model = model
        self.max_turns = max_turns

    def _build_options(self) -> ClaudeAgentOptions:
        explainer_server = build_explainer_mcp_server()
        return ClaudeAgentOptions(
            cwd=self.repo_path,
            system_prompt=self.system_prompt,
            allowed_tools=["Read", "Glob", "Grep", SUBMIT_ANSWER_TOOL],
            disallowed_tools=["Bash", "Write", "Edit", "WebFetch", "WebSearch"],
            mcp_servers={"repo_explainer_tools": explainer_server},
            permission_mode="acceptEdits",  # no-op here since edits are disallowed
            max_turns=self.max_turns,
            model=self.model,
            setting_sources=None,  # fully isolated from any local ~/.claude config
        )

    async def ask(self, question: str) -> ExplorationResult:
        """Run a single question to completion in a fresh session."""
        options = self._build_options()

        final_text_parts: list[str] = []
        tool_calls: list[str] = []
        files_read: list[str] = []
        submitted_answer: str | None = None
        citations: list[str] = []
        confidence: str | None = None
        num_turns = 0
        duration_ms = 0
        total_cost_usd: float | None = None
        is_error = False

        start = time.monotonic()

        try:
            async for message in query(prompt=question, options=options):
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            final_text_parts.append(block.text)
                        elif isinstance(block, ToolUseBlock):
                            tool_calls.append(block.name)
                            if block.name == "Read":
                                fp = block.input.get("file_path")
                                if fp:
                                    files_read.append(fp)
                            if block.name == SUBMIT_ANSWER_TOOL:
                                submitted_answer = block.input.get("answer")
                                citations = list(block.input.get("citations", []))
                                confidence = block.input.get("confidence")
                elif isinstance(message, ResultMessage):
                    num_turns = message.num_turns
                    duration_ms = message.duration_ms
                    total_cost_usd = message.total_cost_usd
                    is_error = message.is_error
        except Exception as exc:  # noqa: BLE001 - surface SDK/CLI errors as a result, not a crash
            is_error = True
            final_text_parts.append(f"[agent error] {exc}")

        elapsed_ms = duration_ms or int((time.monotonic() - start) * 1000)

        return ExplorationResult(
            question=question,
            final_text="\n".join(final_text_parts),
            submitted_answer=submitted_answer,
            citations=citations,
            confidence=confidence,
            tool_calls=tool_calls,
            files_read=files_read,
            num_turns=num_turns,
            duration_ms=elapsed_ms,
            total_cost_usd=total_cost_usd,
            is_error=is_error,
        )
