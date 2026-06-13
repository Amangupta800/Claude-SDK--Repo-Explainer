"""Scoring logic for RepoExplainer eval runs.

Two kinds of checks, combined into a single 0-1 score per case:

1. Deterministic checks (no LLM call, fast, free):
   - `submitted`: did the agent call `submit_answer` at all?
   - `cites_real_files`: do all cited paths actually exist in the repo?
   - `grounded_citations`: is every cited file one the agent actually
     `Read` (no hallucinated citations)?
   - `cites_expected_files`: for cases with `expected_files`, did the
     agent read/cite at least one of them? (For negative cases with an
     empty `expected_files`, this check is skipped.)

2. LLM-judge check (`correctness`): a small model (default: Haiku) reads
   the question, the case's `must_mention` rubric, and the agent's
   answer, and scores 0.0-1.0 on whether the answer reflects those facts.
   This is the only check that requires an API call per case.

Final per-case score = average of all deterministic checks (each 0/1)
and the correctness score, all weighted equally. This keeps the rubric
simple and auditable -- see `score_case` for the exact weighting.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import anthropic

from eval.cases import EvalCase
from src.agent import ExplorationResult

JUDGE_MODEL = os.environ.get("EXPLAINER_JUDGE_MODEL", "claude-haiku-4-5-20251001")


@dataclass
class CaseScore:
    case_id: str
    category: str
    submitted: bool
    cites_real_files: float
    grounded_citations: float
    cites_expected_files: float | None  # None if not applicable (negative cases)
    correctness: float
    judge_rationale: str
    overall: float
    result: ExplorationResult


def _resolve_repo_path(repo_path: str, citation: str) -> Path | None:
    """Best-effort resolution of a citation string to a file under repo_path.

    Citations may include line ranges (e.g. "src/foo.py:10-20") or be
    given relative to the repo root. We strip anything after ':' and try
    relative to repo_path.
    """
    raw = citation.split(":")[0].strip()
    if not raw:
        return None
    candidate = Path(repo_path) / raw
    return candidate


def _check_cites_real_files(repo_path: str, citations: list[str]) -> float:
    if not citations:
        return 0.0
    hits = 0
    for c in citations:
        path = _resolve_repo_path(repo_path, c)
        if path is not None and path.exists():
            hits += 1
    return hits / len(citations)


def _check_grounded_citations(citations: list[str], files_read: list[str]) -> float:
    if not citations:
        return 0.0
    read_set = {Path(f).as_posix() for f in files_read}
    hits = 0
    for c in citations:
        raw = c.split(":")[0].strip()
        # Citations may be relative ("src/foo.py") while files_read are
        # absolute paths -- match on suffix.
        if any(rf.endswith(raw) for rf in read_set):
            hits += 1
    return hits / len(citations)


def _check_cites_expected_files(
    expected_files: list[str], citations: list[str], files_read: list[str]
) -> float | None:
    if not expected_files:
        return None
    referenced = {c.split(":")[0].strip() for c in citations} | {
        Path(f).as_posix() for f in files_read
    }
    hits = sum(
        1
        for expected in expected_files
        if any(r.endswith(expected) for r in referenced)
    )
    return hits / len(expected_files)


_JUDGE_SYSTEM_PROMPT = """\
You are grading the answer of a code-explanation agent. You will be given:
- a QUESTION the agent was asked about a codebase
- a list of FACTS the answer should reflect (a rubric, not exact wording)
- the agent's ANSWER

