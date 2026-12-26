# ---------------------------------------------------------------- the second round: twelve models ran again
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
PAIRS = len(pairs2)
assert PAIRS == 12 and len(runs2) == 12, (PAIRS, len(runs2))
HALF = PAIRS // 2
anchor2 = {b["name"]: f'r2-{b["contestant"]}' for _, b in pairs2}
s1 = np.array([total_of(a) for a, _ in pairs2])
s2 = np.array([total_of(b) for _, b in pairs2])
change = s2 - s1
place1 = (-s1).argsort().argsort() + 1
place2 = (-s2).argsort().argsort() + 1
corr_total = float(spearmanr(s1, s2).statistic)
within_sd = float(np.sqrt((change**2).mean() / 2))
between_sd = (float(np.std(s1, ddof=1)), float(np.std(s2, ddof=1)))
top_half, low_half = place1 <= HALF, place1 > HALF
both_top5 = [display_name(a) for (a, _), p1, p2 in zip(pairs2, place1, place2, strict=True) if p1 <= 5 and p2 <= 5]
both_top3 = [display_name(a) for (a, _), p1, p2 in zip(pairs2, place1, place2, strict=True) if p1 <= 3 and p2 <= 3]
down_most = int(change.argmin())
up_most = int(change.argmax())
# A high total: 40 points or more. How many models have two high totals, and how many does chance give?
HIGH = 40
both_scores = np.concatenate([s1, s2])
high_scores = int((both_scores >= HIGH).sum())
both_high = [display_name(a) for (a, _), v1, v2 in zip(pairs2, s1, s2, strict=True) if v1 >= HIGH and v2 >= HIGH]
expected_high = PAIRS * high_scores * (high_scores - 1) / (2 * PAIRS * (2 * PAIRS - 1))
_rng = np.random.default_rng(20261225)
_draws = np.array([int((np.sort(_rng.permutation(both_scores >= HIGH).reshape(PAIRS, 2), axis=1)[:, 0]).sum()) for _ in range(20000)])
chance_pair = float((_draws >= len(both_high)).mean())
# The standard error of the difference between two mean totals, if each model has this number of runs.
RUNS_SHOWN = 6
diff_error = within_sd * math.sqrt(2 / RUNS_SHOWN)
shift_error = float(change.std(ddof=1) / math.sqrt(len(change)))
shift_ratio = abs(float(change.mean())) / shift_error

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

BRIEF2 = {run["name"]: BRIEF[run["name"]] for run in runs2}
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
low_turn2 = [run["name"] for run in runs2 if seg_value(run, "test", "turnover") < LOW_TURN]
high_turn2 = [run["name"] for run in runs2 if seg_value(run, "test", "turnover") >= HIGH_TURN]
style2 = {style: [name for name in score2 if BRIEF2[name][0] == style] for style in STYLES}
top5_second = sorted(score2, key=lambda name: -score2[name])[:5]
top5_first = [run["name"] for run in runs[:5]]
corr_work2 = float(spearmanr([work2[n] for n in score2], [score2[n] for n in score2]).statistic)
corr_cost2 = float(spearmanr([cost2[n] for n in priced2], [score2[n] for n in priced2]).statistic)
seen2 = [n for n in score2 if n not in no_clock]
corr_work2_seen = float(spearmanr([work2[n] for n in seen2], [score2[n] for n in seen2]).statistic)
# The cost clue of the first round, for the models that have a cost in the second round too.
priced_both = [first_of[run["contestant"]]["name"] for run in runs2 if run["name"] in priced2 and first_of[run["contestant"]]["name"] in priced]
corr_cost_same = float(spearmanr([cost_of[n] for n in priced_both], [scores[n] for n in priced_both]).statistic)
profitable2 = [run for run in runs2 if seg_value(run, "test", "total_return") > 0]
above_example2 = [run for run in runs2 if score2[run["name"]] > example_score]


def mean2(names: list[str]) -> str:
    return f"{sum(score2[n] for n in names) / len(names):.1f}" if names else "—"


