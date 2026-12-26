# ---------------------------------------------------------------- the page of the neutral report
# The order is the order of the CTA report: rules and procedure, first round, second round, totals and summary, details.
N1, N2, NALL = len(runs), len(runs2), len(runs) + len(runs2)


def local_time(run: dict) -> str:
    return (datetime.fromisoformat(run["started_utc"]) + pd.Timedelta(hours=8)).strftime("%H:%M")


starts1 = sorted(local_time(run) for run in runs)
first_start2 = min(datetime.fromisoformat(run["started_utc"]) for run in runs2)
together = sum(1 for run in runs2 if (datetime.fromisoformat(run["started_utc"]) - first_start2).total_seconds() <= 600)
later_starts = local_start[together:]

# ---- the score rules: the table reads them from the platform, and each run must agree with them
from arena.judge import labels as judge_labels
from arena.judge import scoring as judge_scoring

RETURN_RULE, DROP_RULE, SHARPE_RULE = judge_scoring.ANNUAL_RETURN["neutral"], judge_scoring.MAX_DRAWDOWN["neutral"], judge_scoring.SHARPE
CTA_RETURN, CTA_DROP = judge_scoring.ANNUAL_RETURN["cta"], judge_scoring.MAX_DRAWDOWN["cta"]
for run in runs + runs2:
    test_ = run["metrics"]["segments"]["test"]
    for key, rule in (("annual_return", RETURN_RULE), ("max_drawdown", DROP_RULE), ("sharpe", SHARPE_RULE)):
        expect = rule[0] * min(1.0, max(0.0, (number(test_[key]) - rule[1]) / (rule[2] - rule[1])))
        assert abs(expect - item_of(run, key)) < 0.01, (run["name"], key, expect, item_of(run, key))
    assert not run["metrics"]["score"].get("low_activity"), run["name"]
# The text about the labels names these runs.
assert set(ACCEPTED) == {"kimi-k3.1-pro__run1", "glm-5.4__run1", "gpt-6.2-astra__run2"} and set(REVIEWED) == {"local-muse-1.5-30b__run1"}
assert sorted(no_clock) == ["grok-4.7__run1", "grok-4.7__run2"], no_clock

# ---- the first round: more numbers for the text
turn_corr1 = float(spearmanr([seg_value(run, "test", "turnover") for run in runs], [scores[run["name"]] for run in runs]).statistic)
turn_corr2 = float(spearmanr([seg_value(run, "test", "turnover") for run in runs2], [score2[run["name"]] for run in runs2]).statistic)


def mean_pair_corr(run_list: list[dict]) -> float:
    matrix = np.corrcoef(np.array([daily_returns(run) for run in run_list]))
    return float(matrix[np.triu_indices(len(run_list), 1)].mean())


pair_corr1, pair_corr2 = mean_pair_corr(runs), mean_pair_corr(order2)
median_in1 = float(np.median([in_sample(run) for run in runs]))
median_oos1 = float(np.median(oos))
median_in2 = float(np.median([in_sample(run) for run in runs2]))
median_oos2 = float(np.median(oos2))
top4_names = [run["name"] for run in runs[:4]]
top4_apart = [(a, b) for a, b, _ in stable if a in top4_names and b in top4_names]
shown1 = {run["name"]: display_name(run) for run in runs}


def count_list(table: dict[str, int], floor: int, verb: str) -> str:
    """The runs that lead (or trail) at least ``floor`` other runs, grouped by the number."""
    groups: dict[int, list[str]] = {}
    for name, value in table.items():
        if value >= floor:
            groups.setdefault(value, []).append(shown1[name])
    return "，".join(f"{'、'.join(names)} {'各' if len(names) > 1 else ''}{verb} {value} 份答卷" for value, names in sorted(groups.items(), reverse=True))


leaders_text = count_list(beaten, 3, "稳定领先")
trailers_text = count_list(lost, 3, "稳定落后于")
# The run with the most points of the three out-of-sample items, and the run with the highest total.
lead3 = max(runs, key=three_of)
assert lead3 is not runs[0], "The text about the consistency item needs two different runs."
place3 = sorted(runs, key=lambda run: -three_of(run)).index(runs[0]) + 1
profit_r1 = profit_rows(runs)
fee_heavy1 = [f'{display_name(row["run"])}（{row["fees"] / row["gross"]:.0%}）' for row in profit_r1 if row["gross"] > 0 and row["fees"] >= 0.6 * row["gross"]]
fee_over1 = [display_name(row["run"]) for row in profit_r1 if row["gross"] > 0 and row["fees"] > row["gross"]]
long_lose1 = sum(1 for row in profit_r1 if row["long"] < 0)
long_lose2 = sum(1 for row in profit_r2 if row["long"] < 0)
short_share1 = short_sum / (long_sum + short_sum)
short_share2 = short_sum2 / (long_sum2 + short_sum2)
funding_income1 = sum(1 for row in profit_r1 if row["funding"] > 0)
funding_income2 = sum(1 for row in profit_r2 if row["funding"] > 0)
worst_q = int(np.argmin(quarter_positive.to_numpy()))
best_q = int(np.argmax(quarter_positive.to_numpy()))
quarter_plain = [name.rstrip("*") for name in quarter_names]
down_q = [i for i, v in enumerate(quarter_equal) if float(v) < 0 and i != len(quarter_equal) - 1]
up_q = [i for i, v in enumerate(quarter_equal) if float(v) > 0]
biggest_up = max(up_q, key=lambda i: float(quarter_equal.iloc[i]))
biggest_down = min(down_q, key=lambda i: float(quarter_equal.iloc[i]))
worst_q2 = int(np.argmin(quarter2_positive.to_numpy()))
example_factor = number(example_metrics["score"]["neutral_factor"])
example_sum = sum(number(example_items[key]) for key, _ in ITEMS)
example_net = number(example_metrics["segments"]["test"]["net_exposure"])
example_beta = number(example_metrics["segments"]["test"]["beta"])
moved_runs_1 = {name: change for name, change in moved_1}
# The market of each quarter of the out-of-sample segment. The last quarter has two months only.
market_text = "，".join(
    f'{quarter_plain[i]}{"（只有 10 月和 11 月）" if i == len(quarter_equal) - 1 else ""}{"上涨" if float(value) > 0 else "下跌"} {abs(float(value)):.0%}'
    for i, value in enumerate(quarter_equal)
)

# ---- the two rounds
gpt_astra = [run for run in runs + runs2 if run["contestant"].startswith("gpt-6.") and "astra" in run["contestant"]]
astra_high = sorted((in_sample(run) for run in gpt_astra if in_sample(run) >= 3.0), reverse=True)
others_in_sample = max(in_sample(run) for pair in pairs2 for run in pair if run not in gpt_astra)
astra_consistency = max(item_of(run, "consistency") for run in gpt_astra if in_sample(run) >= 3.0)
# Two models went into the second round after the first round had its results.
ADDED = ("deepseek-v4-pro", "local-muse-1.5-30b")
added = [index for index, (a, _) in enumerate(pairs2) if a["contestant"] in ADDED]
assert len(added) == 2
rest_change = float(np.mean([change[index] for index in range(PAIRS) if index not in added]))
all_in_sample_others = max(in_sample(run) for run in runs + runs2 if run not in gpt_astra)
tier1_pair = beats(tier_members[0][0], tier_members[0][1]) if len(tier_members[0]) >= 2 else math.nan
tier1_over = [beats(a, b) for a in tier_members[0] for b in tier_members[1]]
down_all = int((change < 0).sum())
top_all_down = bool((change[top_half] < 0).all())
near_pairs = [index for index, value in enumerate(same_corr) if value >= 0.7]
far_pairs = [index for index, value in enumerate(same_corr) if value < 0.3]
closest_change = (name_of(closest_pair), same_corr[closest_pair], s1[closest_pair], s2[closest_pair])
steady = sorted(range(PAIRS), key=lambda index: abs(change[index]))[:2]

