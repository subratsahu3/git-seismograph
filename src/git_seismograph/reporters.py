"""Terminal, JSON, and self-contained interactive HTML reporters."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone

from .models import SeismographReport

_TIER_COLORS = {
    "CRITICAL": "\033[91m",
    "HIGH": "\033[93m",
    "MODERATE": "\033[33m",
    "LOW": "\033[92m",
}
_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"


def _fmt_bar(score: float, width: int = 12) -> str:
    filled = max(0, min(width, round((score / 100.0) * width)))
    return "#" * filled + "-" * (width - filled)


def _c(text: str, code: str, use_color: bool) -> str:
    if not use_color:
        return text
    return f"{code}{text}{_RESET}"


def render_json_report(report: SeismographReport, indent: int = 2) -> str:
    """Serialize a SeismographReport into formatted JSON."""
    return json.dumps(report.to_dict(), indent=indent)


def render_text_report(
    report: SeismographReport,
    *,
    top_n: int = 15,
    use_color: bool = True,
) -> str:
    """Format a human-readable terminal report."""
    lines: list[str] = []
    ts_str = datetime.fromtimestamp(report.analyzed_at_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines.append(_c("=" * 78, _DIM, use_color))
    lines.append(
        _c(f" GIT SEISMOGRAPH :: {report.repo_name}", _BOLD, use_color)
        + _c(f"  ({ts_str})", _DIM, use_color)
    )
    lines.append(_c("=" * 78, _DIM, use_color))
    lines.append(
        f" Path          : {report.repo_path}\n"
        f" History       : {report.total_commits} commits analyzed "
        f"({report.skipped_mega_commits} mega-commits skipped for coupling)\n"
        f" Tracked Files : {report.total_files} | "
        f"Authors: {report.active_authors} active, {report.dormant_authors} dormant "
        f"(inactive > {report.inactive_days:.0f}d, half-life = {report.half_life_days:.0f}d)"
    )
    lines.append("")
    lines.append(_c(" [SEISMIC SUMMARY]", _BOLD, use_color))
    lines.append(
        f"   Overall Seismic Index : {report.overall_seismic_index:5.1f}/100  [{_fmt_bar(report.overall_seismic_index)}]\n"
        f"   Repo Bus Factor       : {report.repo_bus_factor} active contributor(s) hold >= 50% of active knowledge\n"
        f"   Max File Risk         : {report.max_file_risk:5.1f}/100\n"
        f"   Orphaned Files (BF=0) : {report.orphaned_file_count}\n"
        f"   Cross-Module Faults   : {report.cross_module_fault_count}"
    )

    lines.append("")
    lines.append(_c(f" [TOP {min(top_n, len(report.files))} SEISMIC HOTSPOTS]", _BOLD, use_color))
    if not report.files:
        lines.append("   No committed file history found in the selected window.")
    else:
        header = f"   {'RISK':>5}  {'TIER':<8}  {'BUS':>3}  {'RET%':>5}  {'CHURN':>6}  {'COUP':>4}  FILE"
        lines.append(_c(header, _DIM, use_color))
        for item in report.files[:top_n]:
            tier_colored = _c(f"{item.risk_tier:<8}", _TIER_COLORS.get(item.risk_tier, ""), use_color)
            lines.append(
                f"   {item.seismic_risk_score:5.1f}  {tier_colored}  "
                f"{item.bus_factor:>3}  {item.knowledge_retention_score:5.1f}  "
                f"{item.churn_lines:>6}  {item.coupling_degree:>4}  {item.path}"
            )
            if item.fault_reasons:
                lines.append(_c(f"          -> {item.fault_reasons[0]}", _DIM, use_color))

    lines.append("")
    lines.append(_c(f" [TEMPORAL COUPLING FAULT LINES (TOP {min(top_n, len(report.couplings))})]", _BOLD, use_color))
    if not report.couplings:
        lines.append("   No statistically significant file co-change couplings detected.")
    else:
        header = f"   {'CO':>3}  {'JACC':>5}  {'A->B':>5}  {'B->A':>5}  {'SCOPE':<12}  COUPLED PAIR"
        lines.append(_c(header, _DIM, use_color))
        for cp in report.couplings[:top_n]:
            scope = _c("CROSS-MODULE", "\033[93m", use_color) if cp.cross_module else "same-module"
            pad = " " * (12 - (12 if cp.cross_module else 11))
            lines.append(
                f"   {cp.co_change_count:>3}  {cp.jaccard_similarity:5.2f}  "
                f"{cp.confidence_a_to_b:5.2f}  {cp.confidence_b_to_a:5.2f}  "
                f"{scope}{pad}  {cp.file_a}  <->  {cp.file_b}"
            )

    lines.append("")
    lines.append(_c(f" [CONTRIBUTOR KNOWLEDGE DECAY (TOP {min(10, len(report.authors))})]", _BOLD, use_color))
    if not report.authors:
        lines.append("   No contributors found.")
    else:
        header = f"   {'STATE':<7}  {'SHARE':>6}  {'COMMITS':>7}  {'OWNED':>5}  {'LAST':>6}  AUTHOR"
        lines.append(_c(header, _DIM, use_color))
        for au in report.authors[:10]:
            state = _c("ACTIVE ", "\033[92m", use_color) if au.is_active else _c("DORMANT", "\033[91m", use_color)
            lines.append(
                f"   {state}  {au.decayed_knowledge_share * 100:5.1f}%  "
                f"{au.commits:>7}  {au.files_owned:>5}  {au.days_since_last_commit:5.0f}d  "
                f"{au.name} <{au.email}>"
            )

    lines.append(_c("=" * 78, _DIM, use_color))
    return "\n".join(lines)


def render_html_report(report: SeismographReport) -> str:
    """Render a zero-dependency, self-contained interactive HTML5 seismograph report."""
    payload = json.dumps(report.to_dict()).replace("</", "<\\/")
    safe_title = html.escape(report.repo_name)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Git Seismograph — {safe_title}</title>
  <style>
    :root {{
      --bg: #0b101b;
      --panel: #121928;
      --panel-2: #182235;
      --border: #26344f;
      --text: #e6edf7;
      --muted: #91a1bd;
      --critical: #ff4d6d;
      --high: #ff9f43;
      --moderate: #ffd166;
      --low: #2ec4b6;
      --accent: #56cfe1;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
      background: radial-gradient(circle at top right, #162238 0%, var(--bg) 60%);
      color: var(--text);
      line-height: 1.45;
    }}
    .container {{ max-width: 1360px; margin: 0 auto; padding: 24px; }}
    header {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end;
      gap: 16px; border-bottom: 1px solid var(--border); padding-bottom: 16px; margin-bottom: 20px;
    }}
    h1 {{ margin: 0; font-size: 1.65rem; letter-spacing: 0.02em; }}
    .subtitle {{ color: var(--muted); font-size: 0.9rem; margin-top: 4px; }}
    .badge {{
      display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.75rem; font-weight: 700;
      letter-spacing: 0.04em;
    }}
    .tier-CRITICAL {{ background: rgba(255,77,109,0.16); color: var(--critical); border: 1px solid rgba(255,77,109,0.45); }}
    .tier-HIGH {{ background: rgba(255,159,67,0.16); color: var(--high); border: 1px solid rgba(255,159,67,0.45); }}
    .tier-MODERATE {{ background: rgba(255,209,102,0.15); color: var(--moderate); border: 1px solid rgba(255,209,102,0.4); }}
    .tier-LOW {{ background: rgba(46,196,182,0.15); color: var(--low); border: 1px solid rgba(46,196,182,0.4); }}
    .kpis {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 20px;
    }}
    .card {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 16px;
      box-shadow: 0 10px 30px rgba(0,0,0,0.22);
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em; }}
    .kpi-val {{ font-size: 1.85rem; font-weight: 800; margin-top: 6px; }}
    .kpi-sub {{ color: var(--muted); font-size: 0.82rem; margin-top: 4px; }}
    .grid-2 {{ display: grid; grid-template-columns: 1.45fr 1fr; gap: 16px; margin-bottom: 20px; }}
    @media (max-width: 1024px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}
    .panel-title {{
      display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;
      font-weight: 700; font-size: 1rem;
    }}
    #graph-wrap {{ position: relative; height: 430px; background: #090e17; border-radius: 10px; border: 1px solid var(--border); overflow: hidden; }}
    canvas {{ width: 100%; height: 100%; display: block; cursor: grab; }}
    canvas:active {{ cursor: grabbing; }}
    #tooltip {{
      position: absolute; pointer-events: none; display: none; max-width: 320px;
      background: rgba(11,16,27,0.95); border: 1px solid var(--accent); border-radius: 8px;
      padding: 10px 12px; font-size: 0.8rem; box-shadow: 0 8px 24px rgba(0,0,0,0.45); z-index: 10;
    }}
    .legend {{ display: flex; flex-wrap: wrap; gap: 12px; font-size: 0.78rem; color: var(--muted); margin-top: 10px; }}
    .dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; vertical-align: middle; }}
    .controls {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }}
    input, select {{
      background: var(--panel-2); color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 8px 12px; font-size: 0.88rem; outline: none;
    }}
    input:focus, select:focus {{ border-color: var(--accent); }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.86rem; }}
    th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-weight: 600; font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.05em; cursor: pointer; }}
    tr.file-row:hover {{ background: rgba(86, 207, 225, 0.08); cursor: pointer; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.82rem; }}
    .bar-bg {{ width: 76px; height: 7px; background: #22304a; border-radius: 99px; overflow: hidden; display: inline-block; vertical-align: middle; margin-right: 6px; }}
    .bar-fill {{ height: 100%; border-radius: 99px; }}
    .scroll-table {{ max-height: 410px; overflow-y: auto; }}
    .inspector {{ background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-top: 12px; }}
    .reason-item {{ margin: 4px 0; color: #d5e0f2; font-size: 0.84rem; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Git Seismograph — {safe_title}</h1>
        <div class="subtitle" id="meta-line"></div>
      </div>
      <div class="subtitle">Half-life: <strong id="hl-val"></strong>d · Inactive threshold: <strong id="inact-val"></strong>d</div>
    </header>

    <section class="kpis" id="kpi-grid"></section>

    <section class="grid-2">
      <div class="card">
        <div class="panel-title">
          <span>Temporal Coupling &amp; Fault-Line Network</span>
          <span class="subtitle">Drag nodes · Click to filter</span>
        </div>
        <div id="graph-wrap">
          <canvas id="fault-canvas"></canvas>
          <div id="tooltip"></div>
        </div>
        <div class="legend">
          <span><span class="dot" style="background:var(--critical)"></span>Critical (&ge;75)</span>
          <span><span class="dot" style="background:var(--high)"></span>High (&ge;55)</span>
          <span><span class="dot" style="background:var(--moderate)"></span>Moderate (&ge;35)</span>
          <span><span class="dot" style="background:var(--low)"></span>Low (&lt;35)</span>
          <span><span class="dot" style="background:#ff9f43;border-radius:0;height:3px;width:14px"></span>Cross-module fault</span>
        </div>
      </div>

      <div class="card">
        <div class="panel-title">
          <span>Contributor Knowledge Decay</span>
          <span class="subtitle" id="author-summary"></span>
        </div>
        <div class="scroll-table">
          <table>
            <thead>
              <tr><th>State</th><th>Contributor</th><th>Share</th><th>Commits</th><th>Last</th></tr>
            </thead>
            <tbody id="author-body"></tbody>
          </table>
        </div>
        <div class="inspector" id="inspector">
          <div class="kpi-label">File Fault Inspector</div>
          <div class="subtitle" style="margin-top:6px;">Click any file row or graph node to inspect ownership shares and fault reasons.</div>
        </div>
      </div>
    </section>

    <section class="card" style="margin-bottom:20px;">
      <div class="panel-title">
        <span>File Seismic Risk Matrix</span>
        <span class="subtitle" id="file-count"></span>
      </div>
      <div class="controls">
        <input id="search-box" type="search" placeholder="Filter by file path or owner..." style="min-width:260px;" />
        <select id="tier-filter">
          <option value="ALL">All Risk Tiers</option>
          <option value="CRITICAL">Critical only</option>
          <option value="HIGH">High only</option>
          <option value="MODERATE">Moderate only</option>
          <option value="LOW">Low only</option>
          <option value="ORPHANED">Orphaned (Bus Factor = 0)</option>
        </select>
      </div>
      <div class="scroll-table">
        <table>
          <thead>
            <tr>
              <th data-sort="seismic_risk_score">Risk</th>
              <th>Tier</th>
              <th data-sort="bus_factor">Bus</th>
              <th data-sort="knowledge_retention_score">Retention</th>
              <th data-sort="churn_lines">Churn</th>
              <th data-sort="coupling_degree">Couplings</th>
              <th data-sort="path">File</th>
              <th>Primary Owner</th>
            </tr>
          </thead>
          <tbody id="files-body"></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="panel-title">
        <span>Hidden Temporal Coupling Fault Lines</span>
        <span class="subtitle" id="coupling-count"></span>
      </div>
      <div class="scroll-table">
        <table>
          <thead>
            <tr><th>Scope</th><th>Co-Changes</th><th>Jaccard</th><th>A &rarr; B</th><th>B &rarr; A</th><th>File A</th><th>File B</th></tr>
          </thead>
          <tbody id="couplings-body"></tbody>
        </table>
      </div>
    </section>
  </div>

  <script>
    const DATA = {payload};

    const tierColor = {{
      CRITICAL: '#ff4d6d',
      HIGH: '#ff9f43',
      MODERATE: '#ffd166',
      LOW: '#2ec4b6'
    }};

    function esc(s) {{
      return String(s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
    }}

    document.getElementById('meta-line').textContent =
      `${{DATA.repo_path}} · ${{DATA.total_commits}} commits · ${{DATA.total_files}} files (${{DATA.skipped_mega_commits}} mega-commits filtered)`;
    document.getElementById('hl-val').textContent = DATA.half_life_days;
    document.getElementById('inact-val').textContent = DATA.inactive_days;

    const kpis = [
      ['Seismic Index', `${{DATA.overall_seismic_index.toFixed(1)}} / 100`, `Max file risk: ${{DATA.max_file_risk.toFixed(1)}}`, DATA.overall_seismic_index >= 55 ? 'var(--critical)' : 'var(--accent)'],
      ['Repo Bus Factor', `${{DATA.repo_bus_factor}}`, `${{DATA.active_authors}} active / ${{DATA.dormant_authors}} dormant authors`, DATA.repo_bus_factor <= 1 ? 'var(--critical)' : 'var(--low)'],
      ['Orphaned Files', `${{DATA.orphaned_file_count}}`, 'Bus factor = 0 (dormant knowledge)', DATA.orphaned_file_count > 0 ? 'var(--high)' : 'var(--low)'],
      ['Cross-Module Faults', `${{DATA.cross_module_fault_count}}`, `${{DATA.couplings.length}} total couplings detected`, DATA.cross_module_fault_count > 0 ? 'var(--moderate)' : 'var(--low)'],
    ];
    document.getElementById('kpi-grid').innerHTML = kpis.map(([lbl, val, sub, col]) => `
      <div class="card">
        <div class="kpi-label">${{lbl}}</div>
        <div class="kpi-val" style="color:${{col}}">${{val}}</div>
        <div class="kpi-sub">${{sub}}</div>
      </div>
    `).join('');

    document.getElementById('author-summary').textContent = `${{DATA.active_authors}} active · ${{DATA.dormant_authors}} dormant`;
    document.getElementById('author-body').innerHTML = DATA.authors.slice(0, 30).map(a => `
      <tr>
        <td><span class="badge ${{a.is_active ? 'tier-LOW' : 'tier-CRITICAL'}}">${{a.is_active ? 'ACTIVE' : 'DORMANT'}}</span></td>
        <td><strong>${{esc(a.name)}}</strong><div class="subtitle mono">${{esc(a.email)}}</div></td>
        <td>${{(a.decayed_knowledge_share * 100).toFixed(1)}}%</td>
        <td>${{a.commits}}</td>
        <td>${{Math.round(a.days_since_last_commit)}}d</td>
      </tr>
    `).join('');

    let sortKey = 'seismic_risk_score';
    let sortDesc = true;

    function showInspector(f) {{
      const shares = Object.entries(f.owner_shares || {{}}).map(([owner, share]) => `
        <div style="display:flex;justify-content:space-between;font-size:0.82rem;margin-top:4px;">
          <span>${{esc(owner)}}</span><span>${{(share * 100).toFixed(1)}}%</span>
        </div>
        <div class="bar-bg" style="width:100%;height:6px;margin:2px 0 6px 0;">
          <div class="bar-fill" style="width:${{Math.round(share * 100)}}%;background:var(--accent);"></div>
        </div>
      `).join('');
      const reasons = (f.fault_reasons || []).map(r => `<div class="reason-item">• ${{esc(r)}}</div>`).join('');
      document.getElementById('inspector').innerHTML = `
        <div class="kpi-label">File Fault Inspector</div>
        <div class="mono" style="font-weight:700;margin:6px 0;color:var(--accent);word-break:break-all;">${{esc(f.path)}}</div>
        <div class="subtitle">Risk ${{f.seismic_risk_score.toFixed(1)}} (${{f.risk_tier}}) · Bus factor ${{f.bus_factor}} · Retention ${{f.knowledge_retention_score.toFixed(1)}}% · ${{f.days_since_touch}}d idle</div>
        <div style="margin-top:8px;">${{reasons}}</div>
        <div style="margin-top:10px;"><div class="kpi-label">Decayed Ownership Breakdown</div>${{shares || '<div class="subtitle">No owner shares</div>'}}</div>
      `;
    }}

    function renderFiles() {{
      const q = document.getElementById('search-box').value.trim().toLowerCase();
      const tier = document.getElementById('tier-filter').value;
      const rows = DATA.files.filter(f => {{
        if (tier === 'ORPHANED' && f.bus_factor !== 0) return false;
        if (tier !== 'ALL' && tier !== 'ORPHANED' && f.risk_tier !== tier) return false;
        if (q && !f.path.toLowerCase().includes(q) && !f.primary_owner.toLowerCase().includes(q)) return false;
        return true;
      }}).sort((a, b) => {{
        const va = a[sortKey], vb = b[sortKey];
        if (typeof va === 'string') return sortDesc ? vb.localeCompare(va) : va.localeCompare(vb);
        return sortDesc ? vb - va : va - vb;
      }});
      document.getElementById('file-count').textContent = `${{rows.length}} of ${{DATA.files.length}} files`;
      const tbody = document.getElementById('files-body');
      tbody.innerHTML = rows.slice(0, 200).map((f, idx) => `
        <tr class="file-row" data-idx="${{idx}}">
          <td>
            <div class="bar-bg"><div class="bar-fill" style="width:${{Math.round(f.seismic_risk_score)}}%;background:${{tierColor[f.risk_tier]}}"></div></div>
            <strong>${{f.seismic_risk_score.toFixed(1)}}</strong>
          </td>
          <td><span class="badge tier-${{f.risk_tier}}">${{f.risk_tier}}</span></td>
          <td>${{f.bus_factor}}</td>
          <td>${{f.knowledge_retention_score.toFixed(1)}}%</td>
          <td>${{f.churn_lines}}</td>
          <td>${{f.coupling_degree}}${{f.cross_module_couplings ? ` (${{f.cross_module_couplings}}x)` : ''}}</td>
          <td class="mono">${{esc(f.path)}}</td>
          <td>${{esc(f.primary_owner)}}</td>
        </tr>
      `).join('');
      tbody.querySelectorAll('tr.file-row').forEach(tr => {{
        tr.addEventListener('click', () => showInspector(rows[Number(tr.dataset.idx)]));
      }});
    }}

    document.querySelectorAll('th[data-sort]').forEach(th => {{
      th.addEventListener('click', () => {{
        const key = th.dataset.sort;
        if (sortKey === key) sortDesc = !sortDesc;
        else {{ sortKey = key; sortDesc = true; }}
        renderFiles();
      }});
    }});
    document.getElementById('search-box').addEventListener('input', renderFiles);
    document.getElementById('tier-filter').addEventListener('change', renderFiles);
    renderFiles();

    document.getElementById('coupling-count').textContent = `${{DATA.couplings.length}} pairs`;
    document.getElementById('couplings-body').innerHTML = DATA.couplings.slice(0, 120).map(c => `
      <tr>
        <td><span class="badge ${{c.cross_module ? 'tier-HIGH' : 'tier-LOW'}}">${{c.cross_module ? 'CROSS-MODULE' : 'SAME-MODULE'}}</span></td>
        <td><strong>${{c.co_change_count}}</strong></td>
        <td>${{c.jaccard_similarity.toFixed(2)}}</td>
        <td>${{(c.confidence_a_to_b * 100).toFixed(0)}}%</td>
        <td>${{(c.confidence_b_to_a * 100).toFixed(0)}}%</td>
        <td class="mono">${{esc(c.file_a)}}</td>
        <td class="mono">${{esc(c.file_b)}}</td>
      </tr>
    `).join('');

    // Interactive force-directed fault-line network
    (function initGraph() {{
      const canvas = document.getElementById('fault-canvas');
      const wrap = document.getElementById('graph-wrap');
      const tooltip = document.getElementById('tooltip');
      const ctx = canvas.getContext('2d');
      let W = wrap.clientWidth, H = wrap.clientHeight;
      const dpr = window.devicePixelRatio || 1;
      function resize() {{
        W = wrap.clientWidth; H = wrap.clientHeight;
        canvas.width = W * dpr; canvas.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }}
      resize();
      window.addEventListener('resize', resize);

      const fileMap = new Map(DATA.files.map(f => [f.path, f]));
      const chosenPaths = new Set();
      DATA.couplings.slice(0, 45).forEach(c => {{ chosenPaths.add(c.file_a); chosenPaths.add(c.file_b); }});
      DATA.files.slice(0, 20).forEach(f => {{ if (chosenPaths.size < 60) chosenPaths.add(f.path); }});

      const nodes = Array.from(chosenPaths).map((p, i) => {{
        const f = fileMap.get(p) || {{ path: p, seismic_risk_score: 20, risk_tier: 'LOW', churn_lines: 10, bus_factor: 1, knowledge_retention_score: 50, primary_owner: 'Unknown', fault_reasons: [] }};
        const angle = (i / Math.max(1, chosenPaths.size)) * Math.PI * 2;
        return {{
          id: p, file: f,
          x: W / 2 + Math.cos(angle) * Math.min(W, H) * 0.32,
          y: H / 2 + Math.sin(angle) * Math.min(W, H) * 0.32,
          vx: 0, vy: 0,
          r: Math.max(6, Math.min(18, 5 + Math.log1p(f.churn_lines) * 1.7))
        }};
      }});
      const nodeIdx = new Map(nodes.map((n, i) => [n.id, i]));
      const edges = DATA.couplings
        .filter(c => nodeIdx.has(c.file_a) && nodeIdx.has(c.file_b))
        .map(c => ({{ a: nodeIdx.get(c.file_a), b: nodeIdx.get(c.file_b), c }}));

      let dragged = null, hovered = null, selected = null;
      function tick() {{
        for (let i = 0; i < nodes.length; i++) {{
          const n = nodes[i];
          n.vx += (W / 2 - n.x) * 0.0028;
          n.vy += (H / 2 - n.y) * 0.0028;
          for (let j = i + 1; j < nodes.length; j++) {{
            const m = nodes[j];
            let dx = n.x - m.x, dy = n.y - m.y;
            let distSq = dx * dx + dy * dy + 0.1;
            if (distSq < 18000) {{
              let f = 220 / distSq;
              n.vx += dx * f; n.vy += dy * f;
              m.vx -= dx * f; m.vy -= dy * f;
            }}
          }}
        }}
        for (const e of edges) {{
          const na = nodes[e.a], nb = nodes[e.b];
          const dx = nb.x - na.x, dy = nb.y - na.y;
          const dist = Math.hypot(dx, dy) || 1;
          const target = e.c.cross_module ? 105 : 75;
          const pull = (dist - target) * 0.015 * (0.4 + e.c.jaccard_similarity);
          na.vx += (dx / dist) * pull; na.vy += (dy / dist) * pull;
          nb.vx -= (dx / dist) * pull; nb.vy -= (dy / dist) * pull;
        }}
        for (const n of nodes) {{
          if (n === dragged) continue;
          n.vx *= 0.85; n.vy *= 0.85;
          n.x = Math.max(n.r + 8, Math.min(W - n.r - 8, n.x + n.vx));
          n.y = Math.max(n.r + 8, Math.min(H - n.r - 8, n.y + n.vy));
        }}
        draw();
        requestAnimationFrame(tick);
      }}

      function draw() {{
        ctx.clearRect(0, 0, W, H);
        for (const e of edges) {{
          const na = nodes[e.a], nb = nodes[e.b];
          const active = !selected || selected === na || selected === nb;
          ctx.save();
          ctx.beginPath();
          if (e.c.cross_module) ctx.setLineDash([5, 4]);
          ctx.strokeStyle = e.c.cross_module
            ? (active ? 'rgba(255,159,67,0.8)' : 'rgba(255,159,67,0.15)')
            : (active ? 'rgba(145,161,189,0.55)' : 'rgba(145,161,189,0.12)');
          ctx.lineWidth = Math.max(1, e.c.jaccard_similarity * 4);
          ctx.moveTo(na.x, na.y);
          ctx.lineTo(nb.x, nb.y);
          ctx.stroke();
          ctx.restore();
        }}
        for (const n of nodes) {{
          ctx.beginPath();
          ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
          ctx.fillStyle = tierColor[n.file.risk_tier] || '#56cfe1';
          ctx.fill();
          ctx.lineWidth = (n === hovered || n === selected) ? 2.5 : 1;
          ctx.strokeStyle = (n === hovered || n === selected) ? '#ffffff' : '#090e17';
          ctx.stroke();
          if (n === hovered || n === selected || n.file.seismic_risk_score >= 65) {{
            ctx.fillStyle = '#dce6f7';
            ctx.font = '11px ui-monospace, monospace';
            const label = n.id.split('/').pop();
            ctx.fillText(label, n.x + n.r + 4, n.y + 3);
          }}
        }}
      }}

      function pick(mx, my) {{
        for (let i = nodes.length - 1; i >= 0; i--) {{
          const n = nodes[i];
          if (Math.hypot(mx - n.x, my - n.y) <= n.r + 4) return n;
        }}
        return null;
      }}

      canvas.addEventListener('mousedown', e => {{
        const rect = canvas.getBoundingClientRect();
        const hit = pick(e.clientX - rect.left, e.clientY - rect.top);
        if (hit) {{
          dragged = hit; selected = hit;
          showInspector(hit.file);
        }} else {{
          selected = null;
        }}
      }});
      window.addEventListener('mouseup', () => {{ dragged = null; }});
      canvas.addEventListener('mousemove', e => {{
        const rect = canvas.getBoundingClientRect();
        const mx = e.clientX - rect.left, my = e.clientY - rect.top;
        if (dragged) {{
          dragged.x = Math.max(dragged.r, Math.min(W - dragged.r, mx));
          dragged.y = Math.max(dragged.r, Math.min(H - dragged.r, my));
        }}
        hovered = pick(mx, my);
        if (hovered) {{
          const f = hovered.file;
          tooltip.style.display = 'block';
          tooltip.style.left = Math.min(W - 330, mx + 14) + 'px';
          tooltip.style.top = Math.min(H - 120, my + 14) + 'px';
          tooltip.innerHTML = `<div class="mono" style="color:var(--accent);font-weight:700">${{esc(f.path)}}</div>
            <div>Risk: <strong>${{f.seismic_risk_score.toFixed(1)}}</strong> (${{f.risk_tier}}) · Bus: <strong>${{f.bus_factor}}</strong></div>
            <div>Retention: ${{f.knowledge_retention_score.toFixed(1)}}% · Churn: ${{f.churn_lines}}</div>
            <div style="color:var(--muted);margin-top:4px;">${{esc((f.fault_reasons && f.fault_reasons[0]) || '')}}</div>`;
        }} else {{
          tooltip.style.display = 'none';
        }}
      }});
      canvas.addEventListener('mouseleave', () => {{ hovered = null; tooltip.style.display = 'none'; }});
      tick();
    }})();
  </script>
</body>
</html>
"""
