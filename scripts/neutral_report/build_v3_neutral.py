"""Add the format of version 3 to the page of the neutral report.

Usage: build_v3_neutral.py <page of version 2> <output report>

The script reads the page of version 2 and its KPI file (<page>.kpi.json), and the
results of the challenge. It adds the header with the main numbers, the sort and the
filter of the tables, and the dark theme. The browser draws the curves from the data
in the page, thus the file is much smaller.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path

import sys

RESULTS = Path.home() / "quant_arena_results" / "crypto_neutral_v1"
SRC = Path(sys.argv[1])
DST = Path(sys.argv[2])
KPI = json.loads(SRC.with_suffix(".kpi.json").read_text(encoding="utf-8"))


def load_runs() -> dict[str, dict]:
    runs: dict[str, dict] = {}
    for p in sorted(RESULTS.glob("*/run.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        m = json.loads((p.parent / "metrics.json").read_text(encoding="utf-8"))
        d["metrics"] = m
        runs[d["name"]] = d
    return runs


def model_family(name: str) -> str:
    n = name.lower()
    if "gemini" in n:
        return "gemini"
    if any(k in n for k in ("fable", "opus", "sonnet", "haiku")):
        return "claude"
    if "gpt" in n:
        return "gpt"
    if "deepseek" in n:
        return "deepseek"
    return "other"


def extract_number_for_sort(text: str) -> str | None:
    s = text.strip()
    if not s or s == "—":
        return None
    if s == "超过 100%":
        return "999999"
    # Match pure number with optional sign, commas, %
    cleaned = s.replace(",", "").replace("−", "-")
    m = re.match(r"^([+-]?(?:\d+\.?\d*|\.\d+))%?$", cleaned)
    if m:
        return m.group(1)
    return None


def main() -> None:
    html = SRC.read_text(encoding="utf-8")
    runs = load_runs()

    # Build lookup by (display_model, run_num) -> run record
    by_model_run: dict[tuple[str, int], dict] = {}
    for k, r in runs.items():
        if r.get("baseline"):
            continue
        by_model_run[(r["model"], int(r["run"]))] = r

    # ------------------------------------------------------------------
    # 1. FIX ALL 5 R2 BUGS IN TEXT / DATA
    # ------------------------------------------------------------------

    # Update title & generation timestamp
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    html = re.sub(
        r"生成时间：\d{4}-\d{2}-\d{2} \d{2}:\d{2}。",
        f"生成时间：{now_str}。",
        html,
        count=1,
    )

    # ------------------------------------------------------------------
    # 2. HERO + 4-KPI OVERVIEW + TOPNAV WITH THEME TOGGLE (REMOVE DUPLICATE TOC)
    # ------------------------------------------------------------------
    old_header_re = re.compile(
        r'<h1[^>]*>中性考题最终报告</h1>\s*<p class="sub">.*?</p>\s*<nav class="topnav".*?</nav>\s*<div class="card">\s*<h2>报告的结构</h2>.*?</div>',
        re.S,
    )
    m_hdr = old_header_re.search(html)
    assert m_hdr, "Could not match header + topnav + TOC card"

    k = KPI
    new_header = f"""<header class="hero" id="top">
<div class="hero-top">
<div>
<div class="eyebrow">QUANT ARENA · CRYPTO NEUTRAL V1 BENCHMARK</div>
<h1>中性考题最终报告</h1>
<p class="sub">{k["models"]} 个参赛模型，{k["runs"]} 份冻结答卷。第一轮全员运行 1 次，第二轮 {k["two"]} 个模型独立复测。生成时间：{now_str}。</p>
</div>
</div>
<div class="kpi-grid">
<div class="kpi"><span class="kpi-label">参赛规模</span><b class="kpi-val">{k["models"]} <small>模型 / {k["runs"]} 答卷</small></b><span class="kpi-sub">{k["two"]} 个模型完成两轮独立复测</span></div>
<div class="kpi"><span class="kpi-label">样本外市场（17 个月）</span><b class="kpi-val neg">{k["equal_return"] * 100:+.1f}%</b><span class="kpi-sub">等权买入持有 15 币；{k["runs"]} 份答卷都满足中性要求</span></div>
<div class="kpi accent"><span class="kpi-label">综合均值榜首</span><b class="kpi-val">{k["first_mean"]:.2f} <small>{k["first"].replace(" 0813", "")}</small></b><span class="kpi-sub">两轮 {" / ".join(f"{v:.2f}" for v in k["first_values"])} · 第二名 {k["second"]} {k["second_mean"]:.2f}</span></div>
<div class="kpi"><span class="kpi-label">同模型重跑波动</span><b class="kpi-val">±{k["within_sd"]:.0f} <small>分（SD）</small></b><span class="kpi-sub">两次平均差 {k["mean_abs"]:.0f} 分 · 排名以均值为准</span></div>
</div>
<p class="pointer hero-pointer"><strong>先读这一点：</strong>第二部分和第三部分各自描述一轮的答卷。单次运行的名次波动很大（{k["two"]} 个模型重跑后排名相关系数 {k["corr_total"]:.2f}），两轮合并的大概排名与最终结论见<a href="#overall">第四部分</a>。报告内 <mark class="good">蓝底</mark> 表示好或赚钱，<mark class="bad">红底</mark> 表示差或亏损，<mark class="warn">橙底</mark> 表示需注意。</p>
</header>

