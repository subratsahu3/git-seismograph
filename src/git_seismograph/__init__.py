"""Git Seismograph: codebase knowledge half-life, bus-factor, and temporal-coupling analyzer."""

from .analyzer import AnalysisConfig, analyze_commits
from .git_parser import GitRepositoryError, parse_git_history
from .models import (
    AuthorStats,
    CommitRecord,
    FileChange,
    FileSeismics,
    SeismographReport,
    TemporalCoupling,
)
from .reporters import render_html_report, render_json_report, render_text_report

__all__ = [
    "AnalysisConfig",
    "AuthorStats",
    "CommitRecord",
    "FileChange",
    "FileSeismics",
    "GitRepositoryError",
    "SeismographReport",
    "TemporalCoupling",
    "analyze_commits",
    "parse_git_history",
    "render_html_report",
    "render_json_report",
    "render_text_report",
]

__version__ = "0.1.0"
