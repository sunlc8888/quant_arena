# ---------------------------------------------------------------- summary of the round
import numpy as np
from scipy.stats import spearmanr

from arena import board_data

# The type and the core of each strategy come from the summaries of the strategies.
STYLES = ("多因子", "动量", "反转", "资金费", "其他")
BRIEF = {run["name"]: tuple((summaries.get(run["name"]) or {}).get("brief") or ("其他", "—")) for run in runs + runs2}
missing_brief = [name for name, item in BRIEF.items() if item[1] == "—"]
assert all(item[0] in STYLES for item in BRIEF.values()), {name: item[0] for name, item in BRIEF.items() if item[0] not in STYLES}


def seg_value(run: dict, segment: str, key: str) -> float:
    return number(run["metrics"]["segments"][segment].get(key))


# The report shows these runs as compliant. The operator decided this for GPT-6.2 Astra on 2026-12-25:
# the quota stopped its second run, but the strategy file is complete. For Kimi K3.1 Pro and GLM-5.4 the
# report shows the effort level that the session used, as the CTA report does for Kimi K3.1 Pro.
ACCEPTED = {
    "kimi-k3.1-pro__run1": ("档位不符",), "glm-5.4__run1": ("档位不符",), "gpt-6.2-astra__run2": ("额度中断", "交付物缺失"),
}  # fmt: skip
REAL_EFFORT = {"kimi-k3.1-pro__run1": "max", "glm-5.4__run1": "xhigh"}
# A label that the operator examined. The run stays in the ranking, and the report shows the label with a note.
REVIEWED = {"local-muse-1.5-30b__run1": "⚠️ 越界嫌疑（已核对）"}
for run in runs + runs2:
    if run["name"] in ACCEPTED:
        run["labels"] = [label for label in run["labels"] if not any(word in label for word in ACCEPTED[run["name"]])] or ["✅ 完全合规"]
    if run["name"] in REAL_EFFORT:
        run["effort"] = REAL_EFFORT[run["name"]]
    if run["name"] in REVIEWED:
        run["labels"] = [REVIEWED[run["name"]]]


def signed_net(run: dict) -> float:
    """Return the mean net weight of the out-of-sample days, with its sign. The first mark is the empty start."""
    table = pd.read_parquet(run["directory"] / "segments" / "test" / "positions.parquet", columns=["ts", "weight"])
    return float(table.groupby("ts")["weight"].sum().sort_index().iloc[1:].mean())


def signed_text(value: float) -> str:
    """A net exposure with its sign, as a percentage of the equity."""
    shown = round(value * 100, 2) + 0.0
    return "0.00%" if shown == 0 else f"{shown:+.2f}%"


net_signed = {run["name"]: signed_net(run) for run in runs + runs2}


def tint(color: str, strength: float = 0.24) -> str:
    """Return the style of a table cell with a colored background: good, warn, or bad."""
    rgb = {"good": "37,125,224", "warn": "240,160,0", "bad": "220,60,61"}[color]
    return f' style="background:rgba({rgb},{strength:.3f})"'


def tint_if(good: bool = False, bad: bool = False, warn: bool = False) -> str:
    return tint("bad") if bad else tint("warn") if warn else tint("good") if good else ""


def pills(run: dict) -> str:
    kinds = {"✅": "ok", "⚠": "warn", "🚨": "bad"}
    names = [
        "合规" if label.startswith("✅") else label.split(" ", 1)[1].replace("越界嫌疑", "越界") if label.startswith("🚨") else label.split(" ", 1)[1]
        for label in run.get("labels") or []
    ]
    return " ".join(f'<span class="pill {kinds[label[0]]}">{esc(name)}</span>' for label, name in zip(run.get("labels") or [], names, strict=True))


def is_alarm(run: dict) -> bool:
    return any(label.startswith("🚨") for label in run.get("labels") or [])


