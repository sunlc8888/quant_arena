"""Apply version 2 format, print, visual, and UX polish to the neutral report.

Usage: build_v2_polish.py <input html> <output html>

Reads the report produced by build_v3_neutral.py and the frozen run records of
crypto_neutral_v1. It keeps all numbers, sections, ordering, and accepted label
policies intact, while upgrading:
  - Single consolidated @media print block (consistent light palette, no shadows).
  - Unified brand color (--series-1), subtle table zebra striping & hover states.
  - Four-tier left accent stripe on #tbl-overall and bolder total dividers on heat tables.
  - Subtle '*' footnote indicator with hover title on '合规' pills whose platform
    run.json keeps original labels (without changing the accepted display status).
  - Dynamic family counts in filterbars and '基准常驻' hint on #tbl-r1-rank.
  - Slim reading progress bar at the top of the sticky nav.
  - Appendix live search box, round filter pills, and visible expanded counter.
  - Keyboard shortcut hints on interactive curve charts and concise provenance footer.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

RESULTS = Path.home() / "quant_arena_results" / "crypto_neutral_v1"
SRC = Path(sys.argv[1])
DST = Path(sys.argv[2])


def load_label_notes() -> dict[tuple[str, int], str]:
    """Return {(display_model, run_num): tooltip} for compliant-displayed runs with raw platform labels."""
    notes: dict[tuple[str, int], str] = {}
    for p in sorted(RESULTS.glob("*/run.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("baseline"):
            continue
        labels = d.get("labels") or []
        if labels and labels != ["✅ 完全合规"] and not any(x.startswith("🚨") for x in labels):
            joined = "、".join(labels)
            if d["name"] == "gpt-6.2-astra__run2":
                notes[(d["model"], int(d["run"]))] = f"平台原始标签：{joined}（额度中断、策略完整且通过 3 次回测；操作者确认合规有效，详见表注与附录）"
            else:
                notes[(d["model"], int(d["run"]))] = f"平台原始标签：{joined}（实际运行档位与登记不同；报告显示实际档位并按合规展示，详见表注与附录）"
    return notes


def strip_media_print_blocks(css: str) -> str:
    """Remove all existing @media print { ... } blocks accurately using brace depth."""
    out: list[str] = []
    i = 0
    n = len(css)
    while i < n:
        idx = css.find("@media print", i)
        if idx == -1:
            out.append(css[i:])
            break
        out.append(css[i:idx])
        brace = css.find("{", idx)
        if brace == -1:
            out.append(css[idx:])
            break
        depth = 0
        j = brace
        while j < n:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
                if depth == 0:
                    j += 1
                    break
            j += 1
        i = j
    return "".join(out)


def enhance_filterbar_counts(html: str, table_id: str) -> str:
    """Populate exact (count) labels on every family button of a table's filterbar."""
    m_tbl = re.search(rf'<table[^>]*id="{table_id}"[^>]*>(.*?)</table>', html, re.S)
    if not m_tbl:
        return html
    fam_counts: dict[str, int] = {}
    total = 0
    for tr_attrs in re.findall(r"<tr([^>]*)>", m_tbl.group(1)):
        m_fam = re.search(r'data-fam="([^"]+)"', tr_attrs)
        if m_fam:
            total += 1
            fam = m_fam.group(1)
            fam_counts[fam] = fam_counts.get(fam, 0) + 1

    fam_labels = {
        "all": f"全部 ({total})",
        "gemini": f"Gemini ({fam_counts.get('gemini', 0)})",
        "claude": f"Claude ({fam_counts.get('claude', 0)})",
        "gpt": f"GPT ({fam_counts.get('gpt', 0)})",
        "deepseek": f"DeepSeek ({fam_counts.get('deepseek', 0)})",
        "other": f"其他 ({fam_counts.get('other', 0)})",
    }

    def repl_bar(m: re.Match[str]) -> str:
        bar = m.group(0)
        for fam, label in fam_labels.items():
            bar = re.sub(
                rf'(<button[^>]*data-fam="{fam}"[^>]*>)[^<]*(</button>)',
                lambda bm, lbl=label: bm.group(1) + lbl + bm.group(2),
                bar,
            )
        return bar

    return re.sub(
        rf'<div class="filterbar" data-table="{table_id}">.*?</div>',
        repl_bar,
        html,
        count=1,
        flags=re.S,
    )


