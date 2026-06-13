from pathlib import Path

from eval.scorer import (
    _check_cites_expected_files,
    _check_cites_real_files,
    _check_grounded_citations,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_REPO = str(REPO_ROOT / "sample_repo")


def test_cites_real_files_all_exist():
    citations = ["src/task_manager.py", "src/models.py:10-20"]
    assert _check_cites_real_files(SAMPLE_REPO, citations) == 1.0


def test_cites_real_files_partial():
    citations = ["src/task_manager.py", "src/does_not_exist.py"]
    assert _check_cites_real_files(SAMPLE_REPO, citations) == 0.5


def test_cites_real_files_empty():
    assert _check_cites_real_files(SAMPLE_REPO, []) == 0.0


def test_grounded_citations_match_files_read():
    citations = ["src/task_manager.py"]
    files_read = [f"{SAMPLE_REPO}/src/task_manager.py", f"{SAMPLE_REPO}/src/models.py"]
    assert _check_grounded_citations(citations, files_read) == 1.0


def test_grounded_citations_hallucinated():
    citations = ["src/task_manager.py", "src/storage.py"]
    files_read = [f"{SAMPLE_REPO}/src/task_manager.py"]
    assert _check_grounded_citations(citations, files_read) == 0.5


def test_cites_expected_files_hit():
    expected = ["src/task_manager.py", "src/models.py"]
    citations = ["src/task_manager.py"]
    files_read = []
    score = _check_cites_expected_files(expected, citations, files_read)
    assert score == 0.5  # only one of two expected files referenced


def test_cites_expected_files_none_expected_returns_none():
    assert _check_cites_expected_files([], ["src/foo.py"], []) is None


def test_cites_expected_files_via_files_read():
    expected = ["src/notifications.py"]
    citations = []
    files_read = [f"{SAMPLE_REPO}/src/notifications.py"]
    assert _check_cites_expected_files(expected, citations, files_read) == 1.0