board_runs = board_data.load_runs(paths, CHALLENGE)
baselines = {item["name"]: item for item in board_runs if item["name"].startswith("_")}
clean = [run["name"] for run in runs if not is_alarm(run)]
win = board_data.win_probability(board_runs, clean)
pairs = [(a, b, float(win.loc[a, b])) for i, a in enumerate(clean) for b in clean[i + 1 :]]
stable = [(a, b, p) for a, b, p in pairs if p >= 0.95 or p <= 0.05]
beaten = {name: sum(1 for a, b, p in stable if (a == name and p >= 0.95) or (b == name and p <= 0.05)) for name in clean}
lost = {name: sum(1 for a, b, p in stable if (a == name and p <= 0.05) or (b == name and p >= 0.95)) for name in clean}

oos = [seg_value(run, "test", "sharpe") for run in runs]
corr_train = float(spearmanr([seg_value(run, "train", "sharpe") for run in runs], oos).statistic)
corr_valid = float(spearmanr([seg_value(run, "valid", "sharpe") for run in runs], oos).statistic)
scores = {run["name"]: number(run["metrics"]["score"]["total"]) for run in runs}
example_score = number(baselines["_baseline_example"]["metrics"]["score"]["total"])
equal_score = number(baselines["_baseline_equal_weight"]["metrics"]["score"]["total"])
equal_return = number(baselines["_baseline_equal_weight"]["metrics"]["segments"]["test"]["total_return"])
profitable = [run for run in runs if seg_value(run, "test", "total_return") > 0]
above_example = [run for run in runs if scores[run["name"]] > example_score]
below_valid = [run for run in runs if seg_value(run, "test", "sharpe") < seg_value(run, "valid", "sharpe")]


def group_mean(names: list[str]) -> float:
    return sum(scores[name] for name in names) / len(names)


LOW_TURN, HIGH_TURN = 50, 90
low_turn = [run["name"] for run in runs if seg_value(run, "test", "turnover") < LOW_TURN]
high_turn = [run["name"] for run in runs if seg_value(run, "test", "turnover") >= HIGH_TURN]
mid_turn = [run["name"] for run in runs if run["name"] not in low_turn + high_turn]
by_style = {style: [n for n in scores if BRIEF[n][0] == style] for style in STYLES}
uses_funding = [run["name"] for run in runs if ".funding(" in (run["directory"] / "room" / "strategy.py").read_text(encoding="utf-8")]
no_funding = [name for name in scores if name not in uses_funding]
work = {run["name"]: number(board_data.work_minutes(run)) for run in runs}
cost_of = {run["name"]: number((run.get("telemetry") or {}).get("equivalent_cost_usd")) for run in runs}
priced = [name for name in scores if math.isfinite(cost_of[name])]
corr_work = float(spearmanr([work[n] for n in scores], [scores[n] for n in scores]).statistic)
corr_cost = float(spearmanr([cost_of[n] for n in priced], [scores[n] for n in priced]).statistic)


def has_session_time(run: dict) -> bool:
    """True if the session log gives the time of its last record. The log of Cursor has no time."""
    return bool((run.get("telemetry") or {}).get("last_utc"))


def work_fact(run: dict) -> str:
    """The work time for the detail of a run. Without a time in the session log, the platform uses the last change of the files."""
    minutes = number(board_data.work_minutes(run))
    if not math.isfinite(minutes):
        return "日志里没有"
    return f"{minutes:.0f} 分钟" if has_session_time(run) else f"约 {minutes:.0f} 分钟（会话日志没有时间，平台按文件的最后修改时间计算）"


def backtest_fact(run: dict) -> str:
    """The number of the platform backtests of a run, and the number that passed if some failed."""
    count, passed = int(run.get("backtests") or 0), run.get("backtests_passed")
    return f"{count} 次" if passed is None or int(passed) == count else f"{count} 次（{int(passed)} 次通过）"


# The runs whose work time comes from the platform record. The text gives the correlation without them too.
no_clock = [run["name"] for run in runs + runs2 if not has_session_time(run)]
seen1 = [n for n in scores if n not in no_clock]
corr_work_seen = float(spearmanr([work[n] for n in seen1], [scores[n] for n in seen1]).statistic)

