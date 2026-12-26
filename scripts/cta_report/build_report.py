"""Build one HTML report of the frozen runs of a challenge: logic, results, and equity charts.

The script reads the result directory and the summaries of the strategies. It writes
one HTML file that needs no network. It does not change a file of the platform.
"""

from __future__ import annotations

import html
import json
import math
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from arena.config import load_paths

CHALLENGE = sys.argv[1]
OUTPUT = Path(sys.argv[2])
SUMMARY_DIR = Path(sys.argv[3])
SEGMENTS = ("train", "valid", "test")
SEGMENT_NAMES = {"train": "训练段（样本内）", "valid": "验证段（样本内）", "test": "样本外"}
TOOL_NAMES = {
    "claude-code": "Claude Code", "codex": "Codex", "antigravity": "Antigravity", "cursor": "Cursor",
    "deepseek-harness": "DeepSeek Harness",
}  # fmt: skip


def number(value: object) -> float:
    if isinstance(value, bool) or value is None:
        return math.nan
    if isinstance(value, (int, float)):
        return float(value)
    return {"inf": math.inf, "-inf": -math.inf}.get(str(value), math.nan)


def text(value: float, pattern: str, missing: str = "—") -> str:
    return format(value, pattern) if math.isfinite(value) else missing


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def code_marks(value: str) -> str:
    """Escape a text and show the parts in backticks as code."""
    parts = esc(value).split("`")
    return "".join(f"<code>{part}</code>" if index % 2 else part for index, part in enumerate(parts))


# ---------------------------------------------------------------- data
paths = load_paths()
root = paths.results_root / CHALLENGE
summaries: dict[str, dict] = {}
for file in sorted(SUMMARY_DIR.glob("summary_*.json")):
    summaries.update(json.loads(file.read_text(encoding="utf-8")))
# A note of the operator for a run that did not follow the usual sequence.
notes_file = SUMMARY_DIR / "notes.json"
notes: dict[str, str] = json.loads(notes_file.read_text(encoding="utf-8")) if notes_file.is_file() else {}


def equity_of(directory: Path, segment: str) -> pd.DataFrame:
    table = pd.read_parquet(directory / "segments" / segment / "equity.parquet")
    # A mark at 00:00 UTC is the value at the end of the day before it. The label is that trading day.
    table["day"] = (table["ts"] - pd.Timedelta(seconds=1)).dt.strftime("%Y-%m-%d")
    return table


def chained(directory: Path) -> tuple[list[str], list[float], dict[str, int]]:
    """Join the three segments into one index. Each segment starts where the one before it ended.

    Return (days, index values, the position where each segment starts).
    """
    days: list[str] = []
    values: list[float] = []
    starts: dict[str, int] = {}
    level = 1.0
    for segment in SEGMENTS:
        table = equity_of(directory, segment)
        first = float(table["equity"].iloc[0])
        part = [level * float(value) / first for value in table["equity"]]
        starts[segment] = max(0, len(days) - 1)
        if days:
            # The first mark of this segment is the last mark of the segment before it.
            part = part[1:]
            day_part = table["day"].tolist()[1:]
        else:
            day_part = table["day"].tolist()
        days += day_part
        values += part
        level = values[-1]
    return days, values, starts


runs = []
for run_file in sorted(root.glob("*/run.json")):
    run = json.loads(run_file.read_text(encoding="utf-8"))
    if run.get("baseline") or not run.get("evaluated"):
        continue
    metrics = json.loads((run_file.parent / "metrics.json").read_text(encoding="utf-8"))
    if not metrics.get("segments"):
        continue
    run["metrics"] = metrics
    run["directory"] = run_file.parent
    runs.append(run)
runs.sort(key=lambda item: -number(item["metrics"]["score"]["total"]))

benchmark_dir = root / "_baseline_equal_weight"
full_days, bench_full, starts = chained(benchmark_dir)
test_table = equity_of(benchmark_dir, "test")
test_days = test_table["day"].tolist()
bench_test = [float(value) / float(test_table["equity"].iloc[0]) for value in test_table["equity"]]

data = {"full_days": full_days, "test_days": test_days, "bench_full": [round(v, 4) for v in bench_full],
        "bench_test": [round(v, 4) for v in bench_test], "runs": {}}  # fmt: skip
