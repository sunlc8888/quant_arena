# ---------------------------------------------------------------- the second round: ten models ran again
from math import comb


def total_of(run: dict) -> float:
    return number(run["metrics"]["score"]["total"])


def item_of(run: dict, key: str) -> float:
    return number(run["metrics"]["score"]["items"][key])


def in_sample(run: dict) -> float:
    return number(run["metrics"]["score"]["in_sample_sharpe"])


first_of = {run["contestant"]: run for run in runs}
rank_of = {run["name"]: i for i, run in enumerate(runs, start=1)}
pairs2 = sorted(((first_of[run["contestant"]], run) for run in runs2), key=lambda pair: -(total_of(pair[0]) + total_of(pair[1])))
assert len(pairs2) == 10, len(pairs2)
anchor2 = {b["name"]: f'r2-{b["contestant"]}' for _, b in pairs2}
s1 = np.array([total_of(a) for a, _ in pairs2])
s2 = np.array([total_of(b) for _, b in pairs2])
change = s2 - s1
place1 = (-s1).argsort().argsort() + 1
place2 = (-s2).argsort().argsort() + 1
corr_total = float(spearmanr(s1, s2).statistic)
within_sd = float(np.sqrt((change**2).mean() / 2))
between_sd = (float(np.std(s1, ddof=1)), float(np.std(s2, ddof=1)))
top_half, low_half = place1 <= 5, place1 > 5
both_top5 = [display_name(a) for (a, _), p1, p2 in zip(pairs2, place1, place2, strict=True) if p1 <= 5 and p2 <= 5]
both_top3 = [display_name(a) for (a, _), p1, p2 in zip(pairs2, place1, place2, strict=True) if p1 <= 3 and p2 <= 3]
down_most = int(change.argmin())
up_most = int(change.argmax())
high_scores = int((np.concatenate([s1, s2]) >= 70).sum())
chance_pair = 1 - 2**high_scores * comb(10, high_scores) / comb(20, high_scores)
runs_needed = math.ceil(2 * (2 * within_sd / 20) ** 2)
shift_error = float(change.std(ddof=1) / math.sqrt(len(change)))
assert abs(change.mean()) < shift_error, (change.mean(), shift_error)

# A run whose label is a false alarm that the platform still holds. The scan rule for Grok 4.7 (second round)
# was corrected on 2026-12-25, thus the set is empty.
FALSE_ALARM: set[str] = set()


def pills2(run: dict) -> str:
    if run["name"] in FALSE_ALARM:
        return '<span class="pill warn">越界嫌疑（误报）</span>'
    return pills(run)


# The chance that the second run has the higher total, in the resample of the out-of-sample daily returns.
pair_names = [run["name"] for pair in pairs2 for run in pair]
win2 = board_data.win_probability(board_runs, pair_names)
higher_exact = [float(win2.loc[b["name"], a["name"]]) for a, b in pairs2]
higher = higher_exact  # a color and a count use the exact value


def daily_returns(run: dict) -> np.ndarray:
    values = np.array(run["test"], dtype=float)
    return values[1:] / values[:-1] - 1


same_corr = [float(np.corrcoef(daily_returns(a), daily_returns(b))[0, 1]) for a, b in pairs2]
other_corr = [
    float(np.corrcoef(daily_returns(p[i]), daily_returns(q[j]))[0, 1])
    for x, p in enumerate(pairs2) for q in pairs2[x + 1 :] for i in (0, 1) for j in (0, 1)
]  # fmt: skip

MEASURES = (
    ("训练段 Sharpe", lambda run: seg_value(run, "train", "sharpe"), "p1"),
    ("样本内 Sharpe（两段的平均）", in_sample, "p1"),
    ("验证段 Sharpe", lambda run: seg_value(run, "valid", "sharpe"), "p1"),
    ("样本外最大回撤", lambda run: seg_value(run, "test", "max_drawdown"), "p2"),
    ("样本外 Sharpe", lambda run: seg_value(run, "test", "sharpe"), "p2"),
    ("样本外年换手", lambda run: seg_value(run, "test", "turnover"), "p2"),
    ("一致性得分", lambda run: item_of(run, "consistency"), "p2"),
    ("总分", total_of, "p2"),
    ("样本外收益", lambda run: seg_value(run, "test", "total_return"), "p2"),
)
repeat = sorted(
    ((title, float(spearmanr([get(a) for a, _ in pairs2], [get(b) for _, b in pairs2]).statistic), cls) for title, get, cls in MEASURES),
    key=lambda item: -item[1],
)
repeat_of = {title: value for title, value, _ in repeat}

