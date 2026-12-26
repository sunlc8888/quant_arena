# ---------------------------------------------------------------- summary of the round
import numpy as np
from scipy.stats import spearmanr

from arena import board_data

BRIEF = {
    "gemini-helium__run1": ("混合", "量价跟随、币种强弱、资金费三个排名信号，再加多空不对称的趋势"),
    "claude-sonnet-5.6__run1": ("混合", "单币趋势，加上相对趋势和相对资金费"),
    "gemini-neon__run1": ("混合", "盘内买压、动量和买盘流、资金费三个排名信号，再加趋势"),
    "minimax-m4__run1": ("趋势", "14、30、60 天趋势，资金费高的币少做多，空头打 6 折"),
    "gpt-6.2-astra__run1": ("混合", "对冲 Beta 的多因子排名，加市场方向，急跌后短时买入"),
    "claude-opus-5.6__run1": ("趋势", "放量时顺势做多，低波动时顺势做空，上升趋势中买急跌"),
    "claude-fable-5.2__run1": ("趋势", "多个周期的通道趋势，加成交量信号"),
    "gpt-6.1-terra__run1": ("趋势", "30、60 天动量，固定偏多，每天调仓"),
    "qwen4-max__run1": ("混合", "60 天趋势和 60 天强弱排名各占一半"),
    "deepseek-v4.1-flash-1214__run1": ("排名", "每天按强弱排名做多和做空，再按市场状态缩放仓位"),
    "gpt-6.2-sol__run1": ("排名", "扣掉市场影响后的相对强弱，加低波动和资金费，对冲 Beta"),
    "gemini-carbon__run1": ("趋势", "多个窗口的通道信号，加快趋势和主动买量"),
    "local-muse-1.5-30b__run1": ("趋势", "突破 40、60、80 天新高或新低后，只持有一根 4 小时 K 线"),
    "gpt-6.3-astra__run1": ("混合", "相对趋势，加全市场方向，急跌后短时买入"),
    "local-v4.1-flash-1214__run1": ("混合", "平时按资金费高低做多做空，市场大涨时再加动量"),
    "glm-5.4__run1": ("趋势", "15、20、30 天通道突破，加一个均线交叉"),
    "grok-4.7__run1": ("趋势", "短周期动量，加资金费的反向信号"),
    "claude-haiku-5.5__run1": ("趋势", "五个窗口的动量平均，每天调仓"),
    "deepseek-v4-pro__run1": ("趋势", "14 天动量除以波动率，顺势做多或做空，波动大的币仓位小"),
    "local-qwen4-35b__run1": ("排名", "14、21、30 天动量的强弱排名，加资金费的排名，做多前面的币，做空后面的币"),
    "kimi-k3.1-pro__run1": ("排名", "做多 7 个强势币，做空 7 个弱势币，固定偏多"),
}
assert set(BRIEF) == {run["name"] for run in runs}, set(BRIEF) ^ {run["name"] for run in runs}


def seg_value(run: dict, segment: str, key: str) -> float:
    return number(run["metrics"]["segments"][segment].get(key))


# The operator accepted these two runs on 2026-12-25. The report shows them as compliant.
# Kimi K3.1 Pro: the report shows the real effort level. GPT-6.2 Astra: the quota stopped the run, but the strategy file is complete.
ACCEPTED = {"kimi-k3.1-pro__run1": ("档位不符",), "gpt-6.2-astra__run1": ("额度中断", "交付物缺失")}
for run in runs:
    if run["name"] in ACCEPTED:
        run["labels"] = [label for label in run["labels"] if not any(word in label for word in ACCEPTED[run["name"]])] or ["✅ 完全合规"]
    if run["name"] == "kimi-k3.1-pro__run1":
        run["effort"] = "max"


# The two runs of 2026-12-26 (retakes). DeepSeek V4 Pro: its first run of 2026-12-24 went out of its limits, and the
# operator set the room to its initial state. Qwen4 35B (local): the network stopped its first run, thus it had no result.
RETAKE = {"deepseek-v4-pro__run1": "第一次运行越界，成绩作废", "local-qwen4-35b__run1": "第一次运行因为网络问题中断"}
retakes = [run for run in runs if run["name"] in RETAKE]
assert len(retakes) == len(RETAKE), [run["name"] for run in retakes]


