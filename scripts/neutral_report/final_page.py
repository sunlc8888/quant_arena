SCRIPT = SCRIPT.replace("querySelectorAll('figure.chart')", "querySelectorAll('figure.chart:not(.plain)')")
assert SCRIPT.count("const series = [bench, data.runs[config.run][config.kind]];") == 1
SCRIPT = SCRIPT.replace("const series = [bench, data.runs[config.run][config.kind]];", "const series = [bench].concat((config.runs || [config.run]).map(function(name){ return data.runs[name][config.kind]; }));")
EXTRA_STYLE = """
.lead{font-size:17px;line-height:1.7;margin:10px 0 0}
.viz-root{--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600;--bad:#dc3c3d;--warn:#c77700;--mid:#8a8a8a}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{--c1:#338ced;--c2:#e76624;--c3:#00a888;--c4:#d28e05;--bad:#eb6263;--warn:#fbb315;--mid:#8f8f8f}}
:root[data-theme="dark"] .viz-root{--c1:#338ced;--c2:#e76624;--c3:#00a888;--c4:#d28e05;--bad:#eb6263;--warn:#fbb315;--mid:#8f8f8f}
mark{color:inherit;font-weight:600;padding:1px 5px;border-radius:4px;-webkit-box-decoration-break:clone;box-decoration-break:clone}
mark.good{background:rgba(37,125,224,.24)}mark.warn{background:rgba(240,160,0,.26)}mark.bad{background:rgba(220,60,61,.24)}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12.5px;white-space:nowrap;margin:1px 0}
.pill.ok{background:rgba(10,172,35,.20)}.pill.warn{background:rgba(240,160,0,.30)}.pill.bad{background:rgba(220,60,61,.32);font-weight:600}
.rankno{display:inline-block;min-width:24px;text-align:center;border-radius:6px;line-height:24px}
.rankno.top{background:#2370cd;color:#fff;font-weight:600}
.swatch{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:7px;vertical-align:-1px}
svg .part.p1,.swatch.p1{fill:var(--c1);background:var(--c1)}svg .part.p2,.swatch.p2{fill:var(--c2);background:var(--c2)}
svg .part.p3,.swatch.p3{fill:var(--c3);background:var(--c3)}svg .part.p4,.swatch.p4{fill:var(--c4);background:var(--c4)}
.swatch.bad{background:var(--bad)}.swatch.warn{background:var(--warn)}.swatch.mid{background:var(--mid)}
svg .partname{fill:#191919;font-size:11.5px;font-variant-numeric:tabular-nums}
svg .end.bad{fill:var(--bad)}svg .end.warn{fill:var(--warn)}svg .end.mid{fill:var(--mid)}svg .end.bad,svg .end.warn,svg .end.mid{stroke:var(--surface-1);stroke-width:2}
.rules+figure,.scroll+figure{margin-top:16px}
svg .span.bad{stroke:var(--bad)}svg .span.mid{stroke:var(--mid)}
table.rules td,table.rules th{white-space:normal}table.rules td:last-child{text-align:left}table.rules thead th:last-child{text-align:left}
.finding{margin:16px 0 0}
.finding b{display:block;font-size:15.5px}
.finding p{margin:2px 0 0}
.card h2+p{margin-top:0}
td.left,th.left,table.overview td.left,table.overview thead th.left{text-align:left}
.wrapcell{white-space:normal;min-width:200px}
table.overview.no3 td:nth-child(3){text-align:right}
table.overview td:nth-child(3){text-align:right}
table.overview td.left:nth-child(3){text-align:left}
table.overview thead th:nth-child(3){text-align:right}
table.overview thead th.left:nth-child(3){text-align:left}
table.profit thead th:nth-child(2),table.heat thead th:nth-child(2){text-align:right}
table.profit thead th:last-child,table.num thead th:last-child{text-align:right}
table.rank th,table.rank td{padding:6px 7px}
table.rank td.labels{white-space:normal;min-width:104px}
.tables{grid-template-columns:repeat(auto-fit,minmax(400px,1fr))}
.tables th,.tables td{padding:6px 7px}
tr.total td,tr.total th{color:var(--text-secondary)}
table.heat td{text-align:right}table.heat tr.total td{color:var(--text-primary)}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:12px 24px}
.pair h3{border:none;padding:0;margin:10px 0 4px;font-size:14.5px}
svg .rowname{fill:var(--text-primary);font-size:13px}
svg .pointname{fill:var(--text-primary);font-size:11.5px}
svg .span{stroke-width:2;opacity:.45;stroke-linecap:round}
svg .span.own{stroke:var(--series-1)}svg .span.bench{stroke:var(--text-secondary)}
svg .edge.dash{stroke-dasharray:4 4}
svg .mark:hover .end{stroke:var(--text-primary)}
details.run{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:0 24px;margin:10px 0;scroll-margin-top:12px}
details.run>summary{display:flex;gap:14px;align-items:baseline;flex-wrap:wrap;padding:14px 0;font-size:16px;color:var(--text-primary)}
details.run>summary::before{content:"▸";color:var(--text-secondary)}
details.run[open]>summary::before{content:"▾"}
details.run>summary::-webkit-details-marker{display:none}
details.run>summary b{font-weight:600}
details.run>summary span{color:var(--text-secondary);font-size:13.5px}
details.run[open]{padding-bottom:22px}
svg .link{stroke:var(--axis);stroke-width:2}
svg .line.second{stroke:var(--c2);stroke-width:2}
svg .end.second,svg .dot.second{fill:var(--c2);stroke:var(--surface-1);stroke-width:2}
.key.second{border-top-color:var(--c2)}
table.overview.pairs thead th.group{text-align:center;border-bottom:none;padding-bottom:0}
table.overview.pairs thead tr+tr th{text-align:right;font-weight:500}
table.overview.pairs td:nth-child(2n+2){border-left:1px solid var(--grid)}
table.overview.pairs td.left{border-left:none}
table.overview.pairs.withtool td:nth-child(2n+2){border-left:none}
table.overview.pairs.withtool td:nth-child(2n+3){border-left:1px solid var(--grid)}
table.versus tr:not(.second) td:not([rowspan]){border-bottom-color:transparent}
table.versus td,table.versus th{vertical-align:top}
table.clues th{font-weight:500}
.pointer{margin:0 0 12px;padding:10px 14px;border-left:3px solid var(--warn);background:rgba(240,160,0,.12);border-radius:0 8px 8px 0;font-size:14px}
@media print{
details.run{border:none;padding:0;margin:0 0 14px;break-before:page}
details.run>summary::before{content:none}
/* A print is always light, also if the system uses the dark colors. */
:root:root .viz-root,:root[data-theme] .viz-root{color-scheme:light;--plane:#ffffff;--surface-1:#ffffff;--text-primary:#191919;--text-secondary:#666666;--grid:#e7e7e7;--axis:#c2c2c2;--border:rgba(11,11,11,.10);--series-1:#257de0;--band:rgba(11,11,11,.035);--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600;--bad:#dc3c3d;--warn:#c77700;--mid:#8a8a8a}
}
@media(max-width:640px){.viz-root{padding:16px 10px 40px}.card{padding:16px 14px}details.run{padding:0 14px}.tables{grid-template-columns:1fr;overflow-x:auto}}
"""
EXTRA_SCRIPT = """
(function(){
  document.querySelectorAll('figure.plain').forEach(function(figure){
    const tip = figure.querySelector('.tip');
    figure.querySelectorAll('.mark').forEach(function(mark){
      mark.addEventListener('pointermove', function(event){
        const box = figure.getBoundingClientRect(), x = event.clientX - box.left, right = x > box.width / 2;
        tip.textContent = mark.dataset.tip; tip.hidden = false;
        tip.style.left = right ? '' : (x + 14) + 'px';
        tip.style.right = right ? (box.width - x + 14) + 'px' : '';
        tip.style.top = (event.clientY - box.top - 34) + 'px';
      });
      mark.addEventListener('pointerleave', function(){ tip.hidden = true; });
    });
  });
  function openRun(){
    const target = location.hash ? document.getElementById(location.hash.slice(1)) : null;
    if (target && target.tagName === 'DETAILS') { target.open = true; target.scrollIntoView(); }
  }
  window.addEventListener('hashchange', openRun);
  // A print shows the details of each strategy: open them before the print, and put them back after it.
  window.addEventListener('beforeprint', function(){
    document.querySelectorAll('details.run').forEach(function(item){ item.dataset.open = item.open ? '1' : '0'; item.open = true; });
  });
  window.addEventListener('afterprint', function(){
    document.querySelectorAll('details.run').forEach(function(item){ item.open = item.dataset.open === '1'; });
  });
  document.addEventListener('click', function(event){
    const link = event.target.closest('a[href^="#run-"],a[href^="#r2-"]');
    if (link && link.getAttribute('href') === location.hash) openRun();
  });
  openRun();
})();
"""
top = [display_name(run) for run in runs[:4]]
page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CTA 考题最终报告</title><style>{STYLE}{EXTRA_STYLE}</style></head>
<body><div class="viz-root"><div class="wrap">
<h1>CTA 考题最终报告</h1>
<p class="sub">20 个参赛模型，每个模型运行一次。其中 10 个模型运行了第二次，见<a href="#round2">第二轮复测分析</a>。样本外是 2025-07-01 到 2026-11-30，参赛模型看不到这一段。生成时间：{datetime.now().strftime("%Y-%m-%d %H:%M")}。</p>