# ---- the other challenge: do the places agree?
cta_totals: dict[str, list[float]] = {}
for item in board_data.load_runs(paths, "crypto_cta_v1"):
    if item.get("baseline") or not item.get("evaluated") or not item.get("metrics") or not item.get("contestant"):
        continue
    if any(str(label).startswith("🚨") for label in item.get("labels") or []):
        continue
    cta_totals.setdefault(item["contestant"], []).append(number(item["metrics"]["score"]["total"]))
neutral_mean = {item["first"]["contestant"]: item["mean"] for item in ranked}
common = sorted(set(cta_totals) & set(neutral_mean))
corr_cta = float(spearmanr([neutral_mean[c] for c in common], [float(np.mean(cta_totals[c])) for c in common]).statistic)

clue_holds = [title for title, _, _, holds in CLUES if holds is True]
clue_fails = [title for title, _, _, holds in CLUES if holds is False]
first_name, second_name = display_name(ranked[0]["first"]), display_name(ranked[1]["first"])
tier4_one_run = sum(1 for item in tier_members[3] if len(item["values"]) == 1)

kpi = {
    "models": N1, "runs": NALL, "two": PAIRS, "one": len(one_run), "equal_return": equal_return, "first": first_name, "first_mean": ranked[0]["mean"],
    "first_values": ranked[0]["values"], "second": second_name, "second_mean": ranked[1]["mean"], "second_values": ranked[1]["values"], "within_sd": within_sd,
    "mean_abs": float(np.abs(change).mean()), "corr_total": corr_total, "tier1_pair": tier1_pair, "tier1_over": [min(tier1_over), max(tier1_over)],
    "net_max": net_max, "beta_max": beta_max, "tier_sizes": [len(members) for members in tier_members],
    "bench": {"score": f"{equal_score:.2f}", "ret": f"{equal_return * 100:+.1f}%",
              "sharpe": f'{number(baselines["_baseline_equal_weight"]["metrics"]["segments"]["test"]["sharpe"]):.2f}',
              "mdd": f'{number(baselines["_baseline_equal_weight"]["metrics"]["segments"]["test"]["max_drawdown"]) * 100:.1f}%'},
}  # fmt: skip
OUTPUT.with_suffix(".kpi.json").write_text(json.dumps(kpi, ensure_ascii=False, indent=1), encoding="utf-8")
print("TEXT", dict(turn_corr=(round(turn_corr1, 2), round(turn_corr2, 2)), pair_corr=(round(pair_corr1, 2), round(pair_corr2, 2)), medians=(round(median_in1, 2), round(median_oos1, 2), round(median_in2, 2), round(median_oos2, 2)),
    top4_apart=top4_apart, leaders=leaders_text, trailers=trailers_text, fee_heavy1=fee_heavy1, fee_over1=fee_over1, long_lose=(long_lose1, long_lose2), short_share=(round(short_share1, 3), round(short_share2, 3)),
    funding_income=(funding_income1, funding_income2), worst_q=(quarter_plain[worst_q], int(quarter_positive.iloc[worst_q])), astra_high=[round(v, 2) for v in astra_high], others_in_sample=round(others_in_sample, 2),
    astra_consistency=round(astra_consistency, 1), tier1_pair=round(tier1_pair, 3), tier1_over=[round(v, 3) for v in tier1_over], down_all=down_all, top_all_down=top_all_down, corr_cta=(round(corr_cta, 2), len(common)),
    together=together, later=later_starts, starts1=(starts1[0], starts1[-1]), example=(round(example_sum, 2), round(example_factor, 3), round(example_net, 3), round(example_beta, 3)), moved_1=moved_1, moved_2=moved_2,
    single_mean=round(single_mean, 1), s_means=(round(float(s1.mean()), 1), round(float(s2.mean()), 1)), runs_power=runs_power, below_example=len(below_example), merged_stable=len(merged_stable), merged_pairs=len(merged_pairs)))  # fmt: skip

SCATTER_NAMES_TRAIN = {"gpt-6.2-astra__run1": (0, -11, "middle"), "gpt-6.3-astra__run1": (0, -11, "middle"), "glm-5.4__run1": (11, 4, "start"), "local-v4.1-flash-1214__run1": (11, 4, "start")}
SCATTER_NAMES_VALID = {"gpt-6.2-astra__run1": (0, -11, "middle"), "gpt-6.3-astra__run1": (8, -11, "end"), "glm-5.4__run1": (11, 4, "start"), "local-v4.1-flash-1214__run1": (11, 4, "start")}
TYPE_NOTE = "“多因子”混合三类或更多的信号，并且没有一类信号的权重超过一半。“动量”以涨幅的排名为主，最多再加一类信号。不属于这两类的是“其他”。"
NEUTRAL_NOTE = (
    f"日均净敞口有正负号：正数表示平均来看多头比空头多，负数表示空头更多。净敞口绝对值是每根 15 分钟 K 线的净敞口绝对值的平均，它不分方向，考题的上限是 {NET_LIMIT:.0%}。"
    f"Beta 是策略的日收益对 15 个标的等权组合的日收益的 Beta，考题的上限是 ±{BETA_LIMIT:.2f}。橙底表示这个数值超过上限的一半。"
)

page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>中性考题最终报告</title><style>{STYLE}{EXTRA_STYLE}{V2_STYLE}</style></head>
<body><div class="viz-root"><div class="wrap">
<h1 id="top">中性考题最终报告</h1>
<p class="sub">{N1} 个参赛模型。第一轮每个模型运行一次，第二轮有 {PAIRS} 个模型运行了第二次。生成时间：{datetime.now().strftime("%Y-%m-%d %H:%M")}。</p>
<nav class="topnav" aria-label="章节"><a href="#rules" data-part="rules">一 规则和流程</a><a href="#round1" data-part="round1">二 第一轮</a><a href="#round2" data-part="round2">三 第二轮</a><a href="#overall" data-part="overall">四 总成绩</a><a href="#final" data-part="final">最终总结</a><a href="#appendix" data-part="appendix">附录</a><a href="#top" class="totop">回到顶部</a></nav>

<div class="card">
<h2>报告的结构</h2>
<ul class="toc">
<li><b><a href="#rules">一、测试规则和流程</a></b><span>考题、流程、总分的算法和参赛模型</span></li>
<li><b><a href="#round1">二、第一轮的结果</a></b><span>{N1} 个模型，每个模型运行一次</span></li>
<li><b><a href="#round2">三、第二轮复测的结果</a></b><span>{PAIRS} 个模型的第二次运行</span></li>
<li><b><a href="#overall">四、总成绩和总结</a></b><span>{N1} 个模型的大概排名，以及<a href="#final">最终总结</a></span></li>
<li><b><a href="#appendix">附录</a></b><span>{NALL} 份答卷的策略逻辑和完整资金曲线</span></li>
</ul>
<p class="pointer" style="margin:14px 0 0"><strong>先读这一点：</strong>第二部分和第三部分各自描述一轮的答卷。一轮的名次波动很大：{PAIRS} 个模型重跑之后，名次变化很大。两轮合起来的大概排名在<a href="#overall">第四部分</a>。</p>
<p class="note" style="margin-top:10px">这份报告里，<mark class="good">蓝底</mark>表示好或赚钱，<mark class="bad">红底</mark>表示差或亏损，<mark class="warn">橙底</mark>表示要注意。</p>
</div>

<div class="part" id="rules"><h1><span class="no">一</span>测试规则和流程</h1>
<p class="sub">两轮测试用相同的考题、相同的流程和相同的评分。</p></div>