def signed_net(run: dict) -> float:
    """Return the mean net weight of the out-of-sample days, with its sign. The first mark is the empty start."""
    table = pd.read_parquet(run["directory"] / "segments" / "test" / "positions.parquet", columns=["ts", "weight"])
    return float(table.groupby("ts")["weight"].sum().sort_index().iloc[1:].mean())


def signed_text(value: float) -> str:
    return f"{round(value, 2) + 0.0:+.2f}"


net_signed = {run["name"]: signed_net(run) for run in runs + runs2}


def tint(color: str, strength: float = 0.24) -> str:
    """Return the style of a table cell with a colored background: good, warn, or bad."""
    rgb = {"good": "37,125,224", "warn": "240,160,0", "bad": "220,60,61"}[color]
    return f' style="background:rgba({rgb},{strength:.3f})"'


def tint_if(good: bool = False, bad: bool = False, warn: bool = False) -> str:
    return tint("bad") if bad else tint("warn") if warn else tint("good") if good else ""


def pills(run: dict) -> str:
    kinds = {"✅": "ok", "⚠": "warn", "🚨": "bad"}
    names = ["合规" if label.startswith("✅") else label.split(" ", 1)[1].replace("越界嫌疑", "越界") for label in run.get("labels") or []]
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


low_turn = [run["name"] for run in runs if seg_value(run, "test", "turnover") < 40]
high_turn = [run["name"] for run in runs if seg_value(run, "test", "turnover") >= 90]
mid_turn = [run["name"] for run in runs if run["name"] not in low_turn + high_turn]
by_style = {style: [n for n in scores if BRIEF[n][0] == style] for style in ("混合", "趋势", "排名")}
uses_funding = [run["name"] for run in runs if ".funding(" in (run["directory"] / "room" / "strategy.py").read_text(encoding="utf-8")]
no_funding = [name for name in scores if name not in uses_funding]
work = {run["name"]: number(board_data.work_minutes(run)) for run in runs}
cost_of = {run["name"]: number((run.get("telemetry") or {}).get("equivalent_cost_usd")) for run in runs}
priced = [name for name in scores if math.isfinite(cost_of[name])]
corr_work = float(spearmanr([work[n] for n in scores], [scores[n] for n in scores]).statistic)
corr_cost = float(spearmanr([cost_of[n] for n in priced], [scores[n] for n in priced]).statistic)
# The same statistics without the run that went out of its limits.
clean_runs = [run for run in runs if run["name"] in clean]
oos_clean = [seg_value(run, "test", "sharpe") for run in clean_runs]
corr_train_clean = float(spearmanr([seg_value(run, "train", "sharpe") for run in clean_runs], oos_clean).statistic)
corr_valid_clean = float(spearmanr([seg_value(run, "valid", "sharpe") for run in clean_runs], oos_clean).statistic)
corr_work_clean = float(spearmanr([work[n] for n in clean], [scores[n] for n in clean]).statistic)
low_turn_clean = group_mean([n for n in low_turn if n in clean])
trend_clean = group_mean([n for n in by_style["趋势"] if n in clean])
SCOPE_NOTE = "" if len(clean) == len(runs) else (
    f'<p class="note">口径：这些统计包含全部 {len(runs)} 份答卷，也包含越界的 DeepSeek V4 Pro。去掉它之后，'
    f"验证段的相关系数是 {corr_valid_clean:.2f}，训练段是 {corr_train_clean:.2f}，工作时间是 {corr_work_clean:.2f}，"
    f"低换手策略的平均分是 {low_turn_clean:.1f}，趋势策略的平均分是 {trend_clean:.1f}。</p>"
)
long_sum = sum(number(run["metrics"]["audit"]["long_profit"]) for run in runs)
short_sum = sum(number(run["metrics"]["audit"]["short_profit"]) for run in runs)