def add_label_asterisks(html: str, label_notes: dict[tuple[str, int], str]) -> str:
    """Add a subtle '*' superscript with tooltip next to '合规' pills that carry raw platform labels."""
    def patch_table(table_html: str, run_num: int | None) -> str:
        def patch_row(m: re.Match[str]) -> str:
            tr = m.group(0)
            m_name = re.search(r"<th[^>]*>(.*?)</th>", tr, re.S)
            if not m_name:
                return tr
            disp = html_lib.unescape(re.sub(r"<[^>]+>", "", m_name.group(1)).strip())
            tips: list[str] = []
            if run_num is not None:
                if (disp, run_num) in label_notes:
                    tips.append(label_notes[(disp, run_num)])
            else:
                for rn in (1, 2):
                    if (disp, rn) in label_notes:
                        prefix = f"第{('一' if rn == 1 else '二')}轮 · "
                        tips.append(prefix + label_notes[(disp, rn)])
            if not tips:
                return tr
            tip_attr = html_lib.escape("；".join(tips), quote=True)
            sup = f'<sup class="lbl-mark" title="{tip_attr}" aria-label="{tip_attr}">*</sup>'
            return tr.replace('<span class="pill ok">合规</span>', f'<span class="pill ok">合规{sup}</span>', 1)

        return re.sub(r"<tr[^>]*>.*?</tr>", patch_row, table_html, flags=re.S)

    # R1 rank table
    html = re.sub(
        r'<table class="overview rank sortable" id="tbl-r1-rank">.*?</table>',
        lambda m: patch_table(m.group(0), 1),
        html,
        count=1,
        flags=re.S,
    )
    # R2 rank table (immediately after <h2>第二轮的排名</h2>)
    m_r2h = html.find("<h2>第二轮的排名</h2>")
    if m_r2h != -1:
        m_r2t = re.search(r'<table class="overview rank sortable">.*?</table>', html[m_r2h:], re.S)
        if m_r2t:
            s = m_r2h + m_r2t.start()
            e = m_r2h + m_r2t.end()
            html = html[:s] + patch_table(m_r2t.group(0), 2) + html[e:]
    # Overall table
    html = re.sub(
        r'<table class="overview rank tiers sortable" id="tbl-overall">.*?</table>',
        lambda m: patch_table(m.group(0), None),
        html,
        count=1,
        flags=re.S,
    )
    return html


def add_tier_classes(html: str) -> str:
    """Tag each data row of #tbl-overall with tier-1..tier-4 for subtle left accent border."""
    m = re.search(r'<table class="overview rank tiers sortable" id="tbl-overall">.*?</table>', html, re.S)
    if not m:
        return html

    def patch_row(rm: re.Match[str]) -> str:
        open_tag, body = rm.group(1), rm.group(2)
        m_tier = re.search(r'data-sort="([1-4])"[^>]*>第[一二三四]档</td>', body)
        if not m_tier:
            return rm.group(0)
        cls_add = f"tier-{m_tier.group(1)}"
        if 'class="' in open_tag:
            open_tag = re.sub(r'class="([^"]*)"', rf'class="\1 {cls_add}"', open_tag, count=1)
        else:
            open_tag += f' class="{cls_add}"'
        return f"<tr{open_tag}>{body}</tr>"

    patched = re.sub(r"<tr([^>]*)>(.*?)</tr>", patch_row, m.group(0), flags=re.S)
    return html[: m.start()] + patched + html[m.end() :]