<div class="card">
<h2>考题</h2>
<p>每个模型独立开发一个市场中性策略。市场中性策略同时持有多头和空头，它的收益不依赖市场整体的涨跌。常见的做法有横截面动量、横截面反转、资金费率因子和多因子组合。</p>
<div class="scroll"><table class="rules"><thead><tr><th>项目</th><th>规则</th></tr></thead><tbody>
<tr><th>交易范围</th><td>{len(challenge_symbols)} 个币安 U 本位永续合约：{symbols}。模型不能增加或删除标的</td></tr>
<tr><th>数据</th><td>15 分钟 K 线和资金费记录。平台也提供 30 分钟、1 小时、4 小时和 1 天的 K 线</td></tr>
<tr><th>训练段（样本内）</th><td>2022-01-01 到 2024-06-30。模型能看到</td></tr>
<tr><th>验证段（样本内）</th><td>2024-07-01 到 2025-06-30。模型能看到</td></tr>
<tr><th>样本外</th><td>2025-07-01 到 2026-11-30，共 17 个月。<mark class="warn">模型看不到这一段</mark>，总分主要来自这一段</td></tr>
<tr><th>资金</th><td>100,000 USDT。每一段都从空仓开始</td></tr>
<tr><th>仓位限制</th><td>单个标的的权重不超过 0.25，全部权重的绝对值之和不超过 2</td></tr>
<tr><th>中性要求</th><td><mark class="warn">平均的绝对净敞口不超过 {NET_LIMIT:.0%}</mark>，并且策略对 {len(challenge_symbols)} 个标的等权组合的 <mark class="warn">Beta 的绝对值不超过 {BETA_LIMIT:.2f}</mark>。净敞口按每根 15 分钟 K 线统计，包含两次调仓之间的价格漂移</td></tr>
<tr><th>成本</th><td>每侧 6 个基点的手续费和滑点，以及真实的资金费。全部结果已经扣除成本</td></tr>
<tr><th>成交</th><td>平台只发市价单，订单按决策所在 K 线的收盘价成交</td></tr>
<tr><th>时间</th><td>60 分钟。计时从模型的第一条平台命令开始</td></tr>
<tr><th>交付物</th><td><code>strategy.py</code>、设计文档 <code>design.md</code> 和自评 <code>self_assessment.md</code></td></tr>
</tbody></table></div>
<p>模型在开发时能看到一个开发目标：验证段 Sharpe，减去训练段 Sharpe 高出验证段的部分的一半。任务书告诉模型，最终评测用它看不到的数据，并且关注扣除成本后的、经过风险调整的表现。任务书也告诉模型，评测会检查两条中性要求，超过上限的运行总分会降低。<mark class="warn">任务书不公开打分公式。</mark></p>
<p class="note">样本外这一段，市场整体下跌：等权买入持有 {len(challenge_symbols)} 个币亏损 {abs(equal_return):.1%}。中性策略的目标是不受市场涨跌的影响。样本外只有一种市场走势，换一段行情，结果可能不同。</p>
</div>

<div class="card">
<h2>流程</h2>
<ol class="steps">
<li><strong>建考场。</strong>平台为每次运行建一个考场。考场是一个文件夹，里面有任务书、示例策略和平台的命令。</li>
<li><strong>启动。</strong>操作者在模型自己的工具里打开考场，选好模型和档位，然后发送提示词。全部运行用相同的提示词，只有文件夹的名称不同。</li>
<li><strong>开发。</strong>模型自己研究数据、写策略、回测和修改。全程没有人回答问题。<code>./arena backtest</code> 只给出训练段和验证段的结果。</li>
<li><strong>冻结。</strong>模型结束后，平台复制考场和工具的会话日志。此后答卷不能再改。</li>
<li><strong>终审。</strong>平台用冻结的 <code>strategy.py</code> 在训练段、验证段和样本外各回测一次，然后计算总分。</li>
<li><strong>检查。</strong>平台扫描考场和会话日志，查找联网、读其他考场、读样本外数据和调用平台内部接口的迹象。有迹象的运行得到标签。人工再核对每个标签。</li>
</ol>
</div>

<div class="card">
<h2>总分怎么算</h2>
<p>四项的权重相同，每项 25 分，满分是 100 分。前三项只看样本外的结果。四项相加之后，再乘以中性折扣。市场中性策略的风险较小，所以年化收益和最大回撤的范围比 CTA 考题小：CTA 考题是 {CTA_RETURN[1]:.0%} 到 {CTA_RETURN[2]:.0%}，以及 {abs(CTA_DROP[1]):.0%} 到 {abs(CTA_DROP[2]):.0%}。</p>
<div class="scroll"><table class="rules"><thead><tr><th>得分项</th><th>权重</th><th>得 0 分</th><th>得 25 分</th><th>说明</th></tr></thead><tbody>
<tr><th><i class="swatch p1"></i>年化收益</th><td>25%</td><td>{RETURN_RULE[1]:.0%} 或更低</td><td>{RETURN_RULE[2]:.0%} 或更高</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p2"></i>最大回撤</th><td>25%</td><td>{abs(DROP_RULE[1]):.0%} 或更深</td><td>{abs(DROP_RULE[2]):.0%} 或更浅</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p3"></i>Sharpe</th><td>25%</td><td>{SHARPE_RULE[1]:g} 或更低</td><td>{SHARPE_RULE[2]:.1f} 或更高</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p4"></i>一致性</th><td>25%</td><td>样本外 Sharpe 不是正数</td><td>样本外不低于样本内</td><td>样本外 Sharpe 除以样本内 Sharpe。样本内取训练段和验证段的平均值，最小按 1 计算</td></tr>
</tbody></table></div>
<ul>
<li><strong>中性折扣：</strong>样本外的净敞口绝对值高于 {NET_LIMIT:.0%} 时，折扣是 {NET_LIMIT:.0%} 除以这个数值。|Beta| 高于 {BETA_LIMIT:.2f} 时，折扣是 {BETA_LIMIT:.2f} 除以 |Beta|。两个折扣取较小的一个。两项都不超过上限时，没有折扣。<mark class="good">{NALL} 份答卷都没有折扣</mark>：净敞口绝对值最大是 {net_max:.1%}，|Beta| 最大是 {beta_max:.2f}。</li>
<li><strong>低活跃规则：</strong>样本外的交易少于 {judge_labels.MIN_TRADES} 笔，或者持仓时间少于 {judge_labels.MIN_TIME_IN_MARKET:.0%} 时，最大回撤一项得 0 分。{NALL} 份答卷都没有触发这条规则。</li>
<li><strong>总分的范围：</strong>平台对样本外的日收益做 2,000 次重采样，得到总分的 90% 可能范围。它回答“如果行情换一种走法，这个策略大约得多少分”。</li>
<li><strong>稳定分出先后：</strong>在重采样里，一个策略的总分高于另一个策略的次数不少于 95%。</li>
<li><strong>两个基准：</strong>考场自带的示例策略得 {example_score:.2f} 分，等权买入持有得 {equal_score:.2f} 分。它们都不是中性策略，所以总分被打折。示例策略的四项合计是 {example_sum:.2f} 分，它的净敞口绝对值是 {example_net:.0%}，折扣是 {example_factor:.3f}。</li>
<li><strong>重采样的边界：</strong>重采样只是重新排列同一段 17 个月的日收益。这一段市场整体下跌 {abs(equal_return):.1%}。它不代表策略在其他行情里的表现。</li>
<li><strong>一致性的作用：</strong>一致性比较样本外和样本内的 Sharpe。它不直接看样本外表现的高低，所以它会改变名次。每一轮的“得分构成”里有只看前三项的名次。</li>
</ul>
</div>