def per_backtest(run: dict) -> float:
    return number(run.get("backtest_seconds")) / max(1, int(run.get("backtests") or 0))


speed = (float(np.median([per_backtest(a) for a, _ in pairs2])), float(np.median([per_backtest(b) for _, b in pairs2])))
# All the backtests of a round together: the total time divided by the number of backtests.
speed_all = tuple(
    sum(number(pair[i].get("backtest_seconds")) for pair in pairs2) / sum(int(pair[i].get("backtests") or 0) for pair in pairs2) for i in (0, 1)
)
local_start = sorted((datetime.fromisoformat(b["started_utc"]) + pd.Timedelta(hours=8)).strftime("%H:%M") for _, b in pairs2)


# The dumbbell chart: the two totals of each model.
def pair_chart() -> str:
    width, left, right, step, top = 960, 250, 124, 34, 34
    height = top + step * len(pairs2) + 28
    x = lambda value: left + (width - left - right) * value / 100  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{PAIRS} 个模型两轮的总分">']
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
            cells += heat(seg_value(run, "test", "total_return"), 0.30)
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
    kinds = {"相同思路": "good", "不同": "bad"}
    rows = []
    for index, (a, b) in enumerate(pairs2):
        verdict = VERSUS[b["name"]]["verdict"]
        mark_ = tint(kinds[verdict]) if verdict in kinds else ""
        fund = "、".join("用" if name in group else "不用" for name, group in ((a["name"], uses_funding), (b["name"], funding2)))
        rows.append(
            f'<tr><th rowspan="2">{esc(display_name(a))}</th><td class="left">一</td><td class="left">{esc(BRIEF[a["name"]][0])}</td><td class="left wrapcell">{esc(BRIEF[a["name"]][1])}</td>'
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
in1 = [in_sample(run) for run in runs]
corr_in1 = float(spearmanr(in1, oos).statistic)
corr_in2 = float(spearmanr([in_sample(run) for run in runs2], oos2).statistic)
corr_in_all = float(spearmanr([in_sample(run) for run in all_runs], oos_all).statistic)
turn_corr1 = float(spearmanr([seg_value(run, "test", "turnover") for run in runs], [scores[run["name"]] for run in runs]).statistic)
turn_corr2 = float(spearmanr([seg_value(run, "test", "turnover") for run in runs2], [score2[run["name"]] for run in runs2]).statistic)
multi1, multi2 = by_style["多因子"], style2["多因子"]
other1 = [n for n in scores if n not in multi1]
other2 = [n for n in score2 if n not in multi2]


def _mean_of(names: list[str], table: dict[str, float]) -> float:
    return sum(table[n] for n in names) / len(names) if names else math.nan


style_gap1 = _mean_of(multi1, scores) - _mean_of(other1, scores)
style_gap2 = _mean_of(multi2, score2) - _mean_of(other2, score2)
# The standard error of the difference between the two groups of the second round.
style_error2 = math.sqrt(np.var([score2[n] for n in multi2], ddof=1) / len(multi2) + np.var([score2[n] for n in other2], ddof=1) / len(other2))
# The standard error of a rank correlation of the second round, if there is no relation.
CORR_ERROR = 1 / math.sqrt(len(runs2) - 1)
# Each clue is true in the first round. The last value: True if the second round shows it too, None if the second round cannot test it.
CLUES = [
    ("样本外 Sharpe 低于验证段", f"{len(below_valid)} / {len(runs)} 个策略", f"{len(below_valid2)} / {len(runs2)} 个策略", len(below_valid2) >= 0.8 * len(runs2)),
    ("样本内 Sharpe 高，样本外 Sharpe 也高", f"排名相关系数 {corr_in1:.2f}", f"排名相关系数 {corr_in2:.2f}", corr_in2 >= 0.4),
    ("训练段比验证段更能预测样本外", f"训练段 {corr_train:.2f}，验证段 {corr_valid:.2f}", f"训练段 {corr_train2:.2f}，验证段 {corr_valid2:.2f}", corr_train2 > corr_valid2),
    ("多因子策略和其他策略的得分相近", f"多因子 {_mean_of(multi1, scores):.1f} 分（{len(multi1)} 个），其他 {_mean_of(other1, scores):.1f} 分（{len(other1)} 个）",
     f"多因子 {_mean_of(multi2, score2):.1f} 分（{len(multi2)} 个），其他 {_mean_of(other2, score2):.1f} 分（{len(other2)} 个{'，全是动量' if len(style2.get('动量', [])) == len(other2) else ''}）。差距 {abs(style_gap2):.1f} 分，它的标准误差是 {style_error2:.1f} 分", abs(style_gap2) < style_error2),
    ("用资金费信号的策略得分更高", f"用 {group_mean(uses_funding):.1f} 分（{len(uses_funding)} 个），不用 {group_mean(no_funding):.1f} 分（{len(no_funding)} 个）",
     f"{len(funding2)} 个策略都用" if len(funding2) == len(runs2) else f"{len(funding2)} / {len(runs2)} 个策略用", None),
    ("费用高的模型得分更高", f"排名相关系数 {corr_cost:.2f}（{len(priced)} 个模型，按低谷价是 {corr_cost_low:.2f}）。其中进入第二轮的 {len(priced_both)} 个模型是 {corr_cost_same:.2f}", f"排名相关系数 {corr_cost2:.2f}（{len(priced2)} 个模型）", corr_cost2 >= 0.4),
    ("工作时间长，得分不会更高", f"排名相关系数 {corr_work:.2f}", f"排名相关系数 {corr_work2:.2f}", corr_work2 < 0.4),
    ("年换手和得分没有明显的关系", f"排名相关系数 {turn_corr1:.2f}", f"排名相关系数 {turn_corr2:.2f}", abs(turn_corr2) < 0.4),
]  # fmt: skip
# The text of each clue is true only for these results of the first round.
assert len(below_valid) >= 0.8 * len(runs) and corr_in1 >= 0.4 and corr_train > corr_valid and abs(style_gap1) < 5, "A clue is not true in the first round."
assert group_mean(uses_funding) > group_mean(no_funding) + 5 and corr_cost >= 0.4 and corr_work < 0.4 and abs(turn_corr1) < 0.4, "A clue is not true in the first round."
CLUES.sort(key=lambda item: {True: 0, False: 1, None: 2}[item[3]])
print("CLUE_FIRST", dict(below=len(below_valid), corr_in1=round(corr_in1, 2), train_valid=(round(corr_train, 2), round(corr_valid, 2)), style_gap=(round(style_gap1, 1), round(style_gap2, 1)),
    funding=(round(group_mean(uses_funding), 1), round(group_mean(no_funding), 1) if no_funding else None), cost=round(corr_cost, 2), work=round(corr_work, 2), turn=(round(turn_corr1, 2), round(turn_corr2, 2))))  # fmt: skip


def clue_table() -> str:
    body = "".join(
        f'<tr><th>{esc(title)}</th><td class="left">{esc(one)}</td><td class="left">{esc(two)}</td><td class="left"{"" if holds is None else tint("good") if holds else tint("warn")}>{"不能检验" if holds is None else "重现" if holds else "没有重现"}</td></tr>'
        for title, one, two, holds in CLUES
    )
    return (
        f'<table class="rules clues"><thead><tr><th>线索</th><th class="left">第一轮（{len(runs)} 个策略）</th><th class="left">第二轮（{len(runs2)} 个策略）</th><th class="left">在第二轮</th></tr></thead>'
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
        f'<table class="overview pairs withtool"><thead><tr><th rowspan="2">参赛模型</th><th rowspan="2" class="left">工具</th>{groups}<th rowspan="2">第二轮的标签</th></tr>'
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
    facts = [
        ("工具和档位", f"{tool_name(run)}，{run.get('effort') or '—'}"),
        ("总分", f"{total_of(run):.2f}（范围 {text(number(rng.get('low')), '.0f')} 到 {text(number(rng.get('high')), '.0f')}）"),
        ("得分明细", "、".join(f"{title} {item_of(run, key):.1f}" for key, title in ITEMS)),
        ("第一轮的总分", f"{total_of(a):.2f}"),
        ("标签", "🚨 越界嫌疑（误报）" if run["name"] in FALSE_ALARM else " ".join(run.get("labels") or [])),
        ("调仓周期", str((m.get("declared") or {}).get("rebalance_interval", "—"))),
        ("平台回测", backtest_fact(run)),
        ("自报的试验次数", text(number(audit.get("trials_reported")), ",.0f", "没有自评文件")),
        ("工作时间", work_fact(run)),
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
widths = [number((run["metrics"].get("score_range") or {}).get("high")) - number((run["metrics"].get("score_range") or {}).get("low")) for pair in pairs2 for run in pair]
verdicts = [VERSUS[b["name"]]["verdict"] for _, b in pairs2]
apart = [index for index, p in enumerate(higher) if p >= 0.95 or p <= 0.05]
nearest = max(range(len(higher)), key=lambda index: abs(higher[index] - 0.5))
closest_pair = int(np.argmax(same_corr))
in_sample_top = sorted(((in_sample(run), display_name(run), run["run"]) for pair in pairs2 for run in pair), reverse=True)
print("ROUND2", dict(
    corr_total=round(corr_total, 3), mean_abs=round(float(np.abs(change).mean()), 2), within_sd=round(within_sd, 2), between_sd=[round(v, 2) for v in between_sd],
    top_half=(round(float(s1[top_half].mean()), 2), round(float(s2[top_half].mean()), 2)), low_half=(round(float(s1[low_half].mean()), 2), round(float(s2[low_half].mean()), 2)),
    both_top5=both_top5, both_top3=both_top3, high_scores=high_scores, both_high=both_high, expected_high=round(expected_high, 2), chance_pair=round(chance_pair, 3), diff_error=round(diff_error, 2), style_error2=round(style_error2, 2), corr_cost_same=round(corr_cost_same, 3), corr_work2_seen=round(corr_work2_seen, 3), speed_all=[round(v, 2) for v in speed_all],
    shift=(round(float(change.mean()), 2), round(shift_error, 2), round(shift_ratio, 2)),
    same_corr=[(name_of(i), round(v, 2)) for i, v in enumerate(same_corr)], same_mean=round(float(np.mean(same_corr)), 2), other_mean=round(float(np.mean(other_corr)), 2), higher=[round(v, 3) for v in higher],
    repeat=[(t, round(v, 2)) for t, v, _ in repeat], corr1=(round(corr_train, 2), round(corr_valid, 2), round(corr_in1, 2)), corr2=(round(corr_train2, 2), round(corr_valid2, 2), round(corr_in2, 2)),
    corr_all=(round(corr_train_all, 2), round(corr_valid_all, 2), round(corr_in_all, 2)), below_valid=(len(below_valid), len(below_valid2)),
    low_turn2=(len(low_turn2), mean2(low_turn2)), high_turn2=(len(high_turn2), mean2(high_turn2)), style2={k: (len(v), mean2(v)) for k, v in style2.items()},
    funding=(len(uses_funding), len(funding2), funding_top1, funding_top2), corr_work2=round(corr_work2, 2), corr_cost2=round(corr_cost2, 2),
    cost2=round(sum(cost2[n] for n in priced2), 2), speed=[round(v, 1) for v in speed], starts=local_start, verdicts=verdicts, in_sample_top=[(round(v, 2), n, r) for v, n, r in in_sample_top[:6]],
    widths=(round(min(widths)), round(max(widths))), profitable2=len(profitable2), above_example2=len(above_example2), apart=[name_of(i) for i in apart]))  # fmt: skip
