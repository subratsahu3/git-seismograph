"""Core seismograph analysis: knowledge half-life, bus factor, and temporal coupling."""

from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Iterable

from .models import (
    AuthorStats,
    CommitRecord,
    FileSeismics,
    SeismographReport,
    TemporalCoupling,
)


@dataclass(frozen=True)
class AnalysisConfig:
    """Parameters governing decay, contributor activity, coupling, and scoring."""

    half_life_days: float = 90.0
    inactive_days: float = 90.0
    min_co_changes: int = 3
    min_coupling_jaccard: float = 0.15
    max_commit_files: int = 30
    recent_window_days: float = 30.0
    reference_ts: int | None = None

    def validate(self) -> None:
        if self.half_life_days <= 0:
            raise ValueError("half_life_days must be > 0")
        if self.inactive_days <= 0:
            raise ValueError("inactive_days must be > 0")
        if self.min_co_changes < 1:
            raise ValueError("min_co_changes must be >= 1")
        if not 0.0 <= self.min_coupling_jaccard <= 1.0:
            raise ValueError("min_coupling_jaccard must be between 0 and 1")
        if self.max_commit_files < 2:
            raise ValueError("max_commit_files must be >= 2")


def _top_module(path: str) -> str:
    """Return top-level directory name or '<root>' for root-level files."""
    if "/" not in path:
        return "<root>"
    return path.split("/", 1)[0]


def _compute_shannon_entropy(weights: Iterable[float]) -> float:
    """Return normalized Shannon entropy in [0.0, 1.0]."""
    positive = [w for w in weights if w > 0.0]
    if len(positive) <= 1:
        return 0.0
    total = sum(positive)
    if total <= 0.0:
        return 0.0
    raw_entropy = -sum((w / total) * math.log(w / total) for w in positive)
    max_entropy = math.log(len(positive))
    return raw_entropy / max_entropy if max_entropy > 0 else 0.0


def _compute_file_bus_factor(
    author_weights: dict[str, float],
    active_authors: set[str],
    total_decayed: float,
) -> int:
    """Minimum number of active authors covering >= 50% of total decayed knowledge."""
    if total_decayed <= 0.0:
        return 0
    active_weights = sorted(
        (w for aid, w in author_weights.items() if aid in active_authors and w > 0.0),
        reverse=True,
    )
    target = 0.5 * total_decayed
    cumulative = 0.0
    for idx, weight in enumerate(active_weights, start=1):
        cumulative += weight
        if cumulative >= target:
            return idx
    return 0


def _compute_repo_bus_factor(
    author_repo_weights: dict[str, float],
    active_authors: set[str],
) -> int:
    """Minimum active contributors whose removal removes >= 50% of active knowledge."""
    active_weights = sorted(
        (w for aid, w in author_repo_weights.items() if aid in active_authors and w > 0.0),
        reverse=True,
    )
    total_active = sum(active_weights)
    if total_active <= 0.0:
        return 0
    target = 0.5 * total_active
    cumulative = 0.0
    for idx, weight in enumerate(active_weights, start=1):
        cumulative += weight
        if cumulative >= target:
            return idx
    return len(active_weights)


def _risk_tier(score: float) -> str:
    if score >= 75.0:
        return "CRITICAL"
    if score >= 55.0:
        return "HIGH"
    if score >= 35.0:
        return "MODERATE"
    return "LOW"