<div class="card">
<h2>结论</h2>
<p class="pointer"><strong>读排名之前：</strong>10 个模型的第二轮复测没有重现下面的名次，两轮总分的排名相关系数是 {corr_total:.2f}。请同时读<a href="#round2">第二轮复测分析</a>。这一部分保留第一轮的原文。</p>
<p class="note">这份报告里，<mark class="good">蓝底</mark>表示好或赚钱，<mark class="bad">红底</mark>表示差或亏损，<mark class="warn">橙底</mark>表示要注意。</p>
<p class="lead"><mark class="good">{top[0]} 的总分最高，是 {scores[runs[0]["name"]]:.2f}</mark>。{top[1]}、{top[2]} 和 {top[3]} 紧随其后。这四个模型明显好于最后几名，但它们之间分不出先后。</p>
<div class="finding"><b>大多数策略在下跌的市场里赚了钱</b>
<p>等权买入持有 15 个币，在样本外<mark class="bad">亏损 {abs(equal_return):.1%}</mark>。20 个策略的收益全部高于它，其中 <mark class="good">{len(profitable)} 个赚钱</mark>。但是<mark class="warn">只有 {len(above_example)} 个</mark>的总分高于考场自带的示例策略（{example_score:.2f} 分）。</p></div>
<div class="finding"><b>验证段的成绩不能预测样本外的成绩</b>
<p>20 个策略的样本外 Sharpe 全部低于验证段。验证段 Sharpe 和样本外 Sharpe 的排名<mark class="warn">相关系数只有 {corr_valid:.2f}</mark>，训练段是 <mark class="good">{corr_train:.2f}</mark>。GPT-6.3 Astra 的验证段 Sharpe 最高（5.03），<mark class="warn">样本外只有 0.45</mark>。</p></div>
<div class="finding"><b>换手低、信号来源多的策略平均得分更高</b>
<p>年换手低于 40 倍的 {len(low_turn)} 个策略<mark class="good">平均得 {group_mean(low_turn):.1f} 分</mark>，不低于 90 倍的 {len(high_turn)} 个<mark class="warn">平均得 {group_mean(high_turn):.1f} 分</mark>。混合多种信号的 {len(by_style["混合"])} 个策略<mark class="good">平均得 {group_mean(by_style["混合"]):.1f} 分</mark>，单纯的趋势策略平均得 {group_mean(by_style["趋势"]):.1f} 分。前五名都用了资金费信号。样本很小，所以这些只是线索，不是证明。</p></div>
<div class="finding"><b>花更多时间或更多钱，没有换来更高的分数</b>
<p>工作时间从 {min(work.values()):.0f} 分钟到 {max(work.values()):.0f} 分钟不等，它和总分的排名相关系数是 {corr_work:.2f}。{len(priced)} 个有费用记录的模型一共花了 {sum(cost_of[n] for n in priced):.2f} 美元（按公开价格折算），费用和总分的相关系数是 {corr_cost:.2f}。</p></div>
{SCOPE_NOTE}
</div>