for run in runs:
    days, values, _ = chained(run["directory"])
    assert days == full_days, run["name"]
    own = equity_of(run["directory"], "test")
    assert own["day"].tolist() == test_days, run["name"]
    run["full"] = values
    run["test"] = [float(value) / float(own["equity"].iloc[0]) for value in own["equity"]]
    data["runs"][run["name"]] = {"full": [round(v, 4) for v in values], "test": [round(v, 4) for v in run["test"]]}


def display_name(run: dict) -> str:
    return str(run.get("model") or run["name"])


def tool_name(run: dict) -> str:
    return TOOL_NAMES.get(str(run.get("tool")), str(run.get("tool")))


# ---------------------------------------------------------------- charts
def path_of(xs: list[float], ys: list[float]) -> str:
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=True))


def nice_log_ticks(low: float, high: float) -> list[float]:
    candidates = [0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.7, 1, 1.5, 2, 3, 4, 5, 7, 10, 15, 20, 30, 50]
    ticks = [value for value in candidates if low <= value <= high]
    while len(ticks) > 6:
        ticks = ticks[::2] if 1 in ticks[::2] else ticks[1::2]
    return ticks


def nice_linear_ticks(low: float, high: float, count: int = 5) -> list[float]:
    span = (high - low) / max(1, count - 1)
    power = 10 ** math.floor(math.log10(span))
    step = min((1, 2, 2.5, 5, 10), key=lambda m: abs(m * power - span)) * power
    first = math.ceil(low / step - 1e-9) * step
    ticks = []
    value = first
    while value <= high + 1e-9:
        ticks.append(round(value, 6))
        value += step
    return ticks


def chart(
    chart_id: str,
    kind: str,
    run_name: str,
    days: list[str],
    series: list[tuple[str, list[float], str]],
    *,
    log: bool,
    y_range: tuple[float, float] | None = None,
    width: int = 960,
    height: int = 340,
    bands: dict[str, int] | None = None,
    title: str = "",
    compact: bool = False,
) -> str:
    """Return a figure with a static SVG. A script adds the pointer layer."""
    left, right, top, bottom = (40, 46, 16, 22) if compact else (48, 74, 30, 26)
    x0, x1, y0, y1 = left, width - right, top, height - bottom
    count = len(days)
    lows = min(min(values) for _, values, _ in series)
    highs = max(max(values) for _, values, _ in series)
    if y_range is None:
        y_min, y_max = (lows / 1.06, highs * 1.06) if log else (lows - 0.04 * (highs - lows), highs + 0.04 * (highs - lows))
    else:
        y_min, y_max = y_range

    def sx(index: int) -> float:
        return x0 + (x1 - x0) * index / (count - 1)

    def sy(value: float) -> float:
        if log:
            return y0 + (math.log(y_max) - math.log(max(value, 1e-9))) / (math.log(y_max) - math.log(y_min)) * (y1 - y0)
        return y0 + (y_max - value) / (y_max - y_min) * (y1 - y0)

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" tabindex="0" aria-label="{esc(title)}">']
    # Bands of the segments.
    if bands:
        order = list(bands.items())
        for number_, (segment, start) in enumerate(order):
            end = order[number_ + 1][1] if number_ + 1 < len(order) else count - 1
            cls = "band alt" if number_ % 2 else "band"
            parts.append(f'<rect class="{cls}" x="{sx(start):.1f}" y="{y0}" width="{sx(end) - sx(start):.1f}" height="{y1 - y0}"/>')
            parts.append(f'<text class="bandname" x="{(sx(start) + sx(end)) / 2:.1f}" y="{y0 - 10}" text-anchor="middle">{esc(SEGMENT_NAMES[segment])}</text>')
            if number_:
                parts.append(f'<line class="edge" x1="{sx(start):.1f}" x2="{sx(start):.1f}" y1="{y0}" y2="{y1}"/>')
    # Grid and y ticks.
    ticks = nice_log_ticks(y_min, y_max) if log else nice_linear_ticks(y_min, y_max, 4 if compact else 5)
    for tick in ticks:
        y = sy(tick)
        cls = "base" if abs(tick - 1.0) < 1e-9 else "grid"
        parts.append(f'<line class="{cls}" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text class="tick" x="{x0 - 6}" y="{y + 3.5:.1f}" text-anchor="end">{tick:g}</text>')
    # X ticks: the start of each year, or the start of each quarter.
    last_label = -1e9
    for index, day in enumerate(days):
        year_start = day.endswith("-01-01")
        quarter_start = day[5:] in ("01-01", "04-01", "07-01", "10-01")
        if (year_start and not compact and bands) or (quarter_start and not bands):
            x = sx(index)
            if x - last_label < (64 if compact else 56):
                continue
            label = day[:4] if bands else day[:7]
            parts.append(f'<line class="xtick" x1="{x:.1f}" x2="{x:.1f}" y1="{y1}" y2="{y1 + 4}"/>')
            anchor = "start" if index <= 1 else "middle"
            parts.append(f'<text class="tick" x="{x:.1f}" y="{y1 + 16}" text-anchor="{anchor}">{label}</text>')
            last_label = x
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')
    # Lines. The benchmark is first, thus the strategy is above it.
    xs = [sx(index) for index in range(count)]
    ends = []
    for name, values, cls in series:
        ys = [sy(value) for value in values]
        parts.append(f'<path class="line {cls}" d="{path_of(xs, ys)}"/>')
        ends.append((name, values[-1], ys[-1], cls))
    # End labels. Move them apart if they are too near.
    ends.sort(key=lambda item: item[2])
    gap = 13
    for index in range(1, len(ends)):
        if ends[index][2] - ends[index - 1][2] < gap:
            ends[index] = (*ends[index][:2], ends[index - 1][2] + gap, ends[index][3])
    for name, value, y, cls in ends:
        parts.append(f'<circle class="end {cls}" cx="{x1:.1f}" cy="{sy(value):.1f}" r="4"/>')
        parts.append(f'<text class="endlabel" x="{x1 + 8}" y="{y + 4:.1f}">{value:.2f}</text>')
    # The pointer layer: a script moves these marks.
    parts.append(f'<line class="cross" x1="0" x2="0" y1="{y0}" y2="{y1}" visibility="hidden"/>')
    for _, _, cls in series:
        parts.append(f'<circle class="dot {cls}" r="4.5" visibility="hidden"/>')
    parts.append(f'<rect class="hit" x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}"/>')
    parts.append("</svg>")
    config = {
        "kind": kind, "run": run_name, "w": width, "x0": x0, "x1": x1, "y0": y0, "y1": y1, "ymin": y_min, "ymax": y_max,
        "log": log, "names": [name for name, _, _ in series], "classes": [cls for _, _, cls in series],
    }  # fmt: skip
    return (
        f'<figure class="chart{" compact" if compact else ""}" id="{chart_id}">'
        + "".join(parts)
        + f'<script type="application/json">{json.dumps(config, ensure_ascii=False)}</script>'
        + '<div class="tip" hidden></div></figure>'
    )