# The range chart: one row for each run and for two baselines.
def range_chart() -> str:
    group = lambda n: "own" if beaten.get(n, 0) >= 3 else "bad" if lost.get(n, 0) >= 3 else "mid"  # noqa: E731
    rows = [(f"{i}. {display_name(run)}" + (" 🚨" if is_alarm(run) else ""), run["metrics"], group(run["name"])) for i, run in enumerate(runs, start=1)]
    rows += [("示例策略（基准）", baselines["_baseline_example"]["metrics"], "bench"), ("等权买入持有（基准）", baselines["_baseline_equal_weight"]["metrics"], "bench")]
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
def scatter(segment: str, title: str, named: dict[str, tuple[int, int, str]]) -> str:
    width, height, left, right, top, bottom = 470, 350, 46, 16, 14, 42
    x_min, x_max, y_min, y_max = -0.4, 5.3, -0.8, 2.0
    x = lambda v: left + (width - left - right) * (v - x_min) / (x_max - x_min)  # noqa: E731
    y = lambda v: top + (height - top - bottom) * (y_max - v) / (y_max - y_min)  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">']
    for tick in (-0.5, 0, 0.5, 1, 1.5, 2):
        parts.append(f'<line class="{"base" if tick == 0 else "grid"}" x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>')
        parts.append(f'<text class="tick" x="{left - 7}" y="{y(tick) + 4:.1f}" text-anchor="end">{tick:g}</text>')
    for tick in range(0, 6):
        parts.append(f'<text class="tick" x="{x(tick):.1f}" y="{height - bottom + 17}" text-anchor="middle">{tick}</text>')
    parts.append(f'<line class="edge dash" x1="{x(x_min):.1f}" y1="{y(x_min):.1f}" x2="{x(y_max):.1f}" y2="{y(y_max):.1f}"/>')
    parts.append(f'<text class="tick" x="{(left + width - right) / 2}" y="{height - 6}" text-anchor="middle">{esc(SEGMENT_NAMES[segment][:3])} Sharpe</text>')
    for run in runs:
        a, b = seg_value(run, segment, "sharpe"), seg_value(run, "test", "sharpe")
        tip = f"{display_name(run)}：{SEGMENT_NAMES[segment][:3]} {a:.2f}，样本外 {b:.2f}"
        kind = "bad" if b < 0 else "warn" if seg_value(run, "valid", "sharpe") >= 3 and b < 1 else "own"
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><circle class="hit" cx="{x(a):.1f}" cy="{y(b):.1f}" r="13"/><circle class="end {kind}" cx="{x(a):.1f}" cy="{y(b):.1f}" r="5"/></g>')
        if run["name"] in named:
            dx, dy, anchor = named[run["name"]]
            parts.append(f'<text class="pointname" x="{x(a) + dx:.1f}" y="{y(b) + dy:.1f}" text-anchor="{anchor}">{esc(display_name(run))}</text>')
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
            + heat(t_return, 0.65, "strong") + f'<td{tint_if(t_sharpe >= 1, t_sharpe < 0)}>{t_sharpe:.2f}</td><td{tint_if(t_drop >= -0.12, t_drop <= -0.35)}>{t_drop:.1%}</td>'
            + f'<td>{seg_value(run, "train", "sharpe"):.2f}</td><td{tint_if(warn=v_sharpe >= 3 and t_sharpe < 1)}>{v_sharpe:.2f}</td>'
            + f'<td>{work[run["name"]]:.0f}</td><td>{cost_text}</td><td class="labels">{pills(run)}</td></tr>'
        )
    for name, title in (("_baseline_example", "示例策略（基准）"), ("_baseline_equal_weight", "等权买入持有（基准）")):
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