# DeepSeek has two prices. The platform uses the peak price. The off-peak price is half of it.
# The peak hours are 01:00-04:00 and 06:00-10:00 UTC from Monday to Friday (models.yaml).
PEAK_HOURS = ((1, 4), (6, 10))


def peak_share(run: dict) -> float:
    """The part of the session of a run that is in the peak hours of DeepSeek."""
    start = datetime.fromisoformat(run["started_utc"])
    end = datetime.fromisoformat(run["telemetry"]["last_utc"].replace("Z", "+00:00"))
    minutes = pd.date_range(start, end, freq="1min")
    inside = [moment.weekday() < 5 and any(low <= moment.hour < high for low, high in PEAK_HOURS) for moment in minutes]
    return sum(inside) / len(inside)


def is_deepseek(run: dict) -> bool:
    return str(run.get("model_id") or "").startswith("deepseek") and math.isfinite(number((run.get("telemetry") or {}).get("equivalent_cost_usd")))


deepseek_runs = [run for run in runs + runs2 if is_deepseek(run)]
peak_of = {run["name"]: peak_share(run) for run in deepseek_runs}
assert all(value in (0.0, 1.0) for value in peak_of.values()), peak_of  # the text below is for sessions that are in one price range only
# The cost of the first round with the off-peak price where it applies.
cost_low = {name: cost_of[name] * (0.5 + 0.5 * peak_of.get(name, 1.0)) for name in priced}
corr_cost_low = float(spearmanr([cost_low[n] for n in priced], [scores[n] for n in priced]).statistic)
assert len(clean) == len(runs), "The neutral report has no run that is out of the ranking."
SCOPE_NOTE = f'<p class="note">口径：这些统计包含第一轮的全部 {len(runs)} 份答卷。</p>'
long_sum = sum(number(run["metrics"]["audit"]["long_profit"]) for run in runs)
short_sum = sum(number(run["metrics"]["audit"]["short_profit"]) for run in runs)
# The neutral limits of the challenge, and the largest values of the runs.
NET_LIMIT, BETA_LIMIT = 0.10, 0.20
net_max = max(seg_value(run, "test", "net_exposure") for run in runs + runs2)
beta_max = max(abs(seg_value(run, "test", "beta")) for run in runs + runs2)
assert all(abs(number(run["metrics"]["score"]["neutral_factor"]) - 1.0) < 1e-9 for run in runs + runs2), "A run has a neutral discount."


def shown_items(score: dict) -> dict[str, float]:
    """The four items of a total, after the neutral discount. The items of a contestant run have no discount."""
    factor = number(score.get("neutral_factor")) if score.get("neutral_factor") is not None else 1.0
    return {key: number(score["items"][key]) * factor for key, _ in ITEMS}


BASELINE_ROWS = (("_baseline_example", "示例策略（基准）"), ("_baseline_equal_weight", "等权买入持有（基准）"))