<div class="card">
<h2>总排名</h2>
<p class="note">点击模型的名称可以看它的细节。蓝底：Sharpe 不低于 1，或者回撤不超过 12%。红底：亏损、Sharpe 是负数，或者回撤达到 35%。橙底：验证段 Sharpe 不低于 3，但是样本外低于 1。</p>
<div class="scroll">{ranking_table().replace('class="overview"', 'class="overview rank"')}</div>
<p class="note">{len(scores) - len(priced)} 个模型没有费用：Grok 的日志没有 Token 数量，两个本地模型不收费。</p>
</div>

<div class="card">
<h2>总分怎么算</h2>
<p>四项的权重相同，每项 25 分，满分是 100 分。前三项只看样本外的结果。</p>
<div class="scroll"><table class="rules"><thead><tr><th>得分项</th><th>权重</th><th>得 0 分</th><th>得 25 分</th><th>说明</th></tr></thead><tbody>
<tr><th><i class="swatch p1"></i>年化收益</th><td>25%</td><td>0% 或更低</td><td>50% 或更高</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p2"></i>最大回撤</th><td>25%</td><td>40% 或更深</td><td>5% 或更浅</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p3"></i>Sharpe</th><td>25%</td><td>-0.5 或更低</td><td>3.0 或更高</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p4"></i>一致性</th><td>25%</td><td>样本外 Sharpe 不是正数</td><td>样本外不低于样本内</td><td>样本外 Sharpe 除以样本内 Sharpe。样本内取训练段和验证段的平均值，最小按 1 计算</td></tr>
</tbody></table></div>
{score_chart()}
<p>一致性的影响很大。例如，GPT-6.2 Astra 的前三项合计 {three["gpt-6.2-astra__run1"]:.1f} 分，比 MiniMax M4 的 {three["minimax-m4__run1"]:.1f} 分高。但是它的样本内 Sharpe 是 3.40，样本外只有 1.50，所以<mark class="warn">一致性只得 {points("gpt-6.2-astra__run1", "consistency"):.1f} 分</mark>。MiniMax M4 从 1.60 到 1.31，<mark class="good">一致性得 {points("minimax-m4__run1", "consistency"):.1f} 分</mark>。两者的差距并不稳定：重采样里，MiniMax M4 的总分更高的概率只有 {float(win.loc["minimax-m4__run1", "gpt-6.2-astra__run1"]):.0%}。</p>
</div>