def analyze_commits(
    commits: list[CommitRecord],
    repo_path: str | Path = ".",
    config: AnalysisConfig | None = None,
    tracked_files: set[str] | None = None,
) -> SeismographReport:
    """Compute knowledge half-life, bus-factor, and temporal-coupling seismics."""
    cfg = config or AnalysisConfig()
    cfg.validate()

    resolved_path = Path(repo_path).resolve()
    repo_name = resolved_path.name or str(resolved_path)

    now_ts = cfg.reference_ts if cfg.reference_ts is not None else int(time.time())
    if commits:
        latest_commit_ts = max(c.timestamp for c in commits)
        ref_ts = max(now_ts, latest_commit_ts) if cfg.reference_ts is None else cfg.reference_ts
    else:
        ref_ts = now_ts

    # Aggregate global author activity.
    author_commits: dict[str, int] = defaultdict(int)
    author_added: dict[str, int] = defaultdict(int)
    author_deleted: dict[str, int] = defaultdict(int)
    author_first_ts: dict[str, int] = {}
    author_last_ts: dict[str, int] = {}
    author_display: dict[str, str] = {}

    for commit in commits:
        aid = commit.author_email.lower()
        author_commits[aid] += 1
        if aid not in author_display:
            author_display[aid] = commit.author_name
        if aid not in author_first_ts or commit.timestamp < author_first_ts[aid]:
            author_first_ts[aid] = commit.timestamp
        if aid not in author_last_ts or commit.timestamp > author_last_ts[aid]:
            author_last_ts[aid] = commit.timestamp
        for ch in commit.changes:
            author_added[aid] += ch.insertions
            author_deleted[aid] += ch.deletions

    active_author_ids: set[str] = {
        aid
        for aid, last_ts in author_last_ts.items()
        if ((ref_ts - last_ts) / 86400.0) <= cfg.inactive_days
    }

    # Per-file accumulation & coupling counts.
    file_commits: dict[str, int] = defaultdict(int)
    file_churn: dict[str, int] = defaultdict(int)
    file_recent_churn: dict[str, int] = defaultdict(int)
    file_last_ts: dict[str, int] = {}
    file_undecayed_effort: dict[str, float] = defaultdict(float)
    file_author_decayed: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    coupling_file_commits: dict[str, int] = defaultdict(int)
    pair_co_changes: dict[tuple[str, str], int] = defaultdict(int)
    skipped_mega_commits = 0
    coupling_commit_total = 0

    for commit in commits:
        if not commit.changes:
            continue
        aid = commit.author_email.lower()
        age_days = max(0.0, (ref_ts - commit.timestamp) / 86400.0)
        decay_factor = 0.5 ** (age_days / cfg.half_life_days)
        is_recent = age_days <= cfg.recent_window_days

        # Deduplicate files inside a single commit while summing churn.
        per_file_churn: dict[str, int] = defaultdict(int)
        for ch in commit.changes:
            per_file_churn[ch.path] += ch.total_churn

        for fpath, churn in per_file_churn.items():
            file_commits[fpath] += 1
            file_churn[fpath] += churn
            if is_recent:
                file_recent_churn[fpath] += churn
            if fpath not in file_last_ts or commit.timestamp > file_last_ts[fpath]:
                file_last_ts[fpath] = commit.timestamp

            effort = 1.0 + math.log1p(churn)
            file_undecayed_effort[fpath] += effort
            file_author_decayed[fpath][aid] += effort * decay_factor

        unique_files = sorted(per_file_churn.keys())
        if len(unique_files) > cfg.max_commit_files:
            skipped_mega_commits += 1
        elif len(unique_files) >= 2:
            coupling_commit_total += 1
            for fpath in unique_files:
                coupling_file_commits[fpath] += 1
            for fa, fb in combinations(unique_files, 2):
                pair_co_changes[(fa, fb)] += 1

    # Ensure tracked files without visible commits in window are still represented if requested.
    all_files = set(file_commits.keys())
    if tracked_files:
        all_files |= {f for f in tracked_files if f in file_commits}

    # Build temporal couplings.
    couplings: list[TemporalCoupling] = []
    file_coupling_degree: dict[str, int] = defaultdict(int)
    file_cross_module_degree: dict[str, int] = defaultdict(int)

    for (fa, fb), co_count in pair_co_changes.items():
        if co_count < cfg.min_co_changes:
            continue
        ca = coupling_file_commits[fa]
        cb = coupling_file_commits[fb]
        union = ca + cb - co_count
        jaccard = co_count / union if union > 0 else 0.0
        if jaccard < cfg.min_coupling_jaccard:
            continue

        conf_ab = co_count / ca if ca > 0 else 0.0
        conf_ba = co_count / cb if cb > 0 else 0.0
        expected = (ca / coupling_commit_total) * (cb / coupling_commit_total) if coupling_commit_total > 0 else 0.0
        observed = co_count / coupling_commit_total if coupling_commit_total > 0 else 0.0
        lift = (observed / expected) if expected > 0 else 0.0
        cross_mod = _top_module(fa) != _top_module(fb)

        couplings.append(
            TemporalCoupling(
                file_a=fa,
                file_b=fb,
                co_change_count=co_count,
                commits_a=ca,
                commits_b=cb,
                confidence_a_to_b=round(conf_ab, 3),
                confidence_b_to_a=round(conf_ba, 3),
                jaccard_similarity=round(jaccard, 3),
                lift=round(lift, 2),
                cross_module=cross_mod,
            )
        )
        file_coupling_degree[fa] += 1
        file_coupling_degree[fb] += 1
        if cross_mod:
            file_cross_module_degree[fa] += 1
            file_cross_module_degree[fb] += 1

    couplings.sort(
        key=lambda c: (c.cross_module, c.co_change_count, c.jaccard_similarity),
        reverse=True,
    )

    # Compute per-file seismic metrics.
    max_log_churn = max((math.log1p(v) for v in file_churn.values()), default=1.0) or 1.0
    author_repo_decayed: dict[str, float] = defaultdict(float)
    author_owned_count: dict[str, int] = defaultdict(int)

    file_results: list[FileSeismics] = []
    orphaned_count = 0

    for fpath in sorted(all_files):
        decayed_map = file_author_decayed[fpath]
        total_decayed = sum(decayed_map.values())
        undecayed = file_undecayed_effort[fpath]

        for aid, w in decayed_map.items():
            author_repo_decayed[aid] += w

        retention = (100.0 * total_decayed / undecayed) if undecayed > 0 else 0.0
        retention = max(0.0, min(100.0, retention))

        active_decayed = sum(w for aid, w in decayed_map.items() if aid in active_author_ids)
        active_ratio = (active_decayed / total_decayed) if total_decayed > 0 else 0.0

        bus_factor = _compute_file_bus_factor(decayed_map, active_author_ids, total_decayed)
        entropy = _compute_shannon_entropy(decayed_map.values())

        if decayed_map:
            primary_aid = max(decayed_map.items(), key=lambda kv: kv[1])[0]
            primary_owner = f"{author_display[primary_aid]} ({primary_aid})"
            author_owned_count[primary_aid] += 1
        else:
            primary_owner = "Unknown"

        owner_shares = {
            f"{author_display[aid]} ({aid})": round(w / total_decayed, 3)
            for aid, w in sorted(decayed_map.items(), key=lambda kv: kv[1], reverse=True)[:5]
            if total_decayed > 0
        }

        last_ts = file_last_ts.get(fpath, ref_ts)
        days_since = max(0.0, (ref_ts - last_ts) / 86400.0)
        c_deg = file_coupling_degree[fpath]
        x_deg = file_cross_module_degree[fpath]

        # Seismic Risk Score (0-100)
        if bus_factor == 0:
            ownership_pts = 35.0
        elif bus_factor == 1:
            ownership_pts = 20.0 + 15.0 * (1.0 - active_ratio)
        else:
            ownership_pts = 12.0 * (1.0 - active_ratio)

        decay_pts = 25.0 * (1.0 - retention / 100.0)
        churn_norm = math.log1p(file_churn[fpath]) / max_log_churn
        aftershock_bonus = 4.0 if file_recent_churn[fpath] > 0 else 0.0
        churn_pts = min(20.0, 16.0 * churn_norm + aftershock_bonus)

        coupling_pts = min(20.0, 5.0 * x_deg + 2.5 * max(0, c_deg - x_deg))

        risk_score = round(min(100.0, ownership_pts + decay_pts + churn_pts + coupling_pts), 1)
        tier = _risk_tier(risk_score)

        reasons: list[str] = []
        if bus_factor == 0:
            orphaned_count += 1
            reasons.append(
                f"Orphaned knowledge: active authors hold only {active_ratio * 100:.0f}% of decayed ownership"
            )
        elif bus_factor == 1:
            reasons.append(f"Single point of failure (bus factor = 1, primary: {primary_owner})")

        if retention < 45.0:
            reasons.append(
                f"Severe knowledge decay ({retention:.0f}% retention; last touched {days_since:.0f}d ago)"
            )
        if x_deg > 0:
            reasons.append(f"Cross-module fault lines: coupled to {x_deg} file(s) outside its directory")
        elif c_deg >= 2:
            reasons.append(f"High evolutionary coupling ({c_deg} co-changed files)")
        if file_recent_churn[fpath] > 0 and bus_factor <= 1:
            reasons.append(f"Active aftershock: {file_recent_churn[fpath]} lines churned in last {cfg.recent_window_days:.0f}d")

        if not reasons:
            reasons.append("Healthy shared ownership and low structural coupling")

        file_results.append(
            FileSeismics(
                path=fpath,
                total_commits=file_commits[fpath],
                churn_lines=file_churn[fpath],
                recent_churn_lines=file_recent_churn[fpath],
                last_modified_ts=last_ts,
                days_since_touch=round(days_since, 1),
                knowledge_retention_score=round(retention, 1),
                active_knowledge_ratio=round(active_ratio, 3),
                primary_owner=primary_owner,
                owner_shares=owner_shares,
                bus_factor=bus_factor,
                author_entropy=round(entropy, 3),
                coupling_degree=c_deg,
                cross_module_couplings=x_deg,
                seismic_risk_score=risk_score,
                risk_tier=tier,
                fault_reasons=reasons,
            )
        )

    file_results.sort(key=lambda f: (f.seismic_risk_score, f.churn_lines), reverse=True)

    # Author summary stats.
    total_repo_decayed = sum(author_repo_decayed.values())
    authors: list[AuthorStats] = []
    for aid, count in author_commits.items():
        last_ts = author_last_ts[aid]
        days_ago = max(0.0, (ref_ts - last_ts) / 86400.0)
        share = (author_repo_decayed[aid] / total_repo_decayed) if total_repo_decayed > 0 else 0.0
        authors.append(
            AuthorStats(
                name=author_display[aid],
                email=aid,
                commits=count,
                lines_added=author_added[aid],
                lines_deleted=author_deleted[aid],
                first_commit_ts=author_first_ts[aid],
                last_commit_ts=last_ts,
                days_since_last_commit=round(days_ago, 1),
                is_active=aid in active_author_ids,
                decayed_knowledge_share=round(share, 3),
                files_owned=author_owned_count[aid],
            )
        )
    authors.sort(key=lambda a: (a.decayed_knowledge_share, a.commits), reverse=True)

    repo_bus_factor = _compute_repo_bus_factor(author_repo_decayed, active_author_ids)

    # Overall seismic index: weighted average emphasizing top-quartile hotspots.
    if file_results:
        top_n = max(1, min(len(file_results), max(5, len(file_results) // 4)))
        top_avg = sum(f.seismic_risk_score for f in file_results[:top_n]) / top_n
        all_avg = sum(f.seismic_risk_score for f in file_results) / len(file_results)
        overall_index = round(0.65 * top_avg + 0.35 * all_avg, 1)
        max_risk = file_results[0].seismic_risk_score
    else:
        overall_index = 0.0
        max_risk = 0.0

    cross_module_count = sum(1 for c in couplings if c.cross_module)

    return SeismographReport(
        repo_path=str(resolved_path),
        repo_name=repo_name,
        analyzed_at_ts=ref_ts,
        half_life_days=cfg.half_life_days,
        inactive_days=cfg.inactive_days,
        total_commits=len(commits),
        skipped_mega_commits=skipped_mega_commits,
        total_files=len(file_results),
        active_authors=len(active_author_ids),
        dormant_authors=len(author_commits) - len(active_author_ids),
        repo_bus_factor=repo_bus_factor,
        overall_seismic_index=overall_index,
        max_file_risk=max_risk,
        orphaned_file_count=orphaned_count,
        cross_module_fault_count=cross_module_count,
        files=file_results,
        couplings=couplings,
        authors=authors,
    )
