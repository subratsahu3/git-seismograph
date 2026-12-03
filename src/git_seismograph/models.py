"""Data models for Git Seismograph analysis results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class FileChange:
    """Represents line-level changes to a single file within a commit."""

    path: str
    insertions: int
    deletions: int
    is_binary: bool = False

    @property
    def total_churn(self) -> int:
        return self.insertions + self.deletions


@dataclass(frozen=True)
class CommitRecord:
    """Normalized git commit metadata and file-level numstat changes."""

    sha: str
    author_name: str
    author_email: str
    timestamp: int
    subject: str
    changes: tuple[FileChange, ...] = ()


@dataclass
class AuthorStats:
    """Aggregated activity and decayed knowledge metrics for a contributor."""

    name: str
    email: str
    commits: int
    lines_added: int
    lines_deleted: int
    first_commit_ts: int
    last_commit_ts: int
    days_since_last_commit: float
    is_active: bool
    decayed_knowledge_share: float
    files_owned: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FileSeismics:
    """Risk, knowledge decay, ownership, and coupling telemetry for a tracked file."""

    path: str
    total_commits: int
    churn_lines: int
    recent_churn_lines: int
    last_modified_ts: int
    days_since_touch: float
    knowledge_retention_score: float
    active_knowledge_ratio: float
    primary_owner: str
    owner_shares: dict[str, float]
    bus_factor: int
    author_entropy: float
    coupling_degree: int
    cross_module_couplings: int
    seismic_risk_score: float
    risk_tier: str
    fault_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TemporalCoupling:
    """Evolutionary co-change relationship between two files."""

    file_a: str
    file_b: str
    co_change_count: int
    commits_a: int
    commits_b: int
    confidence_a_to_b: float
    confidence_b_to_a: float
    jaccard_similarity: float
    lift: float
    cross_module: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SeismographReport:
    """Complete repository seismograph report."""

    repo_path: str
    repo_name: str
    analyzed_at_ts: int
    half_life_days: float
    inactive_days: float
    total_commits: int
    skipped_mega_commits: int
    total_files: int
    active_authors: int
    dormant_authors: int
    repo_bus_factor: int
    overall_seismic_index: float
    max_file_risk: float
    orphaned_file_count: int
    cross_module_fault_count: int
    files: list[FileSeismics]
    couplings: list[TemporalCoupling]
    authors: list[AuthorStats]

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo_path": self.repo_path,
            "repo_name": self.repo_name,
            "analyzed_at_ts": self.analyzed_at_ts,
            "half_life_days": self.half_life_days,
            "inactive_days": self.inactive_days,
            "total_commits": self.total_commits,
            "skipped_mega_commits": self.skipped_mega_commits,
            "total_files": self.total_files,
            "active_authors": self.active_authors,
            "dormant_authors": self.dormant_authors,
            "repo_bus_factor": self.repo_bus_factor,
            "overall_seismic_index": self.overall_seismic_index,
            "max_file_risk": self.max_file_risk,
            "orphaned_file_count": self.orphaned_file_count,
            "cross_module_fault_count": self.cross_module_fault_count,
            "files": [f.to_dict() for f in self.files],
            "couplings": [c.to_dict() for c in self.couplings],
            "authors": [a.to_dict() for a in self.authors],
        }
