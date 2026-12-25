"""The leaderboard: a read-only Streamlit page.

Start it with ``arena board``. The page reads the results directory. It cannot create a
challenge and it cannot start a run. Text that a contestant model wrote shows as plain text.
"""

from __future__ import annotations

import math
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from arena.board_data import MAX_SERIES
from arena.board_data import as_number
from arena.board_data import assign_slots
from arena.board_data import challenges_with_results
from arena.board_data import equity_curves
from arena.board_data import load_runs
from arena.board_data import participant_table
from arena.board_data import participant_win_probability
from arena.board_data import read_text
from arena.board_data import runs_table
from arena.board_data import win_probability
from arena.config import Paths
from arena.config import load_paths

# Categorical colors in a fixed sequence, for a light and for a dark chart surface.
SERIES = {
    "light": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
    "dark": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
}
CHROME = {
    "light": {"surface": "#ffffff", "ink": "#666666", "grid": "#e7e7e7"},
    "dark": {"surface": "#191919", "ink": "#9c9c9c", "grid": "#303030"},
}
SEGMENT_NAMES = {"test": "样本外", "valid": "验证段", "train": "训练段"}
SORT_KEYS = {
    "总分": ("score", False),
    "样本外 Sharpe": ("test_sharpe", False),
    "最大回撤（小的在前）": ("test_max_drawdown", False),
    "耗时（短的在前）": ("duration_min", True),
    "等效成本（低的在前）": ("cost_usd", True),
}
METRIC_NAMES = {
    "total_return": "总收益",
    "annual_return": "年化收益",
    "sharpe": "Sharpe",
    "sortino": "Sortino",
    "max_drawdown": "最大回撤",
    "calmar": "Calmar",
    "profit_factor": "Profit Factor（按日）",
    "profitable_months": "盈利月占比",
    "turnover": "年换手（倍）",
    "profit_per_turnover_bps": "单位换手净收益（bps）",
    "trades": "成交笔数",
    "net_exposure": "平均绝对净敞口",
    "gross_exposure": "平均总敞口",
    "time_in_market": "持仓时间占比",
    "beta": "Beta",
    "alpha": "Alpha（年化）",
    "fees": "手续费（USDT）",
    "funding_cost": "资金费支出（USDT）",
    "final_equity": "期末净值（USDT）",
}
PERCENT_METRICS = {"total_return", "annual_return", "max_drawdown", "profitable_months", "net_exposure", "gross_exposure", "time_in_market"}
SCORE_NAMES = {
    "annual_return": "样本外年化收益（25）",
    "max_drawdown": "样本外最大回撤（25）",
    "sharpe": "样本外 Sharpe（25）",
    "consistency": "样本内外的一致性（25）",
}


def theme_mode() -> str:
    """Return "dark" if the page uses the dark theme, else "light"."""
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001  An old Streamlit version has no theme context.
        return "light"


def text_number(value: float, pattern: str) -> str:
    if value is None or math.isnan(value):
        return "—"
    if math.isinf(value):
        # A ratio without an upper limit, for example a profit without a loss.
        return "∞" if value > 0 else "-∞"
    return format(value, pattern)


def line_chart(curves: pd.DataFrame, value: str, title: str, pattern: str, slots: dict[str, int]) -> alt.LayerChart:
    """Make a line chart of one measure for several runs, with one value axis and a hover line."""
    mode = theme_mode()
    chrome = CHROME[mode]
    names = sorted(slots, key=slots.get)
    colors = [SERIES[mode][slots[name]] for name in names]
    legend = alt.Legend(title=None, orient="top", labelLimit=420, labelColor=chrome["ink"]) if len(names) > 1 else None

    lines = (
        alt.Chart(curves)
        .mark_line(strokeWidth=2)
        .encode(
            x=alt.X("ts:T", title=None),
            y=alt.Y(f"{value}:Q", title=title, axis=alt.Axis(format=pattern), scale=alt.Scale(zero=False)),
            color=alt.Color("run:N", scale=alt.Scale(domain=names, range=colors), legend=legend),
        )
    )
    # One hover line for all the runs. The tooltip shows the value of each run on that day.
    wide = curves.pivot(index="ts", columns="run", values=value).reset_index()
    wide = wide.rename(columns={name: f"s{index}" for index, name in enumerate(names)})
    nearest = alt.selection_point(nearest=True, on="pointerover", fields=["ts"], empty=False)
    tips = [alt.Tooltip("ts:T", title="日期", format="%Y-%m-%d")]
    tips += [alt.Tooltip(f"s{index}:Q", title=name, format=pattern) for index, name in enumerate(names)]
    hover = (
        alt.Chart(wide)
        .mark_rule(color=chrome["ink"])
        .encode(x="ts:T", opacity=alt.condition(nearest, alt.value(0.7), alt.value(0.0)), tooltip=tips)
        .add_params(nearest)
    )
    return (
        alt.layer(lines, hover)
        .properties(height=300, background=chrome["surface"])
        .configure_view(strokeWidth=0)
        .configure_axis(
            gridColor=chrome["grid"],
            domainColor=chrome["grid"],
            tickColor=chrome["grid"],
            labelColor=chrome["ink"],
            titleColor=chrome["ink"],
        )
    )