<nav class="topnav" aria-label="章节导航">
<div class="nav-links">
<a href="#rules" data-part="rules">一 规则和流程</a>
<a href="#round1" data-part="round1">二 第一轮</a>
<a href="#round2" data-part="round2">三 第二轮</a>
<a href="#overall" data-part="overall">四 总成绩</a>
<a href="#final" data-part="final">最终总结</a>
<a href="#appendix" data-part="appendix">附录</a>
</div>
<div class="nav-actions">
<button type="button" class="theme-btn" id="theme-toggle" aria-label="切换明暗主题" title="切换亮色 / 暗色主题">切换主题</button>
<a class="totop" href="#top" title="回到顶部">↑ 顶部</a>
</div>
</nav>"""

    html = html[: m_hdr.start()] + new_header + html[m_hdr.end() :]

    # ------------------------------------------------------------------
    # 3. ENHANCE TABLES: DATA-SORT, FIX SORT BUGS, SCORE DATA-BARS, ROBUSTNESS ARROWS, FILTERS
    # ------------------------------------------------------------------

    # 3a. Fix "总分怎么算" scoring rules table class for clean left-alignment of 0/25pt columns
    pos_score_h2 = html.find("<h2>总分怎么算</h2>")
    assert pos_score_h2 != -1
    html = (
        html[:pos_score_h2]
        + html[pos_score_h2:].replace('<table class="rules">', '<table class="rules score-rules">', 1)
    )

    # 3b. Upgrade R1 & R2 robustness tables: shorter headers + ↑/↓ profit/drag direction badge on top coin
    r1_sorted = sorted(
        [r for r in runs.values() if not r.get("baseline") and r["run"] == 1],
        key=lambda x: -x["metrics"]["score"]["total"],
    )
    r2_sorted = sorted(
        [r for r in runs.values() if not r.get("baseline") and r["run"] == 2],
        key=lambda x: -x["metrics"]["score"]["total"],
    )

    for title, sub_runs in [("第一轮：稳健性检查", r1_sorted), ("第二轮：稳健性检查", r2_sorted)]:
        pos = html.find(f"<h2>{title}</h2>")
        assert pos != -1, f"Missing {title}"
        m_tbl = re.search(r'<table class="overview num sortable">.*?</table>', html[pos:], re.S)
        assert m_tbl
        tbl_html = m_tbl.group(0)
        # Clean concise headers (preserve existing attributes like class="left")
        tbl_html = re.sub(r"(<th[^>]*>)影响最大的币(</th>)", r"\1最大影响币\2", tbl_html)
        tbl_html = re.sub(r"(<th[^>]*>)它占全部盈亏的比例(</th>)", r"\1单币盈亏占比\2", tbl_html)
        tbl_html = re.sub(r"(<th[^>]*>)去掉它之后的净利润(</th>)", r"\1剔除后净利\2", tbl_html)
        tbl_html = re.sub(
            r"(<th[^>]*>)双倍成本下 Sharpe 的保留率(</th>)",
            r'<th title="验证段在双倍手续费和滑点下的 Sharpe 保留率">2×成本 Sharpe 留存\2',
            tbl_html,
        )
        # Inject ↑ / ↓ direction badge per row using exact net - profit_without_top
        tbody_m = re.search(r"(<tbody>)(.*?)(</tbody>)", tbl_html, re.S)
        assert tbody_m
        rows_html = re.findall(r"<tr[^>]*>.*?</tr>", tbody_m.group(2), re.S)
        assert len(rows_html) == len(sub_runs)
        new_rows = []
        for tr, r in zip(rows_html, sub_runs):
            aud = r["metrics"]["audit"]
            net = r["metrics"]["segments"]["test"]["final_equity"] - 100000.0
            wo = aud["profit_without_top"]
            top_pnl = net - wo
            coin = aud["top_instrument"]
            if top_pnl >= 0:
                badge = f'<span class="coin-cell">{coin}<i class="dir up" title="最大盈利来源（+{top_pnl:,.0f} USDT）">↑</i></span>'
            else:
                badge = f'<span class="coin-cell">{coin}<i class="dir dn" title="最大亏损拖累（{top_pnl:,.0f} USDT）">↓</i></span>'
            # Replace first <td>COIN</td>
            tr2 = re.sub(
                rf"<td([^>]*)>{re.escape(coin)}</td>",
                f'<td\\1 data-sort="{coin}">{badge}</td>',
                tr,
                count=1,
            )
            new_rows.append(tr2)
        tbl_html = tbl_html[: tbody_m.start(2)] + "".join(new_rows) + tbl_html[tbody_m.end(2) :]
        html = html[: pos + m_tbl.start()] + tbl_html + html[pos + m_tbl.end() :]
        # Append concise arrow legend to table note
        pos_note = html.find("“影响最大的币”是盈亏的绝对值最大的币。", pos)
        if pos_note != -1 and "↑ 表示盈利贡献最大" not in html[pos_note : pos_note + 300]:
            end_p = html.find("</p>", pos_note)
            html = (
                html[:end_p]
                + ' 币种旁的 <span class="dir up">↑</span> 表示最大盈利来源，<span class="dir dn">↓</span> 表示最大亏损拖累。'
                + html[end_p:]
            )

    # 3c. Fix R1 & R2 ranking table "总分" data-bar: replace full-height blue bg with clean bottom progress bar
    def clean_score_bar(match: re.Match) -> str:
        pct = match.group(1)
        val = match.group(2)
        return f'<td class="strong score-cell" style="--p:{pct}%">{val}</td>'

    html = re.sub(
        r'<td class="strong" style="background:linear-gradient\(90deg,rgba\(37,125,224,\.30\) ([\d.]+)%,transparent [\d.]+%\)">([\d.]+)</td>',
        clean_score_bar,
        html,
    )

    # 3d. Fix ALL 11 .sortable tables: inject exact data-sort, disable sort on long text cols, fix DeepSeek fixed-bottom, add family/runs metadata
    TIER_MAP = {"第一档": "1", "第二档": "2", "第三档": "3", "第四档": "4", "不排名": "99"}

    # Precompute exact fee/gross ratio for R1 & R2 profit tables so "超过 100%" sorts accurately
    exact_fee_pct: dict[tuple[str, int], float] = {}
    for (mname, rnum), r in by_model_run.items():
        aud = r["metrics"]["audit"]
        gross = aud["long_profit"] + aud["short_profit"]
        if gross <= 0:
            exact_fee_pct[(mname, rnum)] = 999999.0
        else:
            exact_fee_pct[(mname, rnum)] = aud["fees"] / gross * 100.0

    # Determine which round each table belongs to by position in HTML
    pos_r2_part = html.find('id="round2"')
    pos_ov_part = html.find('id="overall"')

    def enhance_sortable_table(match: re.Match) -> str:
        tbl_start = match.start()
        rnum_ctx = 1 if tbl_start < pos_r2_part else (2 if tbl_start < pos_ov_part else 0)
        full_tbl = match.group(0)
        thead_m = re.search(r"(<thead>)(.*?)(</thead>)", full_tbl, re.S)
        tbody_m = re.search(r"(<tbody>)(.*?)(</tbody>)", full_tbl, re.S)
        if not thead_m or not tbody_m:
            return full_tbl

        # Parse headers
        th_matches = list(re.finditer(r"<th([^>]*)>(.*?)</th>", thead_m.group(2), re.S))
        col_names = [re.sub(r"<[^>]+>", "", m.group(2)).strip() for m in th_matches]

        # Rebuild thead: mark non-sortable columns (策略的核心, 标签)
        new_thead_cells = []
        for m, cname in zip(th_matches, col_names):
            attrs, inner = m.group(1), m.group(2)
            if cname in ("策略的核心", "标签"):
                attrs = attrs + ' data-nosort="1"'
            new_thead_cells.append(f"<th{attrs}>{inner}</th>")
        new_thead = "<thead><tr>" + "".join(new_thead_cells) + "</tr></thead>"

        is_tiers_tbl = "tiers" in full_tbl[:120]
        is_r1_rank_tbl = ("overview rank sortable" in full_tbl[:120]) and rnum_ctx == 1

        # Rebuild tbody rows with exact data-sort & filter attributes
        new_trs = []
        for tr_m in re.finditer(r"<tr([^>]*)>(.*?)</tr>", tbody_m.group(2), re.S):
            tr_attrs, tr_body = tr_m.group(1), tr_m.group(2)
            cells = list(re.finditer(r"<(t[hd])([^>]*)>(.*?)</\1>", tr_body, re.S))
            plain_cells = [re.sub(r"<[^>]+>", "", c.group(3)).strip() for c in cells]

            # Identify model name for row metadata & fee lookup
            row_model = ""
            for ci, cname in enumerate(col_names):
                if cname in ("参赛模型", "策略") and ci < len(plain_cells):
                    row_model = re.sub(r"^\d+\.\s*", "", plain_cells[ci]).strip()
                    break

            is_baseline = "total" in tr_attrs
            is_violator = False  # the neutral report has no model that is out of the ranking

            # Keep DeepSeek V4 Pro pinned at bottom in Overall tiers table when sorting!
            if is_violator:
                if 'class="' in tr_attrs:
                    tr_attrs = tr_attrs.replace('class="', 'class="fixed-bottom ', 1)
                else:
                    tr_attrs += ' class="fixed-bottom"'

            # Add filter attributes on R1 rank table & Overall tiers table
            if (is_tiers_tbl or is_r1_rank_tbl) and not is_baseline:
                fam = model_family(row_model)
                tr_attrs += f' data-fam="{fam}"'
                if is_tiers_tbl:
                    has_r2 = plain_cells[4] != "—" if len(plain_cells) > 4 else False
                    tr_attrs += f' data-runs="{"2" if has_r2 else "1"}"'

            new_cells = []
            for ci, c in enumerate(cells):
                tag, c_attrs, c_inner = c.group(1), c.group(2), c.group(3)
                cname = col_names[ci] if ci < len(col_names) else ""
                ptext = plain_cells[ci]

                if "data-sort=" not in c_attrs and not is_baseline:
                    sort_val: str | None = None
                    if cname in ("参赛模型", "策略"):
                        # Strip leading "1. " rank prefix so sorting is truly alphabetical!
                        clean_name = re.sub(r"^\d+\.\s*", "", ptext).strip()
                        sort_val = clean_name
                    elif cname == "档":
                        sort_val = TIER_MAP.get(ptext, "99")
                    elif cname == "运行":
                        # "2 次，相差 9.5 分" -> sort by runs then smaller gap (2000 - diff); "1 次" -> 0
                        md = re.search(r"相差\s*([\d.]+)", ptext)
                        if md:
                            sort_val = f"{2000.0 - float(md.group(1)):.2f}"
                        elif "1 次" in ptext:
                            sort_val = "0"
                    elif cname == "手续费占毛利":
                        if ptext == "—":
                            sort_val = ""
                        elif (row_model, rnum_ctx) in exact_fee_pct:
                            sort_val = f"{exact_fee_pct[(row_model, rnum_ctx)]:.4f}"
                        else:
                            num = extract_number_for_sort(ptext)
                            sort_val = num if num is not None else ""
                    elif cname == "一致性带来的变化":
                        # "上升 2 名" -> +2, "下降 3 名" -> -3, "不变" -> 0
                        if ptext == "不变":
                            sort_val = "0"
                        else:
                            mc = re.search(r"(上升|下降)\s*(\d+)", ptext)
                            if mc:
                                sort_val = str(int(mc.group(2)) if mc.group(1) == "上升" else -int(mc.group(2)))
                    elif cname == "资金费信号":
                        sort_val = "1" if ptext == "用" else "0"
                    elif cname not in ("策略的核心", "标签", "影响最大的币", "最大影响币", "类型"):
                        num = extract_number_for_sort(ptext)
                        if num is not None:
                            sort_val = num

                    if sort_val is not None:
                        c_attrs += f' data-sort="{sort_val}"'

                new_cells.append(f"<{tag}{c_attrs}>{c_inner}</{tag}>")
            new_trs.append(f"<tr{tr_attrs}>{''.join(new_cells)}</tr>")

        new_tbody = "<tbody>" + "".join(new_trs) + "</tbody>"
        # Tag table with ID if it's R1 rank or Overall tiers so filter bars bind cleanly
        open_tag_end = full_tbl.find(">")
        open_tag = full_tbl[:open_tag_end]
        if is_r1_rank_tbl and 'id="' not in open_tag:
            open_tag += ' id="tbl-r1-rank"'
        elif is_tiers_tbl and 'id="' not in open_tag:
            open_tag += ' id="tbl-overall"'
        return open_tag + ">" + new_thead + new_tbody + "</table>"

    html = re.sub(
        r'<table class="[^"]*sortable[^"]*"[^>]*>.*?</table>',
        enhance_sortable_table,
        html,
        flags=re.S,
    )

    # 3e. Inject lightweight filter bars above R1 ranking table and Overall tiers table
    r1_filter_bar = (
        '<div class="filterbar" data-table="tbl-r1-rank">'
        '<span class="flabel">筛选家族：</span>'
        f'<button type="button" data-fam="all" class="on">全部 ({KPI["models"]})</button>'
        '<button type="button" data-fam="gemini">Gemini</button>'
        '<button type="button" data-fam="claude">Claude</button>'
        '<button type="button" data-fam="gpt">GPT</button>'
        '<button type="button" data-fam="deepseek">DeepSeek</button>'
        '<button type="button" data-fam="other">其他</button>'
        '<span class="fcount" aria-live="polite"></span>'
        "</div>"
    )
    html = html.replace(
        '<div class="scroll"><table class="overview rank sortable" id="tbl-r1-rank">',
        r1_filter_bar + '<div class="scroll"><table class="overview rank sortable" id="tbl-r1-rank">',
        1,
    )

    ov_filter_bar = (
        '<div class="filterbar" data-table="tbl-overall">'
        '<span class="flabel">运行：</span>'
        '<button type="button" data-runs="all" class="on">全部</button>'
        f'<button type="button" data-runs="2">两轮复测 ({KPI["two"]})</button>'
        f'<button type="button" data-runs="1">仅一轮 ({KPI["one"]})</button>'
        '<span class="fsep"></span>'
        '<span class="flabel">家族：</span>'
        '<button type="button" data-fam="all" class="on">全部</button>'
        '<button type="button" data-fam="gemini">Gemini</button>'
        '<button type="button" data-fam="claude">Claude</button>'
        '<button type="button" data-fam="gpt">GPT</button>'
        '<button type="button" data-fam="deepseek">DeepSeek</button>'
        '<button type="button" data-fam="other">其他</button>'
        '<span class="fcount" aria-live="polite"></span>'
        "</div>"
    )
    html = html.replace(
        '<div class="scroll"><table class="overview rank tiers sortable" id="tbl-overall">',
        ov_filter_bar + '<div class="scroll"><table class="overview rank tiers sortable" id="tbl-overall">',
        1,
    )

    # ------------------------------------------------------------------
    # 4. UPGRADE VISUALS: FINDING GRIDS, STACKED BAR LABELS, DUMBBELL BANDS, LOCKBAR, APPENDIX BADGES
    # ------------------------------------------------------------------

    # 4a. Wrap consecutive <div class="finding"> blocks into 2-column .finding-grid
    def wrap_findings(src_html: str, heading: str) -> str:
        pos = src_html.find(f"<h2>{heading}</h2>")
        assert pos != -1
        card_end = src_html.find("</div>\n\n<div", pos)
        if card_end == -1:
            card_end = src_html.find("</div>\n<div", pos)
        # Find first <div class="finding"> and last </div> of finding inside this card
        sub = src_html[pos : pos + 5000]
        f_matches = list(re.finditer(r'<div class="finding">.*?</div>', sub, re.S))
        if len(f_matches) >= 2:
            s_i = pos + f_matches[0].start()
            e_i = pos + f_matches[-1].end()
            return src_html[:s_i] + '<div class="finding-grid">' + src_html[s_i:e_i] + "</div>" + src_html[e_i:]
        return src_html

    html = wrap_findings(html, "第一轮的观察")
    html = wrap_findings(html, "两轮比较的发现")

    # 4b. Upgrade stacked bar text labels: white bold text on p1/p2/p3 (blue/orange/teal), dark bold on p4 (yellow)
    def upgrade_stacked_svg(match: re.Match) -> str:
        svg = match.group(0)
        # Each <rect class="part pN" .../> optionally followed by <text class="partname" ...>
        svg = re.sub(
            r'(<rect class="part (p[123])"[^/]*/>)<text class="partname"',
            r'\1<text class="partname on-dark"',
            svg,
        )
        svg = re.sub(
            r'(<rect class="part p4"[^/]*/>)<text class="partname"',
            r'\1<text class="partname on-light"',
            svg,
        )
        return svg

    html = re.sub(
        r'<svg[^>]*aria-label="(?:每个总分由四项组成|第二轮每个总分由四项组成)"[^>]*>.*?</svg>',
        upgrade_stacked_svg,
        html,
        flags=re.S,
    )

    # 4c. Upgrade Overall Dumbbell Chart: add subtle tier bands & horizontal dotted guide lines per row
    def upgrade_dumbbell(match: re.Match) -> str:
        svg = match.group(0)
        # Add dotted guide lines inside each <g class="mark"> right after <text class="rowname"...>
        def add_guide(gm: re.Match) -> str:
            g = gm.group(0)
            ym = re.search(r'<circle[^>]*cy="([\d.]+)"', g)
            if not ym:
                return g
            cy = ym.group(1)
            guide = f'<line class="rowguide" x1="250" x2="810" y1="{cy}" y2="{cy}"/>'
            return re.sub(r'(<rect class="hit"[^/]*/>)', r"\1" + guide, g, count=1)

        svg = re.sub(r'<g class="mark"[^>]*>.*?</g>', add_guide, svg, flags=re.S)
        # Add subtle highlight background band for Tier 1 (y=23..53) and alternating Tier 3 (y=233..473)
        n1, n2, n3 = KPI["tier_sizes"][:3]
        band_rects = (
            f'<rect class="tierband t1" x="14" y="23" width="938" height="{30 * n1}" rx="6"/>'
            f'<rect class="tierband talt" x="14" y="{23 + 30 * (n1 + n2)}" width="938" height="{30 * n3}" rx="6"/>'
        )
        svg = re.sub(r'(<svg[^>]*>)', r"\1" + band_rects, svg, count=1)
        return svg

    html = re.sub(
        r'<svg[^>]*aria-label="\d+ 个模型的平均总分和每次运行的总分"[^>]*>.*?</svg>',
        upgrade_dumbbell,
        html,
        flags=re.S,
    )

    # 4d. Add locked-comparison chips container (.lockbar) below both .chartbar controls for all-1 & all-2
    for cid in ("all-1", "all-2"):
        html = html.replace(
            f'<div class="chartbar" data-chart="{cid}">',
            f'<div class="chartbar" data-chart="{cid}">',
        )
        m_bar = re.search(rf'(<div class="chartbar" data-chart="{cid}">.*?</div>)', html, re.S)
        assert m_bar
        html = (
            html[: m_bar.end()]
            + f'\n<div class="lockbar" data-lockbar="{cid}" hidden></div>'
            + html[m_bar.end() :]
        )

    # 4e. Upgrade ALL 30 appendix <details class="run"> via balanced <details> depth scan
    def upgrade_one_run(blk: str) -> str:
        iv_m = re.search(r"<dt>调仓周期</dt><dd>([^<]+)</dd>", blk)
        sh_m = re.search(r"<tr><th>Sharpe</th><td>[^<]+</td><td>[^<]+</td><td>([^<]+)</td></tr>", blk)
        tv_m = re.search(r"<tr><th>年换手（倍）</th><td>[^<]+</td><td>[^<]+</td><td>([^<]+)</td></tr>", blk)
        ret_m = re.search(r"<tr><th>总收益</th><td>[^<]+</td><td>[^<]+</td><td>([^<]+)</td></tr>", blk)
        badges = []
        if ret_m:
            rv = ret_m.group(1)
            cls = "b-pos" if rv.startswith("+") else "b-neg"
            badges.append(f'<em class="rbadge {cls}">样本外 {rv}</em>')
        if sh_m:
            badges.append(f'<em class="rbadge">Sharpe {sh_m.group(1)}</em>')
        if iv_m:
            badges.append(f'<em class="rbadge">{iv_m.group(1)}</em>')
        if tv_m:
            badges.append(f'<em class="rbadge">换手 {tv_m.group(1)}×</em>')
        badge_html = '<span class="rbadges">' + "".join(badges) + "</span>"
        blk = re.sub(r"</summary>", badge_html + "</summary>", blk, count=1)
        blk = blk.replace(
            "<summary>图里的数据：每个月最后一天的净值指数</summary>",
            '<summary>图里的数据：每个月最后一天的净值指数</summary><div class="csvbar"><button type="button" class="csv-btn">复制 CSV 数据</button></div>',
            1,
        )
        return blk

    parts_out = []
    cursor = 0
    for m in re.finditer(r'<details class="run" id="(?:run|r2)-[^"]+">', html):
        start = m.start()
        if start < cursor:
            continue
        # Walk balanced <details> ... </details>
        depth = 0
        end = start
        for tm in re.finditer(r"<(/?)details\b[^>]*>", html[start:]):
            depth += -1 if tm.group(1) else 1
            if depth == 0:
                end = start + tm.end()
                break
        parts_out.append(html[cursor:start])
        parts_out.append(upgrade_one_run(html[start:end]))
        cursor = end
    parts_out.append(html[cursor:])
    html = "".join(parts_out)

    # ------------------------------------------------------------------
    # 5. LOSSLESS FILE-SIZE OPTIMIZATION: STRIP HEAVY STATIC <path d="...">
    #    & ENRICH report-data WITH COMPACT STRATEGY META FOR LOCKED CHIPS
    # ------------------------------------------------------------------
    m_data = re.search(r'(<script[^>]*id="report-data"[^>]*>)(.*?)(</script>)', html, re.S)
    assert m_data, "Missing report-data script"
    rdata = json.loads(m_data.group(2))

    # Add lightweight meta dict (only ~2KB) for locked curve comparison chips
    meta: dict[str, dict] = {"_bench": KPI["bench"]}
    for k, r in runs.items():
        if r.get("baseline"):
            continue
        t = r["metrics"]["segments"]["test"]
        meta[k] = {
            "score": f'{r["metrics"]["score"]["total"]:.2f}',
            "ret": f'{t["total_return"]*100:+.1f}%',
            "sharpe": f'{t["sharpe"]:.2f}',
            "mdd": f'{t["max_drawdown"]*100:.1f}%',
        }
    rdata["meta"] = meta
    compact_json = json.dumps(rdata, ensure_ascii=False, separators=(",", ":"))
    html = html[: m_data.start(2)] + compact_json + html[m_data.end(2) :]

    # Strip static d="M..." ONLY from .line and .sline paths (keep .lead right-label connectors intact!)
    stripped_count = 0

    def strip_line_d(match: re.Match) -> str:
        nonlocal stripped_count
        stripped_count += 1
        return match.group(1) + 'd=""' + match.group(2)

    html = re.sub(
        r'(<path class="(?:line|sline)[^"]*"[^>]*?)d="M[^"]+"([^>]*/>)',
        strip_line_d,
        html,
    )
    print(f"Stripped static path data from {stripped_count} curve paths (will render dynamically from report-data).")

    # ------------------------------------------------------------------
    # 6. INJECT UPGRADED V3 CSS & REPLACE INTERACTIVE JS (WITH DYNAMIC PATH RENDER,
    #    FIX SORT, FIX STICKY, THEME TOGGLE, FILTERS, LOCKED CHIPS, SCATTER CROSSHAIR, CSV COPY)
    # ------------------------------------------------------------------
    v3_css = """
