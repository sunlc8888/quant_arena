#!/usr/bin/env python3
"""Render the finalized Quant Arena report using the BewinQuant Research PDF template.

Reads:
  - reports/quant_arena_champion_report.html (finalized content & report-data JSON)
  - the logo file. It is not in this repository: see logo_path().

Outputs:
  - reports/QuantArena_21LLMs_20261226_BewinQuant.pdf
"""

from __future__ import annotations

import base64
import html as htmllib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC_HTML = REPO / "reports" / "quant_arena_champion_report.html"
OUT_PDF = REPO / "reports" / "QuantArena_21LLMs_20261226_BewinQuant.pdf"
LOGO_NAME = "bewinquant_logo_transparent.png"


def logo_path() -> Path:
    """Return the path of the logo. The logo is not in this repository.

    The sequence of the search is: the BEWINQUANT_LOGO environment variable, the assets folder
    next to this script, then the public assets of a project next to this repository.
    Without a logo file, the report has no logo.
    """
    given = os.environ.get("BEWINQUANT_LOGO")
    if given:
        return Path(given)
    local = Path(__file__).resolve().parent / "assets" / LOGO_NAME
    if local.is_file():
        return local
    found = sorted(REPO.parent.glob(f"*/frontend/public/assets/{LOGO_NAME}"))
    return found[0] if found else local


LOGO_PATH = logo_path()
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

REPORT_DATE = "2026-12-26"
CHROMIUM_FLAGS = (
    "--headless=new",
    "--disable-gpu",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-background-networking",
    "--disable-extensions",
    "--disable-sync",
    "--no-first-run",
    "--no-default-browser-check",
    "--hide-scrollbars",
    "--no-pdf-header-footer",
)


def brand_logo_html() -> str:
    if LOGO_PATH.is_file():
        b64 = base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")
        return (
            '<div class="brand-logo-stack">'
            f'<img class="brand-logo-image" src="data:image/png;base64,{b64}" alt="Bewin Quant" />'
            "<span>Research · 量化驱动 · 洞察未来</span>"
            "</div>"
        )
    return (
        '<div class="brand-logo-stack">'
        "<strong>BewinQuant Research</strong>"
        "<span>量化驱动 · 洞察未来</span>"
        "</div>"
    )


def extract_block(src: str, start_marker: str, end_marker: str) -> str:
    i = src.find(start_marker)
    if i == -1:
        raise RuntimeError(f"Missing start marker: {start_marker!r}")
    j = src.find(end_marker, i)
    if j == -1:
        raise RuntimeError(f"Missing end marker: {end_marker!r}")
    return src[i:j]


def extract_element_by_tag(src: str, start_idx: int, tag: str) -> tuple[str, int]:
    """Return balanced <tag ...>...</tag> starting at start_idx."""
    open_re = re.compile(rf"<{tag}\b[^>]*>", re.I)
    close_re = re.compile(rf"</{tag}\s*>", re.I)
    pos = start_idx
    depth = 0
    while pos < len(src):
        mo = open_re.search(src, pos)
        mc = close_re.search(src, pos)
        if mc is None:
            raise RuntimeError(f"Unclosed <{tag}>")
        if mo is not None and mo.start() < mc.start():
            # Skip self-closing tags
            if not mo.group(0).endswith("/>"):
                depth += 1
            pos = mo.end()
        else:
            depth -= 1
            pos = mc.end()
            if depth == 0:
                return src[start_idx:pos], pos
    raise RuntimeError(f"Unbalanced <{tag}>")


def find_div_with_marker(src: str, marker: str) -> str:
    idx = src.find(marker)
    if idx == -1:
        raise RuntimeError(f"Marker not found: {marker!r}")
    start = src.rfind("<div", 0, idx)
    if start == -1:
        raise RuntimeError(f"Opening <div> not found before: {marker!r}")
    blk, _ = extract_element_by_tag(src, start, "div")
    return blk