def board_view(table: pd.DataFrame, runs: list[dict], paths: Paths, challenges: list[str]) -> None:
    st.subheader("榜单")
    left, right = st.columns([1, 1])
    show_alarm = left.toggle("显示有 🚨 标签的运行", value=False)
    sort_name = right.selectbox("排序", list(SORT_KEYS))
    column, ascending = SORT_KEYS[sort_name]

    visible = table if show_alarm else table[~table["alarm"]]
    hidden = len(table) - len(visible)
    if hidden:
        st.caption(f"隐藏了 {hidden} 次有 🚨 标签的运行。🚨 表示违规嫌疑，这次运行的分数有可能无效。")

    participants = participant_table(visible)
    if not participants.empty:
        st.markdown("**参赛模型（各次运行的均值）**")
        st.dataframe(
            participants,
            hide_index=True,
            column_config={
                "participant": "参赛模型",
                "runs": st.column_config.NumberColumn("运行次数", format="%d"),
                "mean": st.column_config.NumberColumn("平均总分", format="%.2f"),
                "lowest": st.column_config.NumberColumn("最低", format="%.2f"),
                "highest": st.column_config.NumberColumn("最高", format="%.2f"),
            },
        )
        st.caption("两次运行只能显示离散程度，不能给出置信区间。")

    pooled = len(challenges) > 1 and st.toggle("成对比较合并全部考题的运行", value=False)
    source = [run for name in challenges for run in load_runs(paths, name)] if pooled else runs
    chances, counts = participant_win_probability(source, show_alarm)
    if len(chances) >= 2:
        st.markdown("**模型对模型：行的平均总分高于列的概率**")
        names = {name: f"{name}（{counts[name]} 次）" for name in chances.index}
        shown_chances = (chances * 100).rename(index=names, columns=names)
        st.dataframe(
            shown_chances,
            column_config={name: st.column_config.NumberColumn(format="%.0f%%") for name in shown_chances.columns},
        )
        st.caption(
            "这个表把一个模型的全部运行合在一起。在每一组重采样里，模型的分数是它各次运行的平均总分。"
            "接近 50% 表示两个模型的先后有可能只是运气。高于 95% 或低于 5% 表示差别是稳定的。括号里是运行的次数。",
        )

    st.markdown("**全部运行和基准**")
    rows = visible.sort_values(column, ascending=ascending, na_position="last").copy()
    rows.insert(0, "kind", rows["baseline"].map({True: "基准", False: "参赛"}))
    rows["test_return"] *= 100
    rows["test_max_drawdown"] *= 100
    rows["score_range"] = [
        f"{low:.1f} – {high:.1f}" if math.isfinite(low) and math.isfinite(high) else "—"
        for low, high in zip(rows["score_low"], rows["score_high"], strict=True)
    ]
    shown = rows[
        ["kind", "name", "score", "score_range", "labels", "test_return", "test_sharpe", "test_max_drawdown", "valid_sharpe",
         "objective", "duration_min", "backtests", "cost_usd"]
    ]  # fmt: skip
    st.dataframe(
        shown,
        hide_index=True,
        column_config={
            "kind": "类型",
            "name": "运行",
            "score": st.column_config.NumberColumn("总分", format="%.2f"),
            "score_range": "总分的范围（90%）",
            "labels": "标签",
            "test_return": st.column_config.NumberColumn("样本外收益", format="%.2f%%"),
            "test_sharpe": st.column_config.NumberColumn("样本外 Sharpe", format="%.2f"),
            "test_max_drawdown": st.column_config.NumberColumn("最大回撤", format="%.2f%%"),
            "valid_sharpe": st.column_config.NumberColumn("验证段 Sharpe", format="%.2f"),
            "objective": st.column_config.NumberColumn("开发目标", format="%.3f"),
            "duration_min": st.column_config.NumberColumn("耗时（分钟）", format="%.1f"),
            "backtests": st.column_config.NumberColumn("回测次数", format="%d"),
            "cost_usd": st.column_config.NumberColumn("等效成本（USD）", format="%.2f"),
        },
    )
    st.caption(
        "总分只用样本外数据。总分的范围来自对样本外日收益的 2000 次重采样：90% 的样本落在这个范围里。"
        "两次运行的范围重叠很多时，它们的差别有可能只是运气。等效成本是 Token 数量乘以公开目录价，它不是真实的账单。",
    )