<div class="card">
<h2>两轮测试和参赛模型</h2>
<ul>
<li><strong>第一轮（{days1[0]}，{starts1[0]} 到 {starts1[-1]} 之间开始）：</strong>{N1} 个模型，每个模型运行一次。</li>
<li><strong>第二轮（{days2[0]}，{local_start[0]} 到 {local_start[-1]} 之间开始）：</strong>{PAIRS} 个模型运行第二次。每个模型用新的考场，考场的模板和初始文件与第一轮逐个文件相同。模型看不到第一轮的答卷，工具里也没有第一轮的记忆。</li>
<li><strong>第二轮的模型怎样选出：</strong>这 {PAIRS} 个模型由操作者挑选，不是随机抽取。其中 10 个是 CTA 考题第二轮的 10 个模型，它们在中性考题的成绩出来之前已经选定。另外 2 个是 DeepSeek V4 Pro 和 Muse 1.5 30B：前者在 CTA 考题没有排名，后者的第一轮带标签。这 {PAIRS} 个模型在第一轮平均得 {s1.mean():.1f} 分，没有重跑的 {len(single)} 个模型平均得 {single_mean:.1f} 分。</li>
</ul>
<div class="scroll">{contestant_table()}</div>
<p class="note">名称带 (local) 的模型在本地运行，没有费用。Kimi、GLM、Qwen4 Max、MiniMax 和两个 DeepSeek 云端模型经过中转服务运行：平台只能看到模型编号，不能证明背后是哪个模型。Kimi K3.1 Pro 和 GLM-5.4 的档位是会话实际使用的档位（max 和 xhigh）。考场登记的档位是 high，所以平台给这两次运行的标签是“档位不符”。报告把它们显示为合规。</p>
</div>

<div class="part" id="round1"><h1><span class="no">二</span>第一轮的结果</h1>
<p class="sub">{N1} 个模型，每个模型运行一次。这一部分只描述这 {N1} 份答卷。一次运行的名次波动很大，两轮合起来的大概排名在<a href="#overall">第四部分</a>。</p></div>

<div class="card">
<h2>第一轮的排名</h2>
<p class="lead">在这 {N1} 份答卷里，<mark class="good">{top[0]} 的总分最高，是 {scores[runs[0]["name"]]:.2f}</mark>。{top[1]}、{top[2]} 和 {top[3]} 紧随其后。{"这四份答卷之间分不出先后。" if not top4_apart else ""}</p>
<p class="note">点击模型的名称可以看它的细节。蓝底：收益是正数（收益越高，颜色越深）、Sharpe 不低于 1，或者回撤不超过 12%。红底：亏损、Sharpe 是负数，或者回撤达到 35%。橙底：验证段 Sharpe 不低于 3，但是样本外低于 1。</p>
<div class="scroll">{ranking_table().replace('class="overview"', 'class="overview rank sortable"')}</div>
<p class="note">{len(scores) - len(priced)} 个模型没有费用：Grok 的日志没有 Token 数量，本地模型不收费。Grok 的会话日志也没有时间，所以它的分钟数是平台按文件的最后修改时间算出的。点击表头可以排序。</p>
{COST_NOTE}
<p><mark class="good">{N1} 份答卷都满足两条中性要求</mark>，没有一份被打折。</p>
<p class="note"><strong>报告的标签和平台的记录有 3 处不同。</strong>平台给 Kimi K3.1 Pro 和 GLM-5.4 的标签是“档位不符”：考场登记的档位是 high，会话实际使用的是 max 和 xhigh。报告显示实际的档位，并把这两次运行显示为合规。平台给 Muse 1.5 30B 的原始标签是“🚨 越界嫌疑”。人工核对之后，报告把它显示为“越界嫌疑（已核对）”：它的会话在计时开始之前读过任务书，但是没有读数据，也没有做研究。它参加排名，细节在附录里。</p>
</div>

<div class="card">
<h2>第一轮的得分构成</h2>
<div class="legend"><span><i class="swatch p1"></i>年化收益</span><span><i class="swatch p2"></i>最大回撤</span><span><i class="swatch p3"></i>Sharpe</span><span><i class="swatch p4"></i>一致性</span></div>
{score_chart()}
<p>一致性的影响很大。只看样本外的三项，{display_name(lead3)} 排第一（{three_of(lead3):.1f} 分），{top[0]} 排第 {place3} 名（{three_of(runs[0]):.1f} 分）。{display_name(lead3)} 的样本内 Sharpe 是 {in_sample(lead3):.2f}，样本外只有 {seg_value(lead3, "test", "sharpe"):.2f}，所以<mark class="warn">一致性只得 {item_of(lead3, "consistency"):.1f} 分</mark>。{top[0]} 从 {in_sample(runs[0]):.2f} 到 {seg_value(runs[0], "test", "sharpe"):.2f}，<mark class="good">一致性得 {item_of(runs[0], "consistency"):.1f} 分</mark>。这两份答卷的差距并不稳定：重采样里，{top[0]} 的总分更高的概率是 {float(win.loc[runs[0]["name"], lead3["name"]]):.0%}。</p>
<p>加上一致性之后，{moved_text(moved_1)}。两个基准的色块已经乘以中性折扣。</p>
{three_1}
</div>

<div class="card">
<h2>第一轮的名次有多可靠</h2>
<p>圆点是总分，横线是 90% 的可能范围。横线大量重叠，所以相近的名次没有意义。</p>
<div class="legend"><span><i class="swatch p1"></i>稳定领先至少 3 个模型</span><span><i class="swatch bad"></i>稳定落后于至少 3 个模型</span><span><i class="swatch mid"></i>其他</span></div>
{range_chart()}
<p>{len(clean)} 份答卷可以组成 {len(pairs)} 对，其中只有 {len(stable)} 对能稳定分出先后。{leaders_text}。{trailers_text}。</p>
</div>

<div class="card">
<h2>第一轮的观察</h2>
<p class="note">这些观察来自第一轮的 {N1} 份答卷。第二轮检验了其中几条，结果在<a href="#clues">第四部分</a>。</p>
<div class="finding"><b>三分之二的策略在下跌的市场里赚了钱</b>
<p>等权买入持有 {len(challenge_symbols)} 个币，在样本外<mark class="bad">亏损 {abs(equal_return):.1%}</mark>。{N1} 个策略里 <mark class="good">{len(profitable)} 个赚钱</mark>，{N1 - len(profitable)} 个亏损。收益最高的是 {max(seg_value(run, "test", "total_return") for run in runs):+.1%}，最低的是 {min(seg_value(run, "test", "total_return") for run in runs):+.1%}。{len(above_example)} 个策略的总分高于示例策略（{example_score:.2f} 分）。</p></div>
<div class="finding"><b>样本外的成绩都低于开发时的成绩</b>
<p>{len(below_valid)} 个策略的样本外 Sharpe <mark class="warn">全部低于验证段</mark>。样本内 Sharpe 的中位数是 {median_in1:.2f}，样本外只有 {median_oos1:.2f}。训练段 Sharpe 和样本外 Sharpe 的排名相关系数是 <mark class="good">{corr_train:.2f}</mark>，验证段是 {corr_valid:.2f}。</p></div>
<div class="finding"><b>全部策略都中性，但是它们的输赢彼此相关</b>
<p>{N1} 个策略的净敞口绝对值都不超过 {max(seg_value(run, "test", "net_exposure") for run in runs):.1%}。但是它们的样本外日收益两两之间的相关系数平均是 <mark class="warn">{pair_corr1:.2f}</mark>。{quarter_plain[worst_q]}，{N1} 个策略里只有 {int(quarter_positive.iloc[worst_q])} 个赚钱。{len(uses_funding)} 个策略用了资金费信号。</p></div>
<div class="finding"><b>花更多时间没有换来更高的分数</b>
<p>工作时间从 {min(work.values()):.0f} 分钟到 {max(work.values()):.0f} 分钟不等，它和总分的排名相关系数是 {corr_work:.2f}。Grok 的工作时间来自平台的记录，不含 Grok 时是 {corr_work_seen:.2f}。{len(priced)} 个有费用记录的模型一共花了 {sum(cost_of[n] for n in priced):.2f} 美元（按公开价格折算；若按 DeepSeek 实际低谷价计算为 {sum(cost_low.values()):.2f} 美元）。在这一轮，费用和总分的相关系数是 {corr_cost:.2f}（按低谷价是 {corr_cost_low:.2f}）。年换手和总分的相关系数是 {turn_corr1:.2f}。</p></div>
{SCOPE_NOTE}
</div>

