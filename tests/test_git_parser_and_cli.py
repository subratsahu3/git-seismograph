"""Integration tests spinning up real git repositories and running the CLI."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from git_seismograph.cli import main
from git_seismograph.git_parser import GitRepositoryError, parse_git_history

DAY = 86400
BASE_TS = 1_750_000_000


def _git(repo: Path, *args: str, env_extra: dict[str, str] | None = None) -> None:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )


def _commit_as(
    repo: Path,
    files: dict[str, str | bytes],
    *,
    name: str,
    email: str,
    ts: int,
    msg: str,
) -> None:
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    date = f"{ts} +0000"
    _git(
        repo,
        "commit",
        "-m",
        msg,
        "--quiet",
        env_extra={
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
            "GIT_COMMITTER_DATE": date,
        },
    )


def test_git_parser_handles_renames_ignores_and_binary_files(tmp_path: Path) -> None:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, "init", "--quiet")

    _commit_as(
        repo,
        {"old_mod.py": "print('v1')\n", "assets/logo.bin": b"\x00\x01\x02\x03", "yarn.lock": "lock\n"},
        name="Alice",
        email="alice@example.com",
        ts=BASE_TS - 200 * DAY,
        msg="initial commit",
    )

    # Rename old_mod.py -> pkg/new_mod.py and modify it.
    (repo / "pkg").mkdir()
    _git(repo, "mv", "old_mod.py", "pkg/new_mod.py")
    (repo / "pkg/new_mod.py").write_text("print('v1')\nprint('v2')\n", encoding="utf-8")
    _git(repo, "add", "-A")
    date = f"{BASE_TS - 10 * DAY} +0000"
    _git(
        repo,
        "commit",
        "-m",
        "refactor: move old_mod to pkg/new_mod",
        "--quiet",
        env_extra={
            "GIT_AUTHOR_NAME": "Bob",
            "GIT_AUTHOR_EMAIL": "bob@example.com",
            "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_NAME": "Bob",
            "GIT_COMMITTER_EMAIL": "bob@example.com",
            "GIT_COMMITTER_DATE": date,
        },
    )

    commits, tracked = parse_git_history(repo, ignore_patterns=["*.lock"])
    assert "pkg/new_mod.py" in tracked
    assert "yarn.lock" not in tracked
    assert len(commits) == 2

    # Both commits should map to the renamed canonical path pkg/new_mod.py.
    paths_per_commit = [{c.path for c in cm.changes} for cm in commits]
    assert "pkg/new_mod.py" in paths_per_commit[0]
    assert "pkg/new_mod.py" in paths_per_commit[1]
    assert any(ch.is_binary for ch in commits[1].changes if ch.path == "assets/logo.bin")


def test_non_git_directory_raises_error(tmp_path: Path) -> None:
    try:
        parse_git_history(tmp_path)
    except GitRepositoryError as exc:
        assert "not a git repository" in str(exc).lower() or "failed" in str(exc).lower()
    else:
        raise AssertionError("Expected GitRepositoryError for non-git directory")


def test_cli_demo_generates_html_json_and_respects_ci_gate(tmp_path: Path, capsys) -> None:
    html_out = tmp_path / "out" / "report.html"
    json_out = tmp_path / "out" / "report.json"

    exit_ok = main(
        [
            "demo",
            "--html-out",
            str(html_out),
            "--json-out",
            str(json_out),
            "--format",
            "json",
            "--fail-above",
            "99.9",
        ]
    )
    assert exit_ok == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["total_files"] >= 4
    assert parsed["cross_module_fault_count"] >= 1
    assert html_out.exists()
    html_text = html_out.read_text(encoding="utf-8")
    assert "Git Seismograph" in html_text
    assert "fault-canvas" in html_text
    assert json_out.exists()

    # Verify CI threshold gate returns exit code 2 when exceeded.
    exit_fail = main(["demo", "--no-color", "--fail-above", "1.0"])
    assert exit_fail == 2