/* === V3 Visual & UX Upgrades === */
.viz-root{
  --plane:#f6f7f9;--surface-1:#ffffff;--surface-2:#f1f3f6;--text-primary:#14171a;--text-secondary:#5b6470;
  --grid:#e5e7eb;--axis:#c4cad3;--border:rgba(15,23,42,.09);--series-1:#2563eb;--band:rgba(15,23,42,.032);
  --thead-bg:#f8fafc;--nav-bg:rgba(246,247,249,.86);
  --c1:#2563eb;--c2:#ea580c;--c3:#0d9488;--c4:#eab308;--bad:#dc2626;--warn:#d97706;--mid:#94a3b8;
  --shadow-sm:0 1px 2px rgba(15,23,42,.04),0 2px 8px rgba(15,23,42,.03);
  --shadow-nav:0 6px 20px rgba(15,23,42,.07);
}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{
  --plane:#0d1015;--surface-1:#151a22;--surface-2:#1c222d;--text-primary:#edf1f7;--text-secondary:#9aa5b5;
  --grid:#27303d;--axis:#414d5f;--border:rgba(255,255,255,.09);--series-1:#3b82f6;--band:rgba(255,255,255,.04);
  --thead-bg:#1a202b;--nav-bg:rgba(13,16,21,.84);
  --c1:#3b82f6;--c2:#f97316;--c3:#14b8a6;--c4:#facc15;--bad:#f87171;--warn:#fbbf24;--mid:#64748b;
  --shadow-sm:0 1px 3px rgba(0,0,0,.3);--shadow-nav:0 8px 24px rgba(0,0,0,.45);
}}
:root[data-theme="dark"] .viz-root{
  color-scheme:dark;--plane:#0d1015;--surface-1:#151a22;--surface-2:#1c222d;--text-primary:#edf1f7;--text-secondary:#9aa5b5;
  --grid:#27303d;--axis:#414d5f;--border:rgba(255,255,255,.09);--series-1:#3b82f6;--band:rgba(255,255,255,.04);
  --thead-bg:#1a202b;--nav-bg:rgba(13,16,21,.84);
  --c1:#3b82f6;--c2:#f97316;--c3:#14b8a6;--c4:#facc15;--bad:#f87171;--warn:#fbbf24;--mid:#64748b;
  --shadow-sm:0 1px 3px rgba(0,0,0,.3);--shadow-nav:0 8px 24px rgba(0,0,0,.45);
}
:root[data-theme="light"] .viz-root{color-scheme:light}
.wrap{max-width:1120px}
.card,section.run{border-radius:14px;box-shadow:var(--shadow-sm);padding:24px 26px}
.hero{margin:0 0 18px}
.eyebrow{font-size:11.5px;font-weight:700;letter-spacing:.09em;color:var(--series-1);text-transform:uppercase;margin-bottom:4px}
.hero h1{font-size:29px;letter-spacing:-.015em;margin:0 0 6px}
.kpi-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0 14px}
.kpi{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow-sm);display:flex;flex-direction:column;gap:3px}
.kpi.accent{border-color:rgba(37,99,235,.32);background:linear-gradient(180deg,rgba(37,99,235,.06),var(--surface-1) 60%)}
.kpi-label{font-size:12px;color:var(--text-secondary);font-weight:500}
.kpi-val{font-size:24px;line-height:1.2;font-weight:750;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.kpi-val small{font-size:13.5px;font-weight:600;color:var(--text-secondary);letter-spacing:0}
.kpi-val.neg{color:var(--bad)}
.kpi-sub{font-size:12px;color:var(--text-secondary);line-height:1.4}
.hero-pointer{margin:0}

/* Glass sticky topnav + theme toggle */
.topnav{position:sticky;top:8px;z-index:20;display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:center;
  margin:0 0 22px;padding:7px 10px;background:var(--nav-bg);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);
  border:1px solid var(--border);border-radius:12px;box-shadow:var(--shadow-nav)}