BRIEF2 = {run["name"]: tuple((summaries.get(run["name"]) or {}).get("brief") or ("—", "—")) for run in runs2}
VERSUS = {run["name"]: (summaries.get(run["name"]) or {}).get("vs_run1") or {"verdict": "—", "text": "—"} for run in runs2}
funding2 = [run["name"] for run in runs2 if ".funding(" in (run["directory"] / "room" / "strategy.py").read_text(encoding="utf-8")]
score2 = {run["name"]: total_of(run) for run in runs2}
work2 = {run["name"]: number(board_data.work_minutes(run)) for run in runs2}
cost2 = {run["name"]: number((run.get("telemetry") or {}).get("equivalent_cost_usd")) for run in runs2}
priced2 = [name for name in score2 if math.isfinite(cost2[name])]
oos2 = [seg_value(run, "test", "sharpe") for run in runs2]
corr_train2 = float(spearmanr([seg_value(run, "train", "sharpe") for run in runs2], oos2).statistic)
corr_valid2 = float(spearmanr([seg_value(run, "valid", "sharpe") for run in runs2], oos2).statistic)
below_valid2 = [run for run in runs2 if seg_value(run, "test", "sharpe") < seg_value(run, "valid", "sharpe")]
low_turn2 = [run["name"] for run in runs2 if seg_value(run, "test", "turnover") < 40]
high_turn2 = [run["name"] for run in runs2 if seg_value(run, "test", "turnover") >= 90]
style2 = {style: [name for name in score2 if BRIEF2[name][0] == style] for style in ("混合", "趋势", "排名")}
top5_second = sorted(score2, key=lambda name: -score2[name])[:5]
top5_first = [run["name"] for run in runs[:5]]
corr_work2 = float(spearmanr([work2[n] for n in score2], [score2[n] for n in score2]).statistic)
corr_cost2 = float(spearmanr([cost2[n] for n in priced2], [score2[n] for n in priced2]).statistic)
profitable2 = [run for run in runs2 if seg_value(run, "test", "total_return") > 0]
above_example2 = [run for run in runs2 if score2[run["name"]] > example_score]


def mean2(names: list[str]) -> str:
    return f"{sum(score2[n] for n in names) / len(names):.1f}" if names else "—"


def per_backtest(run: dict) -> float:
    return number(run.get("backtest_seconds")) / max(1, int(run.get("backtests") or 0))


speed = (float(np.median([per_backtest(a) for a, _ in pairs2])), float(np.median([per_backtest(b) for _, b in pairs2])))
local_start = sorted((datetime.fromisoformat(b["started_utc"]) + pd.Timedelta(hours=8)).strftime("%H:%M") for _, b in pairs2)
together = sum(1 for value in local_start if value <= "13:45")