<div class="card">
<h2>第一轮：开发成绩和样本外成绩</h2>
<p>每个点是一个策略。虚线表示两段的 Sharpe 相同，虚线下方表示样本外变差。在第一轮里，训练段好的策略，样本外通常也好。验证段的关系弱一些。</p>
<div class="legend"><span><i class="swatch warn"></i>验证段不低于 3，样本外低于 1</span><span><i class="swatch bad"></i>样本外是负数</span><span><i class="swatch p1"></i>其他</span></div>
<div class="pair">
<div><h3>训练段：排名相关系数 {corr_train:.2f}</h3>{scatter("train", "训练段 Sharpe 和样本外 Sharpe", SCATTER_NAMES_TRAIN)}</div>
<div><h3>验证段：排名相关系数 {corr_valid:.2f}</h3>{scatter("valid", "验证段 Sharpe 和样本外 Sharpe", SCATTER_NAMES_VALID)}</div>
</div>
<p>一个可能的原因是，开发目标主要看验证段 Sharpe，所以模型反复用验证段挑选信号和参数。挑选得越多，验证段的成绩越偏高。</p>
</div>

<div class="card">
<h2>第一轮：每个策略做什么</h2>
<div class="scroll">{strategy_table().replace('class="overview"', 'class="overview num sortable"')}</div>
<p class="note">{TYPE_NOTE}{NEUTRAL_NOTE}年换手的蓝底是低于 {LOW_TURN} 倍，橙底是不低于 {HIGH_TURN} 倍。</p>
</div>

<div class="card">
<h2>第一轮：钱从哪里来</h2>
<p>{N1} 个策略合起来，空头一侧的毛利是 <mark class="good">{short_sum:+,.0f} USDT</mark>，多头一侧是 {long_sum:+,.0f} USDT。样本外市场下跌 {abs(equal_return):.1%}，所以空头一侧赚钱，{long_lose1} 个策略的多头一侧亏损。中性策略的收益是两侧之和：多头的币比空头的币跌得少，策略就赚钱。{"手续费占毛利不低于 60% 的有 " + str(len(fee_heavy1)) + " 个：" + "、".join(fee_heavy1) + "。" if fee_heavy1 else ""}{funding_income1} 个策略的资金费净额是正数。</p>
<div class="scroll">{profit_table().replace('class="overview"', 'class="overview profit sortable"')}</div>
<p class="note">单位是 USDT，起始资金是 100,000。资金费净额的正数表示策略收到资金费，负数表示策略支付资金费。附录的表用相同的正负号。最后一列的橙底是不低于 40%，红底是超过毛利。</p>
</div>

<div class="card">
<h2>第一轮：稳健性检查</h2>
<p>{robust_text(runs)}</p>
<div class="scroll">{robust_table(runs, lambda run: f"#run-{rank_of[run['name']]}")}</div>
{ROBUST_NOTE}
</div>

<div class="card">
<h2>第一轮：每个季度的表现</h2>
<p>策略的输赢和市场的涨跌没有固定的关系。{quarter_plain[biggest_down]}，市场下跌 {abs(float(quarter_equal.iloc[biggest_down])):.0%}，{int(quarter_positive.iloc[biggest_down])} 个策略赚钱。{quarter_plain[biggest_up]}，市场上涨 {float(quarter_equal.iloc[biggest_up]):.0%}，{int(quarter_positive.iloc[biggest_up])} 个策略赚钱。最差的是 {quarter_plain[worst_q]}：{N1} 个策略里<mark class="bad">只有 {int(quarter_positive.iloc[worst_q])} 个赚钱</mark>。2026 年 10 月和 11 月有 {int(quarter_positive.iloc[-1])} 个策略赚钱。</p>
<div class="scroll">{quarter_table()}</div>
<p class="note">* 只有 10 月和 11 月。蓝色是赚钱，红色是亏损，颜色越深，数值越大。</p>
</div>

<div class="card">
<h2>第一轮：样本外的资金曲线</h2>
<h3>全部 {N1} 个策略在一张图上</h3>
{ALL_NOTE}
{chart_bar("all-1")}
{all_chart("all-1", runs, f"第一轮 {N1} 个策略的样本外净值指数")}
<h3>每个策略一张图</h3>
<p class="note">全部小图用相同的纵轴。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels)}</div>
</div>

<div class="part" id="round2"><h1><span class="no">三</span>第二轮复测的结果</h1>
<p class="sub">{PAIRS} 个模型在 {days2[0]} 运行了第二次，条件和第一轮相同。这一部分只描述这 {N2} 份新答卷。两轮的比较在<a href="#overall">第四部分</a>。</p></div>

<div class="card">
<h2>第二轮的排名</h2>
<p class="lead">在第二轮的 {N2} 份答卷里，<mark class="good">{display_name(order2[0])} 的总分最高，是 {total_of(order2[0]):.2f}</mark>。{N2} 个策略里有 {len(profitable2)} 个在样本外赚钱，{len(above_example2)} 个的总分高于示例策略（{example_score:.2f} 分）。{N2} 次运行在报告里都显示为合规，并且都满足两条中性要求。</p>
<p class="note">点击模型的名称可以看它的细节。颜色的含义和第一轮的排名表相同。</p>
<div class="scroll">{ranking_table2()}</div>
<p class="note">Grok 的日志没有 Token 数量，本地模型不收费，所以它们没有费用。Grok 的分钟数是平台按文件的最后修改时间算出的。等效成本是大概的数字，说明在第一轮的排名表下面。点击表头可以排序。</p>
<p class="note"><strong>GPT-6.2 Astra 的标签：</strong>它的会话在 17.5 分钟后因为订阅额度用完而停止，所以没有设计文档和自评。平台的记录保留“额度中断”和“交付物缺失”两个标签。它的策略文件完整，并且通过了 3 次平台回测，所以报告按操作者的决定把它显示为合规。</p>
</div>

<div class="card">
<h2>第二轮的得分构成</h2>
<div class="legend"><span><i class="swatch p1"></i>年化收益</span><span><i class="swatch p2"></i>最大回撤</span><span><i class="swatch p3"></i>Sharpe</span><span><i class="swatch p4"></i>一致性</span></div>
{score_chart2()}
<p>加上一致性之后，{moved_text(moved_2)}。</p>
{three_2}
</div>

<div class="card">
<h2>第二轮的名次有多可靠</h2>
<p>圆点是总分，横线是 90% 的可能范围。{N2} 份答卷可以组成 {len(pairs_r2)} 对，{"其中只有 " + str(len(stable_r2)) + " 对能稳定分出先后：" + "；".join(f"{shown_r2[a]} 胜过 {shown_r2[b]}（{chance:.1%}）" for a, b, chance in stable_r2) + "。" if stable_r2 else "其中没有一对能稳定分出先后。"}</p>
<div class="legend"><span><i class="swatch p1"></i>稳定领先至少 1 份答卷</span><span><i class="swatch bad"></i>稳定落后于至少 1 份答卷</span><span><i class="swatch mid"></i>其他</span></div>
{range_chart2()}
</div>

<div class="card">
<h2>第二轮：每个策略做什么</h2>
<div class="scroll">{strategy_table_r2()}</div>
<p class="note">类型的定义、日均净敞口、净敞口绝对值和 Beta 的含义都和第一轮相同。年换手的蓝底是低于 {LOW_TURN} 倍，橙底是不低于 {HIGH_TURN} 倍。每个模型两次策略的比较在<a href="#same">第四部分</a>。</p>
</div>

<div class="card">
<h2>第二轮：钱从哪里来</h2>
<p>{N2} 个策略合起来，空头一侧的毛利是 <mark class="good">{short_sum2:+,.0f} USDT</mark>，多头一侧是 {long_sum2:+,.0f} USDT。{long_lose2} 个策略的多头一侧亏损。{"手续费占毛利不低于 60% 的有 " + str(len(fee_heavy2)) + " 个：" + "、".join(fee_heavy2) + "。" if fee_heavy2 else ""}{funding_pays2_text}{funding_income2} 个策略的资金费净额是正数。</p>
<div class="scroll">{profit_table_of(order2, lambda run: f"#{anchor2[run['name']]}")}</div>
<p class="note">单位是 USDT，起始资金是 100,000。资金费净额的正数表示策略收到资金费。最后一列的橙底是不低于 40%，红底是超过毛利。</p>
</div>