def compare_view(table: pd.DataFrame, runs: list[dict]) -> None:
    st.subheader("对比")
    evaluated = table[table["evaluated"]].sort_values("score", ascending=False)
    if evaluated.empty:
        st.info("还没有终审过的运行。")
        return
    directories = {run["name"]: run["directory"] for run in runs}
    default = evaluated[~evaluated["alarm"]]["name"].head(3).tolist() or evaluated["name"].head(3).tolist()
    left, right = st.columns([3, 1])
    selected = left.multiselect("运行（最多 8 个）", evaluated["name"].tolist(), default=default, max_selections=MAX_SERIES)
    segment = right.radio("分段", list(SEGMENT_NAMES), format_func=SEGMENT_NAMES.get, horizontal=True)
    if not selected:
        st.info("请选择至少一个运行。")
        return

    # A run keeps its color while it stays selected.
    slots = assign_slots(selected, st.session_state.get("slots", {}))
    st.session_state["slots"] = slots
    curves = equity_curves({name: directories[name] for name in selected}, segment)
    if curves.empty:
        st.info("选中的运行没有这一段的净值文件。")
        return
    slots = {name: slot for name, slot in slots.items() if name in set(curves["run"])}

    st.markdown(f"**净值（{SEGMENT_NAMES[segment]}，起点为 1）**")
    st.altair_chart(line_chart(curves, "equity_index", "净值", ".2f", slots), width="stretch")
    st.markdown(f"**回撤（{SEGMENT_NAMES[segment]}）**")
    st.altair_chart(line_chart(curves, "drawdown", "回撤", ".0%", slots), width="stretch")
    with st.expander("数据表"):
        st.dataframe(curves.pivot(index="ts", columns="run", values="equity_index"), width="stretch")

    chances = win_probability(runs, selected)
    if len(chances) >= 2:
        st.markdown("**成对比较：行的总分高于列的总分的概率**")
        st.dataframe(
            chances * 100,
            column_config={name: st.column_config.NumberColumn(format="%.0f%%") for name in chances.columns},
        )
        st.caption(
            "终审给一道考题的全部运行相同的 2000 组样本外日期。这个表显示：在多少组里，行的总分高于列的总分。"
            "接近 50% 表示两次运行的先后有可能只是运气。高于 95% 或低于 5% 表示差别是稳定的。",
        )


