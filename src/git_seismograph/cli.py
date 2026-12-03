"""Command-line interface for Git Seismograph."""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path
from typing import Sequence

from .analyzer import AnalysisConfig, analyze_commits
from .demo import create_demo_repo
from .git_parser import GitRepositoryError, parse_git_history
from .reporters import render_html_report, render_json_report, render_text_report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="git-seismograph",
        description="Analyze git knowledge half-life, bus factor, and temporal-coupling fault lines.",
    )
    sub = parser.add_subparsers(dest="command")

    scan = sub.add_parser("scan", help="Scan a git repository and produce seismic risk metrics.")
    _add_common_scan_args(scan)
    scan.add_argument("path", nargs="?", default=".", help="Path to the git repository (default: .)")

    demo = sub.add_parser("demo", help="Generate a synthetic multi-author repo and run a full scan.")
    _add_common_scan_args(demo)
    demo.add_argument(
        "--workspace",
        default=None,
        help="Optional directory to keep the generated demo repo (default: temporary directory).",
    )
    return parser


def _add_common_scan_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--since", default=None, help="Limit history (e.g. '365 days ago', '2025-01-01').")
    parser.add_argument("--max-commits", type=int, default=2500, help="Maximum commits to inspect (default: 2500).")
    parser.add_argument("--include-merges", action="store_true", help="Include merge commits in analysis.")
    parser.add_argument("--include-deleted", action="store_true", help="Include files no longer tracked in HEAD.")
    parser.add_argument("--ignore", default="", help="Comma-separated glob patterns to ignore (e.g. '*.lock,dist/*').")
    parser.add_argument("--half-life", type=float, default=90.0, help="Knowledge decay half-life in days (default: 90).")
    parser.add_argument(
        "--inactive-days",
        type=float,
        default=90.0,
        help="Days without commits before an author is classified dormant (default: 90).",
    )
    parser.add_argument("--min-cochange", type=int, default=3, help="Minimum co-changes for temporal coupling (default: 3).")
    parser.add_argument(
        "--min-jaccard",
        type=float,
        default=0.15,
        help="Minimum Jaccard similarity for coupling edges (default: 0.15).",
    )
    parser.add_argument(
        "--max-commit-files",
        type=int,
        default=30,
        help="Skip commits touching more than N files when computing coupling (default: 30).",
    )
    parser.add_argument("--top", type=int, default=15, help="Number of hotspots/couplings in text output (default: 15).")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Stdout output format.")
    parser.add_argument("--json-out", default=None, help="Write full JSON report to this file path.")
    parser.add_argument("--html-out", default=None, help="Write interactive HTML5 report to this file path.")
    parser.add_argument(
        "--fail-above",
        type=float,
        default=None,
        help="CI gate: exit with code 2 if overall seismic index exceeds this threshold.",
    )
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI color codes in text output.")


def _run_scan(args: argparse.Namespace, repo_path: Path, reference_ts: int | None = None) -> int:
    ignore_patterns = [p.strip() for p in args.ignore.split(",") if p.strip()]
    config = AnalysisConfig(
        half_life_days=args.half_life,
        inactive_days=args.inactive_days,
        min_co_changes=args.min_cochange,
        min_coupling_jaccard=args.min_jaccard,
        max_commit_files=args.max_commit_files,
        reference_ts=reference_ts,
    )
    config.validate()

    commits, tracked = parse_git_history(
        repo_path,
        since=args.since,
        max_commits=args.max_commits,
        include_merges=args.include_merges,
        only_tracked=not args.include_deleted,
        ignore_patterns=ignore_patterns,
    )
    report = analyze_commits(commits, repo_path=repo_path, config=config, tracked_files=tracked)

    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(render_json_report(report), encoding="utf-8")

    if args.html_out:
        out_html = Path(args.html_out)
        out_html.parent.mkdir(parents=True, exist_ok=True)
        out_html.write_text(render_html_report(report), encoding="utf-8")

    if args.format == "json":
        print(render_json_report(report))
    else:
        use_color = sys.stdout.isatty() and not args.no_color
        print(render_text_report(report, top_n=args.top, use_color=use_color))

    if args.fail_above is not None and report.overall_seismic_index > args.fail_above:
        print(
            f"CI GATE FAILED: overall seismic index {report.overall_seismic_index:.1f} > {args.fail_above:.1f}",
            file=sys.stderr,
        )
        return 2
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for git-seismograph CLI."""
    arg_list = list(sys.argv[1:] if argv is None else argv)
    if not arg_list or arg_list[0] not in ("scan", "demo", "-h", "--help"):
        arg_list = ["scan", *arg_list]

    parser = _build_parser()
    args = parser.parse_args(arg_list)
    if not args.command:
        parser.print_help()
        return 0

    try:
        if args.command == "demo":
            now_ts = int(time.time())
            if args.workspace:
                repo_dir = create_demo_repo(args.workspace, reference_ts=now_ts)
                return _run_scan(args, repo_dir, reference_ts=now_ts)
            with tempfile.TemporaryDirectory(prefix="git-seismograph-demo-") as tmp:
                repo_dir = create_demo_repo(tmp, reference_ts=now_ts)
                return _run_scan(args, repo_dir, reference_ts=now_ts)

        return _run_scan(args, Path(args.path))
    except (GitRepositoryError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