# The range chart: one row for each run and for two baselines.
def range_chart() -> str:
    group = lambda n: "own" if beaten.get(n, 0) >= 3 else "bad" if lost.get(n, 0) >= 3 else "mid"  # noqa: E731
    rows = [(f"{i}. {display_name(run)}" + (" 🚨" if is_alarm(run) else ""), run["metrics"], group(run["name"])) for i, run in enumerate(runs, start=1)]
    rows += [(title, baselines[name]["metrics"], "bench") for name, title in BASELINE_ROWS]
    rows.sort(key=lambda item: -number(item[1]["score"]["total"]))
    width, left, right, step, top = 960, 250, 60, 25, 26
    height = top + step * len(rows) + 28
    x = lambda value: left + (width - left - right) * value / 100  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="每次运行的总分和 90% 范围">']
    for tick in range(0, 101, 20):
        parts.append(f'<line class="{"axis" if tick == 0 else "grid"}" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top - 8}" y2="{height - 24}"/>')
        parts.append(f'<text class="tick" x="{x(tick):.1f}" y="{height - 8}" text-anchor="middle">{tick}</text>')
    for index, (name, metrics, cls) in enumerate(rows):
        y = top + step * index + 6
        total, rng = number(metrics["score"]["total"]), metrics.get("score_range") or {}
        low_, high_ = number(rng.get("low")), number(rng.get("high"))
        tip = f"{name}：总分 {total:.2f}，范围 {low_:.0f} 到 {high_:.0f}"
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><rect class="hit" x="0" y="{y - step / 2:.1f}" width="{width}" height="{step}"/>')
        parts.append(f'<text class="rowname" x="{left - 14}" y="{y + 4}" text-anchor="end">{esc(name)}</text>')
        parts.append(f'<line class="span {cls}" x1="{x(low_):.1f}" x2="{x(high_):.1f}" y1="{y}" y2="{y}"/>')
        parts.append(f'<circle class="end {cls}" cx="{x(total):.1f}" cy="{y}" r="5.5"/>')
        parts.append(f'<text class="endlabel" x="{width - right + 12}" y="{y + 4}">{total:.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


# Two scatter panels with the same axes: the Sharpe of a development segment, and the out-of-sample Sharpe.
def scatter(segment: str, title: str, named: dict[str, tuple[int, int, str]], run_list: list[dict] | None = None) -> str:
    run_list = runs if run_list is None else run_list
    width, height, left, right, top, bottom = 470, 350, 46, 16, 14, 42
    # The two panels have the same axes. The ranges come from the runs of the list.
    xs_all = [seg_value(run, s, "sharpe") for run in run_list for s in ("train", "valid")]
    ys_all = [seg_value(run, "test", "sharpe") for run in run_list]
    x_min, x_max = -0.3, math.ceil(max(xs_all) * 2) / 2 + 0.3
    y_min, y_max = math.floor(min(ys_all) * 2) / 2 - 0.15, math.ceil(max(ys_all) * 2) / 2 + 0.2
    x = lambda v: left + (width - left - right) * (v - x_min) / (x_max - x_min)  # noqa: E731
    y = lambda v: top + (height - top - bottom) * (y_max - v) / (y_max - y_min)  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">']
    for half in range(math.ceil(y_min * 2), math.floor(y_max * 2) + 1):
        tick = half / 2
        parts.append(f'<line class="{"base" if tick == 0 else "grid"}" x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>')
        parts.append(f'<text class="tick" x="{left - 7}" y="{y(tick) + 4:.1f}" text-anchor="end">{tick:g}</text>')
    for tick in range(0, math.floor(x_max) + 1):
        parts.append(f'<text class="tick" x="{x(tick):.1f}" y="{height - bottom + 17}" text-anchor="middle">{tick}</text>')
    lo_, hi_ = max(x_min, y_min), min(x_max, y_max)
    parts.append(f'<line class="edge dash" x1="{x(lo_):.1f}" y1="{y(lo_):.1f}" x2="{x(hi_):.1f}" y2="{y(hi_):.1f}"/>')
    parts.append(f'<text class="tick" x="{(left + width - right) / 2}" y="{height - 6}" text-anchor="middle">{esc(SEGMENT_NAMES[segment][:3])} Sharpe</text>')
    for run in run_list:
        a, b = seg_value(run, segment, "sharpe"), seg_value(run, "test", "sharpe")
        tip = f"{display_name(run)}：{SEGMENT_NAMES[segment][:3]} {a:.2f}，样本外 {b:.2f}"
        kind = "bad" if b < 0 else "warn" if seg_value(run, "valid", "sharpe") >= 3 and b < 1 else "own"
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><circle class="hit" cx="{x(a):.1f}" cy="{y(b):.1f}" r="13"/><circle class="end {kind}" cx="{x(a):.1f}" cy="{y(b):.1f}" r="5"/></g>')
        if run["name"] in named:
            dx, dy, anchor = named[run["name"]]
            parts.append(f'<text class="pointname" x="{x(a) + dx:.1f}" y="{y(b) + dy:.1f}" text-anchor="{anchor}">{esc(short_name(run))}</text>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


# The return of each quarter. The equity at 00:00 UTC of a day belongs to the day before it.
def quarter_returns(directory: Path) -> pd.Series:
    table = pd.read_parquet(directory / "segments" / "test" / "equity.parquet")
    close = pd.Series(table["equity"].to_numpy(dtype=float), index=(table["ts"].dt.tz_localize(None) - pd.Timedelta(seconds=1)))
    last = close.groupby(close.index.to_period("Q")).last()
    first = float(close.iloc[0])
    last = last[last.index >= pd.Period("2025Q3")]
    return last / last.shift(1).fillna(first) - 1


quarter = pd.DataFrame({run["name"]: quarter_returns(run["directory"]) for run in runs})
quarter_equal = quarter_returns(root / "_baseline_equal_weight")
quarter_names = [f"{p.year} 年第 {p.quarter} 季" for p in quarter.index]
quarter_names[-1] += "*"
quarter_positive = (quarter > 0).sum(axis=1)
for run in runs:  # The quarters must give the total return of the segment.
    assert abs(float((1 + quarter[run["name"]]).prod()) - 1 - seg_value(run, "test", "total_return")) < 1e-3, run["name"]


def heat(value: float, full: float = 0.30, cls: str = "", form: str = "+.1%") -> str:
    strength = min(1.0, abs(value) / full) * 0.55
    return f'<td class="{cls}"{tint("good" if value > 0 else "bad", strength)}>{value:{form}}</td>'


def quarter_table() -> str:
    head_ = "".join(f"<th>{name}</th>" for name in quarter_names)
    body = "".join(
        f'<tr><th><a href="#run-{i}">{i}. {esc(display_name(run))}</a></th>' + "".join(heat(float(v)) for v in quarter[run["name"]]) + "</tr>"
        for i, run in enumerate(runs, start=1)
    )
    body += '<tr class="total"><th>赚钱的策略数量</th>' + "".join(f"<td>{int(v)} / {len(runs)}</td>" for v in quarter_positive) + "</tr>"
    body += '<tr class="total"><th>市场（等权买入持有）</th>' + "".join(heat(float(v)) for v in quarter_equal) + "</tr>"
    return f'<table class="heat"><thead><tr><th>策略</th>{head_}</tr></thead><tbody>{body}</tbody></table>'


def ranking_table() -> str:
    rows = []
    for i, run in enumerate(runs, start=1):
        cost_text = text(cost_of[run["name"]], ".2f")
        t_sharpe, t_return, t_drop, v_sharpe = (seg_value(run, s, k) for s, k in (("test", "sharpe"), ("test", "total_return"), ("test", "max_drawdown"), ("valid", "sharpe")))
        bar = f' style="background:linear-gradient(90deg,rgba(37,125,224,.30) {scores[run["name"]]:.1f}%,transparent {scores[run["name"]]:.1f}%)"'
        rows.append(
            f'<tr><td><span class="rankno{" top" if i <= 4 else ""}">{i}</span></td><th><a href="#run-{i}">{esc(display_name(run))}</a></th><td class="strong"{bar}>{scores[run["name"]]:.2f}</td>'
            + heat(t_return, 0.30, "strong") + f'<td{tint_if(t_sharpe >= 1, t_sharpe < 0)}>{t_sharpe:.2f}</td><td{tint_if(t_drop >= -0.12, t_drop <= -0.35)}>{t_drop:.1%}</td>'
            + f'<td>{seg_value(run, "train", "sharpe"):.2f}</td><td{tint_if(warn=v_sharpe >= 3 and t_sharpe < 1)}>{v_sharpe:.2f}</td>'
            + f'<td>{work[run["name"]]:.0f}</td><td>{cost_text}</td><td class="labels">{pills(run)}</td></tr>'
        )
    for name, title in BASELINE_ROWS:
        m_ = baselines[name]["metrics"]
        g = m_["segments"]
        rows.append(
            f'<tr class="total"><td></td><th>{title}</th><td class="strong">{number(m_["score"]["total"]):.2f}</td>'
            + f'<td class="strong">{number(g["test"]["total_return"]):+.1%}</td><td>{number(g["test"]["sharpe"]):.2f}</td><td>{number(g["test"]["max_drawdown"]):.1%}</td>'
            + f'<td>{number(g["train"]["sharpe"]):.2f}</td><td>{number(g["valid"]["sharpe"]):.2f}</td><td>—</td><td>—</td><td class="labels"></td></tr>'
        )
    return (
        '<table class="overview"><thead><tr><th>#</th><th>参赛模型</th><th>总分</th>'
        "<th>样本外收益</th><th>样本外 Sharpe</th><th>最大回撤</th><th>训练段 Sharpe</th><th>验证段 Sharpe</th><th>分钟</th><th>美元</th><th>标签</th></tr></thead>"
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def strategy_row(run: dict, link: str, label: str, low_names: list[str], high_names: list[str], funding_names: list[str]) -> str:
    name = run["name"]
    beta = seg_value(run, "test", "beta")
    return (
        f'<tr><th><a href="{link}">{label}</a></th><td class="left"><span class="tag">{esc(BRIEF[name][0])}</span></td><td class="left wrapcell">{esc(BRIEF[name][1])}</td>'
        f'<td>{'<span class="tag">用</span>' if name in funding_names else "—"}</td>'
        f'<td{tint_if(name in low_names, warn=name in high_names)}>{seg_value(run, "test", "turnover"):.1f}</td><td>{seg_value(run, "test", "gross_exposure"):.2f}</td>'
        f'<td>{signed_text(net_signed[name])}</td><td{tint_if(warn=seg_value(run, "test", "net_exposure") > NET_LIMIT / 2)}>{seg_value(run, "test", "net_exposure"):.2%}</td>'
        f'<td{tint_if(warn=abs(beta) > BETA_LIMIT / 2)}>{"0.000" if round(beta, 3) == 0 else f"{round(beta, 3):+.3f}"}</td></tr>'
    )


STRATEGY_HEAD = (
    '<thead><tr><th>参赛模型</th><th class="left">类型</th><th class="left">策略的核心</th><th>资金费信号</th><th>年换手（倍）</th><th>平均总敞口</th>'
    "<th>日均净敞口</th><th>净敞口绝对值</th><th>Beta</th></tr></thead>"
)


def strategy_table() -> str:
    rows = "".join(
        strategy_row(run, f"#run-{i}", f"{i}. {esc(display_name(run))}", low_turn, high_turn, uses_funding) for i, run in enumerate(runs, start=1)
    )
    return f'<table class="overview">{STRATEGY_HEAD}<tbody>{rows}</tbody></table>'


def profit_table() -> str:
    rows = []
    for i, run in enumerate(runs, start=1):
        audit_, test_ = run["metrics"]["audit"], run["metrics"]["segments"]["test"]
        long_, short_, fees_, fund_ = number(audit_["long_profit"]), number(audit_["short_profit"]), number(test_["fees"]), number(test_["funding_cost"])
        net = number(test_["final_equity"]) - 100_000
        assert abs(long_ + short_ - fees_ - fund_ - net) < 200, (run["name"], long_ + short_ - fees_ - fund_, net)
        gross = long_ + short_
        share = "—" if gross <= 0 else f"{fees_ / gross:.0%}"
        rows.append(
            f'<tr><th><a href="#run-{i}">{i}. {esc(display_name(run))}</a></th><td{tint_if(bad=long_ < -0.5)}>{long_:+,.0f}</td><td{tint_if(bad=short_ < -0.5)}>{short_:+,.0f}</td><td>{-fees_:+,.0f}</td><td>{-fund_:+,.0f}</td>'
            + heat(net, 30_000, "strong", "+,.0f") + f'<td{tint_if(bad=gross > 0 and fees_ > gross, warn=gross > 0 and fees_ >= 0.4 * gross)}>{share}</td></tr>'
        )
    return (
        '<table class="overview"><thead><tr><th>参赛模型</th><th>多头毛利</th><th>空头毛利</th><th>手续费和滑点</th><th>资金费净额</th><th>净利润</th><th>手续费占毛利</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


ITEMS = (("annual_return", "年化收益"), ("max_drawdown", "最大回撤"), ("sharpe", "Sharpe"), ("consistency", "一致性"))


def points(name: str, *keys: str) -> float:
    items = next(run for run in runs if run["name"] == name)["metrics"]["score"]["items"]
    return sum(number(items[key]) for key in keys)


# The stacked bars: how the four items make the total.
def score_chart() -> str:
    rows = [(f"{i}. {display_name(run)}", run["metrics"]["score"]) for i, run in enumerate(runs, start=1)]
    rows += [(title, baselines[name]["metrics"]["score"]) for name, title in BASELINE_ROWS]
    rows.sort(key=lambda item: -number(item[1]["total"]))
    width, left, right, step, top = 960, 250, 60, 27, 8
    height, unit = top + step * len(rows) + 26, (width - left - right) / 100
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="每个总分由四项组成">']
    for tick in range(0, 101, 25):
        parts.append(f'<line class="{"axis" if tick == 0 else "grid"}" x1="{left + unit * tick:.1f}" x2="{left + unit * tick:.1f}" y1="{top - 4}" y2="{height - 22}"/>')
        parts.append(f'<text class="tick" x="{left + unit * tick:.1f}" y="{height - 6}" text-anchor="middle">{tick}</text>')
    for index, (name, item) in enumerate(rows):
        y, x = top + step * index, float(left)
        parts_of = shown_items(item)
        assert abs(sum(parts_of.values()) - number(item["total"])) < 0.01, name
        tip = f"{name}：" + "、".join(f"{title} {parts_of[key]:.1f}" for key, title in ITEMS)
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><rect class="hit" x="0" y="{y}" width="{width}" height="{step}"/>')
        parts.append(f'<text class="rowname" x="{left - 14}" y="{y + 17}" text-anchor="end">{esc(name)}</text>')
        for order, (key, _) in enumerate(ITEMS, start=1):
            value = parts_of[key]
            if value * unit > 0.5:
                parts.append(f'<rect class="part p{order}" x="{x:.1f}" y="{y + 4}" width="{max(0.5, value * unit - 2):.1f}" height="{step - 9}" rx="2"/>')
            if value >= 4.5:
                parts.append(f'<text class="partname" x="{x + (value * unit - 2) / 2:.1f}" y="{y + 17}" text-anchor="middle">{value:.1f}</text>')
            x += value * unit
        parts.append(f'<text class="endlabel" x="{x + 7:.1f}" y="{y + 17}">{number(item["total"]):.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


three = {name: points(name, "annual_return", "max_drawdown", "sharpe") for name in scores}
print("KEY", dict(stable=len(stable), pairs=len(pairs), beaten=beaten, lost=lost, corr_train=round(corr_train, 2), corr_valid=round(corr_valid, 2),
    corr_work=round(corr_work, 2), corr_cost=round(corr_cost, 2), profitable=len(profitable), above_example=len(above_example), below_valid=len(below_valid),
    low=(len(low_turn), round(group_mean(low_turn), 1)), mid=(len(mid_turn), round(group_mean(mid_turn), 1)), high=(len(high_turn), round(group_mean(high_turn), 1)),
    style={k: (len(v), round(group_mean(v), 1) if v else None) for k, v in by_style.items()}, funding=(len(uses_funding), round(group_mean(uses_funding), 1), round(group_mean(no_funding), 1) if no_funding else None),
    long_sum=round(long_sum), short_sum=round(short_sum), quarter_positive=quarter_positive.tolist(), quarter_equal=[round(float(v), 3) for v in quarter_equal],
    cost_total=round(sum(cost_of[n] for n in priced), 2), work=(round(min(work.values()), 1), round(max(work.values()), 1)), net_max=round(net_max, 4), beta_max=round(beta_max, 3),
    missing_brief=missing_brief))  # fmt: skip