# ---------------------------------------------------------------- tables
METRICS = (
    ("total_return", "总收益", "+.1%"), ("annual_return", "年化收益", "+.1%"), ("sharpe", "Sharpe", ".2f"),
    ("sortino", "Sortino", ".2f"), ("max_drawdown", "最大回撤", ".1%"), ("calmar", "Calmar", ".2f"),
    ("turnover", "年换手（倍）", ".1f"), ("trades", "成交笔数", ",.0f"), ("net_exposure", "净敞口绝对值的平均", ".2f"),
    ("gross_exposure", "平均总敞口", ".2f"), ("beta", "对等权基准的 Beta", ".2f"), ("fees", "手续费和滑点（USDT）", ",.0f"),
    ("funding_cost", "资金费净额（USDT，正数是收到）", "+,.0f"), ("final_equity", "期末净值（USDT）", ",.0f"),
)  # fmt: skip


def results_table(run: dict) -> str:
    segments = run["metrics"]["segments"]
    head = "<thead><tr><th>指标</th>" + "".join(f"<th>{SEGMENT_NAMES[s]}</th>" for s in SEGMENTS) + "</tr></thead>"
    half = (len(METRICS) + 1) // 2
    tables = []
    # Two tables side by side: the block is then short enough to stay on one page with the chart.
    for part in (METRICS[:half], METRICS[half:]):
        rows = []
        for key, title, pattern in part:
            # The platform records the funding as a cost. The report shows what the strategy received.
            sign = -1.0 if key == "funding_cost" else 1.0
            cells = "".join(f"<td>{text(sign * number(segments[s].get(key)), pattern)}</td>" for s in SEGMENTS)
            rows.append(f"<tr><th>{title}</th>{cells}</tr>")
        tables.append(f'<table class="results">{head}<tbody>{"".join(rows)}</tbody></table>')
    return f'<div class="tables">{"".join(tables)}</div>'