# The dumbbell chart: the two totals of each model.
def pair_chart() -> str:
    width, left, right, step, top = 960, 250, 124, 34, 34
    height = top + step * len(pairs2) + 28
    x = lambda value: left + (width - left - right) * value / 100  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="10 个模型两轮的总分">']
    parts.append(f'<text class="tick" x="{width - right + 20}" y="16">两轮平均</text>')
    for tick in range(0, 101, 20):
        parts.append(f'<line class="{"axis" if tick == 0 else "grid"}" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top - 10}" y2="{height - 24}"/>')
        parts.append(f'<text class="tick" x="{x(tick):.1f}" y="{height - 8}" text-anchor="middle">{tick}</text>')
    for index, (a, b) in enumerate(pairs2):
        y = top + step * index + 8
        v1, v2 = total_of(a), total_of(b)
        tip = f"{display_name(a)}：第一轮 {v1:.2f}，第二轮 {v2:.2f}，相差 {v2 - v1:+.2f}，平均 {(v1 + v2) / 2:.2f}"
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><rect class="hit" x="0" y="{y - step / 2:.1f}" width="{width}" height="{step}"/>')
        parts.append(f'<text class="rowname" x="{left - 14}" y="{y + 4}" text-anchor="end">{index + 1}. {esc(display_name(a))}</text>')
        parts.append(f'<line class="link" x1="{x(v1):.1f}" x2="{x(v2):.1f}" y1="{y}" y2="{y}"/>')
        parts.append(f'<circle class="end own" cx="{x(v1):.1f}" cy="{y}" r="6"/><circle class="end second" cx="{x(v2):.1f}" cy="{y}" r="6"/>')
        for value, is_low in ((v1, v1 <= v2), (v2, v2 < v1)):
            parts.append(f'<text class="pointname" x="{x(value) + (-11 if is_low else 11):.1f}" y="{y + 4}" text-anchor="{"end" if is_low else "start"}">{value:.1f}</text>')
        parts.append(f'<text class="endlabel" x="{width - right + 20}" y="{y + 4}">{(v1 + v2) / 2:.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


# The bars: the rank correlation of each measure between the two rounds.
def repeat_chart() -> str:
    width, left, right, step, top = 960, 250, 60, 30, 8
    height = top + step * len(repeat) + 44
    x = lambda value: left + (width - left - right) * (value + 1) / 2  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="每个指标在两轮之间的排名相关系数">']
    for tick in (-1, -0.5, 0, 0.5, 1):
        parts.append(f'<line class="{"axis" if tick == 0 else "grid"}" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top - 4}" y2="{height - 40}"/>')
        parts.append(f'<text class="tick" x="{x(tick):.1f}" y="{height - 24}" text-anchor="middle">{tick:+g}</text>')
    parts.append(f'<text class="tick" x="{x(0):.1f}" y="{height - 6}" text-anchor="middle">两轮之间的排名相关系数：+1 表示名次完全相同，0 表示没有关系</text>')
    for index, (title, value, cls) in enumerate(repeat):
        y = top + step * index
        tip = f"{title}：两轮之间的排名相关系数 {value:+.2f}"
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><rect class="hit" x="0" y="{y}" width="{width}" height="{step}"/>')
        parts.append(f'<text class="rowname" x="{left - 14}" y="{y + 19}" text-anchor="end">{esc(title)}</text>')
        low_, high_ = sorted((x(0), x(value)))
        parts.append(f'<rect class="part {cls}" x="{low_:.1f}" y="{y + 6}" width="{max(1.5, high_ - low_):.1f}" height="{step - 12}" rx="2"/>')
        parts.append(f'<text class="endlabel" x="{x(value) + (8 if value >= 0 else -8):.1f}" y="{y + 19}" text-anchor="{"start" if value >= 0 else "end"}">{value:+.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


def score_table2() -> str:
    rows = []
    for index, (a, b) in enumerate(pairs2):
        v1, v2 = total_of(a), total_of(b)
        p = higher[index]
        rows.append(
            f'<tr><td><span class="rankno{" top" if index == 0 else ""}">{index + 1}</span></td><th>{esc(display_name(a))}</th>'
            f'<td><a href="#run-{rank_of[a["name"]]}">{v1:.2f}</a></td><td><a href="#{anchor2[b["name"]]}">{v2:.2f}</a></td>'
            + heat(v2 - v1, 50, "strong", "+.1f")
            + f'<td class="strong">{(v1 + v2) / 2:.2f}</td><td>{place1[index]} → {place2[index]}</td>'
            f'<td{tint_if(p >= 0.95 or p <= 0.05)}>{p:.1%}</td><td class="labels">{pills2(b)}</td></tr>'
        )
    return (
        '<table class="overview rank"><thead><tr><th>#</th><th>参赛模型</th><th>第一轮</th><th>第二轮</th><th>差值</th><th>两轮平均</th>'
        "<th>名次</th><th>第二轮更高的概率</th><th>第二轮的标签</th></tr></thead>"
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def metric_table2() -> str:
    rows = []
    for a, b in pairs2:
        cells = ""
        for run in (a, b):
            cells += heat(seg_value(run, "test", "total_return"), 0.65)
        for run in (a, b):
            value = seg_value(run, "test", "sharpe")
            cells += f"<td{tint_if(value >= 1, value < 0)}>{value:.2f}</td>"
        for run in (a, b):
            value = seg_value(run, "test", "max_drawdown")
            cells += f"<td{tint_if(value >= -0.12, value <= -0.35)}>{value:.1%}</td>"
        for run in (a, b):
            value = in_sample(run)
            cells += f"<td{tint_if(warn=value >= 2.5)}>{value:.2f}</td>"
        for run in (a, b):
            value = item_of(run, "consistency")
            cells += f"<td{tint_if(value >= 20, warn=value < 8)}>{value:.1f}</td>"
        rows.append(f"<tr><th>{esc(display_name(a))}</th>{cells}</tr>")
    groups = "".join(f'<th colspan="2" class="group">{title}</th>' for title in ("样本外收益", "样本外 Sharpe", "最大回撤", "样本内 Sharpe", "一致性得分"))
    return (
        f'<table class="overview pairs"><thead><tr><th rowspan="2">参赛模型</th>{groups}</tr><tr>{"<th>一</th><th>二</th>" * 5}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def strategy_table2() -> str:
    kinds = {"相同思路": "good", "不同思路": "bad"}
    rows = []
    for index, (a, b) in enumerate(pairs2):
        verdict = VERSUS[b["name"]]["verdict"]
        mark_ = tint(kinds[verdict]) if verdict in kinds else ""
        fund = "、".join("用" if name in group else "不用" for name, group in ((a["name"], uses_funding), (b["name"], funding2)))
        rows.append(
            f'<tr><th rowspan="2">{esc(display_name(a))}</th><td class="left">一</td><td class="left">{BRIEF[a["name"]][0]}</td><td class="left wrapcell">{esc(BRIEF[a["name"]][1])}</td>'
            f'<td>{seg_value(a, "test", "turnover"):.1f}</td><td rowspan="2" class="left"{mark_}>{esc(verdict)}</td><td rowspan="2"{tint_if(same_corr[index] >= 0.7)}>{same_corr[index]:.2f}</td><td rowspan="2" class="left">{fund}</td></tr>'
            f'<tr class="second"><td class="left">二</td><td class="left">{esc(BRIEF2[b["name"]][0])}</td><td class="left wrapcell">{esc(BRIEF2[b["name"]][1])}</td><td>{seg_value(b, "test", "turnover"):.1f}</td></tr>'
        )
    return (
        '<table class="overview versus"><thead><tr><th>参赛模型</th><th class="left">轮</th><th class="left">类型</th><th class="left">策略的核心</th><th>年换手（倍）</th>'
        '<th class="left">两次的思路</th><th>日收益的相关系数</th><th class="left">资金费信号</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def versus_list() -> str:
    return "<ul>" + "".join(
        f'<li><strong>{esc(display_name(a))}：</strong>{code_marks(VERSUS[b["name"]]["text"])}</li>' for a, b in pairs2
    ) + "</ul>"


all_runs = runs + runs2
oos_all = [seg_value(run, "test", "sharpe") for run in all_runs]
corr_train_all = float(spearmanr([seg_value(run, "train", "sharpe") for run in all_runs], oos_all).statistic)
corr_valid_all = float(spearmanr([seg_value(run, "valid", "sharpe") for run in all_runs], oos_all).statistic)
funding_top1 = sum(1 for name in top5_first if name in uses_funding)
funding_top2 = sum(1 for name in top5_second if name in funding2)
CLUES = [
    ("验证段 Sharpe 高，样本外 Sharpe 不会更高", f"排名相关系数 {corr_valid:.2f}", f"排名相关系数 {corr_valid2:.2f}", corr_valid2 < 0.4),
    ("样本外 Sharpe 低于验证段", f"{len(below_valid)} / {len(runs)} 个策略", f"{len(below_valid2)} / {len(runs2)} 个策略", len(below_valid2) >= 8),
    ("年换手低于 40 倍的策略得分更高", f"低换手 {group_mean(low_turn):.1f} 分，高换手 {group_mean(high_turn):.1f} 分",
     f"低换手 {mean2(low_turn2)} 分（{len(low_turn2)} 个），高换手 {mean2(high_turn2)} 分（{len(high_turn2)} 个）",
     bool(low_turn2 and high_turn2) and float(mean2(low_turn2)) > float(mean2(high_turn2)) + 5),
    ("工作时间长，得分不会更高", f"排名相关系数 {corr_work:.2f}", f"排名相关系数 {corr_work2:.2f}", corr_work2 < 0.4),
    ("训练段 Sharpe 高，样本外 Sharpe 也高", f"排名相关系数 {corr_train:.2f}", f"排名相关系数 {corr_train2:.2f}", corr_train2 >= 0.5),
    ("混合信号的策略得分更高", f'混合 {group_mean(by_style["混合"]):.1f} 分，趋势 {group_mean(by_style["趋势"]):.1f} 分',
     f'混合 {mean2(style2["混合"])} 分（{len(style2["混合"])} 个），趋势 {mean2(style2["趋势"])} 分（{len(style2["趋势"])} 个）',
     bool(style2["混合"] and style2["趋势"]) and float(mean2(style2["混合"])) > float(mean2(style2["趋势"])) + 5),
    ("前五名都用资金费信号", f"{funding_top1} / 5", f"{funding_top2} / 5", funding_top2 >= 4),
    ("费用高，得分不会更高", f"排名相关系数 {corr_cost:.2f}", f"排名相关系数 {corr_cost2:.2f}", corr_cost2 < 0.4),
]  # fmt: skip
CLUES.sort(key=lambda item: not item[3])
held = [title for title, _, _, holds in CLUES if holds]
failed = [title for title, _, _, holds in CLUES if not holds]


def clue_table() -> str:
    body = "".join(
        f'<tr><th>{esc(title)}</th><td class="left">{esc(one)}</td><td class="left">{esc(two)}</td><td class="left"{tint("good") if holds else tint("warn")}>{"成立" if holds else "不成立"}</td></tr>'
        for title, one, two, holds in CLUES
    )
    return (
        f'<table class="rules clues"><thead><tr><th>第一轮的线索</th><th class="left">第一轮（{len(runs)} 个策略）</th><th class="left">第二轮（{len(runs2)} 个策略）</th><th class="left">在第二轮</th></tr></thead>'
        f"<tbody>{body}</tbody></table>"
    )


def process_table2() -> str:
    rows = []
    for a, b in pairs2:
        cells = "".join(f"<td>{text(number(board_data.work_minutes(run)), '.0f')}</td>" for run in (a, b))
        cells += "".join(f"<td>{int(run.get('backtests') or 0)}</td>" for run in (a, b))
        cells += "".join(f"<td>{text(number((run['metrics'].get('audit') or {}).get('trials_reported')), ',.0f')}</td>" for run in (a, b))
        cells += "".join(f"<td>{text(number((run.get('telemetry') or {}).get('equivalent_cost_usd')), '.2f')}</td>" for run in (a, b))
        rows.append(f'<tr><th>{esc(display_name(a))}</th><td class="left">{esc(tool_name(b))}</td>{cells}<td class="labels">{pills2(b)}</td></tr>')
    groups = "".join(f'<th colspan="2" class="group">{title}</th>' for title in ("工作时间（分钟）", "平台回测（次）", "自报的试验次数", "等效成本（美元）"))
    return (
        f'<table class="overview pairs"><thead><tr><th rowspan="2">参赛模型</th><th rowspan="2" class="left">工具</th>{groups}<th rowspan="2">第二轮的标签</th></tr>'
        f'<tr>{"<th>一</th><th>二</th>" * 4}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )


low2 = min(min(min(run["test"]) for pair in pairs2 for run in pair), min(bench_test))
high2 = max(max(max(run["test"]) for pair in pairs2 for run in pair), max(bench_test))
shared2 = (math.floor(low2 * 10) / 10, math.ceil(high2 * 10) / 10)
panels2 = []
for index, (a, b) in enumerate(pairs2, start=1):
    figure = chart(
        f"pair-{index}", "test", a["name"], test_days,
        [("等权基准", bench_test, "bench"), ("第一轮", a["test"], "own"), ("第二轮", b["test"], "second")],
        log=False, y_range=shared2, width=320, height=200, compact=True,
        title=f"{display_name(a)} 两轮的样本外净值指数",
    )  # fmt: skip
    marker = f'"run": "{a["name"]}"'
    assert figure.count(marker) == 1, a["name"]
    figure = figure.replace(marker, f'{marker}, "runs": ["{a["name"]}", "{b["name"]}"]')
    panels2.append(
        f'<div class="panel"><div class="paneltitle">{index}. {esc(display_name(a))}'
        f'<span>第一轮 {seg_value(a, "test", "total_return"):+.1%}，第二轮 {seg_value(b, "test", "total_return"):+.1%}</span></div>{figure}</div>'
    )

# The details of each run of the second round, folded.
sections2 = []
for index, (a, run) in enumerate(pairs2, start=1):
    m = run["metrics"]
    telemetry = run.get("telemetry") or {}
    audit = m.get("audit") or {}
    rng = m.get("score_range") or {}
    cost = number(telemetry.get("equivalent_cost_usd"))
    minutes_ = number(board_data.work_minutes(run))
    facts = [
        ("工具和档位", f"{tool_name(run)}，{run.get('effort') or '—'}"),
        ("总分", f"{total_of(run):.2f}（范围 {text(number(rng.get('low')), '.0f')} 到 {text(number(rng.get('high')), '.0f')}）"),
        ("得分明细", "、".join(f"{title} {item_of(run, key):.1f}" for key, title in ITEMS)),
        ("第一轮的总分", f"{total_of(a):.2f}"),
        ("标签", "🚨 越界嫌疑（误报）" if run["name"] in FALSE_ALARM else " ".join(run.get("labels") or [])),
        ("调仓周期", str((m.get("declared") or {}).get("rebalance_interval", "—"))),
        ("平台回测", f"{run.get('backtests', 0)} 次"),
        ("自报的试验次数", text(number(audit.get("trials_reported")), ",.0f", "没有自评文件")),
        ("工作时间", text(minutes_, ".0f", "日志里没有") + (" 分钟" if math.isfinite(minutes_) else "")),
        ("等效成本", text(cost, ".2f", "日志里没有 Token") + (" 美元" if math.isfinite(cost) else "")),
    ]
    fact_html = "".join(f"<div><dt>{esc(key)}</dt><dd>{esc(value)}</dd></div>" for key, value in facts)
    figure = chart(
        f"full2-{index}", "full", run["name"], full_days,
        [("等权基准", bench_full, "bench"), ("策略", run["full"], "own")],
        log=True, bands=starts, title=f"{display_name(run)} 第二轮的净值指数，三段相连",
    )  # fmt: skip
    sections2.append(
        f'<details class="run" id="{anchor2[run["name"]]}"><summary><b>{index}. {esc(display_name(run))}（第二轮）</b><span>{total_of(run):.2f} 分，{esc(BRIEF2[run["name"]][0])}</span></summary>'
        f'<dl class="facts">{fact_html}</dl>'
        + (f'<p class="runnote">{esc(notes[run["name"]])}</p>' if run["name"] in notes else "")
        + f'<p><strong>和第一轮相比：</strong>{code_marks(VERSUS[run["name"]]["text"])}</p>'
        f"<h3>策略的逻辑</h3>{logic_block(run)}"
        f'<div class="block"><h3>测试结果</h3>{results_table(run)}'
        '<h3>资金曲线</h3><p class="note">净值指数，起点是 1。三段相连：每一段从上一段的终点开始。纵轴是对数刻度，所以相同的坡度表示相同的收益率。</p>'
        '<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>'
        f"{figure}</div>{monthly_table(run)}</details>"
    )

name_of = lambda index: display_name(pairs2[index][0])  # noqa: E731
place_of = {a["contestant"]: int(place2[index]) for index, (a, _) in enumerate(pairs2)}
astra = [(a, b) for a, b in pairs2 if a["contestant"].startswith("gpt-6.")]
others_in_sample = max(in_sample(run) for a, b in pairs2 if not a["contestant"].startswith("gpt-6.") for run in (a, b))
astra_in_sample = sorted(in_sample(run) for pair in astra for run in pair)
astra_consistency = max(item_of(run, "consistency") for pair in astra for run in pair)
neon = next(index for index, (a, _) in enumerate(pairs2) if a["contestant"] == "gemini-neon")
carbon = next(index for index, (a, _) in enumerate(pairs2) if a["contestant"] == "gemini-carbon")
widths = [number((run["metrics"].get("score_range") or {}).get("high")) - number((run["metrics"].get("score_range") or {}).get("low")) for pair in pairs2 for run in pair]
verdicts = [VERSUS[b["name"]]["verdict"] for _, b in pairs2]
apart = [index for index, p in enumerate(higher) if p >= 0.95 or p <= 0.05]
nearest = max(range(len(higher)), key=lambda index: abs(higher[index] - 0.5))
apart_text = (f"10 个模型里只有 {len(apart)} 个（{"、".join(name_of(index) for index in apart)}）的两次结果能稳定分出高低" if apart else
              f"10 个模型里没有一个的两次结果能稳定分出高低（最接近的是 {name_of(nearest)}，它的第二轮更高的概率是 {higher[nearest]:.1%}）")
mean_order = "、".join(f"{display_name(a)}（{(total_of(a) + total_of(b)) / 2:.1f}）" for a, b in pairs2[1:4])
print("ROUND2", dict(
    corr_total=round(corr_total, 3), mean_abs=round(float(np.abs(change).mean()), 2), within_sd=round(within_sd, 2), between_sd=[round(v, 2) for v in between_sd],
    top_half=(round(float(s1[top_half].mean()), 2), round(float(s2[top_half].mean()), 2)), low_half=(round(float(s1[low_half].mean()), 2), round(float(s2[low_half].mean()), 2)),
    both_top5=both_top5, both_top3=both_top3, high_scores=high_scores, chance_pair=round(chance_pair, 3), runs_needed=runs_needed,
    same_corr=[round(v, 2) for v in same_corr], higher_exact=[round(v, 4) for v in higher_exact], same_mean=round(float(np.mean(same_corr)), 2), other_mean=round(float(np.mean(other_corr)), 2), higher=[round(v, 2) for v in higher],
    repeat=[(t, round(v, 2)) for t, v, _ in repeat], corr_train2=round(corr_train2, 2), corr_valid2=round(corr_valid2, 2), below_valid2=len(below_valid2),
    low_turn2=(len(low_turn2), mean2(low_turn2)), high_turn2=(len(high_turn2), mean2(high_turn2)), style2={k: (len(v), mean2(v)) for k, v in style2.items()},
    funding_top=(funding_top1, funding_top2), corr_all=(round(corr_train_all, 2), round(corr_valid_all, 2)), held=held, failed=failed, corr_work2=round(corr_work2, 2), corr_cost2=round(corr_cost2, 2),
    cost2=round(sum(cost2[n] for n in priced2), 2), speed=[round(v, 1) for v in speed], starts=local_start, together=together, verdicts=verdicts,
    astra_in_sample=[round(v, 2) for v in astra_in_sample], others_in_sample=round(others_in_sample, 2), astra_consistency=round(astra_consistency, 2),
    widths=(round(min(widths)), round(max(widths))), profitable2=len(profitable2), above_example2=len(above_example2)))  # fmt: skip