<div class="card">
<h2>名次有多可靠</h2>
<p>圆点是总分，横线是 90% 的可能范围。范围来自对样本外日收益的 2,000 次重采样。横线大量重叠，所以相近的名次没有意义。</p>
<div class="legend"><span><i class="swatch p1"></i>稳定领先至少 3 个模型</span><span><i class="swatch bad"></i>稳定落后于至少 3 个模型</span><span><i class="swatch mid"></i>其他</span></div>
{range_chart()}
<p>除去越界的 DeepSeek V4 Pro，其他 {len(clean)} 个模型可以组成 {len(pairs)} 对，其中只有 {len(stable)} 对能稳定分出先后。{top[0]}、{top[1]} 和 {top[2]} 各自稳定领先 4 个模型，{top[3]} 稳定领先 3 个。Kimi K3.1 Pro 稳定落后于 {lost["kimi-k3.1-pro__run1"]} 个模型，是最确定的结果。</p>
</div>

<div class="card">
<h2>开发成绩和样本外成绩</h2>
<p>每个点是一个策略。虚线表示两段的 Sharpe 相同，虚线下方表示样本外变差。训练段好的策略，样本外通常也好。验证段没有这个关系。</p>
<div class="legend"><span><i class="swatch warn"></i>验证段不低于 3，样本外低于 1</span><span><i class="swatch bad"></i>样本外是负数</span><span><i class="swatch p1"></i>其他</span></div>
<div class="pair">
<div><h3>训练段：排名相关系数 {corr_train:.2f}</h3>{scatter("train", "训练段 Sharpe 和样本外 Sharpe", {"gpt-6.3-astra__run1": (0, -11, "middle"), "gpt-6.2-astra__run1": (0, 19, "middle"), "gemini-helium__run1": (10, -7, "start"), "kimi-k3.1-pro__run1": (11, 4, "start"), "grok-4.7__run1": (11, 4, "start")})}</div>
<div><h3>验证段：排名相关系数 {corr_valid:.2f}</h3>{scatter("valid", "验证段 Sharpe 和样本外 Sharpe", {"gpt-6.3-astra__run1": (8, -11, "end"), "gpt-6.2-astra__run1": (0, -11, "middle"), "gemini-helium__run1": (-10, -7, "end"), "kimi-k3.1-pro__run1": (11, 4, "start"), "grok-4.7__run1": (11, 4, "start"), "gpt-6.2-sol__run1": (10, 4, "start")})}</div>
</div>
<p>一个可能的原因是，任务书的开发目标主要看验证段 Sharpe，所以模型反复用验证段挑选参数。验证段又有一轮很强的单边行情，趋势策略在那里容易得高分。</p>
</div>