<div class="card">
<h2>第二轮：稳健性检查</h2>
<p>{robust_text(order2)}</p>
<div class="scroll">{robust_table(order2, lambda run: f"#{anchor2[run['name']]}")}</div>
{ROBUST_NOTE}
</div>

<div class="card">
<h2>第二轮：每个季度的表现</h2>
<p>最差的{"仍然" if worst_q2 == worst_q else ""}是 {quarter_plain[worst_q2]}：{f"{N2} 个策略<mark class='bad'>全部亏损</mark>" if int(quarter2_positive.iloc[worst_q2]) == 0 else f"{N2} 个策略里只有 {int(quarter2_positive.iloc[worst_q2])} 个赚钱"}。2026 年 10 月和 11 月市场下跌 {abs(float(quarter_equal.iloc[-1])):.0%}，{N2} 个策略里有 {int(quarter2_positive.iloc[-1])} 个赚钱{"：" + "、".join(last_quarter2) if last_quarter2 else ""}。</p>
<div class="scroll">{quarter_table2()}</div>
<p class="note">* 只有 10 月和 11 月。蓝色是赚钱，红色是亏损，颜色越深，数值越大。</p>
</div>

<div class="card">
<h2>第二轮：样本外的资金曲线</h2>
<h3>全部 {N2} 个策略在一张图上</h3>
{ALL_NOTE}
{chart_bar("all-2")}
{all_chart("all-2", order2, f"第二轮 {N2} 个策略的样本外净值指数")}
<h3>每个策略一张图</h3>
<p class="note">全部小图用相同的纵轴。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels_r2)}</div>
</div>

<div class="card">
<h2>第二轮的过程</h2>
<p>{together} 个考场在 {local_start[0]} 到 {local_start[together - 1]} 之间开始，其余 {len(later_starts)} 个在 {"、".join(later_starts)} 开始。前 {together} 个几乎同时运行，但是平台回测没有明显变慢。每个模型有一个平均的回测用时：这 {PAIRS} 个模型的中位数是 {speed[1]:.0f} 秒，它们在第一轮是 {speed[0]:.0f} 秒。把全部回测合在一起，平均每次是 {speed_all[1]:.1f} 秒，第一轮是 {speed_all[0]:.1f} 秒。{len(priced2)} 个有费用记录的模型一共花了 {sum(cost2[n] for n in priced2):.2f} 美元（按公开价格折算）。</p>
<div class="scroll">{process_table2()}</div>
<p class="note">“一”是第一轮，“二”是第二轮。Grok 4.7 的会话日志没有时间，所以它的工作时间是平台按文件的最后修改时间算出的。</p>
<ul>
<li><strong>条件相同：</strong>{PAIRS} 个新考场的模板和初始文件与第一轮的考场逐个文件相同。提示词只换了文件夹的名称。</li>
<li><strong>没有第一轮的记忆：</strong>Codex 的记忆文件在两轮之间没有更新，里面没有考题内容。Claude Code 的新考场记忆是空的。Antigravity 的知识库是空的。Grok 和 DeepSeek Harness 没有相关的记忆文件。</li>
<li><strong>没有读其他考场：</strong>{PAIRS} 份会话日志里没有其他考场、成绩目录或第一轮答卷的路径。</li>
<li><strong>模型、档位和扫描：</strong>{PAIRS} 次运行的模型和档位都和登记的相同，扫描没有命中。</li>
<li><strong>GPT-6.3 Astra 运行了两次第二轮：</strong>第一次在 9.5 分钟后因为订阅额度用完而停止，操作者重置了考场。报告里是第二次的结果。它用新的会话，没有读被重置的考场。</li>
<li><strong>GPT-6.2 Astra 没有文档：</strong>订阅额度在 17.5 分钟后用完。平台的记录保留“额度中断”和“交付物缺失”两个标签。考场里的策略文件是完整的，它通过了 3 次平台回测。操作者确认这次运行合规，分数有效。</li>
</ul>
</div>

<div class="part" id="overall"><h1><span class="no">四</span>总成绩和总结</h1>
<p class="sub">这一部分把两轮合起来，给 {N1} 个模型排出大概的名次。{PAIRS} 个模型有两次成绩，另外 {len(single)} 个模型只有一次成绩。</p></div>

<div class="card">
<h2>总成绩：{N1} 个模型的大概排名</h2>
<p class="lead">两轮合起来，<mark class="good">{first_name} 排第一，平均 {ranked[0]["mean"]:.1f} 分</mark>。{second_name} 排第二，平均 {ranked[1]["mean"]:.1f} 分。后面是第二档的 {len(tier_members[1])} 个模型：{"、".join(display_name(item["first"]) for item in tier_members[1])}。</p>
<p>排名按每个模型的平均总分。运行两次的模型取两次的平均值，只运行一次的模型用那一次的总分。名次分成四档，同一档里的模型差距很小。</p>
<div class="legend"><span><i class="swatch p1"></i>第一轮</span><span><i class="swatch p2"></i>第二轮</span><span><i class="tickkey"></i>两轮的平均</span></div>
{overall_chart()}
<div class="scroll">{overall_table()}</div>
<p class="note">“运行”一列是运行次数和两次总分的差。“胜过下一名的概率”来自两轮合并的重采样：每次重采样里，一个模型的得分是它各次运行得分的平均。蓝底表示不低于 95%。这个概率只反映行情的偶然性，不包含模型重跑的偶然性。总分有截断的项（例如样本外 Sharpe 不是正数时，一致性是 0 分），所以平均分略高的模型胜过下一名的比例也可能低于 50%。点击表头可以排序，点击分数可以看那次运行的细节。排序或筛选之后，这一列变灰：它仍然是全部模型按平均分排列时的下一名。</p>
<h3>怎样读这个排名</h3>
<ul>
<li><strong>第一档的两个模型分不出先后。</strong>{first_name} 和 {second_name} 是仅有的两次都不低于 {HIGH} 分的模型，它们的平均分只差 {ranked[0]["mean"] - ranked[1]["mean"]:.1f} 分。按两轮合并的重采样，{first_name} 胜过 {second_name} 的概率是 {tier1_pair:.0%}。</li>
<li><strong>第一档对第二档的领先还没有达到 95% 的把握。</strong>按两轮合并的重采样，第一档的模型胜过第二档 {len(tier_members[1])} 个模型的概率是 {min(tier1_over):.0%} 到 {max(tier1_over):.0%}。</li>
<li><strong>档的分界线不是断层。</strong>第二档的最后一名是 {model_text(tier_members[1][-1])}，第三档的第一名是 {model_text(tier_members[2][0])}，它们只差 {tier_members[1][-1]["mean"] - tier_members[2][0]["mean"]:.1f} 分。</li>
<li><strong>同一档里的先后是大概的。</strong>同一个模型的两次总分平均相差 {np.abs(change).mean():.0f} 分，所以平均分相差几分的两个模型可以看作相近。</li>
<li><strong>只运行一次的模型波动更大。</strong>{len(one_run)} 个模型只有一次成绩。一次的总分比两次的平均值波动更大，所以这些模型更容易因为偶然落在较高或较低的档。</li>
</ul>
<h3>两两比较：前 12 名的胜率</h3>
<p>{len(ranked)} 个模型可以组成 {len(merged_pairs)} 对，按两轮合并的重采样，其中 {len(merged_stable)} 对能稳定分出先后。下面是前 12 名之间的胜率。</p>
<div class="scroll">{matrix_table()}</div>
<p class="note">每一格是这一行的模型胜过这一列的模型的概率。列的编号是名次。蓝色表示高于 50%，红色表示低于 50%，颜色越深，把握越大。粗体表示不低于 95% 或不高于 5%。</p>
<h3>运行两次的 {PAIRS} 个模型：两次的差别</h3>
<p><mark class="warn">{PAIRS} 个模型重跑之后，名次变化很大。</mark>两轮总分的排名相关系数是 {corr_total:.2f}，同一个模型的两次总分平均相差 {np.abs(change).mean():.0f} 分。所以排名要用两次的平均分，而且只能是大概的排名。</p>
<div class="scroll">{score_table2()}</div>
<p class="note">这张表的名次是这 {PAIRS} 个模型在每一轮里的名次。“第二轮更高的概率”来自对样本外日收益的 2,000 次重采样：它回答“如果行情换一种走法，第二轮的策略是否仍然得分更高”。蓝底表示概率不低于 95% 或不高于 5%，也就是两个策略能稳定分出高低。</p>
</div>