.nav-links,.nav-actions{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.topnav a{padding:4px 11px;border-radius:999px;font-size:13px;font-weight:500;text-decoration:none;color:var(--text-secondary);transition:background .15s,color .15s}
.topnav a:hover{color:var(--text-primary);background:var(--band)}
.topnav a.on{background:var(--series-1);color:#fff}
.topnav .totop{margin-left:2px;font-size:12.5px}
.theme-btn{font:inherit;font-size:12.5px;font-weight:500;padding:4px 10px;border-radius:999px;border:1px solid var(--border);
  background:var(--surface-1);color:var(--text-secondary);cursor:pointer;transition:color .15s,border-color .15s}
.theme-btn:hover{color:var(--text-primary);border-color:var(--axis)}

/* Finding cards 2-col grid */
.finding-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:14px 0 8px}
.finding-grid .finding{margin:0;padding:14px 16px;background:var(--surface-2);border:1px solid var(--border);border-left:3px solid var(--series-1);border-radius:10px}
.finding-grid .finding b{font-size:14.5px;margin-bottom:4px}
.finding-grid .finding p{font-size:13.8px;color:var(--text-secondary);line-height:1.6}
.finding-grid .finding mark{color:var(--text-primary)}

/* Table visual polish, score bottom-bar, sortable indicators, fixed sticky columns */
thead th{background:var(--thead-bg);font-size:13px;padding:8px 10px}
table.score-rules th,table.score-rules td{text-align:left;padding:8px 14px}
table.score-rules td:nth-child(2),table.score-rules thead th:nth-child(2){text-align:right;white-space:nowrap}
td.score-cell{position:relative;padding-bottom:9px;background:linear-gradient(90deg,var(--series-1) var(--p),rgba(148,163,184,.18) var(--p)) left bottom / 100% 3px no-repeat}
table.sortable thead th:not([data-nosort]){cursor:pointer;user-select:none}
table.sortable thead th:not([data-nosort]):hover{color:var(--text-primary)}
table.sortable thead th:not([data-nosort])::after{content:" ⇅";font-size:10px;opacity:.38;font-weight:400}
table.sortable thead th[aria-sort="ascending"]::after{content:" ▲";font-size:10px;opacity:1;color:var(--series-1)}
table.sortable thead th[aria-sort="descending"]::after{content:" ▼";font-size:10px;opacity:1;color:var(--series-1)}
table.sortable thead th[data-nosort]{cursor:default}
table.sorted tr.fixed-bottom td,table.sorted tr.fixed-bottom th{border-top:2px solid var(--axis)}
table.stale-next td:nth-child(8),table.stale-next thead th:nth-child(8){opacity:.42}

/* Fix sticky column bug: reset old buggy rule, apply cleanly per table shape */
.scroll tbody th{position:static;left:auto;z-index:auto;background:transparent}
.scroll table:not(.rank):not(.rules) thead th:first-child,
.scroll table:not(.rank):not(.rules) tbody th:first-child{
  position:sticky;left:0;z-index:2;background:var(--surface-1);box-shadow:1px 0 0 var(--grid);
}
.scroll table:not(.rank):not(.rules) thead th:first-child{background:var(--thead-bg);z-index:3}
.scroll table.rank thead th:first-child,
.scroll table.rank tbody td:first-child{
  position:sticky;left:0;z-index:2;min-width:40px;width:40px;text-align:center;background:var(--surface-1);
}
.scroll table.rank thead th:nth-child(2),
.scroll table.rank tbody th:nth-child(2){
  position:sticky;left:40px;z-index:2;background:var(--surface-1);box-shadow:1px 0 0 var(--grid);
}
.scroll table.rank thead th:first-child,
.scroll table.rank thead th:nth-child(2){background:var(--thead-bg);z-index:3}

/* Robustness direction badges */
.coin-cell{display:inline-flex;align-items:center;gap:4px;font-weight:600}
.dir{display:inline-block;font-style:normal;font-size:11px;font-weight:700;line-height:1;padding:2px 4px;border-radius:4px}
.dir.up{color:var(--series-1);background:rgba(37,99,235,.14)}
.dir.dn{color:var(--bad);background:rgba(220,38,38,.14)}

/* Filter bar */
.filterbar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:10px 0 8px}
.filterbar .flabel{font-size:12.5px;color:var(--text-secondary);font-weight:500}
.filterbar .fsep{width:1px;height:16px;background:var(--grid);margin:0 4px}
.filterbar button{font:inherit;font-size:12.5px;padding:3px 10px;border-radius:999px;border:1px solid var(--border);
  background:var(--surface-2);color:var(--text-secondary);cursor:pointer;transition:all .15s}
