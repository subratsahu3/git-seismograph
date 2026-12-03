"""Git history parser using git CLI with rename resolution and ignore filtering."""

from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path
from typing import Sequence

from .models import CommitRecord, FileChange

_RECORD_SEP = "\x1e"
_FIELD_SEP = "\x1f"
_BRACE_RENAME_RE = re.compile(r"^(.*)\{([^{}]*) => ([^{}]*)\}(.*)$")


class GitRepositoryError(RuntimeError):
    """Raised when the target directory is not a valid git repository or git fails."""


def _run_git(repo_path: Path, args: Sequence[str]) -> str:
    """Execute a git command inside repo_path and return decoded stdout."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_path), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitRepositoryError("git executable not found on PATH.") from exc

    if proc.returncode != 0:
        stderr = proc.stderr.strip() or proc.stdout.strip()
        raise GitRepositoryError(f"git {' '.join(args)} failed: {stderr}")
    return proc.stdout


def _normalize_git_path(raw_path: str) -> str:
    """Unquote C-escaped git paths and normalize separators to POSIX slashes."""
    path = raw_path.strip()
    if len(path) >= 2 and path.startswith('"') and path.endswith('"'):
        path = path[1:-1]
        try:
            path = path.encode("latin-1").decode("unicode_escape")
        except UnicodeDecodeError:
            pass
    return path.replace("\\", "/")


def _parse_numstat_rename(raw_path: str) -> tuple[str | None, str]:
    """Parse git --numstat path, returning (old_path_or_None, new_path)."""
    brace_match = _BRACE_RENAME_RE.match(raw_path)
    if brace_match:
        prefix, old_mid, new_mid, suffix = brace_match.groups()
        old_path = _normalize_git_path(f"{prefix}{old_mid}{suffix}".replace("//", "/"))
        new_path = _normalize_git_path(f"{prefix}{new_mid}{suffix}".replace("//", "/"))
        return old_path, new_path

    if " => " in raw_path:
        old_part, new_part = raw_path.split(" => ", 1)
        return _normalize_git_path(old_part), _normalize_git_path(new_part)

    return None, _normalize_git_path(raw_path)


def _is_ignored(path: str, ignore_patterns: Sequence[str]) -> bool:
    """Return True if path matches any glob ignore pattern."""
    if not ignore_patterns:
        return False
    basename = path.rsplit("/", 1)[-1]
    for pattern in ignore_patterns:
        pat = pattern.strip()
        if not pat:
            continue
        if fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(basename, pat):
            return True
    return False


def get_tracked_files(repo_path: Path, ignore_patterns: Sequence[str] = ()) -> set[str]:
    """Return the set of currently tracked files in the repository."""
    out = _run_git(repo_path, ["ls-files", "-z"])
    tracked: set[str] = set()
    for raw in out.split("\x00"):
        if not raw:
            continue
        norm = _normalize_git_path(raw)
        if not _is_ignored(norm, ignore_patterns):
            tracked.add(norm)
    return tracked


def parse_git_history(
    repo_path: str | Path,
    *,
    since: str | None = None,
    max_commits: int | None = None,
    include_merges: bool = False,
    only_tracked: bool = True,
    ignore_patterns: Sequence[str] = (),
) -> tuple[list[CommitRecord], set[str]]:
    """Parse commit history and tracked files for a git repository.

    Commits are read newest-to-oldest so renames are resolved forward to each
    file's current path.
    """
    root = Path(repo_path).resolve()
    if not root.exists() or not root.is_dir():
        raise GitRepositoryError(f"Repository path does not exist: {root}")

    top_level = _run_git(root, ["rev-parse", "--show-toplevel"]).strip()
    repo_root = Path(top_level).resolve()

    # Check if repository has at least one commit (HEAD resolves).
    head_check = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if head_check.returncode != 0:
        return [], set()

    tracked_files = get_tracked_files(repo_root, ignore_patterns)

    git_args: list[str] = [
        "log",
        "-M",
        "--numstat",
        f"--pretty=format:{_RECORD_SEP}%H{_FIELD_SEP}%an{_FIELD_SEP}%ae{_FIELD_SEP}%at{_FIELD_SEP}%s{_FIELD_SEP}",
    ]
    if not include_merges:
        git_args.append("--no-merges")
    if since:
        git_args.append(f"--since={since}")
    if max_commits is not None and max_commits > 0:
        git_args.append(f"-n{max_commits}")

    raw_log = _run_git(repo_root, git_args)
    if not raw_log.strip():
        return [], tracked_files

    rename_map: dict[str, str] = {}
    commits: list[CommitRecord] = []

    for chunk in raw_log.split(_RECORD_SEP):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(_FIELD_SEP, 5)
        if len(parts) < 5:
            continue

        sha, author_name, author_email, ts_raw, subject = parts[:5]
        body = parts[5] if len(parts) > 5 else ""

        try:
            timestamp = int(ts_raw.strip())
        except ValueError:
            continue

        changes: list[FileChange] = []
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            cols = stripped.split("\t", 2)
            if len(cols) != 3:
                continue
            ins_raw, del_raw, path_raw = cols
            is_binary = ins_raw == "-" or del_raw == "-"
            insertions = 0 if is_binary else int(ins_raw)
            deletions = 0 if is_binary else int(del_raw)

            old_path, new_path = _parse_numstat_rename(path_raw)
            canonical_new = rename_map.get(new_path, new_path)
            if old_path:
                rename_map[old_path] = canonical_new

            if _is_ignored(canonical_new, ignore_patterns):
                continue
            if only_tracked and canonical_new not in tracked_files:
                continue

            changes.append(
                FileChange(
                    path=canonical_new,
                    insertions=insertions,
                    deletions=deletions,
                    is_binary=is_binary,
                )
            )

        commits.append(
            CommitRecord(
                sha=sha.strip(),
                author_name=author_name.strip() or "Unknown",
                author_email=author_email.strip().lower() or "unknown@local",
                timestamp=timestamp,
                subject=subject.strip(),
                changes=tuple(changes),
            )
        )

    return commits, tracked_files