def main() -> None:
    src_html = SRC.read_text(encoding="utf-8")
    label_notes = load_label_notes()
    html = src_html

    # 1. Title, eyebrow, and concise v2 subtitle tag
    html = html.replace("<title>中性考题最终报告</title>", "<title>中性考题最终报告 v2</title>", 1)
    html = html.replace(
        "QUANT ARENA · CRYPTO NEUTRAL V1 BENCHMARK",
        "QUANT ARENA · CRYPTO NEUTRAL V1 · REPORT V2",
        1,
    )
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    html = re.sub(
        r"生成时间：\d{4}-\d{2}-\d{2} \d{2}:\d{2}。",
        f"版本：v2 · 生成时间：{now_str}。",
        html,
        count=1,
    )

    # 2. Reading progress bar inside sticky topnav
    html = html.replace(
        '<nav class="topnav" aria-label="章节导航">',
        '<nav class="topnav" aria-label="章节导航">\n<div class="read-progress" aria-hidden="true"></div>',
        1,
    )

    # 3. Enhance filterbars with exact counts
    html = enhance_filterbar_counts(html, "tbl-r1-rank")
    html = enhance_filterbar_counts(html, "tbl-overall")
    # Update total label on tbl-overall runs=all to show count
    m_ov = re.search(r'<table[^>]*id="tbl-overall"[^>]*>(.*?)</table>', html, re.S)
    if m_ov:
        ov_total = len(re.findall(r'data-runs="[12]"', m_ov.group(1)))
        html = html.replace(
            '<button type="button" data-runs="all" class="on">全部</button>',
            f'<button type="button" data-runs="all" class="on">全部 ({ov_total})</button>',
            1,
        )

    # 4. Subtle '*' superscript on compliant-displayed rows that keep raw platform labels
    html = add_label_asterisks(html, label_notes)

    # 5. Four-tier left accent class on #tbl-overall
    html = add_tier_classes(html)

    # 6. Upgrade keyboard shortcut hint on interactive all-curves charts
    html = html.replace(
        "最多锁定 4 条线来对比，再点一次取消。</span>",
        '最多锁定 4 条线来对比，再点一次取消。<kbd>←</kbd><kbd>→</kbd> 逐日，<kbd>Shift</kbd>+<kbd>←</kbd><kbd>→</kbd> 按月。</span>',
    )

    # 7. Upgrade appendix foldbar with search input, round filter pills, and live counter
    r1_count = len(re.findall(r'<details class="run" id="run-\d+">', html))
    r2_count = len(re.findall(r'<details class="run" id="r2-[^"]+">', html))
    all_count = r1_count + r2_count
    new_foldbar = (
        '<div class="chartbar foldbar" id="appendix-bar">'
        '<input type="search" id="app-search" class="app-search" placeholder="筛选模型或策略关键词…" aria-label="筛选附录策略">'
        '<span class="fsep"></span>'
        f'<button type="button" data-app-round="all" class="on">全部 ({all_count})</button>'
        f'<button type="button" data-app-round="1">第一轮 ({r1_count})</button>'
        f'<button type="button" data-app-round="2">第二轮 ({r2_count})</button>'
        '<span class="fsep"></span>'
        '<button type="button" data-open="1">展开当前</button>'
        '<button type="button" data-open="0">全部折叠</button>'
        f'<span class="app-stat" id="app-stat" aria-live="polite">显示 {all_count} / {all_count} · 已展开 0</span>'
        "</div>"
    )
    html = html.replace(
        '<div class="chartbar foldbar"><button type="button" data-open="1">全部展开</button><button type="button" data-open="0">全部折叠</button></div>',
        new_foldbar,
        1,
    )

    # 8. Add subtle provenance footer inside .wrap
    footer_html = (
        '<footer class="report-footer">'
        "<div><b>Quant Arena · crypto_neutral_v1</b> · 报告版本 v2（离线自包含单文件 HTML）</div>"
        "<div>评分版本：v5（年化收益 0%–30%、最大回撤 25%–2%、Sharpe −0.5–3.0、一致性 0–1） · 复现命令：<code>scripts/neutral_report/build.sh v2</code></div>"
        "</footer>"
    )
    m_end = re.search(r"</div>\s*</div>\s*</body>", html)
    assert m_end, "Could not locate closing container tags"
    html = html[: m_end.start()] + footer_html + "\n" + html[m_end.start() :]

    # 9. Consolidate all @media print blocks + add v2 visual/typography polish CSS
    m_style = re.search(r"<style>(.*?)</style>", html, re.S)
    assert m_style, "Could not locate <style>"
    css = strip_media_print_blocks(m_style.group(1))
    # Unify legacy blue #2370cd -> var(--series-1)
    css = css.replace("#2370cd", "var(--series-1)")

    v2_css = """
/* === V2 Polish: Unified colors, subtle hierarchy, search bar, progress bar, single print stylesheet === */
.read-progress{position:absolute;left:0;right:0;top:0;height:2px;border-radius:12px 12px 0 0;overflow:hidden;pointer-events:none}
.read-progress::after{content:"";display:block;height:100%;width:var(--read-pct,0%);background:var(--series-1);transition:width .08s linear}
.kpi-val,.kpi-sub,table,summary,.rbadge{font-feature-settings:"tnum" 1}
.kpi{transition:border-color .15s,box-shadow .15s}
.kpi:hover{border-color:var(--axis)}
.part,.card[id],details.run{scroll-margin-top:76px}

/* Subtle zebra + row hover for analytical overview tables (not heat/matrix) */
table.overview:not(.versus) tbody tr:nth-child(even):not(.total) td:not([style*="background"]),
table.overview:not(.versus) tbody tr:nth-child(even):not(.total) th{background-color:rgba(15,23,42,.018)}
:root[data-theme="dark"] table.overview:not(.versus) tbody tr:nth-child(even):not(.total) td:not([style*="background"]),
:root[data-theme="dark"] table.overview:not(.versus) tbody tr:nth-child(even):not(.total) th{background-color:rgba(255,255,255,.022)}
@media (prefers-color-scheme:dark){
  :root:where(:not([data-theme="light"])) table.overview:not(.versus) tbody tr:nth-child(even):not(.total) td:not([style*="background"]),
  :root:where(:not([data-theme="light"])) table.overview:not(.versus) tbody tr:nth-child(even):not(.total) th{background-color:rgba(255,255,255,.022)}
}
table.overview tbody tr:hover:not(.total) th,
table.overview tbody tr:hover:not(.total) td:not([style*="background"]){background-color:var(--surface-2)}
table.overview tbody tr.total th,table.overview tbody tr.total td{background-color:var(--thead-bg);font-weight:550}
table.heat tbody tr.total:first-of-type th,table.heat tbody tr.total:first-of-type td,
table.heat tbody tr:nth-last-child(2) th,table.heat tbody tr:nth-last-child(2) td{border-top:2px solid var(--axis)}

/* Four-tier left indicator stripe on #tbl-overall (border-left works reliably in both screen & print) */
table#tbl-overall tbody tr.tier-1 td:first-child{border-left:3px solid var(--c1)}
table#tbl-overall tbody tr.tier-2 td:first-child{border-left:3px solid var(--c3)}
table#tbl-overall tbody tr.tier-3 td:first-child{border-left:3px solid var(--warn)}
table#tbl-overall tbody tr.tier-4 td:first-child{border-left:3px solid var(--mid)}

/* Improved pill contrast in both light & dark modes + subtle asterisk footnote marker */
.pill.ok{background:rgba(16,185,129,.15);color:#065f46;border:1px solid rgba(16,185,129,.28)}
.pill.warn{background:rgba(245,158,11,.18);color:#92400e;border:1px solid rgba(245,158,11,.34)}
.pill.bad{background:rgba(239,68,68,.18);color:#991b1b;border:1px solid rgba(239,68,68,.34);font-weight:600}
@media (prefers-color-scheme:dark){
  :root:where(:not([data-theme="light"])) .pill.ok{background:rgba(16,185,129,.18);color:#6ee7b7;border-color:rgba(16,185,129,.34)}
  :root:where(:not([data-theme="light"])) .pill.warn{background:rgba(245,158,11,.20);color:#fcd34d;border-color:rgba(245,158,11,.36)}
  :root:where(:not([data-theme="light"])) .pill.bad{background:rgba(239,68,68,.22);color:#fca5a5;border-color:rgba(239,68,68,.38)}
}
:root[data-theme="dark"] .pill.ok{background:rgba(16,185,129,.18);color:#6ee7b7;border-color:rgba(16,185,129,.34)}
:root[data-theme="dark"] .pill.warn{background:rgba(245,158,11,.20);color:#fcd34d;border-color:rgba(245,158,11,.36)}
:root[data-theme="dark"] .pill.bad{background:rgba(239,68,68,.22);color:#fca5a5;border-color:rgba(239,68,68,.38)}
.lbl-mark{color:var(--warn);font-weight:800;margin-left:2px;font-size:11px;cursor:help}

/* Subtle kbd chips */
kbd{font:11px ui-monospace,SFMono-Regular,Menlo,monospace;padding:1px 5px;border-radius:4px;
  border:1px solid var(--axis);background:var(--surface-2);color:var(--text-primary);margin:0 1px}

/* Appendix search & filter bar */
.foldbar{padding:10px 12px;background:var(--surface-1);border:1px solid var(--border);border-radius:12px;box-shadow:var(--shadow-sm);margin:14px 0 6px}
.foldbar .fsep{width:1px;height:18px;background:var(--grid);margin:0 2px}
.app-search{font:inherit;font-size:13px;padding:4px 10px;border-radius:8px;border:1px solid var(--axis);
  background:var(--plane);color:var(--text-primary);min-width:190px;outline:none;transition:border-color .15s}
.app-search:focus{border-color:var(--series-1)}
.app-stat{margin-left:auto;font-size:12.5px;color:var(--text-secondary);font-variant-numeric:tabular-nums}
.app-empty{padding:24px;text-align:center;color:var(--text-secondary);background:var(--surface-1);border:1px dashed var(--axis);border-radius:12px;margin:12px 0}
details.run:hover:not([open]){border-color:var(--axis)}

/* Clean provenance footer */
.report-footer{margin:40px 0 8px;padding:16px 4px 4px;border-top:1px solid var(--grid);
  display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 20px;font-size:12.5px;color:var(--text-secondary)}
.report-footer b{color:var(--text-primary);font-weight:600}

/* === Single Consolidated Print Stylesheet (always light, clean page breaks, full appendix) === */
@media print{
  *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  :root:root .viz-root,:root[data-theme] .viz-root{
    color-scheme:light;background:#ffffff;padding:0;font-size:11.5px;line-height:1.45;
    --plane:#ffffff;--surface-1:#ffffff;--surface-2:#f8fafc;--thead-bg:#f8fafc;
    --text-primary:#14171a;--text-secondary:#5b6470;--grid:#e5e7eb;--axis:#c4cad3;
    --border:rgba(15,23,42,.12);--band:rgba(15,23,42,.035);--series-1:#2563eb;
    --c1:#2563eb;--c2:#ea580c;--c3:#0d9488;--c4:#eab308;--bad:#dc2626;--warn:#d97706;--mid:#94a3b8;
    --shadow-sm:none;--shadow-nav:none;
  }
  .wrap{max-width:none}
  .topnav,.chartbar,.filterbar,.lockbar,.csvbar,.theme-btn,.nav-actions,.tip,.hover-hint,.read-progress,.app-empty,details:not(.run){display:none!important}
  .card,section.run,.kpi,.foldbar{box-shadow:none!important}
  .card,section.run{border:none;padding:0;margin:0 0 11px;border-radius:0}
  .hero{margin:0 0 10px}
  .kpi-grid{grid-template-columns:repeat(4,1fr);margin:10px 0 8px;gap:8px}
  .kpi{padding:9px 11px}
  .part{break-before:page;margin:0 0 8px;padding-top:2px;border-top:none}
  .part#rules{break-before:auto;margin-top:12px;padding-top:10px;border-top:1px solid var(--axis)}
  details.run{display:block!important;border:none;padding:0;margin:0 0 10px;break-before:page}
  details.run>summary{padding:4px 0 8px;font-size:14.5px}
  details.run>summary::before{content:none}
  h1{font-size:20px}h2{font-size:16px;margin:0 0 6px}h3{font-size:13.5px;margin:10px 0 4px;padding-top:6px}h4{font-size:12px;margin:8px 0 1px}
  h2,h3,h4,.legend,.note,h2+p,h3+p{break-after:avoid}
  figure.chart,figure.all,.card:has(> figure.all),.panel,table.results,dl.facts,.runnote,li,tr,.finding,.finding-grid,.pair,p.note{break-inside:avoid}
  table.heat tbody tr.total th,table.heat tbody tr.total td{background-color:var(--thead-bg)}
  table{font-size:10.6px}th,td{padding:3px 5.5px}td.labels{white-space:normal}
  table.sortable thead th::after{content:none!important}
  table.score-cell,td.score-cell{padding-bottom:6px}
  .scroll{overflow:visible}
  .scroll table.rank thead th:first-child,.scroll table.rank tbody td:first-child,
  .scroll table.rank thead th:nth-child(2),.scroll table.rank tbody th:nth-child(2),
  .scroll table:not(.rank):not(.rules) thead th:first-child,.scroll table:not(.rank):not(.rules) tbody th:first-child{
    position:static;
  }
  .scroll table.rank tbody th:nth-child(2),
  .scroll table:not(.rank):not(.rules) tbody th:first-child{box-shadow:none}
  .finding-grid{grid-template-columns:repeat(2,1fr);gap:8px;margin:8px 0 6px}
  .finding-grid .finding{padding:9px 11px}
  .panels{grid-template-columns:repeat(4,1fr);gap:8px}
  .panel{padding:6px 6px 2px}
  .tables{grid-template-columns:1fr 1fr}
  figure.chart:not(.compact) svg{max-height:285px}
  .pill{font-size:10.5px;padding:0 6px}
  .pill.ok{background:rgba(16,185,129,.14);color:#065f46;border-color:rgba(16,185,129,.30)}
  .pill.warn{background:rgba(245,158,11,.16);color:#92400e;border-color:rgba(245,158,11,.35)}
  .pill.bad{background:rgba(239,68,68,.16);color:#991b1b;border-color:rgba(239,68,68,.35)}
  .report-footer{margin-top:14px;font-size:10px}
  a{text-decoration:none}
}
"""
    html = html[: m_style.start()] + "<style>" + css + v2_css + "</style>" + html[m_style.end() :]

    # 10. Inject lightweight v2 JS enhancements (reading progress + appendix search/round filter/counter + print reset + base-row note)
    v2_js = r"""<script>
(function(){
  // 1. Reading progress bar inside sticky topnav
  const bar = document.querySelector('.read-progress');
  if (bar) {
    let tick = false;
    function updProg(){
      tick = false;
      const doc = document.documentElement;
      const max = Math.max(1, doc.scrollHeight - window.innerHeight);
      bar.style.setProperty('--read-pct', Math.min(100, Math.max(0, window.scrollY / max * 100)).toFixed(1) + '%');
    }
    window.addEventListener('scroll', function(){ if (!tick) { tick = true; requestAnimationFrame(updProg); } }, {passive: true});
    updProg();
  }

  // 2. Append '基准常驻' hint when #tbl-r1-rank is filtered
  document.querySelectorAll('.filterbar[data-table="tbl-r1-rank"]').forEach(function(fb){
    const countEl = fb.querySelector('.fcount');
    if (!countEl) return;
    const obs = new MutationObserver(function(){
      if (countEl.textContent && countEl.textContent.indexOf('基准') === -1) {
        countEl.textContent += '（基准行常驻）';
      }
    });
    obs.observe(countEl, {childList: true, characterData: true, subtree: true});
  });

  // 3. Appendix live search, round filter, visible-only expand, live counter, and print reset
  const appBar = document.getElementById('appendix-bar');
  const searchEl = document.getElementById('app-search');
  const statEl = document.getElementById('app-stat');
  const allDets = Array.prototype.slice.call(document.querySelectorAll('details.run'));
  if (appBar && allDets.length) {
    const rHead1 = Array.prototype.find.call(document.querySelectorAll('#appendix ~ h2'), function(h){ return h.textContent.indexOf('第一轮') !== -1; });
    const rHead2 = Array.prototype.find.call(document.querySelectorAll('#appendix ~ h2'), function(h){ return h.textContent.indexOf('第二轮') !== -1; });
    const rNote1 = rHead1 ? rHead1.nextElementSibling : null;
    const rNote2 = rHead2 ? rHead2.nextElementSibling : null;
    let emptyEl = document.createElement('div');
    emptyEl.className = 'app-empty';
    emptyEl.textContent = '没有匹配的策略记录。';
    emptyEl.hidden = true;
    appBar.insertAdjacentElement('afterend', emptyEl);

    const state = {round: 'all', q: ''};
    function detRound(d){ return d.id.indexOf('r2-') === 0 ? '2' : '1'; }
    function updateStat(){
      let vis = 0, opened = 0;
      allDets.forEach(function(d){ if (!d.hidden) { vis++; if (d.open) opened++; } });
      if (statEl) statEl.textContent = '显示 ' + vis + ' / ' + allDets.length + ' · 已展开 ' + opened;
      emptyEl.hidden = vis > 0;
      if (rHead1) {
        const has1 = allDets.some(function(d){ return !d.hidden && detRound(d) === '1'; });
        rHead1.hidden = !has1;
        if (rNote1 && rNote1.tagName === 'P') rNote1.hidden = !has1;
      }
      if (rHead2) {
        const has2 = allDets.some(function(d){ return !d.hidden && detRound(d) === '2'; });
        rHead2.hidden = !has2;
        if (rNote2 && rNote2.tagName === 'P') rNote2.hidden = !has2;
      }
    }
    function applyAppFilter(){
      const q = state.q.trim().toLowerCase();
      allDets.forEach(function(d){
        const okR = state.round === 'all' || detRound(d) === state.round;
        const okQ = !q || d.querySelector('summary').textContent.toLowerCase().indexOf(q) !== -1;
        d.hidden = !(okR && okQ);
      });
      updateStat();
    }
    appBar.querySelectorAll('button[data-app-round]').forEach(function(btn){
      btn.addEventListener('click', function(){
        state.round = btn.dataset.appRound;
        appBar.querySelectorAll('button[data-app-round]').forEach(function(b){ b.classList.toggle('on', b === btn); });
        applyAppFilter();
      });
    });
    if (searchEl) searchEl.addEventListener('input', function(){ state.q = searchEl.value; applyAppFilter(); });
    // Intercept foldbar 'expand visible' before generic handler so hidden items stay closed
    const expBtn = appBar.querySelector('button[data-open="1"]');
    if (expBtn) {
      expBtn.addEventListener('click', function(ev){
        ev.stopImmediatePropagation();
        allDets.forEach(function(d){
          if (!d.hidden) {
            d.open = true;
            d.dispatchEvent(new Event('toggle'));
          }
        });
        updateStat();
      }, true);
    }
    allDets.forEach(function(d){ d.addEventListener('toggle', updateStat); });
    window.addEventListener('beforeprint', function(){
      allDets.forEach(function(d){ d.dataset.wasHidden = d.hidden ? '1' : '0'; d.hidden = false; });
      if (rHead1) rHead1.hidden = false; if (rNote1 && rNote1.tagName === 'P') rNote1.hidden = false;
      if (rHead2) rHead2.hidden = false; if (rNote2 && rNote2.tagName === 'P') rNote2.hidden = false;
      emptyEl.hidden = true;
    });
    window.addEventListener('afterprint', function(){
      allDets.forEach(function(d){ d.hidden = d.dataset.wasHidden === '1'; });
      updateStat();
    });
    updateStat();
  }
})();
</script>"""
    html = html.replace("</body>", v2_js + "\n</body>", 1)

    DST.write_text(html, encoding="utf-8")
    print(f"Wrote {DST} ({DST.stat().st_size:,} bytes, from {SRC.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