def populate_all_curve_svg(fig_html: str, report_data: dict) -> str:
    """Pre-render SVG <path d='...'> statically from report-data JSON so zero JS is needed."""
    m_cfg = re.search(r'<script type="application/json">(.*?)</script>', fig_html, re.S)
    if not m_cfg:
        raise RuntimeError("Missing chart config JSON inside figure.all")
    cfg = json.loads(m_cfg.group(1))
    days = report_data["test_days"]
    count = len(days)
    x0, x1 = cfg["x0"], cfg["x1"]
    y0, y1 = cfg["y0"], cfg["y1"]
    ymin, ymax = cfg["ymin"], cfg["ymax"]

    def sx(i: int) -> float:
        return x0 + (x1 - x0) * i / (count - 1)

    def sy(v: float) -> float:
        return y0 + (ymax - v) / (ymax - ymin) * (y1 - y0)

    def path_d(vals: list[float]) -> str:
        # Downsample slightly only? No, 519 points is lightweight vector & crisp
        return " ".join(f"{'M' if i == 0 else 'L'}{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(vals))

    # Map key idx -> path d string
    d_map: dict[int, str] = {}
    for idx, key in enumerate(cfg["keys"]):
        if key == "_bench_cta":
            vals = report_data["bench_cta"]
        elif key == "_bench_neu":
            vals = report_data["bench_neu"]
        else:
            vals = report_data["series"][key]
        d_map[idx] = path_d(vals)

    def repl_path(m: re.Match) -> str:
        tag = m.group(0)
        mk = re.search(r'data-key="(\d+)"', tag)
        if not mk:
            return tag
        idx = int(mk.group(1))
        return re.sub(r'd=""', f'd="{d_map[idx]}"', tag)

    out = re.sub(r'<path class="sline[^>]*d=""\s*/>', repl_path, fig_html)

    # Bring colored top-4 paths & benchmark to end of <g class="lines"> so they draw on top
    m_lines = re.search(r'(<g class="lines">)(.*?)(</g>)', out, re.S)
    if m_lines:
        paths = re.findall(r'<path\b[^>]*/>', m_lines.group(2))
        gray = [p for p in paths if " col" not in p and " bm" not in p]
        bm = [p for p in paths if " bm" in p]
        top4 = [p for p in paths if " col" in p]
        out = out[: m_lines.start(2)] + "".join(gray + bm + top4) + out[m_lines.end(2) :]

    # Strip interactive tip & config script
    out = re.sub(r'<div class="tip"[^>]*></div>', "", out)
    out = re.sub(r'<script type="application/json">.*?</script>', "", out, flags=re.S)
    return out


def strip_interactive_bits(html_chunk: str) -> str:
    # Remove filterbars, chartbars, csvbars, tips, lockbars
    html_chunk = re.sub(r'<div class="(?:filterbar|chartbar|lockbar|csvbar|tip|tabs)[^"]*"[^>]*>.*?</div>', "", html_chunk, flags=re.S)
    # Remove internal anchors targeting collapsed/other ids so PDF links stay clean? Actually keep text only
    html_chunk = re.sub(r'<a href="#[^"]*">(.*?)</a>', r"\1", html_chunk, flags=re.S)
    # Remove data-sort / aria-live noise? Harmless, keep simple.
    # Remove trailing <kbd> hint sentence in arena curve caption
    return html_chunk


def parse_archive_items(archive_block: str) -> list[str]:
    """Convert <details class='run'> blocks into compact always-open printable archive cards."""
    cards = []
    pos = 0
    while True:
        idx = archive_block.find('<details class="run"', pos)
        if idx == -1:
            break
        blk, pos = extract_element_by_tag(archive_block, idx, "details")
        blk = re.sub(r'^<details class="run"[^>]*>', '<article class="arc-card">', blk)
        blk = re.sub(r"</details>$", "</article>", blk)
        blk = re.sub(r"<summary>", '<div class="arc-head">', blk)
        blk = re.sub(r"</summary>", "</div>", blk)
        blk = re.sub(r'<div class="csvbar">.*?</div>', "", blk, flags=re.S)
        cards.append(blk)
    return cards


def build_pdf_html() -> str:
    src = SRC_HTML.read_text(encoding="utf-8")
    m_rd = re.search(r'<script type="application/json" id="report-data">(.*?)</script>', src, re.S)
    if not m_rd:
        raise RuntimeError("Missing #report-data JSON in finalized HTML")
    report_data = json.loads(m_rd.group(1))

    # Header & KPIs from finalized HTML
    hero_m = re.search(r'<header class="hero">(.*?)</header>', src, re.S)
    if not hero_m:
        raise RuntimeError("Missing hero header")
    hero_inner = hero_m.group(1)
    title = htmllib.unescape(re.search(r"<h1>(.*?)</h1>", hero_inner, re.S).group(1).strip())
    kpis = []
    kpos = 0
    while True:
        kidx = hero_inner.find('<div class="kpi', kpos)
        if kidx == -1:
            break
        if re.match(r'<div class="kpi(?:\s|")', hero_inner[kidx:]):
            kblk, kpos = extract_element_by_tag(hero_inner, kidx, "div")
            inner_k = re.sub(r'^<div class="kpi[^"]*">|</div>$', "", kblk)
            kpis.append(inner_k)
        else:
            kpos = kidx + 10
    assert len(kpis) == 4, f"Expected 4 KPIs, got {len(kpis)}"
    kpi_html = "".join(
        '<div class="metric">'
        + re.sub(
            r'class="kpi-label"', 'class="metric-label"',
            re.sub(
                r'class="kpi-val"', 'class="metric-value"',
                re.sub(r'class="kpi-sub"', 'class="metric-note"', k),
            ),
        )
        + "</div>"
        for k in kpis
    )

    # Extract each finalized card
    champ_table_card = strip_interactive_bits(find_div_with_marker(src, "<h2>21 款大模型综合总榜</h2>"))
    champ_table_card = champ_table_card.replace(
        '点击表头排序（排序/筛选时“胜过下 1 名”自动变灰）；<b>蓝底</b>为胜率 ≥ 95%，悬停均分看单次得分，悬停 <b>*</b> 看原始标签。',
        '括号内为该题有效运行次数；<b>*</b> 表示存在补考或平台原始标签（详注见附录）。',
    )
    quad_card = strip_interactive_bits(find_div_with_marker(src, "<h2>双题实力象限</h2>"))
    verdict_card = strip_interactive_bits(find_div_with_marker(src, "<h2>关键席位排名理由与评价</h2>"))
    # Extract the entire rules <div class="card"> after #rules part header (both grid columns)
    rules_part_idx = src.find('<div class="part" id="rules">')
    rules_card_idx = src.find('<div class="card">', rules_part_idx)
    rules_card_raw, _ = extract_element_by_tag(src, rules_card_idx, "div")
    rules_card = strip_interactive_bits(rules_card_raw)

    # Arena panels
    p_cta_start = src.find('<div class="tab-panel" id="panel-cta">')
    p_cta_html, _ = extract_element_by_tag(src, p_cta_start, "div")
    p_neu_start = src.find('<div class="tab-panel" id="panel-neu"')
    p_neu_html, _ = extract_element_by_tag(src, p_neu_start, "div")

    def split_arena(panel_html: str) -> tuple[str, str, str]:
        m_fig = re.search(r'<figure class="all"[^>]*>.*?</figure>', panel_html, re.S)
        fig = populate_all_curve_svg(m_fig.group(0), report_data)
        # Rank table
        m_tbl_hdr = re.search(r"<h3>([^<]*核心战绩总表[^<]*)</h3>", panel_html)
        m_tbl = re.search(r'<div class="scroll"><table class="overview rank compact-wide[^>]*>.*?</table></div>', panel_html, re.S)
        m_note = re.search(r'</table></div>\s*(<p class="note">.*?</p>)', panel_html, re.S)
        note_txt = m_note.group(1) if m_note else ""
        note_txt = note_txt.replace("点击表头可排序。", "")
        rank_sec = (
            f"<h3>{m_tbl_hdr.group(1)}</h3>"
            + strip_interactive_bits(m_tbl.group(0))
            + note_txt
        )
        # Quarter table
        m_q_hdr = re.search(r"<h3>([^<]*各季度表现[^<]*)</h3>", panel_html)
        m_q = re.search(r'<div class="scroll"><table class="heat sortable">.*?</table></div>', panel_html, re.S)
        q_sec = f"<h3>{m_q_hdr.group(1)}</h3>" + strip_interactive_bits(m_q.group(0))
        return fig, rank_sec, q_sec

    cta_fig, cta_rank, cta_q = split_arena(p_cta_html)
    neu_fig, neu_rank, neu_q = split_arena(p_neu_html)

    # Insights & recommendations
    findings_card = strip_interactive_bits(find_div_with_marker(src, "<h2>核心发现</h2>"))
    picks_card = strip_interactive_bits(find_div_with_marker(src, "<h2>按场景怎么选模型</h2>"))

    # Archive 64 items
    arch_idx = src.find('<div class="part" id="archive">')
    arch_end = src.find('<footer class="report-footer">', arch_idx)
    archive_cards = parse_archive_items(src[arch_idx:arch_end])
    assert len(archive_cards) == 64, f"Expected 64 archive cards, got {len(archive_cards)}"

    # Replace inline dark/light color vars used inside SVG or inline styles
    # (note: heat_bg/prob_bg use rgba(37,125,224,...) which already looks great on white!)
    logo_html = brand_logo_html()

    # Format HTML with exact BewinQuant Research palette & A4 landscape institutional layout
    css = r"""
@page {
  size: A4 landscape;
  margin: 10mm 8mm 10.5mm 8mm;
  @top-right {
    content: "BewinQuant Research · 谁是量化世一模：21款大模型巅峰对决";
    color: #65758b;
    font-size: 6.4pt;
  }
  @bottom-center {
    content: "数据来源：Quant Arena 实盘级回测（crypto_cta_v1 / crypto_neutral_v1） | BewinQuant Research | 第 " counter(page) " 页";
    color: #65758b;
    font-size: 6.4pt;
  }
}
@page :first {
  margin: 0mm 8mm 8.5mm 8mm;
  @top-right { content: none; }
}
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
:root {
  --bq-navy: #0b3d91;
  --bq-navy-dark: #0f2f5f;
  --bq-ink: #1f2937;
  --bq-muted: #667085;
  --bq-border: #d7deeb;
  --bq-border-strong: #cfd8e6;
  --bq-surface: #f8fafc;
  --bq-thead: #eef3fb;
  --bq-tint: #f3f6fb;
  --bq-green: #087443;
  --bq-red: #b42318;
  --bq-warn: #b45309;
  --c1: #0b3d91;
  --c2: #d97706;
  --c3: #0d9488;
  --c4: #ca8a04;
  --warn: #d97706;
  --bad: #b42318;
  --mid: #94a3b8;
  --series-1: #0b3d91;
  --surface-1: #ffffff;
  --surface-2: #f8fafc;
  --grid: #e5e9f0;
  --axis: #b8c4d6;
  --text-primary: #1f2937;
  --text-secondary: #667085;
}
body {
  margin: 0;
  background: #ffffff;
  color: var(--bq-ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  font-size: 9.2px;
  line-height: 1.44;
  font-variant-numeric: tabular-nums;
}
.page-watermark {
  position: fixed;
  left: 50%;
  top: 54%;
  transform: translate(-50%, -50%) rotate(-24deg);
  color: rgba(11, 61, 145, 0.036);
  font-family: Georgia, "Times New Roman", serif;
  font-size: 74pt;
  font-weight: 500;
  letter-spacing: 0.04em;
  z-index: 0;
  pointer-events: none;
  white-space: nowrap;
}
.report-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin: 0 -8mm 3.5mm -8mm;
  height: 19.5mm;
  padding: 3.2mm 10mm;
  background: linear-gradient(110deg, #051428 0%, #0b2b55 60%, #06162d 100%);
  color: #ffffff;
  border-bottom: 1.6px solid #0a2d5c;
  position: relative;
  z-index: 2;
}
.brand-logo-stack { display: flex; flex-direction: column; justify-content: center; gap: 0.6mm; }
.brand-logo-image { display: block; width: auto; height: 8.6mm; object-fit: contain; object-position: left center; }
.brand-logo-stack strong { display: block; font-family: Georgia, "Times New Roman", serif; font-size: 16pt; font-weight: 500; }
.brand-logo-stack span { display: block; margin-left: 0.6mm; color: #d7e4f6; font-size: 6.8pt; letter-spacing: 0.14em; }
.report-meta { text-align: right; }
.report-meta b { display: block; font-size: 9.8pt; font-weight: 700; letter-spacing: 0.02em; }
.report-meta span { display: block; margin-top: 1.2mm; font-size: 7.4pt; color: #d7e4f6; }

main { position: relative; z-index: 1; }
.kicker { color: var(--bq-navy); font-size: 8.6px; font-weight: 800; letter-spacing: 0.08em; text-transform: uppercase; margin: 0 0 2.5px; }
.cover {
  border: 1px solid var(--bq-border-strong);
  background: var(--bq-surface);
  padding: 6px 10px 6px;
  margin-bottom: 4px;
}
.cover-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.cover h1 { color: var(--bq-navy); font-size: 18px; line-height: 1.18; margin: 0 0 1px; font-weight: 800; letter-spacing: -0.01em; }
.company-line { color: #475467; font-size: 8.2px; }
.tag-row { display: flex; gap: 5px; flex-wrap: wrap; justify-content: flex-end; }
.bq-tag {
  border: 1px solid var(--bq-border-strong);
  background: #ffffff;
  color: var(--bq-navy);
  padding: 2px 7px;
  font-size: 7.4px;
  font-weight: 700;
  white-space: nowrap;
}
.bq-tag.ok { color: var(--bq-green); border-color: #abefc6; background: #ecfdf3; }
.metric-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-top: 5px; }
.metric { border: 1px solid var(--bq-border); background: #ffffff; padding: 4px 8px; }
.metric-label { color: var(--bq-muted); font-size: 7.1px; font-weight: 600; margin-bottom: 1px; }
.metric-value { display: block; color: var(--bq-navy); font-size: 13px; line-height: 1.18; font-weight: 800; }
.metric-value small { font-size: 7.8px; font-weight: 600; color: #475467; }
.metric-note { display: block; color: var(--bq-muted); font-size: 6.9px; margin-top: 1px; }

.part-bar {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 7px 0 5px;
  padding-bottom: 3px;
  border-bottom: 1.5px solid var(--bq-navy);
  break-after: avoid;
}
.part-no {
  display: inline-block;
  min-width: 19px;
  text-align: center;
  padding: 1px 5px;
  background: var(--bq-navy);
  color: #ffffff;
  font-size: 9px;
  font-weight: 800;
  border-radius: 2px;
}
.part-bar h1 { color: var(--bq-navy-dark); font-size: 13px; margin: 0; font-weight: 800; }
.part-sub { color: var(--bq-muted); font-size: 7.8px; margin-left: auto; }
.page-break { break-before: page; }

.card { margin: 0 0 6px; }
h2 {
  color: var(--bq-navy);
  font-size: 10.6px;
  font-weight: 800;
  margin: 6px 0 4px;
  padding-left: 6px;
  border-left: 3px solid var(--bq-navy);
  break-after: avoid;
}
h3 {
  color: var(--bq-navy-dark);
  font-size: 9.6px;
  font-weight: 800;
  margin: 6px 0 3px;
  padding-left: 5px;
  border-left: 2.5px solid #4a6fa5;
  break-after: avoid;
}
p.note {
  margin: 3px 0 4px;
  padding: 4px 7px;
  border-left: 2.5px solid var(--bq-navy);
  background: var(--bq-tint);
  color: #475467;
  font-size: 7.4px;
  line-height: 1.4;
}
code { font: 7.4px ui-monospace, SFMono-Regular, Menlo, monospace; background: #eef3fb; color: #0f2f5f; padding: 0 3px; border-radius: 2px; }

/* Tables matching BewinQuant Research */
.scroll { overflow: visible; }
table { width: 100%; border-collapse: collapse; margin: 2px 0 4px; font-size: 7.7px; }
th, td { border: 1px solid var(--bq-border); padding: 2.7px 4.2px; text-align: right; vertical-align: middle; white-space: nowrap; }
thead th { background: var(--bq-thead); color: var(--bq-navy); font-weight: 800; font-size: 7.3px; }
tbody th, table.rank thead th:nth-child(2), td.left, th.left, td.labels { text-align: left; }
tbody th { font-weight: 600; color: #111827; }
table.rank thead th:first-child, table.rank tbody td:first-child { text-align: center; width: 22px; }
table#tbl-champion { font-size: 7.1px; }
table#tbl-champion th, table#tbl-champion td { padding: 2.15px 3.6px; line-height: 1.22; }
table#tbl-champion tbody tr.tier-1 td:first-child { border-left: 3px solid #0b3d91; }
table#tbl-champion tbody tr.tier-2 td:first-child { border-left: 3px solid #0d9488; }
table#tbl-champion tbody tr.tier-3 td:first-child { border-left: 3px solid #d97706; }
table#tbl-champion tbody tr.tier-4 td:first-child { border-left: 3px solid #94a3b8; }
table.rank tr.tierstart td, table.rank tr.tierstart th { border-top: 1.6px solid #7f95b8; }
td.strong { font-weight: 800; color: var(--bq-navy-dark); }
td.score-cell { background-image: linear-gradient(90deg, #0b3d91 var(--p), #e2e8f0 var(--p)); background-size: 100% 2.2px; background-position: left bottom; background-repeat: no-repeat; padding-bottom: 4px; }
td.wrapcell { white-space: normal; min-width: 155px; max-width: 245px; font-size: 6.95px; color: #475467; line-height: 1.28; }
.subnum { color: #667085; font-size: 6.6px; font-weight: 400; }
.rtag { font-size: 6.6px; color: #667085; font-weight: 600; margin-left: 1px; }
.lbl-mark { color: #b45309; font-weight: 800; margin-left: 1px; font-size: 6.6px; }
.rankno { display: inline-block; min-width: 16px; line-height: 15px; border-radius: 2px; text-align: center; font-weight: 700; }
.rankno.top { background: var(--bq-navy); color: #ffffff; }
table.compact-wide { font-size: 6.9px; }
table.compact-wide th, table.compact-wide td { padding: 1.9px 3.2px; line-height: 1.18; }
table.heat { font-size: 7.3px; }
table.heat th, table.heat td { padding: 2.3px 4.5px; }
table.heat thead th:first-child, table.heat tbody th:first-child { text-align: left; }
table.heat tr.total th, table.heat tr.total td { background: var(--bq-thead); color: var(--bq-navy); font-weight: 800; border-top: 1.4px solid #7f95b8; }
table.rules td, table.rules th { text-align: left; white-space: normal; padding: 5px 7px; font-size: 8.2px; line-height: 1.42; vertical-align: top; }
table.rules tbody th { white-space: nowrap; width: 108px; background: #f8fafc; color: var(--bq-navy-dark); font-weight: 700; }
tr { break-inside: avoid; }
table.overview, table.heat, table.rules { break-inside: avoid; }

/* Pills & tags */
.pill { display: inline-block; padding: 0.5px 5px; border-radius: 2px; font-size: 6.5px; font-weight: 700; white-space: nowrap; }
.pill.ok { background: #ecfdf3; color: #067647; border: 1px solid #abefc6; }
.pill.warn { background: #fffbeb; color: #b45309; border: 1px solid #fedf89; }
.pill.bad { background: #fef3f2; color: #b42318; border: 1px solid #fecdca; }
.tag { display: inline-block; padding: 0 4.5px; border: 1px solid #b8c4d6; border-radius: 2px; font-size: 6.5px; line-height: 13px; color: #344054; background: #f8fafc; }
.ch-pill { display: inline-block; padding: 0.5px 4.5px; border-radius: 2px; font-size: 6.6px; font-weight: 800; }
.ch-pill.cta { background: #eef3fb; color: #0b3d91; border: 1px solid #b6c8e6; }
.ch-pill.neu { background: #e6f6f4; color: #0f766e; border: 1px solid #99d8d1; }

/* Grids & finding cards */
.grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; align-items: start; }
.grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; }
.finding {
  border: 1px solid var(--bq-border);
  border-left: 3px solid var(--bq-navy);
  background: #ffffff;
  padding: 6.5px 8.5px;
  break-inside: avoid;
}
.finding.accent-g { border-left-color: #0d9488; }
.finding.accent-w { border-left-color: #d97706; }
.finding.accent-r { border-left-color: #b42318; }
.finding > b { display: block; color: var(--bq-navy-dark); font-size: 8.6px; margin-bottom: 2.5px; }
.finding p { margin: 0; color: #374151; font-size: 7.7px; line-height: 1.42; }

/* Legend & SVG charts */
.legend { display: flex; flex-wrap: wrap; gap: 12px; font-size: 7.6px; color: #475467; margin: 2px 0 4px; }
.swatch { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 4px; vertical-align: -1px; }
.swatch.c1 { background: #0b3d91; }
.swatch.c3 { background: #0d9488; }
.swatch.warn { background: #d97706; }
.swatch.mid { background: #94a3b8; }
figure.chart, figure.all {
  margin: 2px 0 4px;
  padding: 6px 8px;
  border: 1px solid var(--bq-border);
  background: #ffffff;
  break-inside: avoid;
}
figure.chart svg, figure.all svg { display: block; width: 100%; height: auto; }
figure.quad svg { max-height: 112mm; width: auto; margin: 0 auto; }
figure.all svg { max-height: 156mm; width: auto; margin: 0 auto; }
svg .grid { stroke: #e5e9f0; stroke-width: 1; }
svg .base, svg .axis, svg .xtick { stroke: #98a8c0; stroke-width: 1; }
svg .medline { stroke: #7f95b8; stroke-width: 1.1; stroke-dasharray: 4 3; }
svg .tick { fill: #475467; font-size: 10.6px; }
svg .qlabel { fill: #667085; font-size: 11px; font-weight: 700; opacity: 0.78; }
svg .pointname { fill: #111827; font-size: 10.4px; font-weight: 500; }
figure.all svg .sline { fill: none; stroke: #b8c2cf; stroke-width: 1.0; opacity: 0.52; stroke-linejoin: round; stroke-linecap: round; }
figure.all svg .sline.c1 { stroke: #0b3d91; }
figure.all svg .sline.c2 { stroke: #d97706; }
figure.all svg .sline.c3 { stroke: #0d9488; }
figure.all svg .sline.c4 { stroke: #ca8a04; }
figure.all svg .sline.col { opacity: 1; stroke-width: 2.0; }
figure.all svg .sline.bm { stroke: #111827; stroke-dasharray: 5 3; stroke-width: 1.45; opacity: 0.9; }
figure.all svg .lab text { fill: #475467; }
figure.all svg .lab.col text, figure.all svg .lab.bm text { fill: #0f2f5f; font-weight: 700; }
figure.all svg .lab .dotk { fill: #b8c2cf; }
figure.all svg .lab.c1 .dotk { fill: #0b3d91; }
figure.all svg .lab.c2 .dotk { fill: #d97706; }
figure.all svg .lab.c3 .dotk { fill: #0d9488; }
figure.all svg .lab.c4 .dotk { fill: #ca8a04; }
figure.all svg .lab.bm .dotk { fill: #111827; }
figure.all svg .lead { stroke: #cbd5e1; stroke-width: 0.9; fill: none; }

/* Disclaimer */
.disclaimer {
  margin-top: 8px;
  border: 1px solid #fedf89;
  background: #fffbeb;
  color: #7a2e0e;
  padding: 7px 10px;
  font-size: 7.6px;
  line-height: 1.45;
  break-inside: avoid;
}

/* Compact 2x2 per page archive cards */
.arc-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.arc-card {
  border: 1px solid var(--bq-border);
  border-top: 2px solid var(--bq-navy);
  background: #ffffff;
  padding: 5.5px 7px;
  break-inside: avoid;
  font-size: 7px;
}
.arc-head {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
  padding-bottom: 3px;
  margin-bottom: 3px;
  border-bottom: 1px solid #e5e9f0;
  font-size: 7.8px;
}
.arc-head b { color: var(--bq-navy-dark); }
.arc-head .sc-sum { color: #475467; font-size: 7.1px; }
.rbadges { display: inline-flex; gap: 3px; margin-left: auto; align-items: center; }
.rbadge { font-style: normal; font-size: 6.4px; padding: 0.5px 4px; border: 1px solid var(--bq-border); background: #f8fafc; color: #344054; border-radius: 2px; }
.rbadge.b-pos { color: #0b3d91; border-color: #b6c8e6; background: #eef3fb; }
.rbadge.b-neg { color: #b42318; border-color: #fecdca; background: #fef3f2; }
.runnote { margin: 2px 0 3px; padding: 2.5px 5px; border-left: 2.5px solid #d97706; background: #fffbeb; color: #7a2e0e; font-size: 6.6px; }
.core-line { margin: 2px 0 4px; color: #1f2937; font-size: 6.95px; line-height: 1.32; }
dl.facts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 3px 6px;
  margin: 0 0 4px;
  padding: 4px 5px;
  background: #f8fafc;
  border: 1px solid #e5e9f0;
}
dl.facts dt { font-size: 6px; color: var(--bq-muted); line-height: 1.2; }
dl.facts dd { margin: 0; font-size: 6.6px; font-weight: 700; color: #0f2f5f; line-height: 1.25; }
table.results { font-size: 6.6px; margin: 0; }
table.results thead th:first-child, table.results tbody th { text-align: left; }
table.results th, table.results td { padding: 1.65px 4px; line-height: 1.2; }
"""

    archive_html = "\n".join(archive_cards)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{htmllib.escape(title)} - BewinQuant Research</title>
<style>{css}</style>
</head>
<body>
<div class="page-watermark">BewinQuant</div>
<header class="report-header">
  <div class="brand-lockup">{logo_html}</div>
  <div class="report-meta">
    <b>Quant Arena Benchmark</b>
    <span>LLM Quantitative Strategy Research</span>
    <span>{REPORT_DATE}</span>
  </div>
</header>
<main>
  <p class="kicker">BewinQuant · Quantitative Benchmark Report</p>
  <section class="cover">
    <div class="cover-head">
      <div>
        <h1>{htmllib.escape(title)}</h1>
        <div class="company-line">CTA 与市场中性两场实盘级回测 · 统一平台 / 统一费用 / 17 个月样本外检验</div>
      </div>
      <div class="tag-row">
        <span class="bq-tag ok">21 款模型 · 64 份有效答卷</span>
        <span class="bq-tag">评分版本 v5</span>
        <span class="bq-tag">2025-07 至 2026-11 样本外</span>
      </div>
    </div>
    <div class="metric-grid">{kpi_html}</div>
  </section>

  <!-- Page 1: Champion main table -->
  <div class="part-bar"><span class="part-no">一</span><h1>巅峰对决：总排名、评分与上榜理由</h1></div>
  <section class="card">{champ_table_card}</section>

  <!-- Page 2: Quadrant + 6 verdict cards -->
  <div class="page-break"></div>
  <section class="card">{quad_card}</section>
  <section class="card" style="margin-top:8px">{verdict_card}</section>

  <!-- Page 3: Rules -->
  <div class="page-break"></div>
  <div class="part-bar"><span class="part-no">二</span><h1>统一赛制与双题差异</h1></div>
  <section class="card">{rules_card}</section>
  <div class="disclaimer" style="margin-top:10px">
    <strong>阅读说明：</strong>CTA 考题关注单币量价时序趋势与突破，允许方向性净敞口；市场中性考题关注横截面多空对冲，要求 15m |净敞口| ≤ 10%、|Beta| ≤ 0.20（超标按比例打折）。两题均以 100,000 USDT 空仓起步，单币权重 ≤ 0.25、总杠杆 ≤ 2.0，计入每侧 6 bps（4 bps 手续费 + 2 bps 滑点）及真实资金费。综合总分 = 0.5 × CTA 均分 + 0.5 × 中性均分。
  </div>

  <!-- Page 4: CTA curves -->
  <div class="page-break"></div>
  <div class="part-bar"><span class="part-no">三</span><h1>分赛场核心战况：CTA 赛场（31 份有效答卷）</h1><span class="part-sub">默认按总分前 4 名着色，虚线为等权买入持有基准</span></div>
  <section class="card">{cta_fig}</section>

  <!-- Page 5: CTA rank table -->
  <div class="page-break"></div>
  <section class="card">{cta_rank}</section>

  <!-- Page 6: CTA quarter table -->
  <div class="page-break"></div>
  <section class="card">{cta_q}</section>

  <!-- Page 7: Neutral curves -->
  <div class="page-break"></div>
  <div class="part-bar"><span class="part-no">三</span><h1>分赛场核心战况：市场中性赛场（33 份有效答卷）</h1><span class="part-sub">默认按总分前 4 名着色，虚线为等权买入持有基准</span></div>
  <section class="card">{neu_fig}</section>

  <!-- Page 8: Neutral rank table -->
  <div class="page-break"></div>
  <section class="card">{neu_rank}</section>

  <!-- Page 9: Neutral quarter table -->
  <div class="page-break"></div>
  <section class="card">{neu_q}</section>

  <!-- Page 10: Insights & Selection + Disclaimer -->
  <div class="page-break"></div>
  <div class="part-bar"><span class="part-no">四</span><h1>跨题核心发现与选型建议</h1></div>
  <section class="card">{findings_card}</section>
  <section class="card" style="margin-top:8px">{picks_card}</section>
  <div class="disclaimer">
    <strong>免责声明与数据边界：</strong>本报告为 BewinQuant Research 内部定量评测资料，基于 Quant Arena（<code>crypto_cta_v1</code> / <code>crypto_neutral_v1</code>）冻结答卷与本地回测快照生成。全部样本外结果绑定单一 17 个月历史窗口（2025-07-01 至 2026-11-30，等权基准 −39.5%），不可直接外推至单边牛市或实盘滑点环境；等效费用按公开 API 价格折算，仅供参考，不构成任何投资建议或模型采购保证。
  </div>

  <!-- Page 11+: Archive 2x2 per page -->
  <div class="page-break"></div>
  <div class="part-bar"><span class="part-no">附</span><h1>64 份答卷精简速查档案</h1><span class="part-sub">按赛场与总分排列（CTA 31 份 + 中性 33 份）</span></div>
  <div class="arc-grid">
    {archive_html}
  </div>
</main>
</body>
</html>"""


def main() -> None:
    html_str = build_pdf_html()
    with tempfile.TemporaryDirectory(prefix="bq-quant-pdf-") as tmpdir:
        html_path = Path(tmpdir) / "report.html"
        profile_dir = Path(tmpdir) / "chrome-profile"
        profile_dir.mkdir()
        html_path.write_text(html_str, encoding="utf-8")
        # To examine the page, set BEWINQUANT_PDF_HTML to a path. The script writes a copy of the page there.
        keep_html = os.environ.get("BEWINQUANT_PDF_HTML")
        if keep_html:
            Path(keep_html).parent.mkdir(parents=True, exist_ok=True)
            Path(keep_html).write_text(html_str, encoding="utf-8")

        cmd = [
            CHROME,
            *CHROMIUM_FLAGS,
            f"--user-data-dir={profile_dir}",
            f"--print-to-pdf={OUT_PDF}",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not OUT_PDF.exists() or OUT_PDF.stat().st_size == 0:
            raise RuntimeError(f"Chrome failed (rc={res.returncode}): {res.stderr[:500]}")

    pdf_bytes = OUT_PDF.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page\b(?!s)", pdf_bytes))
    print(f"Wrote {OUT_PDF} ({len(pdf_bytes):,} bytes, {pages} pages)")


if __name__ == "__main__":
    main()