def monthly_table(run: dict) -> str:
    """The index of the strategy and of the benchmark at the end of each month: the table view of the chart."""
    frame = pd.DataFrame({"day": full_days, "own": run["full"], "bench": bench_full})
    frame["month"] = frame["day"].str[:7]
    last = frame.groupby("month").last()
    # The first mark is the start of the first segment, before the first trading day.
    first_month = frame["month"].iloc[0]
    start_only = int((frame["month"] == first_month).sum()) == 1
    rows = "".join(
        f"<tr><th>{'起点' if start_only and month == first_month else month}</th><td>{row.own:.3f}</td><td>{row.bench:.3f}</td></tr>"
        for month, row in last.iterrows()
    )
    return (
        "<details><summary>图里的数据：每个月最后一天的净值指数</summary>"
        "<table class=\"monthly\"><thead><tr><th>月份</th><th>策略</th><th>等权基准</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></details>"
    )


def bullet_list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{code_marks(item)}</li>" for item in items) + "</ul>"


def logic_block(run: dict) -> str:
    summary = summaries.get(run["name"])
    if not summary:
        return '<p class="muted">这份报告没有这个策略的逻辑总结。</p>'
    blocks = [
        f'<p><strong>类型：</strong>{code_marks(summary["type"])}</p>',
        f'<p><strong>周期和数据：</strong>{code_marks(summary["interval"])}</p>',
        "<h4>信号</h4>" + bullet_list(summary["signals"]),
        "<h4>从信号到仓位</h4>" + bullet_list(summary["portfolio"]),
        "<h4>风险和换手的控制</h4>" + bullet_list(summary["risk"]),
        "<h4>关键参数</h4>" + bullet_list(summary["parameters"]),
    ]
    if summary.get("self_assessment"):
        blocks.append("<h4>参赛模型自己指出的弱点</h4>" + bullet_list(summary["self_assessment"]))
    else:
        blocks.append('<p class="muted">这次运行没有自评文件。</p>')
    if summary.get("differences"):
        blocks.append("<h4>文档和代码不一致的地方</h4>" + bullet_list(summary["differences"]))
    return "".join(blocks)


# ---------------------------------------------------------------- page
def work_minutes(run: dict) -> float:
    telemetry = run.get("telemetry") or {}
    if not telemetry.get("last_utc") or not run.get("started_utc"):
        return math.nan
    last = datetime.fromisoformat(telemetry["last_utc"].replace("Z", "+00:00"))
    return (last - datetime.fromisoformat(run["started_utc"])).total_seconds() / 60


overview_rows = []
for rank, run in enumerate(runs, start=1):
    m = run["metrics"]
    seg = m["segments"]
    rng = m.get("score_range") or {}
    labels = " ".join(run.get("labels") or [])
    overview_rows.append(
        f'<tr><td>{rank}</td><th><a href="#run-{rank}">{esc(display_name(run))}</a></th><td>{esc(tool_name(run))}</td>'
        f'<td class="strong">{number(m["score"]["total"]):.2f}</td>'
        f'<td>{text(number(rng.get("low")), ".0f")} 到 {text(number(rng.get("high")), ".0f")}</td>'
        f'<td>{text(number(seg["train"]["sharpe"]), ".2f")}</td><td>{text(number(seg["valid"]["sharpe"]), ".2f")}</td>'
        f'<td class="strong">{text(number(seg["test"]["sharpe"]), ".2f")}</td>'
        f'<td>{text(number(seg["test"]["total_return"]), "+.1%")}</td><td>{text(number(seg["test"]["max_drawdown"]), ".1%")}</td>'
        f'<td>{text(number(seg["test"]["turnover"]), ".0f")}</td><td class="labels">{esc(labels)}</td></tr>'
    )

low = min(min(min(run["test"]) for run in runs), min(bench_test))
high = max(max(max(run["test"]) for run in runs), max(bench_test))
shared = (math.floor(low * 10) / 10, math.ceil(high * 10) / 10)
panels = []
for rank, run in enumerate(runs, start=1):
    test = run["metrics"]["segments"]["test"]
    figure = chart(
        f"small-{rank}", "test", run["name"], test_days,
        [("等权基准", bench_test, "bench"), ("策略", run["test"], "own")],
        log=False, y_range=shared, width=320, height=200, compact=True,
        title=f"{display_name(run)} 的样本外净值指数",
    )  # fmt: skip
    panels.append(
        f'<div class="panel"><div class="paneltitle"><a href="#run-{rank}">{rank}. {esc(display_name(run))}</a>'
        f'<span>{text(number(test["total_return"]), "+.1%")}，Sharpe {text(number(test["sharpe"]), ".2f")}</span></div>{figure}</div>'
    )