def strategy_table() -> str:
    rows = "".join(
        f'<tr><th><a href="#run-{i}">{i}. {esc(display_name(run))}</a></th><td class="left"{tint_if(BRIEF[run["name"]][0] == "混合")}>{BRIEF[run["name"]][0]}</td><td class="left wrapcell">{esc(BRIEF[run["name"]][1])}</td>'
        f'<td{tint_if(run["name"] in uses_funding)}>{"用" if run["name"] in uses_funding else "—"}</td><td{tint_if(run["name"] in low_turn, warn=run["name"] in high_turn)}>{seg_value(run, "test", "turnover"):.1f}</td><td>{signed_text(net_signed[run["name"]])}</td><td>{seg_value(run, "test", "net_exposure"):.2f}</td><td>{round(seg_value(run, "test", "beta"), 2) + 0.0:+.2f}</td></tr>'
        for i, run in enumerate(runs, start=1)
    )
    return (
        '<table class="overview"><thead><tr><th>参赛模型</th><th class="left">类型</th><th class="left">策略的核心</th><th>资金费信号</th><th>年换手（倍）</th><th>日均净敞口</th><th>净敞口绝对值</th><th>Beta</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


def profit_table() -> str:
    rows = []
    for i, run in enumerate(runs, start=1):
        audit_, test_ = run["metrics"]["audit"], run["metrics"]["segments"]["test"]
        long_, short_, fees_, fund_ = number(audit_["long_profit"]), number(audit_["short_profit"]), number(test_["fees"]), number(test_["funding_cost"])
        net = number(test_["final_equity"]) - 100_000
        assert abs(long_ + short_ - fees_ - fund_ - net) < 200, (run["name"], long_ + short_ - fees_ - fund_, net)
        gross = long_ + short_
        share = "—" if gross <= 0 else "超过 100%" if fees_ > gross else f"{fees_ / gross:.0%}"
        rows.append(
            f'<tr><th><a href="#run-{i}">{i}. {esc(display_name(run))}</a></th><td{tint_if(bad=long_ < -0.5)}>{long_:+,.0f}</td><td{tint_if(bad=short_ < -0.5)}>{short_:+,.0f}</td><td>{-fees_:+,.0f}</td><td>{-fund_:+,.0f}</td>'
            + heat(net, 65_000, "strong", "+,.0f") + f'<td{tint_if(bad=gross > 0 and fees_ > gross, warn=gross > 0 and fees_ >= 0.4 * gross)}>{share}</td></tr>'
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
    rows += [("示例策略（基准）", baselines["_baseline_example"]["metrics"]["score"]), ("等权买入持有（基准）", baselines["_baseline_equal_weight"]["metrics"]["score"])]
    rows.sort(key=lambda item: -number(item[1]["total"]))
    width, left, right, step, top = 960, 250, 60, 27, 8
    height, unit = top + step * len(rows) + 26, (width - left - right) / 100
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="每个总分由四项组成">']
    for tick in range(0, 101, 25):
        parts.append(f'<line class="{"axis" if tick == 0 else "grid"}" x1="{left + unit * tick:.1f}" x2="{left + unit * tick:.1f}" y1="{top - 4}" y2="{height - 22}"/>')
        parts.append(f'<text class="tick" x="{left + unit * tick:.1f}" y="{height - 6}" text-anchor="middle">{tick}</text>')
    for index, (name, item) in enumerate(rows):
        y, x = top + step * index, float(left)
        assert abs(sum(number(item["items"][key]) for key, _ in ITEMS) - number(item["total"])) < 0.01, name
        tip = f"{name}：" + "、".join(f"{title} {number(item['items'][key]):.1f}" for key, title in ITEMS)
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><rect class="hit" x="0" y="{y}" width="{width}" height="{step}"/>')
        parts.append(f'<text class="rowname" x="{left - 14}" y="{y + 17}" text-anchor="end">{esc(name)}</text>')
        for order, (key, _) in enumerate(ITEMS, start=1):
            value = number(item["items"][key])
            if value * unit > 0.5:
                parts.append(f'<rect class="part p{order}" x="{x:.1f}" y="{y + 4}" width="{max(0.5, value * unit - 2):.1f}" height="{step - 9}" rx="2"/>')
            if value >= 4.5:
                parts.append(f'<text class="partname" x="{x + (value * unit - 2) / 2:.1f}" y="{y + 17}" text-anchor="middle">{value:.1f}</text>')
            x += value * unit
        parts.append(f'<text class="endlabel" x="{x + 7:.1f}" y="{y + 17}">{number(item["total"]):.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


three = {name: points(name, "annual_return", "max_drawdown", "sharpe") for name in scores}
print("PAIR minimax over astra-6.2", round(float(win.loc["minimax-m4__run1", "gpt-6.2-astra__run1"]), 3), "| three items:", [(n, round(v, 2)) for n, v in sorted(three.items(), key=lambda i: -i[1])][:8])
print("KEY", dict(stable=len(stable), pairs=len(pairs), beaten=beaten, lost=lost, corr_train=round(corr_train, 2), corr_valid=round(corr_valid, 2),
    corr_work=round(corr_work, 2), corr_cost=round(corr_cost, 2), profitable=len(profitable), above_example=len(above_example), below_valid=len(below_valid),
    low=(len(low_turn), round(group_mean(low_turn), 1)), mid=(len(mid_turn), round(group_mean(mid_turn), 1)), high=(len(high_turn), round(group_mean(high_turn), 1)),
    style={k: (len(v), round(group_mean(v), 1)) for k, v in by_style.items()}, funding=(len(uses_funding), round(group_mean(uses_funding), 1), round(group_mean(no_funding), 1)),
    long_sum=round(long_sum), short_sum=round(short_sum), quarter_positive=quarter_positive.tolist(), quarter_equal=[round(float(v), 3) for v in quarter_equal],
    cost_total=round(sum(cost_of[n] for n in priced), 2), work=(min(work.values()), max(work.values()))))  # fmt: skip
