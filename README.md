# Git Seismograph

**Live Interactive Website (24/7):** [https://subratsahu3.github.io/git-seismograph/](https://subratsahu3.github.io/git-seismograph/)

**Codebase Knowledge Half-Life, Bus-Factor & Temporal-Coupling Seismograph for Git Repositories.**

Most git analytics tools stop at commit counts and lines of code. **Git Seismograph** models *team memory decay* and *architectural fault lines*:

- **Live Browser Analyzer (GitHub Pages):** Scan any public `owner/repo` directly in your browser via the GitHub API, upload CLI `seismograph.json` reports for large/private repos, or tune half-life and coupling sliders in real time.
- **Exponential Knowledge Half-Life:** Models how human familiarity decays over time (`0.5^(age / half_life)`) weighted by change effort (`1 + ln(1 + churn)`), surfacing files whose historical complexity is no longer understood by active maintainers.
- **Orphaned Code & Bus-Factor Detection:** Classifies active vs. dormant/departed contributors and detects `bus_factor = 0` files where active maintainers hold less than 50% of decayed knowledge.
- **Cross-Module Temporal Coupling:** Mines evolutionary co-change pairs (`Jaccard`, directional confidence `A -> B` / `B -> A`, `lift`) while automatically filtering noisy formatting mega-commits and resolving git file renames (`git log -M`).
- **Zero-Dependency Interactive HTML5 Report:** Generates a single self-contained `.html` dashboard with a live force-directed fault-line network graph, searchable/sortable risk matrix, and per-file ownership inspector.
- **CI Quality Gate (`--fail-above`):** Fails CI builds (exit code `2`) if overall repository seismic risk exceeds your threshold.

## Installation

Pure Python 3.9+ standard library (zero third-party runtime dependencies; requires `git` on `PATH`):

```bash
pip install -e .
```

Or run directly from source without installing:

```bash
PYTHONPATH=src python -m git_seismograph scan .
```

## Quick Start

Try the built-in synthetic multi-author demo repository and export an interactive HTML dashboard:

```bash
git-seismograph demo --html-out seismograph-demo.html
```

Scan any local repository:

```bash
git-seismograph scan /path/to/repo \
  --half-life 90 \
  --inactive-days 90 \
  --min-cochange 3 \
  --ignore "*.lock,dist/*,node_modules/*" \
  --html-out seismograph.html \
  --json-out seismograph.json
```

Use as a CI quality gate:

```bash
git-seismograph scan . --fail-above 65
```

## How Seismic Risk Is Computed

Each tracked file receives a **Seismic Risk Score (`0–100`)** combining four structural signals:

1. **Ownership Fragility (`0–35 pts`)**: Penalizes `bus_factor = 0` (orphaned), `bus_factor = 1` (single point of failure), and low active-author ownership share.
2. **Knowledge Decay (`0–25 pts`)**: Measures `1 - retention`, comparing decayed team familiarity against total historical effort.
3. **Churn Instability & Aftershocks (`0–20 pts`)**: Log-normalized total churn plus an aftershock bonus for recent churn.
4. **Coupling Blast Radius (`0–20 pts`)**: Weighs evolutionary co-change degree, placing double weight on **cross-module** fault lines across directory boundaries.

## Run Tests

```bash
python -m pytest -v
```

## Author

Subrat Sahu ([@subratsahu3](https://github.com/subratsahu3)) — `subratsahu195@gmail.com`