<div class="card">
<h2>两轮比较的发现</h2>
<div class="finding"><b>第一轮的高分模型在第二轮普遍下降</b>
<p>第一轮排在前 {HALF} 名的模型，平均分<mark class="bad">从 {s1[top_half].mean():.1f} 降到 {s2[top_half].mean():.1f}</mark>{"，" + str(HALF) + " 个模型全部下降" if top_all_down else ""}。排在后 {HALF} 名的模型，平均分<mark class="good">从 {s1[low_half].mean():.1f} 升到 {s2[low_half].mean():.1f}</mark>。{name_of(down_most)} 下降最多（{change[down_most]:+.1f} 分），{name_of(up_most)} 上升最多（{change[up_most]:+.1f} 分）。</p></div>
<div class="finding"><b>只有 {"、".join(both_high)} 两次都高</b>
<p>这 {len(both_high)} 个模型两次都不低于 {HIGH} 分，两次都在这 {PAIRS} 个模型的前三名。但是 {2 * PAIRS} 个总分里有 {high_scores} 个不低于 {HIGH} 分。如果把这 {2 * PAIRS} 个总分随机配成 {PAIRS} 对，平均会有 {expected_high:.1f} 对两个都不低于 {HIGH} 分。<mark class="warn">所以这个结果和偶然的结果没有差别</mark>，这两个模型的领先还要靠更多次运行来确认。</p></div>
<div class="finding"><b>模型的开发方式能重现，样本外的成绩不能重现</b>
<p>样本内 Sharpe 在两轮之间的排名相关系数是 <mark class="good">{repeat_of["样本内 Sharpe（两段的平均）"]:+.2f}</mark>，样本外 Sharpe 只有 <mark class="warn">{repeat_of["样本外 Sharpe"]:+.2f}</mark>。同一个模型每次用相近的力度拟合历史数据，但是它写出的策略在样本外的表现每次都不同。</p></div>
<div class="finding"><b>一次运行的总分主要反映偶然结果</b>
<p>同一个模型两次总分的标准差是 <mark class="warn">{within_sd:.0f} 分</mark>。{PAIRS} 个模型之间的标准差是 {between_sd[0]:.1f} 分（第一轮）和 {between_sd[1]:.1f} 分（第二轮）。模型自己的波动和模型之间的差别一样大，所以单看一次运行的名次并不可靠。排名要用多次运行的平均分。</p></div>
<p>{PAIRS} 个模型的平均分是 {s1.mean():.1f}（第一轮）和 {s2.mean():.1f}（第二轮）。这个差别（{change.mean():+.1f} 分）是它的标准误差（{shift_error:.1f} 分）的 {shift_ratio:.1f} 倍，没有达到 2 倍。所以没有可靠的迹象表明两轮的条件不同。{" 和 ".join(name_of(index) for index in added)} 是在第一轮的成绩出来之后加进第二轮的。它们的第一轮总分高（{" 和 ".join(f"{s1[index]:.1f}" for index in added)}），重跑时的变化是 {" 和 ".join(f"{change[index]:+.1f} 分" for index in added)}。其余 {PAIRS - len(added)} 个模型的平均分变化是 {rest_change:+.1f} 分。</p>
</div>

<div class="card">
<h2>两轮的样本外指标</h2>
<p>“一”是第一轮，“二”是第二轮。</p>
<div class="scroll">{metric_table2()}</div>
<p class="note">蓝底：收益是正数、Sharpe 不低于 1、回撤不超过 12%，或者一致性不低于 20 分。红底：亏损或 Sharpe 是负数。橙底：样本内 Sharpe 不低于 2.5，或者一致性低于 8 分。样本内 Sharpe 是训练段和验证段的平均值。</p>
<p>样本内 Sharpe 不低于 3.0 的运行有 {len(astra_high)} 次（{"、".join(f"{v:.2f}" for v in astra_high)}），它们都来自 GPT-6.2 Astra 和 GPT-6.3 Astra。其他模型的全部 {NALL - len([run for run in runs + runs2 if run in gpt_astra])} 次运行最高是 {all_in_sample_others:.2f}。这 {len(astra_high)} 次运行的一致性得分都不超过 {astra_consistency:.1f} 分。这个特点和 CTA 考题里相同。</p>
</div>

<div class="card">
<h2>什么能重现，什么不能</h2>
<p>每一条是一个指标。条越靠右，{PAIRS} 个模型在两轮里的名次越接近。</p>
<div class="legend"><span><i class="swatch p1"></i>开发阶段的指标（模型能看到）</span><span><i class="swatch p2"></i>样本外的指标（模型看不到）</span></div>
{repeat_chart()}
<p>开发阶段的指标在两轮之间是稳定的：样本内 Sharpe 高的模型，重跑后仍然高。样本外的指标里，只有最大回撤有一部分重现（{repeat_of["样本外最大回撤"]:+.2f}）。样本外 Sharpe 是 {repeat_of["样本外 Sharpe"]:+.2f}，样本外收益是 {repeat_of["样本外收益"]:+.2f}。{PAIRS} 个模型太少，所以这两个数值和 0 没有可靠的差别。</p>
</div>

<div class="card" id="same">
<h2>两次写的策略相同吗</h2>
<p>按代码判断，{verdicts.count("相同思路")} 个模型两次的思路相同，{verdicts.count("部分相同")} 个部分相同，{verdicts.count("不同")} 个换了思路。按样本外日收益的相关系数，{len(near_pairs)} 个模型的两个策略接近（不低于 0.70），{len(far_pairs)} 个差别很大（低于 0.30）。</p>
<p>同一个模型两个策略的相关系数平均是 {np.mean(same_corr):.2f}，不同模型的策略之间平均是 <mark class="warn">{np.mean(other_corr):.2f}</mark>。不同模型写出的中性策略本来就相似，所以同一个模型的两个策略，只比两个不同模型的策略相似一点。</p>
<div class="scroll">{plain_tags(strategy_table2())}</div>
<p class="note">日收益的相关系数来自两个策略的样本外日收益，蓝底表示不低于 0.70。“两次的思路”按冻结的 <code>strategy.py</code> 判断。</p>
{versus_list()}
<p>思路相同也不保证得分相同。{closest_change[0]} 两次的策略最接近（相关系数 {closest_change[1]:.2f}），总分却从 {closest_change[2]:.2f} 变成 {closest_change[3]:.2f}。两次总分最接近的是 {name_of(steady[0])}（{s1[steady[0]]:.2f} 和 {s2[steady[0]]:.2f}）和 {name_of(steady[1])}（{s1[steady[1]]:.2f} 和 {s2[steady[1]]:.2f}）。</p>
</div>