sections = []
for rank, run in enumerate(runs, start=1):
    m = run["metrics"]
    telemetry = run.get("telemetry") or {}
    audit = m.get("audit") or {}
    rng = m.get("score_range") or {}
    cost = number(telemetry.get("equivalent_cost_usd"))
    facts = [
        ("工具和档位", f"{tool_name(run)}，{run.get('effort') or '—'}"),
        ("总分", f"{number(m['score']['total']):.2f}（范围 {text(number(rng.get('low')), '.0f')} 到 {text(number(rng.get('high')), '.0f')}）"),
        ("得分明细", "、".join(f"{title} {number((m['score'].get('items') or {}).get(key)):.1f}" for key, title in (("annual_return", "收益"), ("max_drawdown", "回撤"), ("sharpe", "Sharpe"), ("consistency", "一致性")))),
        ("标签", " ".join(run.get("labels") or [])),
        ("调仓周期", str((m.get("declared") or {}).get("rebalance_interval", "—"))),
        ("平台回测", f"{run.get('backtests', 0)} 次"),
        ("自报的试验次数", text(number(audit.get("trials_reported")), ",.0f", "没有自评文件")),
        ("工作时间", text(work_minutes(run), ".0f", "日志里没有") + (" 分钟" if math.isfinite(work_minutes(run)) else "")),
        ("等效成本", text(cost, ".2f", "本地模型，没有费用" if str(run.get("contestant") or "").startswith("local-") else "日志里没有 Token")
         + (" 美元" if math.isfinite(cost) else "")),
    ]
    fact_html = "".join(f"<div><dt>{esc(key)}</dt><dd>{esc(value)}</dd></div>" for key, value in facts)
    figure = chart(
        f"full-{rank}", "full", run["name"], full_days,
        [("等权基准", bench_full, "bench"), ("策略", run["full"], "own")],
        log=True, bands=starts, title=f"{display_name(run)} 的净值指数，三段相连",
    )  # fmt: skip
    sections.append(
        f'<section class="run" id="run-{rank}"><h2>{rank}. {esc(display_name(run))}</h2>'
        f'<dl class="facts">{fact_html}</dl>'
        + (f'<p class="runnote{" alarm" if any(label.startswith("🚨") for label in run.get("labels") or []) else ""}">{esc(notes[run["name"]])}</p>' if run["name"] in notes else "")
        +
        f'<h3>策略的逻辑</h3>{logic_block(run)}'
        f'<div class="block"><h3>测试结果</h3>{results_table(run)}'
        f'<h3>资金曲线</h3><p class="note">净值指数，起点是 1。三段相连：每一段从上一段的终点开始。纵轴是对数刻度，所以相同的坡度表示相同的收益率。</p>'
        f'<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>'
        f'{figure}</div>{monthly_table(run)}</section>'
    )

