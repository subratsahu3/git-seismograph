"""Synthetic multi-author repository generator for instant demos."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def _git_commit(
    repo: Path,
    files: dict[str, str],
    *,
    author_name: str,
    author_email: str,
    timestamp: int,
    message: str,
) -> None:
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    env = os.environ.copy()
    date_str = f"{timestamp} +0000"
    env["GIT_AUTHOR_NAME"] = author_name
    env["GIT_AUTHOR_EMAIL"] = author_email
    env["GIT_AUTHOR_DATE"] = date_str
    env["GIT_COMMITTER_NAME"] = author_name
    env["GIT_COMMITTER_EMAIL"] = author_email
    env["GIT_COMMITTER_DATE"] = date_str
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", message, "--quiet"],
        check=True,
        env=env,
        capture_output=True,
    )


def create_demo_repo(target_dir: str | Path, reference_ts: int) -> Path:
    """Create a realistic sample git repo illustrating decay, bus-factor=0, and cross-module coupling."""
    repo = Path(target_dir).resolve()
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(repo), "init", "--quiet"], check=True, capture_output=True)

    day = 86400
    alice = ("Alice Vance (Departed)", "alice@example.com")
    bob = ("Bob Chen", "bob@example.com")
    carol = ("Carol Patel", "carol@example.com")

    # Old core architecture by Alice (> 200 days ago -> dormant/departed).
    _git_commit(
        repo,
        {
            "billing/settlement_engine.py": "def settle(tx):\n    return tx.amount * 100\n",
            "auth/token_signer.py": "def sign_token(uid):\n    return f'tok_{uid}'\n",
            "api/checkout.py": "def checkout(cart):\n    return {'ok': True}\n",
            "README.md": "# Demo Payment Core\n",
        },
        author_name=alice[0],
        author_email=alice[1],
        timestamp=reference_ts - 240 * day,
        message="feat: bootstrap core settlement and auth signer",
    )
    _git_commit(
        repo,
        {
            "billing/settlement_engine.py": "def settle(tx, fx=1.0):\n    fee = tx.amount * 0.029\n    return (tx.amount - fee) * fx\n",
            "billing/reconciler.py": "def reconcile(batch):\n    return sum(batch)\n",
        },
        author_name=alice[0],
        author_email=alice[1],
        timestamp=reference_ts - 210 * day,
        message="feat(billing): add FX conversion and batch reconciler",
    )

    # Cross-module temporal coupling between billing/settlement_engine.py and api/checkout.py.
    for step in range(1, 5):
        who = bob if step % 2 == 0 else carol
        _git_commit(
            repo,
            {
                "billing/settlement_engine.py": (
                    f"def settle(tx, fx=1.0, step={step}):\n"
                    f"    fee = tx.amount * 0.029\n"
                    f"    return (tx.amount - fee) * fx + step\n"
                ),
                "api/checkout.py": (
                    f"from billing.settlement_engine import settle\n"
                    f"def checkout(cart, step={step}):\n"
                    f"    return {{'ok': True, 'v': step}}\n"
                ),
            },
            author_name=who[0],
            author_email=who[1],
            timestamp=reference_ts - (45 - step * 8) * day,
            message=f"fix: sync checkout payload with settlement v{step}",
        )

    # Active shared module with healthy bus factor >= 2.
    _git_commit(
        repo,
        {"ui/dashboard.py": "def render():\n    return 'v1'\n"},
        author_name=bob[0],
        author_email=bob[1],
        timestamp=reference_ts - 10 * day,
        message="feat(ui): dashboard v1",
    )
    _git_commit(
        repo,
        {"ui/dashboard.py": "def render():\n    return 'v2'\n"},
        author_name=carol[0],
        author_email=carol[1],
        timestamp=reference_ts - 3 * day,
        message="feat(ui): dashboard v2",
    )

    return repo