<div class="card" id="clues">
<h2>第一轮的线索在第二轮是否成立</h2>
<p>第一轮的观察里有几条线索。第二轮的 {N2} 个新策略可以检验它们。</p>
<div class="scroll">{clue_table()}</div>
<p class="note">第二轮只有 {N2} 个策略。{N2} 个样本的排名相关系数，标准误差大约是 {CORR_ERROR:.1f}。所以“重现”和“没有重现”都只是又一次观察，“没有重现”不等于“被推翻”。第一轮的数字包含全部 {N1} 份答卷。费用的相关系数只包含有费用记录的模型。Grok 的工作时间来自平台的记录：不含 Grok 时，两轮的工作时间相关系数是 {corr_work_seen:.2f} 和 {corr_work2_seen:.2f}。</p>
<p>{len(clue_holds)} 条线索在第二轮重现，{len(clue_fails)} 条没有重现。样本内 Sharpe（训练段和验证段的平均）在两轮里都和样本外 Sharpe 有关系（{corr_in1:.2f} 和 {corr_in2:.2f}）。但是单看一段并不可靠：第一轮里训练段的关系更强（{corr_train:.2f} 对 {corr_valid:.2f}），第二轮里验证段的关系更强（{corr_valid2:.2f} 对 {corr_train2:.2f}）。{NALL} 个策略合起来，训练段的排名相关系数是 {corr_train_all:.2f}，验证段是 {corr_valid_all:.2f}，两段的平均是 {corr_in_all:.2f}。</p>
<p>费用的线索没有重现。进入第二轮的 {len(priced_both)} 个有费用记录的模型，在第一轮的排名相关系数只有 {corr_cost_same:.2f}。所以第一轮的 {corr_cost:.2f}（按低谷价是 {corr_cost_low:.2f}）有一部分来自没有重跑的 {len(priced) - len(priced_both)} 个模型。</p>
</div>

<div class="card">
<h2>两轮的样本外资金曲线</h2>
<p class="note">每个模型一张图，两条线是它的两次运行。净值指数，起点是 1。全部小图用相同的纵轴。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>第一轮</span><span><i class="key second"></i>第二轮</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels2)}</div>
</div>

<div class="card" id="final">
<h2>最终总结</h2>
<p class="lead">两轮合起来，{N1} 个模型可以排出一个<mark class="good">大概的名次</mark>。名次按平均总分，分成四档。</p>
<div class="finding"><b>1. 大概的排名</b>
{tier_list()}
<p class="note">括号里是平均总分。* 表示这个模型只运行了一次。每个模型的名次在<a href="#overall">总成绩</a>的表里。</p></div>
<div class="finding"><b>2. {first_name} 和 {second_name} 在第一档，领先还要靠更多运行来确认</b>
<p>它们两次的总分是 {" 和 ".join(f"{v:.2f}" for v in ranked[0]["values"])}，以及 {" 和 ".join(f"{v:.2f}" for v in ranked[1]["values"])}。它们是仅有的两次都不低于 {HIGH} 分的模型。按两轮合并的重采样，它们胜过第二档 {len(tier_members[1])} 个模型的概率是 {min(tier1_over):.0%} 到 {max(tier1_over):.0%}，还没有达到 95%。随机配对也会给出大约 {expected_high:.1f} 个“两次都高”的模型。所以它们是目前最靠前的两个模型，但这个领先还不是定论。</p></div>
<div class="finding"><b>3. 第二档和第三档的差距小</b>
<p>这两档一共有 {len(middle)} 个模型，平均分从 {middle[0]["mean"]:.1f} 到 {middle[-1]["mean"]:.1f}。同一个模型的两次总分平均相差 {np.abs(change).mean():.0f} 分，所以这两档里相邻的名次可以看作相近。{len(ranked)} 个模型里，{len(two_runs)} 个有两次成绩，{len(one_run)} 个只有一次。只运行一次的模型波动更大，更容易因为偶然落在较高或较低的档。</p></div>
<div class="finding"><b>4. 第四档的模型接近或低于示例策略</b>
<p>第四档有 {len(tier_members[3])} 个模型，其中 {len(below_example)} 个的平均分低于考场自带的示例策略（{example_score:.2f} 分）。{tier4_one_run} 个只运行了一次，所以它们的名次还要靠第二次运行来确认。</p></div>
<div class="finding"><b>5. 稳定的是模型的开发方式</b>
<p>样本内 Sharpe 的名次在两轮之间很接近（相关系数 {repeat_of["样本内 Sharpe（两段的平均）"]:+.2f}）。两个 GPT Astra 模型把样本内 Sharpe 做到最高，一致性得分低。这是模型的特点，不是偶然结果。样本外的成绩没有这种稳定性。</p></div>
<div class="finding"><b>6. 第一轮的线索只有一部分重现</b>
<p>在第二轮重现的有 {len(clue_holds)} 条：{"；".join(clue_holds)}。没有重现的有 {len(clue_fails)} 条：{"；".join(clue_fails)}。第二轮只有 {N2} 个策略，所以“没有重现”不等于“被推翻”。</p></div>
<div class="finding"><b>7. 中性考题的名次和 CTA 考题的名次关系很弱</b>
<p>{len(common)} 个模型在两道考题里都有排名。它们在两道考题里的平均总分的排名相关系数是 <mark class="warn">{corr_cta:.2f}</mark>。只有 {len(common)} 个模型时，这个数值和 0 没有可靠的差别。所以一道考题的名次不能代表模型写另一类策略的水平。</p></div>
<div class="finding"><b>8. 样本外只有一段行情，而且它大起大落</b>
<p>样本外的 17 个月里，等权买入持有亏损 {abs(equal_return):.1%}。但是市场不是一直下跌：{market_text}。两轮的策略合起来，空头一侧的毛利是 {short_sum:+,.0f} 和 {short_sum2:+,.0f} USDT，多头一侧是 {long_sum:+,.0f} 和 {long_sum2:+,.0f} USDT。{quarter_plain[worst_q]}，第一轮只有 {int(quarter_positive.iloc[worst_q])} 个策略赚钱，第二轮{"全部亏损" if int(quarter2_positive.iloc[worst_q]) == 0 else f"只有 {int(quarter2_positive.iloc[worst_q])} 个赚钱"}。所以这个排名只反映这一段行情里的表现。换一段行情，名次可能不同。</p></div>
<div class="finding"><b>9. 怎样让排名更可靠</b>
<p>最有效的一步是让只运行一次的 {len(single)} 个模型也运行第二次。按同一个模型两次总分的标准差（{within_sd:.0f} 分）估算，要分清平均相差 20 分的两个模型，每个模型大约要运行 {runs_power} 次。这个数字用两个样本的 t 检验计算，条件是双侧 5% 的显著水平和 80% 的检验功效。每个模型运行 {RUNS_SHOWN} 次时，两个平均分之差的标准误差仍有 {diff_error:.0f} 分左右。更长的样本外或更多的考题也能减少波动。</p></div>
<div class="finding"><b>10. 怎样使用这个排名</b>
<p>选模型写市场中性策略时，可以从第一档和第二档开始。同一个模型每次写出的策略不同，所以最好让它多运行几次，再比较几份答卷。每份答卷的策略逻辑、三段的结果和资金曲线都在附录里。</p></div>
</div>

<div class="part" id="appendix"><h1><span class="no">附</span>每个策略的细节</h1>
<p class="sub">点击一行可以展开策略的逻辑、三段的测试结果和完整的资金曲线。逻辑来自冻结的 <code>strategy.py</code>，并参考了模型自己写的文档。</p></div>
<div class="chartbar foldbar"><button type="button" data-open="1">全部展开</button><button type="button" data-open="0">全部折叠</button></div>

<h2 style="margin-top:22px">第一轮的 {N1} 个策略</h2>
<p class="note">按第一轮的总分排列。</p>
{"".join(sections)}

<h2 style="margin-top:34px">第二轮的 {N2} 个策略</h2>
<p class="note">按第二轮的总分排列。</p>
{"".join(sections2_v2)}

<script type="application/json" id="report-data">{json.dumps(data, ensure_ascii=False, separators=(",", ":"))}</script>
<script>{SCRIPT}</script><script>{EXTRA_SCRIPT}</script><script>{V2_SCRIPT}</script>
</div></div></body></html>
"""