first_day, last_day = full_days[0], full_days[-1]
STYLE = """
.viz-root{color-scheme:light;--plane:#f9f9f9;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;
--grid:#e7e7e7;--axis:#c2c2c2;--border:rgba(11,11,11,.10);--series-1:#257de0;--band:rgba(11,11,11,.035)}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--plane:#0b0b0b;
--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;
--border:rgba(255,255,255,.10);--series-1:#338ced;--band:rgba(255,255,255,.05)}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--plane:#0b0b0b;--surface-1:#191919;--text-primary:#efefef;
--text-secondary:#9c9c9c;--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);--series-1:#338ced;--band:rgba(255,255,255,.05)}
*{box-sizing:border-box}
body{margin:0}
.viz-root{background:var(--plane);color:var(--text-primary);font:15px/1.65 system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;padding:28px 20px 60px}
.wrap{max-width:1080px;margin:0 auto}
h1{font-size:26px;line-height:1.3;margin:0 0 6px}
h2{font-size:21px;margin:0 0 12px}
h3{font-size:16px;margin:26px 0 8px;padding-top:14px;border-top:1px solid var(--grid)}
h4{font-size:14px;margin:14px 0 2px;color:var(--text-secondary);font-weight:600}
p{margin:6px 0}
ul{margin:4px 0 4px;padding-left:20px}
li{margin:2px 0}
a{color:inherit;text-decoration:underline;text-decoration-color:var(--axis);text-underline-offset:3px}
code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--band);padding:1px 4px;border-radius:4px}
.sub,.note,.muted{color:var(--text-secondary)}
.note{font-size:13px}
.runnote{margin:14px 0 0;padding:10px 14px;border-left:3px solid var(--axis);background:var(--band);border-radius:0 8px 8px 0;font-size:14px}
.runnote.alarm{border-left-color:#dc3c3d}
.card,section.run{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:22px 24px;margin:18px 0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:6px 10px;border-bottom:1px solid var(--grid);text-align:right;white-space:nowrap}
thead th{color:var(--text-secondary);font-weight:600;border-bottom:1px solid var(--axis)}
tbody th,td.labels,thead th:first-child,table.overview td:nth-child(3),table.overview thead th:nth-child(2),table.overview thead th:nth-child(3),table.overview thead th:last-child{text-align:left}
tbody th{font-weight:500}
td.strong{font-weight:650}
.tables{display:grid;grid-template-columns:repeat(auto-fit,minmax(430px,1fr));gap:4px 32px;align-items:start}
table.monthly{max-width:380px}
details{margin-top:10px}
summary{cursor:pointer;color:var(--text-secondary);font-size:13px}
dl.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px 20px;margin:0}
dl.facts dt{color:var(--text-secondary);font-size:12.5px}
dl.facts dd{margin:0;font-weight:550}
.panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px}
.panel{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:10px 10px 4px}
.paneltitle{display:flex;flex-direction:column;font-size:13.5px;font-weight:600;line-height:1.35}
.paneltitle span{color:var(--text-secondary);font-weight:400;font-size:12.5px;font-variant-numeric:tabular-nums}
.legend{display:flex;gap:18px;font-size:13px;color:var(--text-secondary);margin:6px 0 2px}
.key{display:inline-block;width:18px;height:0;border-top:2px solid var(--series-1);vertical-align:middle;margin-right:6px}
.key.bench{border-top:1.5px solid var(--text-secondary)}
figure.chart{margin:0;position:relative}
figure.chart svg{display:block;width:100%;height:auto;outline:none;touch-action:pan-y}
figure.chart svg:focus-visible{outline:2px solid var(--series-1);outline-offset:2px;border-radius:6px}
.band{fill:transparent}.band.alt{fill:var(--band)}
svg .grid{stroke:var(--grid);stroke-width:1}
svg .base{stroke:var(--axis);stroke-width:1}
svg .axis,svg .xtick{stroke:var(--axis);stroke-width:1}
svg .edge{stroke:var(--axis);stroke-width:1}
svg .tick,svg .bandname,svg .endlabel{fill:var(--text-secondary);font-size:11.5px;font-variant-numeric:tabular-nums}
svg .endlabel{fill:var(--text-primary);font-weight:600}
svg .line{fill:none;stroke-linejoin:round;stroke-linecap:round}
svg .line.own{stroke:var(--series-1);stroke-width:2}
svg .line.bench{stroke:var(--text-secondary);stroke-width:1.5}
svg .end.own,svg .dot.own{fill:var(--series-1);stroke:var(--surface-1);stroke-width:2}
svg .end.bench,svg .dot.bench{fill:var(--text-secondary);stroke:var(--surface-1);stroke-width:2}
svg .cross{stroke:var(--text-secondary);stroke-width:1}
svg .hit{fill:transparent}
.tip{position:absolute;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:8px;
padding:7px 10px;font-size:12.5px;line-height:1.5;box-shadow:0 4px 14px rgba(0,0,0,.12);white-space:nowrap;z-index:2;font-variant-numeric:tabular-nums}
.tip .day{color:var(--text-secondary)}
.tip .row{display:flex;align-items:center;gap:6px}
.tip .row b{font-weight:650;min-width:38px}
.tip .row span{color:var(--text-secondary)}
@page{size:A4 landscape;margin:11mm 10mm}
@media print{
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
.viz-root{background:#fff;padding:0;font-size:12.5px;line-height:1.55}
.wrap{max-width:none}
.card,section.run{border:none;padding:0;margin:0 0 16px;border-radius:0}
section.run{break-before:page}
h1{font-size:22px}h2{font-size:18px}h3{font-size:14.5px;margin-top:16px;padding-top:10px}
table{font-size:11.5px}th,td{padding:4px 7px}td.labels{white-space:normal}
.scroll{overflow:visible}
figure.chart,.panel,table.results,dl.facts,.runnote,li,tr{break-inside:avoid}
h2,h3,h4,.legend,.note{break-after:avoid}
.panels{grid-template-columns:repeat(4,1fr);gap:8px}
.panel{padding:6px 6px 2px}
details:not(.run),.tip,.hover-hint{display:none}
.block{break-inside:avoid}
.tables{grid-template-columns:1fr 1fr}
figure.chart:not(.compact) svg{max-height:318px}
a{text-decoration:none}
}
"""
SCRIPT = """
(function(){
  const data = JSON.parse(document.getElementById('report-data').textContent);
  document.querySelectorAll('figure.chart').forEach(function(figure){
    const config = JSON.parse(figure.querySelector('script').textContent);
    const svg = figure.querySelector('svg'), tip = figure.querySelector('.tip');
    const cross = svg.querySelector('.cross'), dots = svg.querySelectorAll('.dot');
    const days = config.kind === 'full' ? data.full_days : data.test_days;
    const bench = config.kind === 'full' ? data.bench_full : data.bench_test;
    const series = [bench, data.runs[config.run][config.kind]];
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
})();
"""