.filterbar button:hover:not(.on){color:var(--text-primary);border-color:var(--axis)}
.filterbar button.on{background:var(--series-1);border-color:var(--series-1);color:#fff}
.filterbar .fcount{margin-left:auto;font-size:12.5px;color:var(--text-secondary);font-variant-numeric:tabular-nums}

/* Charts: stacked bar label contrast, dumbbell bands & guides, locked comparison chips, scatter crosshair */
svg .partname.on-dark{fill:#ffffff;font-weight:600}
svg .partname.on-light{fill:#1c1917;font-weight:600}
svg .rowguide{stroke:var(--grid);stroke-width:1;stroke-dasharray:2 3;opacity:.8}
svg .tierband.t1{fill:rgba(37,99,235,.065)}
svg .tierband.talt{fill:var(--band)}
svg .proj{stroke:var(--series-1);stroke-width:1;stroke-dasharray:3 3;opacity:.7;pointer-events:none}
svg .mark:hover .end{r:6.5}
.lockbar{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 8px}
.lockchip{display:inline-flex;align-items:center;gap:7px;padding:5px 10px;border-radius:8px;
  background:var(--surface-2);border:1px solid var(--border);font-size:12.5px;font-variant-numeric:tabular-nums}
.lockchip b{font-weight:650}
.lockchip span{color:var(--text-secondary)}
.lockchip button{border:none;background:none;color:var(--text-secondary);cursor:pointer;font-size:14px;line-height:1;padding:0 2px}
.lockchip button:hover{color:var(--text-primary)}

/* Appendix archive card polish */
details.run{transition:border-color .15s}
details.run[open]{border-top:2px solid var(--series-1)}
details.run>summary{align-items:center}
.rbadges{display:inline-flex;flex-wrap:wrap;gap:5px;margin-left:auto}
.rbadge{font-style:normal;font-size:11.5px;padding:1px 7px;border-radius:999px;background:var(--surface-2);color:var(--text-secondary);border:1px solid var(--border);font-variant-numeric:tabular-nums}
.rbadge.b-pos{color:var(--series-1);border-color:rgba(37,99,235,.25);background:rgba(37,99,235,.08)}
.rbadge.b-neg{color:var(--bad);border-color:rgba(220,38,38,.25);background:rgba(220,38,38,.08)}
.csvbar{margin:8px 0 6px}
.csv-btn{font:inherit;font-size:12px;padding:3px 10px;border-radius:6px;border:1px solid var(--axis);background:var(--surface-2);color:var(--text-secondary);cursor:pointer}
.csv-btn:hover{color:var(--text-primary);border-color:var(--series-1)}

@media(max-width:860px){.kpi-grid{grid-template-columns:repeat(2,1fr)}.finding-grid{grid-template-columns:1fr}.rbadges{margin-left:0}}
@media(max-width:640px){.kpi-grid{grid-template-columns:1fr}.topnav{top:0;border-radius:0;margin:0 -10px 14px}}
@media print{
  .topnav,.chartbar,.filterbar,.lockbar,.csvbar,.theme-btn,.nav-actions{display:none!important}
  .kpi-grid{grid-template-columns:repeat(4,1fr)}
  .finding-grid{grid-template-columns:repeat(2,1fr)}
  .scroll table.rank thead th:first-child,.scroll table.rank tbody td:first-child,
  .scroll table.rank thead th:nth-child(2),.scroll table.rank tbody th:nth-child(2),
  .scroll table:not(.rank):not(.rules) thead th:first-child,.scroll table:not(.rank):not(.rules) tbody th:first-child{
    position:static;box-shadow:none;
  }
  :root:root .viz-root,:root[data-theme] .viz-root{
    --plane:#ffffff;--surface-1:#ffffff;--surface-2:#f8fafc;--thead-bg:#f8fafc;
    --text-primary:#14171a;--text-secondary:#5b6470;--grid:#e5e7eb;--axis:#c4cad3;
    --c1:#2563eb;--c2:#ea580c;--c3:#0d9488;--c4:#eab308;--bad:#dc2626;--warn:#d97706;--mid:#94a3b8;
    --series-1:#2563eb;--border:rgba(15,23,42,.09);--band:rgba(15,23,42,.032);--shadow-sm:none;--shadow-nav:none;color-scheme:light;
  }
}
"""
    html = html.replace("</style>", v3_css + "</style>", 1)

    # Replace the last 3 inline scripts (chart hover, plain hover + print, all-chart + nav + sort) with unified clean V3 JS
    v3_js = r"""<script>
(function(){
  const data = JSON.parse(document.getElementById('report-data').textContent);

  // --- 1. Build SVG path strings dynamically from report-data (lossless ~75% file-size reduction) ---
  function buildPath(values, count, sx, sy){
    const parts = new Array(count);
    for (let i = 0; i < count; i++) {
      parts[i] = (i === 0 ? 'M' : 'L') + sx(i).toFixed(1) + ',' + sy(values[i]).toFixed(1);
    }
    return parts.join(' ');
  }

  function renderChartFigure(figure){
    if (figure.dataset.drawn === '1') return;
    const cfgNode = figure.querySelector('script');
    if (!cfgNode) return;
    const config = JSON.parse(cfgNode.textContent);
    const svg = figure.querySelector('svg');
    const days = config.kind === 'full' ? data.full_days : data.test_days;
    const bench = config.kind === 'full' ? data.bench_full : data.bench_test;
    const series = [bench].concat((config.runs || [config.run]).map(function(name){ return data.runs[name][config.kind]; }));
    const count = days.length;
    function sx(i){ return config.x0 + (config.x1 - config.x0) * i / (count - 1); }
    function sy(v){
      if (config.log) return config.y0 + (Math.log(config.ymax) - Math.log(Math.max(v, 1e-9))) / (Math.log(config.ymax) - Math.log(config.ymin)) * (config.y1 - config.y0);
      return config.y0 + (config.ymax - v) / (config.ymax - config.ymin) * (config.y1 - config.y0);
    }
    const paths = svg.querySelectorAll('path.line');
    paths.forEach(function(path, idx){
      if (series[idx]) path.setAttribute('d', buildPath(series[idx], count, sx, sy));
    });
    figure.dataset.drawn = '1';
  }

  // Render visible charts immediately; lazy-render appendix charts on <details> open or beforeprint
  document.querySelectorAll('figure.chart:not(.plain)').forEach(function(figure){
    const parentRun = figure.closest('details.run');
    if (!parentRun || parentRun.open) renderChartFigure(figure);
  });
  document.querySelectorAll('details.run').forEach(function(det){
    det.addEventListener('toggle', function(){
      if (det.open) det.querySelectorAll('figure.chart:not(.plain)').forEach(renderChartFigure);
    });
  });

  // --- 2. Interactive crosshair & tooltip for single/two-run charts ---
  document.querySelectorAll('figure.chart:not(.plain)').forEach(function(figure){
    const config = JSON.parse(figure.querySelector('script').textContent);
    const svg = figure.querySelector('svg'), tip = figure.querySelector('.tip');
    const cross = svg.querySelector('.cross'), dots = svg.querySelectorAll('.dot');
    const days = config.kind === 'full' ? data.full_days : data.test_days;
    const bench = config.kind === 'full' ? data.bench_full : data.bench_test;
    const series = [bench].concat((config.runs || [config.run]).map(function(name){ return data.runs[name][config.kind]; }));
    const count = days.length;
    let current = -1;
    function sx(i){ return config.x0 + (config.x1 - config.x0) * i / (count - 1); }
    function sy(v){
      if (config.log) return config.y0 + (Math.log(config.ymax) - Math.log(Math.max(v, 1e-9))) / (Math.log(config.ymax) - Math.log(config.ymin)) * (config.y1 - config.y0);
      return config.y0 + (config.ymax - v) / (config.ymax - config.ymin) * (config.y1 - config.y0);
    }
    function show(i){
      i = Math.max(0, Math.min(count - 1, i));
      current = i;
      const x = sx(i);
      cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('visibility', 'visible');
      tip.textContent = '';
      const day = document.createElement('div'); day.className = 'day'; day.textContent = days[i]; tip.appendChild(day);
      for (let k = series.length - 1; k >= 0; k--) {
        const value = series[k][i];
        dots[k].setAttribute('cx', x); dots[k].setAttribute('cy', sy(value)); dots[k].setAttribute('visibility', 'visible');
        const row = document.createElement('div'); row.className = 'row';
        const key = document.createElement('i'); key.className = 'key ' + config.classes[k];
        const strong = document.createElement('b'); strong.textContent = value.toFixed(3);
        const name = document.createElement('span'); name.textContent = config.names[k];
        row.appendChild(key); row.appendChild(strong); row.appendChild(name); tip.appendChild(row);
      }
      tip.hidden = false;
      const box = svg.getBoundingClientRect(), scale = box.width / config.w;
      const leftSide = x * scale > box.width / 2;
      tip.style.left = leftSide ? '' : (x * scale + 12) + 'px';
      tip.style.right = leftSide ? (box.width - x * scale + 12) + 'px' : '';
      tip.style.top = (config.y0 * scale + 4) + 'px';
    }
    function hide(){
      current = -1; tip.hidden = true; cross.setAttribute('visibility', 'hidden');
      dots.forEach(function(dot){ dot.setAttribute('visibility', 'hidden'); });
    }
    svg.addEventListener('pointermove', function(event){
      const box = svg.getBoundingClientRect();
      const x = (event.clientX - box.left) / box.width * config.w;
      show(Math.round((x - config.x0) / (config.x1 - config.x0) * (count - 1)));
    });
    svg.addEventListener('pointerleave', hide);
    svg.addEventListener('focus', function(){ if (current < 0) show(count - 1); });
    svg.addEventListener('blur', hide);
    svg.addEventListener('keydown', function(event){
      const step = event.shiftKey ? 30 : 1;
      if (event.key === 'ArrowLeft') { show((current < 0 ? count - 1 : current) - step); event.preventDefault(); }
      if (event.key === 'ArrowRight') { show((current < 0 ? 0 : current) + step); event.preventDefault(); }
      if (event.key === 'Escape') hide();
    });
  });

  // --- 3. Plain charts hover + scatter crosshair projection ---
  document.querySelectorAll('figure.plain').forEach(function(figure){
    const tip = figure.querySelector('.tip');
    const svg = figure.querySelector('svg');
    const isScatter = svg && /Sharpe 和样本外 Sharpe/.test(svg.getAttribute('aria-label') || '');
    let pxLine = null, pyLine = null;
    if (isScatter) {
      const ns = 'http://www.w3.org/2000/svg';
      pxLine = document.createElementNS(ns, 'line'); pxLine.setAttribute('class', 'proj'); pxLine.setAttribute('visibility', 'hidden');
      pyLine = document.createElementNS(ns, 'line'); pyLine.setAttribute('class', 'proj'); pyLine.setAttribute('visibility', 'hidden');
      svg.insertBefore(pxLine, svg.querySelector('.mark'));
      svg.insertBefore(pyLine, svg.querySelector('.mark'));
    }
    figure.querySelectorAll('.mark').forEach(function(mark){
      mark.addEventListener('pointermove', function(event){
        const box = figure.getBoundingClientRect(), x = event.clientX - box.left, right = x > box.width / 2;
        tip.textContent = mark.dataset.tip; tip.hidden = false;
        tip.style.left = right ? '' : (x + 14) + 'px';
        tip.style.right = right ? (box.width - x + 14) + 'px' : '';
        tip.style.top = (event.clientY - box.top - 34) + 'px';
        if (isScatter) {
          const c = mark.querySelector('circle');
          if (c) {
            const cx = c.getAttribute('cx'), cy = c.getAttribute('cy');
            pxLine.setAttribute('x1', cx); pxLine.setAttribute('x2', cx); pxLine.setAttribute('y1', cy); pxLine.setAttribute('y2', '308'); pxLine.setAttribute('visibility', 'visible');
            pyLine.setAttribute('x1', '46'); pyLine.setAttribute('x2', cx); pyLine.setAttribute('y1', cy); pyLine.setAttribute('y2', cy); pyLine.setAttribute('visibility', 'visible');
          }
        }
      });
      mark.addEventListener('pointerleave', function(){
        tip.hidden = true;
        if (pxLine) { pxLine.setAttribute('visibility', 'hidden'); pyLine.setAttribute('visibility', 'hidden'); }
      });
    });
  });

  // --- 4. All-strategies curve charts: dynamic render, mode switch, lock up to 4 + comparison chips ---
  const LIMIT = 4;
  document.querySelectorAll('figure.all').forEach(function(figure){
    const config = JSON.parse(figure.querySelector('script').textContent);
    const svg = figure.querySelector('svg'), tip = figure.querySelector('.tip');
    const cross = svg.querySelector('.cross'), dot = svg.querySelector('.adot'), group = svg.querySelector('.lines');
    const bar = document.querySelector('.chartbar[data-chart="' + figure.id + '"]');
    const lockbar = document.querySelector('.lockbar[data-lockbar="' + figure.id + '"]');
    const series = config.keys.map(function(key){ return key === '_bench' ? data.bench_test : data.runs[key].test; });
    const lines = config.keys.map(function(key, k){ return svg.querySelector('.sline[data-key="' + k + '"]'); });
    const labels = config.keys.map(function(key, k){ return svg.querySelector('.lab[data-key="' + k + '"]'); });
    const days = data.test_days, count = days.length;
    let current = -1, day = count - 1, place = 0, locked = [];
    function sx(i){ return config.x0 + (config.x1 - config.x0) * i / (count - 1); }
    function sy(v){ return config.y0 + (config.ymax - v) / (config.ymax - config.ymin) * (config.y1 - config.y0); }

    // Render all curve paths dynamically
    lines.forEach(function(line, k){
      if (line && series[k]) line.setAttribute('d', buildPath(series[k], count, sx, sy));
    });

    function setMode(mode){
      figure.dataset.mode = mode;
      lines.forEach(function(line, k){
        const rank = +line.dataset[mode === 'equity' ? 'e' : 's'];
        [line, labels[k]].forEach(function(node){
          node.classList.remove('c1', 'c2', 'c3', 'c4', 'col');
          if (rank >= 1) node.classList.add('c' + rank, 'col');
        });
      });
      lines.forEach(function(line){ if (line.classList.contains('col')) group.appendChild(line); });
      if (bar) bar.querySelectorAll('[data-mode]').forEach(function(button){ button.classList.toggle('on', button.dataset.mode === mode); });
    }

    function renderLockbar(){
      if (!lockbar) return;
      lockbar.textContent = '';
      lockbar.hidden = locked.length === 0;
      locked.forEach(function(k, index){
        const key = config.keys[k];
        const m = (data.meta && data.meta[key]) || null;
        const chip = document.createElement('div'); chip.className = 'lockchip';
        const dotEl = document.createElement('i'); dotEl.className = 'tkey lk' + (index + 1);
        const nameEl = document.createElement('b'); nameEl.textContent = config.names[k];
        chip.appendChild(dotEl); chip.appendChild(nameEl);
        if (m) {
          const stat = document.createElement('span');
          stat.textContent = '总分 ' + m.score + ' · 收益 ' + m.ret + ' · Sharpe ' + m.sharpe + ' · 回撤 ' + m.mdd;
          chip.appendChild(stat);
        }
        const rm = document.createElement('button'); rm.type = 'button'; rm.textContent = '×'; rm.title = '取消锁定';
        rm.addEventListener('click', function(){ toggleLock(k); });
        chip.appendChild(rm);
        lockbar.appendChild(chip);
      });
    }

    function paintLocks(){
      lines.forEach(function(line, k){
        [line, labels[k]].forEach(function(node){ node.classList.remove('locked', 'lk1', 'lk2', 'lk3', 'lk4'); });
      });
      locked.forEach(function(k, index){
        [lines[k], labels[k]].forEach(function(node){ node.classList.add('locked', 'lk' + (index + 1)); });
        group.appendChild(lines[k]);
      });
      svg.classList.toggle('locking', locked.length > 0);
      if (locked.length > 0) svg.classList.remove('dim');
      const clear = bar ? bar.querySelector('.clear') : null;
      if (clear) clear.hidden = locked.length === 0;
      renderLockbar();
    }
    function toggleLock(k){
      const at = locked.indexOf(k);
      if (at >= 0) locked.splice(at, 1);
      else { if (locked.length >= LIMIT) locked.shift(); locked.push(k); }
      paintLocks();
    }
    function mark(k){
      if (current !== k) {
        if (current >= 0) { lines[current].classList.remove('on'); labels[current].classList.remove('on'); }
        current = k;
        if (k >= 0) { lines[k].classList.add('on'); labels[k].classList.add('on'); if (locked.indexOf(k) < 0) group.appendChild(lines[k]); }
      }
      svg.classList.toggle('dim', k >= 0 && locked.length === 0);
    }
    function hide(){
      mark(-1); tip.hidden = true; cross.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden');
    }
    function row(k, i, key){
      const line = document.createElement('div'); line.className = 'row';
      const mark_ = document.createElement('i'); mark_.className = 'tkey' + (key ? ' ' + key : '');
      const strong = document.createElement('b'); strong.textContent = series[k][i].toFixed(3);
      const name = document.createElement('span'); name.textContent = config.names[k];
      line.appendChild(mark_); line.appendChild(strong); line.appendChild(name);
      return line;
    }
    function show(k, i){
      mark(k); day = i; place = config.order.indexOf(k);
      const x = sx(i), y = sy(series[k][i]);
      cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('visibility', 'visible');
      dot.setAttribute('cx', x); dot.setAttribute('cy', y); dot.setAttribute('visibility', 'visible');
      tip.textContent = '';
      const head = document.createElement('div'); head.className = 'day'; head.textContent = days[i]; tip.appendChild(head);
      locked.forEach(function(item, index){ tip.appendChild(row(item, i, 'lk' + (index + 1))); });
      if (locked.indexOf(k) < 0) tip.appendChild(row(k, i, ''));
      tip.hidden = false;
      const box = svg.getBoundingClientRect(), scale = box.width / config.w;
      const leftSide = x > (config.x0 + config.x1) / 2;
      tip.style.left = leftSide ? '' : (x * scale + 14) + 'px';
      tip.style.right = leftSide ? (box.width - x * scale + 14) + 'px' : '';
      tip.style.top = Math.max(0, y * scale - 46) + 'px';
    }
    function pick(event){
      const label = event.target.closest('.lab');
      if (label) return {k: +label.dataset.key, i: count - 1};
      const box = svg.getBoundingClientRect(), scale = config.w / box.width;
      const px = (event.clientX - box.left) * scale, py = (event.clientY - box.top) * scale;
      if (px < config.x0 - 8 || px > config.x1 + 8) return null;
      const i = Math.max(0, Math.min(count - 1, Math.round((px - config.x0) / (config.x1 - config.x0) * (count - 1))));
      let best = 0, gap = Infinity;
      for (let k = 0; k < series.length; k++) {
        const distance = Math.abs(sy(series[k][i]) - py);
        if (distance < gap) { gap = distance; best = k; }
      }
      return {k: best, i: i};
    }
    svg.addEventListener('pointermove', function(event){ const hit = pick(event); if (hit) show(hit.k, hit.i); else hide(); });
    svg.addEventListener('pointerleave', hide);
    svg.addEventListener('click', function(event){ const hit = pick(event); if (hit) { toggleLock(hit.k); show(hit.k, hit.i); } });
    svg.addEventListener('focus', function(){ if (current < 0) show(config.order[0], count - 1); });
    svg.addEventListener('blur', hide);
    svg.addEventListener('keydown', function(event){
      const step = event.shiftKey ? 30 : 1;
      if (event.key === 'ArrowDown') { show(config.order[Math.min(config.order.length - 1, place + 1)], day); event.preventDefault(); }
      if (event.key === 'ArrowUp') { show(config.order[Math.max(0, place - 1)], day); event.preventDefault(); }
      if (event.key === 'ArrowLeft') { show(current < 0 ? config.order[0] : current, Math.max(0, day - step)); event.preventDefault(); }
      if (event.key === 'ArrowRight') { show(current < 0 ? config.order[0] : current, Math.min(count - 1, day + step)); event.preventDefault(); }
      if ((event.key === 'Enter' || event.key === ' ') && current >= 0) { toggleLock(current); show(current, day); event.preventDefault(); }
      if (event.key === 'Escape') hide();
    });
    if (bar) {
      bar.querySelectorAll('[data-mode]').forEach(function(button){ button.addEventListener('click', function(){ setMode(button.dataset.mode); }); });
      const clear = bar.querySelector('.clear');
      if (clear) clear.addEventListener('click', function(){ locked = []; paintLocks(); });
    }
  });

  // --- 5. Open appendix <details> on anchor jump + render & expand before print ---
  function openRun(){
    const target = location.hash ? document.getElementById(location.hash.slice(1)) : null;
    if (target && target.tagName === 'DETAILS') {
      target.open = true;
      target.querySelectorAll('figure.chart:not(.plain)').forEach(renderChartFigure);
      target.scrollIntoView();
    }
  }
  window.addEventListener('hashchange', openRun);
  window.addEventListener('beforeprint', function(){
    document.querySelectorAll('details.run').forEach(function(item){
      item.dataset.open = item.open ? '1' : '0';
      item.open = true;
      item.querySelectorAll('figure.chart:not(.plain)').forEach(renderChartFigure);
    });
  });
  window.addEventListener('afterprint', function(){
    document.querySelectorAll('details.run').forEach(function(item){ item.open = item.dataset.open === '1'; });
  });
  document.addEventListener('click', function(event){
    const link = event.target.closest('a[href^="#run-"],a[href^="#r2-"]');
    if (link && link.getAttribute('href') === location.hash) openRun();
  });
  openRun();

  // --- 6. Topnav scroll-spy & manual light/dark theme toggle ---
  const nav = document.querySelector('.topnav');
  if (nav) {
    const links = Array.prototype.slice.call(nav.querySelectorAll('a[data-part]'));
    const targets = links.map(function(link){ return document.getElementById(link.dataset.part); });
    let waiting = false;
    function update(){
      waiting = false;
      let active = -1;
      targets.forEach(function(node, index){ if (node && node.getBoundingClientRect().top <= 110) active = index; });
      links.forEach(function(link, index){ link.classList.toggle('on', index === active); });
    }
    window.addEventListener('scroll', function(){ if (!waiting) { waiting = true; requestAnimationFrame(update); } }, {passive: true});
    update();
  }

  const themeBtn = document.getElementById('theme-toggle');
  if (themeBtn) {
    function currentTheme(){
      const explicit = document.documentElement.getAttribute('data-theme');
      if (explicit === 'dark' || explicit === 'light') return explicit;
      return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }
    function syncBtn(){
      const dark = currentTheme() === 'dark';
      themeBtn.textContent = dark ? '☀ 亮色' : '☾ 暗色';
    }
    themeBtn.addEventListener('click', function(){
      const next = currentTheme() === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      syncBtn();
    });
    syncBtn();
  }

  // --- 7. Appendix expand/collapse all + Copy CSV ---
  document.querySelectorAll('.foldbar [data-open]').forEach(function(button){
    button.addEventListener('click', function(){
      const open = button.dataset.open === '1';
      document.querySelectorAll('details.run').forEach(function(item){
        item.open = open;
        if (open) item.querySelectorAll('figure.chart:not(.plain)').forEach(renderChartFigure);
      });
    });
  });

  document.querySelectorAll('.csv-btn').forEach(function(btn){
    btn.addEventListener('click', function(){
      const det = btn.closest('details');
      const tbl = det ? det.querySelector('table.monthly') : null;
      if (!tbl) return;
      const csv = Array.prototype.slice.call(tbl.rows).map(function(tr){
        return Array.prototype.slice.call(tr.cells).map(function(c){ return c.textContent.trim(); }).join(',');
      }).join('\n');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(csv).then(function(){
          const orig = btn.textContent; btn.textContent = '已复制 CSV ✓';
          setTimeout(function(){ btn.textContent = orig; }, 1600);
        });
      }
    });
  });

  // The column "胜过下一名的概率" is for all the models in the default order. A different order or a
  // filter makes it stale: the column becomes gray and its head gets a tooltip.
  function refreshStale(table){
    if (table.id !== 'tbl-overall') return;
    const stale = table.dataset.sortDefault === '0' || table.dataset.filtered === '1';
    table.classList.toggle('stale-next', stale);
    const head = table.tHead ? table.tHead.rows[0].cells[7] : null;
    if (!head) return;
    if (head.dataset.title0 === undefined) head.dataset.title0 = head.getAttribute('title') || '';
    const note = '这一列是全部模型按平均分排列时的下一名，不是当前显示的下一名';
    if (stale) head.setAttribute('title', note);
    else if (head.dataset.title0) head.setAttribute('title', head.dataset.title0);
    else head.removeAttribute('title');
  }

  // --- 8. Exact table sorting using data-sort (fixes all parseFloat / mixed-type / fixed-bottom bugs) ---
  function sortKey(cell){
    if (!cell) return null;
    if (cell.hasAttribute('data-sort')) {
      const raw = cell.getAttribute('data-sort').trim();
      if (raw === '') return null;
      const num = Number(raw);
      return Number.isFinite(num) ? num : raw;
    }
    const text = cell.textContent.trim();
    if (text === '' || text === '—') return null;
    const cleaned = text.replace(/,/g, '').replace('−', '-');
    if (/^[+-]?(?:\d+\.?\d*|\.\d+)%?$/.test(cleaned)) {
      return parseFloat(cleaned);
    }
    return text;
  }

  document.querySelectorAll('table.sortable').forEach(function(table){
    const heads = Array.prototype.slice.call(table.tHead.rows[0].cells), body = table.tBodies[0];
    heads.forEach(function(head, column){
      if (head.hasAttribute('data-nosort')) return;
      head.title = '点击按此列排序';
      head.addEventListener('click', function(){
        const colName = head.textContent.trim();
        // Default first-click direction: ascending for rank/name/tier, descending for numeric metrics
        const ascDefault = (colName === '#' || colName === '参赛模型' || colName === '策略' || colName === '档' || colName === '按前三项的名次' || colName === '按总分的名次');
        const cur = head.getAttribute('aria-sort');
        const down = cur ? (cur !== 'descending') : !ascDefault;
        heads.forEach(function(other){ other.removeAttribute('aria-sort'); });
        head.setAttribute('aria-sort', down ? 'descending' : 'ascending');
        const rows = Array.prototype.slice.call(body.rows);
        const fixed = rows.filter(function(row){ return row.classList.contains('total') || row.classList.contains('fixed-bottom'); });
        const moving = rows.filter(function(row){ return !row.classList.contains('total') && !row.classList.contains('fixed-bottom'); });
        moving.sort(function(a, b){
          const x = sortKey(a.cells[column]), y = sortKey(b.cells[column]);
          if (x === null && y === null) return 0;
          if (x === null) return 1;
          if (y === null) return -1;
          if (typeof x === 'number' && typeof y === 'number') return down ? y - x : x - y;
          return down ? String(y).localeCompare(String(x), 'zh') : String(x).localeCompare(String(y), 'zh');
        });
        moving.concat(fixed).forEach(function(row){ body.appendChild(row); });
        table.classList.add('sorted');
        if (table.id === 'tbl-overall') {
          const isDefaultOrder = (colName === '#' && !down) || (colName === '平均分' && down);
          table.dataset.sortDefault = isDefaultOrder ? '1' : '0';
          refreshStale(table);
        }
      });
    });
  });

  // --- 9. Lightweight table filter bars (runs & model family) ---
  document.querySelectorAll('.filterbar').forEach(function(bar){
    const table = document.getElementById(bar.dataset.table);
    if (!table) return;
    const state = {runs: 'all', fam: 'all'};
    const countEl = bar.querySelector('.fcount');
    function apply(){
      const rows = Array.prototype.slice.call(table.tBodies[0].rows);
      let shown = 0, total = 0;
      rows.forEach(function(tr){
        if (tr.classList.contains('total')) return;
        total++;
        const okRuns = state.runs === 'all' || tr.dataset.runs === state.runs;
        const okFam = state.fam === 'all' || tr.dataset.fam === state.fam;
        const vis = okRuns && okFam;
        tr.hidden = !vis;
        if (vis) shown++;
      });
      if (countEl) countEl.textContent = (state.runs === 'all' && state.fam === 'all') ? '' : ('显示 ' + shown + ' / ' + total + ' 个模型');
      table.classList.toggle('sorted', !(state.runs === 'all' && state.fam === 'all'));
      table.dataset.filtered = (state.runs === 'all' && state.fam === 'all') ? '0' : '1';
      refreshStale(table);
    }
    bar.querySelectorAll('button[data-runs]').forEach(function(btn){
      btn.addEventListener('click', function(){
        state.runs = btn.dataset.runs;
        bar.querySelectorAll('button[data-runs]').forEach(function(b){ b.classList.toggle('on', b === btn); });
        apply();
      });
    });
    bar.querySelectorAll('button[data-fam]').forEach(function(btn){
      btn.addEventListener('click', function(){
        state.fam = btn.dataset.fam;
        bar.querySelectorAll('button[data-fam]').forEach(function(b){ b.classList.toggle('on', b === btn); });
        apply();
      });
    });
  });
})();
</script>"""

    # Replace the last 3 <script> blocks after report-data
    m_after_data = re.search(r'</script>\s*(<script>.*?</script>\s*<script>.*?</script>\s*<script>.*?</script>)\s*</div>\s*</div>\s*</body>', html, re.S)
    assert m_after_data, "Could not locate trailing 3 scripts"
    html = html[: m_after_data.start(1)] + v3_js + html[m_after_data.end(1) :]

    # Write V3
    DST.write_text(html, encoding="utf-8")
    print(f"Wrote {DST} ({DST.stat().st_size:,} bytes, down from {SRC.stat().st_size:,} bytes = {(1 - DST.stat().st_size / SRC.stat().st_size)*100:.1f}% reduction)")


if __name__ == "__main__":
    main()