Score how well the ANSWER reflects the FACTS, from 0.0 to 1.0:
- 1.0: all facts are correctly reflected (in the agent's own words is fine)
- 0.5: about half the facts are reflected, or facts are present but vague/partly wrong
- 0.0: the answer is missing, contradicts the facts, or fabricates information

Respond ONLY with a JSON object: {"score": <float 0-1>, "rationale": "<one sentence>"}
"""


def _judge_correctness(case: EvalCase, answer: str | None, client: anthropic.Anthropic) -> tuple[float, str]:
    if not answer:
        return 0.0, "No answer was submitted."

    facts = "\n".join(f"- {f}" for f in case.must_mention)
    user_content = (
        f"QUESTION:\n{case.question}\n\n"
        f"FACTS THE ANSWER SHOULD REFLECT:\n{facts}\n\n"
        f"AGENT'S ANSWER:\n{answer}"
    )

    response = client.messages.create(
        model=JUDGE_MODEL,
        max_tokens=200,
        system=_JUDGE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_content}],
    )

    text = "".join(
        block.text for block in response.content if block.type == "text"
    ).strip()

    try:
        # Be tolerant of markdown fences.
        if text.startswith("```"):
            text = text.strip("`")
            text = text.split("\n", 1)[1] if "\n" in text else text
            text = text.rsplit("```", 1)[0]
        parsed = json.loads(text)
        score = float(parsed.get("score", 0.0))
        rationale = str(parsed.get("rationale", ""))
        score = max(0.0, min(1.0, score))
        return score, rationale
    except (json.JSONDecodeError, ValueError, KeyError):
        return 0.0, f"Judge returned unparseable output: {text[:200]!r}"


def score_case(
    case: EvalCase,
    result: ExplorationResult,
    repo_path: str,
    client: anthropic.Anthropic,
) -> CaseScore:
    submitted = result.submitted_answer is not None

    cites_real = _check_cites_real_files(repo_path, result.citations)
    grounded = _check_grounded_citations(result.citations, result.files_read)
    cites_expected = _check_cites_expected_files(
        case.expected_files, result.citations, result.files_read
    )

    correctness, rationale = _judge_correctness(case, result.submitted_answer, client)

    # Weighted average. Correctness is the most important signal; the
    # deterministic grounding checks each get an equal share of the rest.
    components = [correctness * 0.5]
    weight_remaining = 0.5
    det_checks = [c for c in (cites_real, grounded, cites_expected) if c is not None]
    if det_checks:
        per_check_weight = weight_remaining / len(det_checks)
        components.extend(c * per_check_weight for c in det_checks)
    else:
        # Negative case with no expected files / citations to check --
        # correctness alone determines the score.
        components = [correctness]

    if not submitted:
        overall = 0.0
    else:
        overall = sum(components)

    return CaseScore(
        case_id=case.id,
        category=case.category,
        submitted=submitted,
        cites_real_files=cites_real,
        grounded_citations=grounded,
        cites_expected_files=cites_expected,
        correctness=correctness,
        judge_rationale=rationale,
        overall=overall,
        result=result,
    )


@dataclass
class EvalSummary:
    case_scores: list[CaseScore] = field(default_factory=list)

    @property
    def mean_overall(self) -> float:
        if not self.case_scores:
            return 0.0
        return sum(cs.overall for cs in self.case_scores) / len(self.case_scores)

    @property
    def mean_correctness(self) -> float:
        if not self.case_scores:
            return 0.0
        return sum(cs.correctness for cs in self.case_scores) / len(self.case_scores)

    @property
    def submission_rate(self) -> float:
        if not self.case_scores:
            return 0.0
        return sum(1 for cs in self.case_scores if cs.submitted) / len(self.case_scores)

    @property
    def mean_grounded_citations(self) -> float:
        if not self.case_scores:
            return 0.0
        return sum(cs.grounded_citations for cs in self.case_scores) / len(self.case_scores)

    @property
    def mean_cost_usd(self) -> float:
        costs = [cs.result.total_cost_usd for cs in self.case_scores if cs.result.total_cost_usd is not None]
        if not costs:
            return 0.0
        return sum(costs) / len(costs)

    @property
    def mean_turns(self) -> float:
        if not self.case_scores:
            return 0.0
        return sum(cs.result.num_turns for cs in self.case_scores) / len(self.case_scores)

    def to_dict(self) -> dict:
        return {
            "mean_overall": self.mean_overall,
            "mean_correctness": self.mean_correctness,
            "submission_rate": self.submission_rate,
            "mean_grounded_citations": self.mean_grounded_citations,
            "mean_cost_usd": self.mean_cost_usd,
            "mean_turns": self.mean_turns,
            "cases": [
                {
                    "case_id": cs.case_id,
                    "category": cs.category,
                    "overall": cs.overall,
                    "correctness": cs.correctness,
                    "submitted": cs.submitted,
                    "cites_real_files": cs.cites_real_files,
                    "grounded_citations": cs.grounded_citations,
                    "cites_expected_files": cs.cites_expected_files,
                    "judge_rationale": cs.judge_rationale,
                    "num_turns": cs.result.num_turns,
                    "tool_calls": cs.result.tool_calls,
                    "files_read": cs.result.files_read,
                    "answer": cs.result.submitted_answer,
                    "citations": cs.result.citations,
                    "cost_usd": cs.result.total_cost_usd,
                }
                for cs in self.case_scores
            ],
        }