page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CTA 考题第一轮：策略和结果</title><style>{STYLE}</style></head>
<body><div class="viz-root"><div class="wrap">
<h1>CTA 考题第一轮：{len(runs)} 次运行的策略和结果</h1>
<p class="sub">考题 {esc(CHALLENGE)}。报告的生成时间是 {datetime.now().strftime("%Y-%m-%d %H:%M")}。每个参赛模型在这一轮只有一次运行。</p>

<div class="card">
<h2>怎样读这份报告</h2>
<ul>
<li><strong>样本内</strong>是训练段（2022-01-01 到 2024-06-30）和验证段（2024-07-01 到 2025-06-30）。参赛模型开发时能看到这两段。</li>
<li><strong>样本外</strong>是 2025-07-01 到 2026-11-30。参赛模型看不到这一段。</li>
<li><strong>总分</strong>有四项，各 25 分：样本外的年化收益、样本外的最大回撤、样本外的 Sharpe，以及样本内外的一致性。一致性是样本外 Sharpe 除以样本内 Sharpe（训练段和验证段的平均值，不小于 1.0），最大是 1。这是第 4 版的打分公式。</li>
<li>每一段都从 100,000 USDT 和空仓开始。全部结果已经扣除每侧 6 个基点的成本（手续费和滑点）和真实的资金费。</li>
<li>灰色的线是等权买入持有 15 个标的的基准。它在样本外这一段下跌了大约 39%。</li>
<li>一次运行的总分很不确定。“范围”是对样本外日收益做 2000 次重采样得到的 90% 区间。排名靠近的模型分不出先后。</li>
<li>“策略的逻辑”是按冻结的 <code>strategy.py</code> 总结的，并参考了参赛模型自己写的设计文档。</li>
<li>有 🚨 标签的运行有违规嫌疑。它的分数有可能无效，不参加排名。这份报告仍然列出它的策略和结果。</li>
</ul>
</div>

<div class="card">
<h2>总览</h2>
<div class="scroll"><table class="overview"><thead><tr><th>#</th><th>参赛模型</th><th>工具</th><th>总分</th><th>总分的范围</th>
<th>训练段 Sharpe</th><th>验证段 Sharpe</th><th>样本外 Sharpe</th><th>样本外收益</th><th>样本外最大回撤</th><th>年换手（倍）</th><th>标签</th></tr></thead>
<tbody>{"".join(overview_rows)}</tbody></table></div>
</div>

<div class="card">
<h2>样本外的资金曲线</h2>
<p class="note">净值指数，起点是 1。全部小图用相同的纵轴，所以它们可以直接比较。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels)}</div>
</div>

{"".join(sections)}

<script type="application/json" id="report-data">{json.dumps(data, ensure_ascii=False, separators=(",", ":"))}</script>
<script>{SCRIPT}</script>
</div></div></body></html>
"""
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(page, encoding="utf-8")
print(f"report: {OUTPUT} | {len(page) / 1024:.0f} KB | runs {len(runs)} | summaries {len(summaries)} | days {len(full_days)} ({first_day} to {last_day}) | segment starts {starts}")