def detail_view(table: pd.DataFrame, runs: list[dict]) -> None:
    st.subheader("详情")
    by_name = {run["name"]: run for run in runs}
    name = st.selectbox("运行", table.sort_values("score", ascending=False, na_position="last")["name"].tolist())
    run = by_name[name]
    row = table[table["name"] == name].iloc[0]
    metrics = run.get("metrics") or {}
    if not run.get("evaluated"):
        st.warning("这次运行已经冻结，但是还没有终审。请运行 arena evaluate。")

    tiles = st.columns(4)
    tiles[0].metric("总分", text_number(row["score"], ".2f"))
    tiles[1].metric("样本外 Sharpe", text_number(row["test_sharpe"], ".2f"))
    tiles[2].metric("样本外收益", text_number(row["test_return"], "+.2%"))
    tiles[3].metric("最大回撤", text_number(row["test_max_drawdown"], ".2%"))
    if math.isfinite(row["score_low"]) and math.isfinite(row["score_high"]):
        st.caption(f"总分的范围（90%）：{row['score_low']:.1f} 到 {row['score_high']:.1f}。它来自对样本外日收益的重采样。")

    st.markdown("**标签和依据**")
    st.text("  ".join(run.get("labels") or ["（没有标签）"]))
    reasons = []
    if run.get("model_check"):
        reasons.append({"来源": "模型不符", "内容": run["model_check"]})
    if run.get("effort_check"):
        reasons.append({"来源": "档位不符", "内容": run["effort_check"]})
    for check, problems in (run.get("checks") or {}).items():
        reasons += [{"来源": f"检查：{check}", "内容": problem} for problem in problems]
    reasons += [
        {"来源": f"扫描：{hit['rule']}", "内容": f"{hit['source']} 第 {hit['line']} 行：{hit['text']}"}
        for hit in run.get("scan_hits") or []
    ]
    reasons += [{"来源": "策略不能运行", "内容": f"{error['strategy']}：{error['error']}"} for error in run.get("strategy_errors") or []]
    if reasons:
        st.dataframe(pd.DataFrame(reasons), hide_index=True, width="stretch")
    if run.get("used_strategy"):
        st.caption(f"终审使用的策略文件：{run['used_strategy']}")

    if not run.get("baseline"):
        left, right = st.columns(2)
        with left:
            st.markdown("**你的声明（未验证）**")
            offline = {True: "是", False: "否"}.get(run.get("offline_declared"), "—")
            st.text(f"工具：{run.get('tool')}\n模型：{run.get('model')}\n档位：{run.get('effort') or '—'}\n已断网：{offline}")
        with right:
            st.markdown("**遥测**")
            telemetry = run.get("telemetry") or {}
            tokens = telemetry.get("tokens") or {}
            lines = [
                f"耗时：{text_number(row['duration_min'], '.1f')} 分钟",
                f"回测次数：{text_number(row['backtests'], '.0f')}",
                f"累计回测时长：{text_number(row['backtest_min'], '.1f')} 分钟",
                f"第一条消息到计时开始：{text_number(as_number(telemetry.get('lead_seconds')), '.0f')} 秒",
                f"模型调用次数：{telemetry.get('api_calls', '—')}",
                "Token："
                + ("、".join(f"{kind} {count:,}" for kind, count in tokens.items()) if tokens and sum(tokens.values()) else "日志里没有"),
                f"等效成本：{text_number(row['cost_usd'], '.2f')} USD",
                f"实际运行的模型：{', '.join(telemetry.get('models') or []) or '—'}",
                "日志里的档位："
                + ("、".join(sorted({level for levels in (telemetry.get('efforts_by_model') or {}).values() for level in levels})) or "—"),
            ]
            st.text("\n".join(lines))

    segments = metrics.get("segments") or {}
    if segments:
        st.markdown("**指标**")
        rows = []
        for key, title in METRIC_NAMES.items():
            cells = {"指标": title}
            for segment in ("train", "valid", "test"):
                value = (segments.get(segment) or {}).get(key)
                number = as_number(value)
                cells[SEGMENT_NAMES[segment]] = text_number(number, ".2%" if key in PERCENT_METRICS else ",.2f")
            rows.append(cells)
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        score = metrics.get("score") or {}
        if score.get("items"):
            st.markdown("**得分明细**")
            items = pd.DataFrame(
                [{"项目": SCORE_NAMES.get(key, key), "得分": value} for key, value in score["items"].items()],
            )
            st.dataframe(items, hide_index=True, column_config={"得分": st.column_config.NumberColumn(format="%.2f")})
            if score.get("low_activity"):
                st.caption("这次运行有“低活跃度”标签，所以“最大回撤”这一项得 0 分。")
            factor = as_number(score.get("neutral_factor"))
            if factor < 1:
                st.caption(f"这次运行没有满足中性的要求，所以总分是四项之和乘以 {factor:.2f}。")

        audit = metrics.get("audit") or {}
        if audit:
            st.markdown("**审计指标（只显示，不计分）**")
            monthly = pd.DataFrame(audit.get("monthly") or [])
            pairs = [
                ("多头的价格盈亏（USDT）", audit.get("long_profit"), ",.2f"),
                ("空头的价格盈亏（USDT）", audit.get("short_profit"), ",.2f"),
                ("R²", audit.get("r_squared"), ".2f"),
                ("Deflated Sharpe（验证段）", audit.get("deflated_sharpe_valid"), ".2f"),
                ("门槛：同样次数的无能力试验里最好的验证段 Sharpe", audit.get("best_sharpe_without_skill"), ".2f"),
                ("试验次数（计算用，取下面两项里较大的）", audit.get("trials"), ".0f"),
                ("平台记录的回测次数", audit.get("trials_platform"), ".0f"),
                ("参赛模型自报的试验次数（未验证）", audit.get("trials_reported"), ".0f"),
                ("两倍成本下验证段 Sharpe 的保留率", audit.get("double_cost_sharpe_retention"), ".2f"),
                ("期末未平仓头寸的浮盈占比", audit.get("unrealized_share_of_profit"), ".2%"),
                ("盈亏最大的标的占各标的盈亏绝对值之和的比例", audit.get("top_instrument_share"), ".1%"),
                ("去掉这个标的之后的盈亏（USDT）", audit.get("profit_without_top"), ",.2f"),
            ]
            st.dataframe(
                pd.DataFrame(
                    [
                        {"指标": title, "值": text_number(float(value) if isinstance(value, (int, float)) else math.nan, pattern)}
                        for title, value, pattern in pairs
                    ],
                ),
                hide_index=True,
            )
            by_instrument = pd.DataFrame(audit.get("instrument_profit") or [])
            if not by_instrument.empty:
                st.caption(f"盈亏最大的标的：{audit.get('top_instrument') or '—'}。下面的表显示每个标的在样本外段贡献的盈亏。")
                with st.expander("每个标的的盈亏"):
                    by_instrument = by_instrument.rename(
                        columns={
                            "symbol": "标的",
                            "net_profit": "净盈亏",
                            "price_profit": "价格盈亏",
                            "fees": "手续费",
                            "funding_cost": "资金费",
                        },
                    )
                    st.dataframe(
                        by_instrument[["标的", "净盈亏", "价格盈亏", "手续费", "资金费"]],
                        hide_index=True,
                        column_config={
                            name: st.column_config.NumberColumn(format="%.2f") for name in ("净盈亏", "价格盈亏", "手续费", "资金费")
                        },
                    )
                    st.caption("净盈亏 = 价格盈亏 - 手续费 - 资金费。单位是 USDT。资金费是正数时，它是成本。")
            if not monthly.empty:
                with st.expander("逐月收益"):
                    monthly = monthly.rename(columns={"month": "月份", "return": "策略", "benchmark": "基准"})
                    st.dataframe(monthly, hide_index=True, column_config={
                        "策略": st.column_config.NumberColumn(format="percent"),
                        "基准": st.column_config.NumberColumn(format="percent"),
                    })  # fmt: skip

    st.markdown("**文件**")
    tearsheet = Path(run["directory"]) / "tearsheet.html"
    if tearsheet.is_file():
        st.download_button("下载样本外段的报告（tearsheet.html）", tearsheet.read_bytes(), file_name=f"{name}_tearsheet.html")
    used = run.get("used_strategy") or "strategy.py"
    for title, relative in (("策略源码", used), ("design.md", "design.md"), ("self_assessment.md", "self_assessment.md")):
        text = read_text(run["directory"], relative)
        with st.expander(title):
            # Text from a contestant model shows as plain text, not as formatted content.
            if text is None:
                st.caption("没有这个文件。")
            elif relative.endswith(".py"):
                st.code(text, language="python")
            else:
                st.text(text)


def main() -> None:
    st.set_page_config(page_title="Quant Arena 榜单", layout="wide")
    st.title("Quant Arena 榜单")
    paths = load_paths()
    challenges = challenges_with_results(paths)
    if not challenges:
        st.info(f"结果目录里还没有运行：{paths.results_root}")
        return

    challenge = st.sidebar.selectbox("考题", challenges)
    view = st.sidebar.radio("视图", ["榜单", "对比", "详情"])
    runs = load_runs(paths, challenge)
    table = runs_table(runs)
    st.sidebar.caption(f"{len(table)} 次运行，其中 {int(table['baseline'].sum())} 条是基准。")
    st.sidebar.caption("这个页面只读结果目录。它不能创建考题，也不能启动运行。")

    if view == "榜单":
        board_view(table, runs, paths, challenges)
    elif view == "对比":
        compare_view(table, runs)
    else:
        detail_view(table, runs)


main()
