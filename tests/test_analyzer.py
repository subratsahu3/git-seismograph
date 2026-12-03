"""Unit tests for the core seismograph knowledge-decay and coupling analyzer."""

from __future__ import annotations

import pytest

from git_seismograph.analyzer import AnalysisConfig, analyze_commits
from git_seismograph.models import CommitRecord, FileChange

DAY = 86400
REF_TS = 1_800_000_000


def _commit(
    sha: str,
    author: str,
    days_ago: float,
    changes: list[tuple[str, int, int]],
) -> CommitRecord:
    return CommitRecord(
        sha=sha,
        author_name=author.split("@")[0].title(),
        author_email=author,
        timestamp=int(REF_TS - days_ago * DAY),
        subject=f"commit {sha}",
        changes=tuple(FileChange(path=p, insertions=i, deletions=d) for p, i, d in changes),
    )


def test_knowledge_half_life_decay_and_orphaned_bus_factor() -> None:
    commits = [
        # Alice worked heavily 270 days ago (3 half-lives -> 1/8 weight, and dormant > 90d).
        _commit("c1", "alice@example.com", 270, [("core/legacy.py", 120, 10)]),
        _commit("c2", "alice@example.com", 260, [("core/legacy.py", 80, 5)]),
        # Bob owns almost all of spof.py (bus factor = 1).
        _commit("c3", "bob@example.com", 5, [("app/spof.py", 120, 20)]),
        _commit("c4", "carol@example.com", 6, [("app/spof.py", 2, 1)]),
        # Bob, Carol, and Dave actively share shared.py (bus factor = 2).
        _commit("c5", "bob@example.com", 5, [("app/shared.py", 40, 10)]),
        _commit("c6", "carol@example.com", 5, [("app/shared.py", 40, 10)]),
        _commit("c7", "dave@example.com", 5, [("app/shared.py", 40, 10)]),
    ]
    cfg = AnalysisConfig(half_life_days=90.0, inactive_days=90.0, reference_ts=REF_TS)
    report = analyze_commits(commits, repo_path="/tmp/demo", config=cfg)

    by_path = {f.path: f for f in report.files}
    legacy = by_path["core/legacy.py"]
    spof = by_path["app/spof.py"]
    shared = by_path["app/shared.py"]

    assert legacy.bus_factor == 0
    assert legacy.active_knowledge_ratio == 0.0
    assert legacy.knowledge_retention_score < 20.0
    assert report.orphaned_file_count == 1

    assert spof.bus_factor == 1
    assert shared.bus_factor == 2
    assert shared.active_knowledge_ratio == 1.0
    assert shared.knowledge_retention_score > 90.0
    assert shared.seismic_risk_score < legacy.seismic_risk_score


def test_temporal_coupling_detects_cross_module_and_skips_mega_commits() -> None:
    commits = [
        _commit("c1", "bob@example.com", 20, [("billing/calc.py", 10, 2), ("api/routes.py", 12, 3)]),
        _commit("c2", "bob@example.com", 15, [("billing/calc.py", 8, 1), ("api/routes.py", 9, 2)]),
        _commit("c3", "carol@example.com", 10, [("billing/calc.py", 6, 4), ("api/routes.py", 5, 1)]),
        # Mega-commit touching 10 files should be ignored when max_commit_files=5.
        _commit(
            "mega",
            "bob@example.com",
            5,
            [(f"misc/file_{idx}.py", 1, 1) for idx in range(10)],
        ),
    ]
    cfg = AnalysisConfig(
        min_co_changes=3,
        min_coupling_jaccard=0.5,
        max_commit_files=5,
        reference_ts=REF_TS,
    )
    report = analyze_commits(commits, repo_path="/tmp/demo", config=cfg)

    assert report.skipped_mega_commits == 1
    assert len(report.couplings) == 1
    coupling = report.couplings[0]
    assert {coupling.file_a, coupling.file_b} == {"api/routes.py", "billing/calc.py"}
    assert coupling.co_change_count == 3
    assert coupling.jaccard_similarity == 1.0
    assert coupling.cross_module is True
    assert report.cross_module_fault_count == 1


def test_invalid_config_raises_value_error() -> None:
    with pytest.raises(ValueError):
        AnalysisConfig(half_life_days=0).validate()
    with pytest.raises(ValueError):
        AnalysisConfig(min_coupling_jaccard=1.5).validate()