<div class="card">
<h2>每个策略做什么</h2>
<div class="scroll">{strategy_table().replace('class="overview"', 'class="overview num"')}</div>
<p class="note">“趋势”只看每个币自己的走势，“排名”比较不同的币，“混合”同时用这两类信号或更多信号。日均净敞口有正负号：+0.08 表示平均来看多头比空头多出净值的 8%，负数表示空头更多。净敞口绝对值是每次调仓时净敞口绝对值的平均，它不分方向。蓝底是平均得分更高的三个特征：混合信号、资金费信号、年换手低于 40 倍。橙底是年换手不低于 90 倍。</p>
</div>

<div class="card">
<h2>钱从哪里来</h2>
<p>20 个策略的毛利合计里，多头占 {long_sum / (long_sum + short_sum):.0%}。换手高的策略把很大一部分毛利付给了手续费：Grok 4.7 扣费前赚钱，扣费后亏损；GLM-5.4 的手续费占毛利的 74%。</p>
<div class="scroll">{profit_table().replace('class="overview"', 'class="overview profit"')}</div>
<p class="note">单位是 USDT，起始资金是 100,000。资金费净额的正数表示策略收到资金费，负数表示策略支付资金费。附录的表用相同的正负号。最后一列的橙底是不低于 40%，红底是超过毛利。</p>
</div>

<div class="card">
<h2>每个季度的表现</h2>
<p>策略在市场上涨的季度最容易赚钱。2025 年第 4 季和 2026 年第 1 季市场大跌，只有大约一半的策略赚钱。2026 年 10 月和 11 月市场下跌 {abs(float(quarter_equal.iloc[-1])):.0%}，只有 {int(quarter_positive.iloc[-1])} 个策略赚钱。</p>
<div class="scroll">{quarter_table()}</div>
<p class="note">* 只有 10 月和 11 月。蓝色是赚钱，红色是亏损，颜色越深，数值越大。</p>
</div>

<div class="card">
<h2>样本外的资金曲线</h2>
<p class="note">净值指数，起点是 1。全部小图用相同的纵轴。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels)}</div>
</div>

<div class="card">
<h2>使用这些结果之前</h2>
<ul>
<li><strong>每个模型只运行了一次。</strong>这份排名比较的是这 20 次答卷，还不能代表模型的稳定水平。要比较模型，需要重复运行。<a href="#round2">第二轮复测</a>证实了这一点。</li>
<li><strong>样本外只有 17 个月，</strong>而且只有一种市场走势。换一段行情，名次可能不同。</li>
<li><strong>有一次运行越界。</strong><mark class="bad">DeepSeek V4 Pro 越界，已经确认</mark>：它读了平台的源代码。记录里没有它读样本外数据的证据，它的分数不参加排名比较。另外，本机 Qwen4 35B 因为网络问题退出，没有成绩。</li>
<li><strong>模型的身份不能完全确认。</strong>Kimi、GLM、Qwen4 Max、MiniMax 和两个 DeepSeek 云端模型经过中转服务运行。平台只能看到模型编号，不能证明背后是哪个模型。</li>
<li><strong>全部结果已经扣除成本：</strong>每侧 6 个基点的手续费和滑点，以及真实的资金费。</li>
</ul>
</div>

{round2_html}

<h2 style="margin-top:34px">第一轮每个策略的细节</h2>
<p class="note">点击一行可以展开策略的逻辑、三段的测试结果和完整的资金曲线。逻辑来自冻结的 <code>strategy.py</code>，并参考了模型自己写的文档。</p>
{"".join(sections)}

<h2 style="margin-top:34px">第二轮每个策略的细节</h2>
<p class="note">这是 10 个模型第二次运行的答卷，按两轮的平均分排列。</p>
{"".join(sections2)}

<script type="application/json" id="report-data">{json.dumps(data, ensure_ascii=False, separators=(",", ":"))}</script>
<script>{SCRIPT}</script><script>{EXTRA_SCRIPT}</script>
</div></div></body></html>
"""
