# ---------------------------------------------------------------- version 2 of the page
# The order is: rules and procedure, first round, second round, totals and summary, details.
import re as _re

from arena.challenge import load_challenge as _load_challenge

_challenge = _load_challenge(CHALLENGE)
challenge_symbols = _challenge.symbols() if callable(_challenge.symbols) else list(_challenge.symbols)

V2_STYLE = """
.part{margin:48px 0 0;padding-top:20px;border-top:2px solid var(--axis)}
.part h1{font-size:24px;margin:0 0 4px}
.part .no{display:inline-block;min-width:34px;text-align:center;margin-right:10px;padding:0 8px;border-radius:8px;background:#2370cd;color:#fff;font-size:18px;line-height:32px;vertical-align:3px}
.toc{display:grid;grid-template-columns:repeat(auto-fit,minmax(225px,1fr));gap:10px 14px;margin:10px 0 0;padding:0;list-style:none}
.toc li{margin:0;padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--plane)}
.toc b{display:block}
.toc span{color:var(--text-secondary);font-size:13px}
ol.steps{margin:6px 0 0;padding-left:22px}
ol.steps li{margin:6px 0}
table.rules tbody th{white-space:nowrap}
.card h3:first-of-type{margin-top:18px}
figure.all{margin:0;position:relative}
figure.all svg{display:block;width:100%;height:auto;outline:none;touch-action:pan-y;cursor:pointer}
figure.all svg:focus-visible{outline:2px solid var(--series-1);outline-offset:2px;border-radius:6px}
figure.all svg .sline{fill:none;stroke:var(--mid);stroke-width:1.3;opacity:.6;stroke-linejoin:round;stroke-linecap:round}
figure.all svg .sline.c1{stroke:var(--c1)}figure.all svg .sline.c2{stroke:var(--c2)}figure.all svg .sline.c3{stroke:var(--c3)}figure.all svg .sline.c4{stroke:var(--c4)}
figure.all svg .sline.col{opacity:1;stroke-width:2}
figure.all svg .sline.bm{stroke:var(--text-primary);stroke-dasharray:5 4;stroke-width:1.6;opacity:.85}
figure.all svg .lab text{fill:var(--text-secondary);font-size:11.5px;font-variant-numeric:tabular-nums}
figure.all svg .lab.col text,figure.all svg .lab.bm text{fill:var(--text-primary);font-weight:600}
figure.all svg .lab .dotk{fill:var(--mid)}
figure.all svg .lab.c1 .dotk{fill:var(--c1)}figure.all svg .lab.c2 .dotk{fill:var(--c2)}figure.all svg .lab.c3 .dotk{fill:var(--c3)}figure.all svg .lab.c4 .dotk{fill:var(--c4)}
figure.all svg .lab.bm .dotk{fill:var(--text-primary)}
figure.all svg .lead{stroke:var(--axis);stroke-width:1;fill:none}
figure.all svg .adot{fill:var(--text-primary);stroke:var(--surface-1);stroke-width:2}
figure.all svg.dim .sline{opacity:.13}
figure.all svg.dim .sline.on{opacity:1;stroke-width:2.8}
figure.all svg.dim .sline.on:not(.col):not(.bm){stroke:var(--text-primary)}
figure.all svg.dim .lab{opacity:.38}
figure.all svg.dim .lab.on{opacity:1}
figure.all svg.dim .lab.on text{fill:var(--text-primary);font-weight:600}
figure.all svg.locking .sline{stroke:var(--mid);opacity:.13;stroke-width:1.3}
figure.all svg.locking .sline.bm{stroke:var(--text-primary);opacity:.3}
figure.all svg.locking .sline.locked{opacity:1;stroke-width:2.4}
figure.all svg.locking .sline.lk1{stroke:var(--c1)}figure.all svg.locking .sline.lk2{stroke:var(--c2)}figure.all svg.locking .sline.lk3{stroke:var(--c3)}figure.all svg.locking .sline.lk4{stroke:var(--c4)}
figure.all svg.locking .sline.on:not(.locked){stroke:var(--text-primary);opacity:.8;stroke-width:2}
figure.all svg.locking .lab{opacity:.38}
figure.all svg.locking .lab text{fill:var(--text-secondary);font-weight:400}
figure.all svg.locking .lab .dotk{fill:var(--mid)}
figure.all svg.locking .lab.locked,figure.all svg.locking .lab.on{opacity:1}
figure.all svg.locking .lab.locked text{fill:var(--text-primary);font-weight:600}
figure.all svg.locking .lab.lk1 .dotk{fill:var(--c1)}figure.all svg.locking .lab.lk2 .dotk{fill:var(--c2)}figure.all svg.locking .lab.lk3 .dotk{fill:var(--c3)}figure.all svg.locking .lab.lk4 .dotk{fill:var(--c4)}
.tip .tkey{display:inline-block;width:9px;height:9px;border-radius:2px;background:var(--mid)}
.tip .tkey.lk1{background:var(--c1)}.tip .tkey.lk2{background:var(--c2)}.tip .tkey.lk3{background:var(--c3)}.tip .tkey.lk4{background:var(--c4)}
.tickkey{display:inline-block;width:3px;height:13px;background:var(--text-primary);border-radius:2px;vertical-align:-2px;margin-right:7px}
svg .meantick{stroke:var(--text-primary);stroke-width:2.6;stroke-linecap:round}
table.tiers tr.tierstart td,table.tiers tr.tierstart th{border-top:2px solid var(--axis)}
ul.tierlist{margin:6px 0 0;padding-left:20px}ul.tierlist li{margin:5px 0}
.topnav{position:sticky;top:0;z-index:6;display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin:12px 0 0;padding:8px 10px;background:var(--plane);border:1px solid var(--border);border-radius:12px}
.topnav a{padding:3px 11px;border-radius:999px;font-size:13.5px;text-decoration:none;color:var(--text-secondary)}
.topnav a:hover{color:var(--text-primary)}
.topnav a.on{background:#2370cd;color:#fff}
.topnav .totop{margin-left:auto}
.part,.card[id],details.run{scroll-margin-top:64px}
.chartbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0 4px}
.chartbar button{font:inherit;font-size:13px;padding:3px 11px;border-radius:999px;border:1px solid var(--axis);background:var(--surface-1);color:var(--text-secondary);cursor:pointer}
.chartbar button.on{background:#2370cd;border-color:#2370cd;color:#fff}
.chartbar button:hover:not(.on){color:var(--text-primary)}
.tag{display:inline-block;padding:0 8px;border:1px solid var(--axis);border-radius:999px;font-size:12.5px;line-height:19px}
table.sortable thead th{cursor:pointer;user-select:none}
table.sortable thead th[aria-sort="ascending"]::after{content:" ▲";font-size:10px}
table.sortable thead th[aria-sort="descending"]::after{content:" ▼";font-size:10px}
table.sorted tr.tierstart td,table.sorted tr.tierstart th{border-top:none}
.scroll tbody th{position:sticky;left:0;z-index:1;background:var(--surface-1)}
table.matrix td,table.matrix thead th{padding:5px 6px;text-align:right}
table.matrix td.self{color:var(--text-secondary)}
details.more{margin-top:10px}
@media print{.part{break-before:page}.topnav,.chartbar{display:none}}
"""
V2_SCRIPT = """
(function(){
  const data = JSON.parse(document.getElementById('report-data').textContent);
  const LIMIT = 4;
  document.querySelectorAll('figure.all').forEach(function(figure){
    const config = JSON.parse(figure.querySelector('script').textContent);
    const svg = figure.querySelector('svg'), tip = figure.querySelector('.tip');
    const cross = svg.querySelector('.cross'), dot = svg.querySelector('.adot'), group = svg.querySelector('.lines');
    const bar = document.querySelector('.chartbar[data-chart="' + figure.id + '"]');
    const series = config.keys.map(function(key){ return key === '_bench' ? data.bench_test : data.runs[key].test; });
    const lines = config.keys.map(function(key, k){ return svg.querySelector('.sline[data-key="' + k + '"]'); });
    const labels = config.keys.map(function(key, k){ return svg.querySelector('.lab[data-key="' + k + '"]'); });
    const days = data.test_days, count = days.length;
    let current = -1, day = count - 1, place = 0, locked = [];
    function sx(i){ return config.x0 + (config.x1 - config.x0) * i / (count - 1); }
    function sy(v){ return config.y0 + (config.ymax - v) / (config.ymax - config.ymin) * (config.y1 - config.y0); }
    // The four lines with a color: the highest totals, or the highest values at the end.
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
    // A locked line keeps its color. The reader can lock up to four lines and compare them.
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
    // The series and the day below the pointer, or null out of the plot.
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

  // The bar at the top shows the part that the reader is in.
  const nav = document.querySelector('.topnav');
  if (nav) {
    const links = Array.prototype.slice.call(nav.querySelectorAll('a[data-part]'));
    const targets = links.map(function(link){ return document.getElementById(link.dataset.part); });
    let waiting = false;
    function update(){
      waiting = false;
      let active = -1;
      targets.forEach(function(node, index){ if (node && node.getBoundingClientRect().top <= 96) active = index; });
      links.forEach(function(link, index){ link.classList.toggle('on', index === active); });
    }
    window.addEventListener('scroll', function(){ if (!waiting) { waiting = true; requestAnimationFrame(update); } }, {passive: true});
    update();
  }

  // Open or close the details of all the strategies.
  document.querySelectorAll('.foldbar [data-open]').forEach(function(button){
    button.addEventListener('click', function(){
      const open = button.dataset.open === '1';
      document.querySelectorAll('details.run').forEach(function(item){ item.open = open; });
    });
  });

  // A click on the head of a column sorts the table. The rows of the baselines stay at the end.
  function cellValue(cell){
    const text = (cell ? cell.textContent : '').trim();
    if (text === '' || text === '—') return null;
    const number = parseFloat(text.replace(/,/g, '').replace('−', '-'));
    return isNaN(number) ? text : number;
  }
  document.querySelectorAll('table.sortable').forEach(function(table){
    const heads = Array.prototype.slice.call(table.tHead.rows[0].cells), body = table.tBodies[0];
    heads.forEach(function(head, column){
      head.title = '点击排序';
      head.addEventListener('click', function(){
        const down = head.getAttribute('aria-sort') !== 'descending';
        heads.forEach(function(other){ other.removeAttribute('aria-sort'); });
        head.setAttribute('aria-sort', down ? 'descending' : 'ascending');
        const rows = Array.prototype.slice.call(body.rows);
        const fixed = rows.filter(function(row){ return row.classList.contains('total'); });
        const moving = rows.filter(function(row){ return !row.classList.contains('total'); });
        moving.sort(function(a, b){
          const x = cellValue(a.cells[column]), y = cellValue(b.cells[column]);
          if (x === null && y === null) return 0;
          if (x === null) return 1;
          if (y === null) return -1;
          if (typeof x === 'number' && typeof y === 'number') return down ? y - x : x - y;
          return down ? String(y).localeCompare(String(x), 'zh') : String(x).localeCompare(String(y), 'zh');
        });
        moving.concat(fixed).forEach(function(row){ body.appendChild(row); });
        table.classList.add('sorted');
      });
    });
  });
})();
"""


def short_name(run: dict) -> str:
    return display_name(run).replace(" 1214", "").replace(" 0813", "")


def all_chart(chart_id: str, run_list: list[dict], title: str) -> str:
    """One large chart: the out-of-sample index of each run of a list, and of the benchmark.

    Four runs have a color: the highest totals, or (after a click on a button) the highest
    index at the end. The other runs are gray. A name at the right edge identifies each
    line. A script highlights one line, and a click locks a line for a comparison.
    """
    width, height, left, right, top, bottom = 960, 560, 46, 236, 14, 30
    x0, x1, y0, y1 = left, width - right, top, height - bottom
    count = len(test_days)
    lows = min(min(min(run["test"]) for run in run_list), min(bench_test))
    highs = max(max(max(run["test"]) for run in run_list), max(bench_test))
    y_min, y_max = math.floor(lows * 10) / 10, math.ceil(highs * 10) / 10

    def sx(index: int) -> float:
        return x0 + (x1 - x0) * index / (count - 1)

    def sy(value: float) -> float:
        return y0 + (y_max - value) / (y_max - y_min) * (y1 - y0)

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" tabindex="0" aria-label="{esc(title)}">']
    for tick in nice_linear_ticks(y_min, y_max, 6):
        y = sy(tick)
        parts.append(f'<line class="{"base" if abs(tick - 1.0) < 1e-9 else "grid"}" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text class="tick" x="{x0 - 6}" y="{y + 3.5:.1f}" text-anchor="end">{tick:g}</text>')
    for index, day in enumerate(test_days):
        if day[5:] in ("01-01", "04-01", "07-01", "10-01"):
            x = sx(index)
            parts.append(f'<line class="xtick" x1="{x:.1f}" x2="{x:.1f}" y1="{y1}" y2="{y1 + 4}"/>')
            parts.append(f'<text class="tick" x="{x:.1f}" y="{y1 + 17}" text-anchor="{"start" if index <= 1 else "middle"}">{day[:7]}</text>')
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')

    by_end = sorted(run_list, key=lambda run: -run["test"][-1])
    end_rank = {run["name"]: place_ for place_, run in enumerate(by_end[:4], start=1)}
    score_rank = {run["name"]: place_ for place_, run in enumerate(sorted(run_list, key=lambda run: -total_of(run))[:4], start=1)}
    # The series: key, name, values, place by the total, place by the last value. The benchmark is number 0.
    series = [("_bench", "等权买入持有（基准）", bench_test, 0, 0)]
    series += [(run["name"], short_name(run), run["test"], score_rank.get(run["name"], 0), end_rank.get(run["name"], 0)) for run in by_end]

    def classes(k: int) -> str:
        if k == 0:
            return "bm"
        return f"c{series[k][3]} col" if series[k][3] else ""

    xs = [sx(index) for index in range(count)]
    # The gray lines are below the lines with a color.
    drawing = [0] + [k for k in range(len(series) - 1, 0, -1) if not series[k][3]] + [k for k in range(len(series) - 1, 0, -1) if series[k][3]]
    parts.append('<g class="lines">')
    for k in drawing:
        parts.append(f'<path class="sline {classes(k)}" data-key="{k}" data-s="{series[k][3]}" data-e="{series[k][4]}" d="{path_of(xs, [sy(value) for value in series[k][2]])}"/>')
    parts.append("</g>")

    # The names at the right edge, in the order of the last value. Move them apart, and keep them in the plot.
    places = sorted(range(len(series)), key=lambda k: -series[k][2][-1])
    gap = 13.4
    label_y = [sy(series[k][2][-1]) for k in places]
    for index in range(1, len(label_y)):
        label_y[index] = max(label_y[index], label_y[index - 1] + gap)
    label_y[-1] = min(label_y[-1], y1 + 2)
    for index in range(len(label_y) - 2, -1, -1):
        label_y[index] = min(label_y[index], label_y[index + 1] - gap)
    for k, y in zip(places, label_y, strict=True):
        _, name, values, _, _ = series[k]
        end = sy(values[-1])
        parts.append(
            f'<g class="lab {classes(k)}" data-key="{k}"><path class="lead" d="M{x1 + 2:.1f},{end:.1f} L{x1 + 15:.1f},{y:.1f}"/>'
            f'<circle class="dotk" cx="{x1 + 20:.1f}" cy="{y:.1f}" r="3.4"/>'
            f'<text x="{x1 + 28:.1f}" y="{y + 4:.1f}">{esc(name)} {values[-1]:.2f}</text>'
            f'<rect class="hit" x="{x1 + 12:.1f}" y="{y - gap / 2:.1f}" width="{right - 14}" height="{gap:.1f}"/></g>'
        )
    parts.append(f'<line class="cross" x1="0" x2="0" y1="{y0}" y2="{y1}" visibility="hidden"/>')
    parts.append('<circle class="adot" r="4.5" visibility="hidden"/>')
    parts.append("</svg>")
    config = {
        "w": width, "x0": x0, "x1": x1, "y0": y0, "y1": y1, "ymin": y_min, "ymax": y_max,
        "keys": [item[0] for item in series], "names": [item[1] for item in series], "order": places,
    }  # fmt: skip
    return (
        f'<figure class="all" id="{chart_id}" data-mode="score">' + "".join(parts)
        + f'<script type="application/json">{json.dumps(config, ensure_ascii=False)}</script><div class="tip" hidden></div></figure>'
    )


def chart_bar(chart_id: str) -> str:
    return (
        f'<div class="chartbar" data-chart="{chart_id}"><button type="button" data-mode="score" class="on">按总分前四名着色</button>'
        '<button type="button" data-mode="equity">按期末净值前四名着色</button><button type="button" class="clear" hidden>取消全部锁定</button></div>'
    )


ALL_NOTE = (
    '<p class="note">每条线是一个策略的样本外净值指数，起点是 1。日期是交易日，数值是当天结束时的净值。'
    "彩色的线是总分最高的 4 个策略，也可以切换成期末净值最高的 4 个。灰色的线是其他策略，虚线是等权买入持有基准。"
    "右边的名称按期末净值排列，名称后面是期末净值。"
    '<span class="hover-hint">把鼠标放在一条线或一个名称上，可以突出这个策略。点击可以锁定它，最多锁定 4 条线来对比，再点一次取消。</span></p>'
)

# ---- the second round by itself
order2 = sorted(runs2, key=lambda run: -total_of(run))


def ranking_table2() -> str:
    rows = []
    for i, run in enumerate(order2, start=1):
        name = run["name"]
        t_sharpe, t_return, t_drop, v_sharpe = (seg_value(run, s, k) for s, k in (("test", "sharpe"), ("test", "total_return"), ("test", "max_drawdown"), ("valid", "sharpe")))
        bar = f' style="background:linear-gradient(90deg,rgba(37,125,224,.30) {score2[name]:.1f}%,transparent {score2[name]:.1f}%)"'
        rows.append(
            f'<tr><td><span class="rankno">{i}</span></td><th><a href="#{anchor2[name]}">{esc(display_name(run))}</a></th><td class="strong"{bar}>{score2[name]:.2f}</td>'
            + heat(t_return, 0.65, "strong") + f'<td{tint_if(t_sharpe >= 1, t_sharpe < 0)}>{t_sharpe:.2f}</td><td{tint_if(t_drop >= -0.12, t_drop <= -0.35)}>{t_drop:.1%}</td>'
            + f'<td>{seg_value(run, "train", "sharpe"):.2f}</td><td{tint_if(warn=v_sharpe >= 3 and t_sharpe < 1)}>{v_sharpe:.2f}</td>'
            + f'<td>{text(work2[name], ".0f")}</td><td>{text(cost2[name], ".2f")}</td><td class="labels">{pills(run)}</td></tr>'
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
        '<table class="overview rank sortable"><thead><tr><th>#</th><th>参赛模型</th><th>总分</th>'
        "<th>样本外收益</th><th>样本外 Sharpe</th><th>最大回撤</th><th>训练段 Sharpe</th><th>验证段 Sharpe</th><th>分钟</th><th>美元</th><th>标签</th></tr></thead>"
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def score_chart2() -> str:
    rows = [(f"{i}. {display_name(run)}", run["metrics"]["score"]) for i, run in enumerate(order2, start=1)]
    rows += [("示例策略（基准）", baselines["_baseline_example"]["metrics"]["score"]), ("等权买入持有（基准）", baselines["_baseline_equal_weight"]["metrics"]["score"])]
    rows.sort(key=lambda item: -number(item[1]["total"]))
    width, left, right, step, top = 960, 250, 60, 27, 8
    height, unit = top + step * len(rows) + 26, (width - left - right) / 100
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="第二轮每个总分由四项组成">']
    for tick in range(0, 101, 25):
        parts.append(f'<line class="{"axis" if tick == 0 else "grid"}" x1="{left + unit * tick:.1f}" x2="{left + unit * tick:.1f}" y1="{top - 4}" y2="{height - 22}"/>')
        parts.append(f'<text class="tick" x="{left + unit * tick:.1f}" y="{height - 6}" text-anchor="middle">{tick}</text>')
    for index, (name, item) in enumerate(rows):
        y, x = top + step * index, float(left)
        assert abs(sum(number(item["items"][key]) for key, _ in ITEMS) - number(item["total"])) < 0.01, name
        tip = f"{name}：" + "、".join(f"{title} {number(item['items'][key]):.1f}" for key, title in ITEMS)
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><rect class="hit" x="0" y="{y}" width="{width}" height="{step}"/>')
        parts.append(f'<text class="rowname" x="{left - 14}" y="{y + 17}" text-anchor="end">{esc(name)}</text>')
        for number_, (key, _) in enumerate(ITEMS, start=1):
            value = number(item["items"][key])
            if value * unit > 0.5:
                parts.append(f'<rect class="part p{number_}" x="{x:.1f}" y="{y + 4}" width="{max(0.5, value * unit - 2):.1f}" height="{step - 9}" rx="2"/>')
            if value >= 4.5:
                parts.append(f'<text class="partname" x="{x + (value * unit - 2) / 2:.1f}" y="{y + 17}" text-anchor="middle">{value:.1f}</text>')
            x += value * unit
        parts.append(f'<text class="endlabel" x="{x + 7:.1f}" y="{y + 17}">{number(item["total"]):.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


def strategy_table_r2() -> str:
    rows = "".join(
        f'<tr><th><a href="#{anchor2[run["name"]]}">{i}. {esc(display_name(run))}</a></th><td class="left">{esc(BRIEF2[run["name"]][0])}</td><td class="left wrapcell">{esc(BRIEF2[run["name"]][1])}</td>'
        f'<td>{"用" if run["name"] in funding2 else "—"}</td><td{tint_if(warn=run["name"] in high_turn2)}>{seg_value(run, "test", "turnover"):.1f}</td><td>{signed_text(net_signed[run["name"]])}</td><td>{seg_value(run, "test", "net_exposure"):.2f}</td><td>{round(seg_value(run, "test", "beta"), 2) + 0.0:+.2f}</td></tr>'
        for i, run in enumerate(order2, start=1)
    )
    return (
        '<table class="overview num sortable"><thead><tr><th>参赛模型</th><th class="left">类型</th><th class="left">策略的核心</th><th>资金费信号</th><th>年换手（倍）</th><th>日均净敞口</th><th>净敞口绝对值</th><th>Beta</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


low_r2 = min(min(min(run["test"]) for run in order2), min(bench_test))
high_r2 = max(max(max(run["test"]) for run in order2), max(bench_test))
shared_r2 = (math.floor(low_r2 * 10) / 10, math.ceil(high_r2 * 10) / 10)
panels_r2 = []
for index, run in enumerate(order2, start=1):
    test = run["metrics"]["segments"]["test"]
    figure = chart(
        f"small2-{index}", "test", run["name"], test_days,
        [("等权基准", bench_test, "bench"), ("策略", run["test"], "own")],
        log=False, y_range=shared_r2, width=320, height=200, compact=True,
        title=f"{display_name(run)} 第二轮的样本外净值指数",
    )  # fmt: skip
    panels_r2.append(
        f'<div class="panel"><div class="paneltitle"><a href="#{anchor2[run["name"]]}">{index}. {esc(display_name(run))}</a>'
        f'<span>{text(number(test["total_return"]), "+.1%")}，Sharpe {text(number(test["sharpe"]), ".2f")}</span></div>{figure}</div>'
    )

# The details of the second round, in the order of the second round.
detail_of = {b["name"]: sections2[index] for index, (_, b) in enumerate(pairs2)}
sections2_v2 = [_re.sub(r"<b>\d+\. ", f"<b>{index}. ", detail_of[run["name"]], count=1) for index, run in enumerate(order2, start=1)]

# ---- the rules and the procedure
TOOL_ORDER = ("claude-code", "codex", "antigravity", "cursor", "deepseek-harness")
second_models = {b["contestant"] for _, b in pairs2}


def contestant_table() -> str:
    listed = sorted(runs, key=lambda run: (TOOL_ORDER.index(run.get("tool")) if run.get("tool") in TOOL_ORDER else 9, display_name(run)))
    rows = "".join(
        f'<tr><th>{esc(display_name(run))}</th><td class="left">{esc(tool_name(run))}</td><td class="left">{esc(run.get("effort") or "—")}</td>'
        f'<td>{"✓（补考）" if run["name"] in RETAKE else "✓"}</td><td>{"✓" if run["contestant"] in second_models else "—"}</td></tr>'
        for run in listed
    )
    return (
        '<table class="overview num"><thead><tr><th>参赛模型</th><th class="left">工具</th><th class="left">档位</th><th>第一轮</th><th>第二轮</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


def single_table() -> str:
    rows = []
    for run in runs:
        if run["contestant"] in second_models:
            continue
        rng = run["metrics"].get("score_range") or {}
        rows.append(
            f'<tr><th><a href="#run-{rank_of[run["name"]]}">{esc(display_name(run))}</a></th><td class="strong">{scores[run["name"]]:.2f}</td>'
            f'<td>{text(number(rng.get("low")), ".0f")} 到 {text(number(rng.get("high")), ".0f")}</td><td>{rank_of[run["name"]]}</td><td class="labels">{pills(run)}</td></tr>'
        )
    return (
        '<table class="overview num"><thead><tr><th>参赛模型</th><th>第一轮的总分</th><th>总分的范围</th><th>第一轮的名次</th><th>标签</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


# ---- the approximate ranking of the models: the mean total of the runs of each model
second_of = {b["contestant"]: b for _, b in pairs2}
TIERS = ((60, "第一档", "平均 60 分以上"), (45, "第二档", "45 到 60 分"), (30, "第三档", "30 到 45 分"), (-1000, "第四档", "30 分以下"))


def tier_of(mean: float) -> int:
    return next(index for index, (floor, _, _) in enumerate(TIERS) if mean >= floor)


def evidence_of(values: list[float]) -> str:
    """The facts behind a place: the number of runs, and the difference of the two totals."""
    return f"2 次，相差 {abs(values[0] - values[1]):.1f} 分" if len(values) == 2 else "1 次"


models_all = []
for run in runs:
    other = second_of.get(run["contestant"])
    values = [total_of(run)] + ([total_of(other)] if other else [])
    models_all.append({"first": run, "second": other, "values": values, "mean": sum(values) / len(values), "alarm": is_alarm(run)})
ranked = sorted((item for item in models_all if not item["alarm"]), key=lambda item: -item["mean"])
unranked = [item for item in models_all if item["alarm"]]
for place_, item in enumerate(ranked, start=1):
    item.update(place=place_, tier=tier_of(item["mean"]), runs_text=evidence_of(item["values"]))
tier_members = [[item for item in ranked if item["tier"] == index] for index in range(len(TIERS))]
middle = tier_members[1] + tier_members[2]
below_example = [item for item in tier_members[3] if item["mean"] < example_score]


def model_text(item: dict) -> str:
    return f'{display_name(item["first"])}（{item["mean"]:.1f}{"*" if len(item["values"]) == 1 else ""}）'


def tier_list() -> str:
    lines = [
        f'<li><strong>{name}（{rule}）：</strong>{"、".join(model_text(item) for item in tier_members[index]) or "没有模型"}</li>'
        for index, (_, name, rule) in enumerate(TIERS)
    ]
    if unranked:
        lines.append(f'<li><strong>不排名：</strong>{"、".join(display_name(item["first"]) for item in unranked)}（越界）</li>')
    return '<ul class="tierlist">' + "".join(lines) + "</ul>"


# One row for each model: the total of each run, and the mean.
def overall_chart() -> str:
    rows = ranked + unranked
    width, left, right, step, top = 960, 250, 150, 30, 30
    height = top + step * len(rows) + 28
    x = lambda value: left + (width - left - right) * value / 100  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{len(rows)} 个模型的平均总分和每次运行的总分">']
    parts.append(f'<text class="tick" x="{width - right + 20}" y="14">平均分</text>')
    for tick in range(0, 101, 20):
        parts.append(f'<line class="{"axis" if tick == 0 else "grid"}" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top - 10}" y2="{height - 24}"/>')
        parts.append(f'<text class="tick" x="{x(tick):.1f}" y="{height - 8}" text-anchor="middle">{tick}</text>')
    group = None
    for index, item in enumerate(rows):
        y = top + step * index + 8
        placed = not item["alarm"]
        name = display_name(item["first"])
        tier_name = TIERS[item["tier"]][1] if placed else "不排名"
        if tier_name != group:
            if group is not None:
                parts.append(f'<line class="edge dash" x1="14" x2="{width - 8}" y1="{y - step / 2:.1f}" y2="{y - step / 2:.1f}"/>')
            parts.append(f'<text class="tick" x="{width - 8}" y="{y + 4}" text-anchor="end">{tier_name}</text>')
            group = tier_name
        values = item["values"]
        tip = f"{name}：" + "，".join(f"第{'一二'[number_]}轮 {value:.2f}" for number_, value in enumerate(values)) + f"，平均 {item['mean']:.2f}，{tier_name}"
        parts.append(f'<g class="mark" data-tip="{esc(tip)}"><rect class="hit" x="0" y="{y - step / 2:.1f}" width="{width}" height="{step}"/>')
        label = f'{item["place"]}. {name}' if placed else f"{name}（越界）"
        parts.append(f'<text class="rowname" x="{left - 14}" y="{y + 4}" text-anchor="end">{esc(label)}</text>')
        if len(values) == 2:
            parts.append(f'<line class="link" x1="{x(values[0]):.1f}" x2="{x(values[1]):.1f}" y1="{y}" y2="{y}"/>')
        parts.append(f'<circle class="end {"own" if placed else "mid"}" cx="{x(values[0]):.1f}" cy="{y}" r="6"/>')
        if len(values) == 2:
            parts.append(f'<circle class="end second" cx="{x(values[1]):.1f}" cy="{y}" r="6"/>')
            parts.append(f'<line class="meantick" x1="{x(item["mean"]):.1f}" x2="{x(item["mean"]):.1f}" y1="{y - 8}" y2="{y + 8}"/>')
            for value, is_low in ((values[0], values[0] <= values[1]), (values[1], values[1] < values[0])):
                parts.append(f'<text class="pointname" x="{x(value) + (-11 if is_low else 11):.1f}" y="{y + 4}" text-anchor="{"end" if is_low else "start"}">{value:.1f}</text>')
        parts.append(f'<text class="endlabel" x="{width - right + 20}" y="{y + 4}">{item["mean"]:.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


# ---- the merged comparison of the models: for each resample, the score of a model is the mean of its runs
merged, merged_counts = board_data.participant_win_probability(board_runs)
key_of = {run["contestant"]: board_data.participant_name(run) for run in board_runs if not run.get("baseline") and run.get("contestant")}
for contestant in second_models:
    assert merged_counts[key_of[contestant]] == 2, contestant


def beats(first: dict, second: dict) -> float:
    """The part of the resamples in which the first model has the higher score than the second model."""
    return float(merged.loc[key_of[first["first"]["contestant"]], key_of[second["first"]["contestant"]]])


for index, item in enumerate(ranked):
    item["next"] = beats(item, ranked[index + 1]) if index + 1 < len(ranked) else math.nan
neon_over = [beats(ranked[0], item) for item in tier_members[1]]
merged_pairs = [(a, b, beats(a, b)) for i, a in enumerate(ranked) for b in ranked[i + 1 :]]
merged_stable = [pair for pair in merged_pairs if pair[2] >= 0.95 or pair[2] <= 0.05]
two_runs = [item for item in ranked if len(item["values"]) == 2]
one_run = [item for item in ranked if len(item["values"]) == 1]
runs_power = math.ceil(2 * (1.96 + 0.84) ** 2 * within_sd**2 / 20**2)
single_mean = float(np.mean([total_of(run) for run in runs if run["contestant"] not in second_models]))


def overall_table() -> str:
    rows = []
    group = None
    for item in ranked + unranked:
        a, b = item["first"], item["second"]
        placed = not item["alarm"]
        tier_name = TIERS[item["tier"]][1] if placed else "不排名"
        start = ' class="tierstart"' if tier_name != group and group is not None else ""
        group = tier_name
        badge = f'<span class="rankno{" top" if item["tier"] == 0 else ""}">{item["place"]}</span>' if placed else "—"
        second_cell = f'<td><a href="#{anchor2[b["name"]]}">{total_of(b):.2f}</a></td>' if b else "<td>—</td>"
        chance = item["next"] if placed else math.nan
        next_cell = f"<td{tint_if(chance >= 0.95)}>{chance:.1%}</td>" if math.isfinite(chance) else "<td>—</td>"
        rows.append(
            f'<tr{start}><td>{badge}</td><th>{esc(display_name(a))}</th><td class="left">{tier_name}</td>'
            f'<td><a href="#run-{rank_of[a["name"]]}">{total_of(a):.2f}</a></td>{second_cell}<td class="strong">{item["mean"]:.2f}</td>'
            f'<td class="left">{evidence_of(item["values"])}</td>{next_cell}<td class="labels">{pills(a)}</td></tr>'
        )
    return (
        '<table class="overview rank tiers sortable"><thead><tr><th>#</th><th>参赛模型</th><th class="left">档</th><th>第一轮</th><th>第二轮</th><th>平均分</th>'
        '<th class="left">运行</th><th>胜过下一名的概率</th><th>标签</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def matrix_table(limit: int = 12) -> str:
    """For the first models of the ranking: the chance that the model of a row has the higher merged score."""
    first = ranked[:limit]
    head = "".join(f'<th title="{esc(display_name(item["first"]))}">{item["place"]}</th>' for item in first)
    rows = []
    for item in first:
        cells = ""
        for other in first:
            if other is item:
                cells += '<td class="self">—</td>'
                continue
            chance = beats(item, other)
            strong = ' class="strong"' if chance >= 0.95 or chance <= 0.05 else ""
            cells += f'<td{strong}{tint("good" if chance >= 0.5 else "bad", min(1.0, abs(chance - 0.5) / 0.5) * 0.55)}>{chance:.0%}</td>'
        rows.append(f'<tr><th>{item["place"]}. {esc(display_name(item["first"]))}</th>{cells}</tr>')
    return f'<table class="heat matrix"><thead><tr><th>行的模型胜过列的模型</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


# ---- the three items of the out-of-sample segment, without the consistency item
def three_of(run: dict) -> float:
    return sum(item_of(run, key) for key in ("annual_return", "max_drawdown", "sharpe"))


def three_block(run_list: list[dict], link_of) -> tuple[str, list[tuple[str, int]]]:
    """Return a folded table, and the runs whose place changes by two or more because of the consistency item."""
    by_three = {run["name"]: place_ for place_, run in enumerate(sorted(run_list, key=lambda run: -three_of(run)), start=1)}
    by_total = {run["name"]: place_ for place_, run in enumerate(sorted(run_list, key=lambda run: -total_of(run)), start=1)}
    rows, moved = [], []
    for run in sorted(run_list, key=lambda run: -three_of(run)):
        change = by_three[run["name"]] - by_total[run["name"]]  # a positive number: the consistency item moved the run up
        if abs(change) >= 2:
            moved.append((display_name(run), change))
        words = "不变" if change == 0 else f"上升 {change} 名" if change > 0 else f"下降 {-change} 名"
        rows.append(
            f'<tr><th><a href="{link_of(run)}">{esc(display_name(run))}</a></th><td class="strong">{three_of(run):.2f}</td><td>{item_of(run, "consistency"):.2f}</td>'
            f'<td>{by_three[run["name"]]}</td><td>{by_total[run["name"]]}</td><td class="left"{tint_if(change >= 2, bad=change <= -2)}>{words}</td></tr>'
        )
    table = (
        '<table class="overview num sortable"><thead><tr><th>策略</th><th>前三项得分（满分 75）</th><th>一致性得分</th><th>按前三项的名次</th><th>按总分的名次</th>'
        f'<th class="left">一致性带来的变化</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )
    return f'<details class="more"><summary>展开：只看样本外三项的名次（{len(rows)} 行）</summary><div class="scroll">{table}</div></details>', moved


def moved_text(moved: list[tuple[str, int]]) -> str:
    up = "、".join(f"{name}（上升 {change} 名）" for name, change in moved if change > 0)
    down = "、".join(f"{name}（下降 {-change} 名）" for name, change in moved if change < 0)
    return "；".join(part for part in (f"名次上升的有 {up}" if up else "", f"名次下降的有 {down}" if down else "") if part) or "没有策略的名次变化达到 2 名"


three_1, moved_1 = three_block(runs, lambda run: f"#run-{rank_of[run['name']]}")
three_2, moved_2 = three_block(order2, lambda run: f"#{anchor2[run['name']]}")
example_metrics = baselines["_baseline_example"]["metrics"]
example_items = example_metrics["score"]["items"]

# ---- the second round: how reliable its places are
names_r2 = [run["name"] for run in order2]
shown_r2 = {run["name"]: display_name(run) for run in order2}
win_r2 = board_data.win_probability(board_runs, names_r2)
pairs_r2 = [(a, b, float(win_r2.loc[a, b])) for i, a in enumerate(names_r2) for b in names_r2[i + 1 :]]
stable_r2 = [(a, b, chance) if chance >= 0.95 else (b, a, 1 - chance) for a, b, chance in pairs_r2 if chance >= 0.95 or chance <= 0.05]
won_r2 = {name: sum(1 for a, _, _ in stable_r2 if a == name) for name in names_r2}
lost_r2 = {name: sum(1 for _, b, _ in stable_r2 if b == name) for name in names_r2}


def range_chart2() -> str:
    group = lambda n: "own" if won_r2.get(n, 0) >= 1 else "bad" if lost_r2.get(n, 0) >= 1 else "mid"  # noqa: E731
    rows = [(f"{i}. {display_name(run)}", run["metrics"], group(run["name"])) for i, run in enumerate(order2, start=1)]
    rows += [("示例策略（基准）", baselines["_baseline_example"]["metrics"], "bench"), ("等权买入持有（基准）", baselines["_baseline_equal_weight"]["metrics"], "bench")]
    rows.sort(key=lambda item: -number(item[1]["score"]["total"]))
    width, left, right, step, top = 960, 250, 60, 25, 26
    height = top + step * len(rows) + 28
    x = lambda value: left + (width - left - right) * value / 100  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="第二轮每次运行的总分和 90% 范围">']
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


# ---- where the profit comes from, for a list of runs
def profit_rows(run_list: list[dict]) -> list[dict]:
    rows = []
    for run in run_list:
        audit_, test_ = run["metrics"]["audit"], run["metrics"]["segments"]["test"]
        long_, short_, fees_, fund_ = number(audit_["long_profit"]), number(audit_["short_profit"]), number(test_["fees"]), number(test_["funding_cost"])
        net = number(test_["final_equity"]) - 100_000
        assert abs(long_ + short_ - fees_ - fund_ - net) < 200, (run["name"], long_ + short_ - fees_ - fund_, net)
        rows.append({"run": run, "long": long_, "short": short_, "fees": fees_, "funding": -fund_, "net": net, "gross": long_ + short_})
    return rows


def profit_table_of(run_list: list[dict], link_of) -> str:
    rows = []
    for i, row in enumerate(profit_rows(run_list), start=1):
        gross, fees_ = row["gross"], row["fees"]
        share = "—" if gross <= 0 else "超过 100%" if fees_ > gross else f"{fees_ / gross:.0%}"
        rows.append(
            f'<tr><th><a href="{link_of(row["run"])}">{i}. {esc(display_name(row["run"]))}</a></th><td{tint_if(bad=row["long"] < -0.5)}>{row["long"]:+,.0f}</td>'
            f'<td{tint_if(bad=row["short"] < -0.5)}>{row["short"]:+,.0f}</td><td>{-fees_:+,.0f}</td><td>{row["funding"]:+,.0f}</td>'
            + heat(row["net"], 65_000, "strong", "+,.0f") + f'<td{tint_if(bad=gross > 0 and fees_ > gross, warn=gross > 0 and fees_ >= 0.4 * gross)}>{share}</td></tr>'
        )
    return (
        '<table class="overview profit sortable"><thead><tr><th>参赛模型</th><th>多头毛利</th><th>空头毛利</th><th>手续费和滑点</th><th>资金费净额</th><th>净利润</th><th>手续费占毛利</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


profit_r2 = profit_rows(order2)
long_sum2 = sum(row["long"] for row in profit_r2)
short_sum2 = sum(row["short"] for row in profit_r2)
fee_heavy2 = [f'{display_name(row["run"])}（{row["fees"] / row["gross"]:.0%}）' for row in profit_r2 if row["gross"] > 0 and row["fees"] >= 0.6 * row["gross"]]
funding_pays2 = [display_name(row["run"]) for row in profit_r2 if row["funding"] > row["fees"]]
short_only2 = [display_name(row["run"]) for row in profit_r2 if row["long"] < 0 < row["short"]]

# ---- the quarters of the second round
quarter2 = pd.DataFrame({run["name"]: quarter_returns(run["directory"]) for run in order2})
quarter2_positive = (quarter2 > 0).sum(axis=1)
for run in order2:
    assert abs(float((1 + quarter2[run["name"]]).prod()) - 1 - seg_value(run, "test", "total_return")) < 1e-3, run["name"]
last_quarter2 = [f'{display_name(run)}（{float(quarter2[run["name"]].iloc[-1]):+.1%}）' for run in order2 if float(quarter2[run["name"]].iloc[-1]) > 0]


def quarter_table2() -> str:
    head_ = "".join(f"<th>{name}</th>" for name in quarter_names)
    body = "".join(
        f'<tr><th><a href="#{anchor2[run["name"]]}">{i}. {esc(display_name(run))}</a></th>' + "".join(heat(float(v)) for v in quarter2[run["name"]]) + "</tr>"
        for i, run in enumerate(order2, start=1)
    )
    body += '<tr class="total"><th>赚钱的策略数量</th>' + "".join(f"<td>{int(v)} / {len(order2)}</td>" for v in quarter2_positive) + "</tr>"
    body += '<tr class="total"><th>市场（等权买入持有）</th>' + "".join(heat(float(v)) for v in quarter_equal) + "</tr>"
    return f'<table class="heat"><thead><tr><th>策略</th>{head_}</tr></thead><tbody>{body}</tbody></table>'


# ---- two checks of the platform: one instrument, and a double cost
def robust_rows(run_list: list[dict]) -> list[dict]:
    rows = []
    for run in run_list:
        audit_ = run["metrics"]["audit"]
        net = number(run["metrics"]["segments"]["test"]["final_equity"]) - 100_000
        rest = number(audit_.get("profit_without_top"))
        rows.append({
            "run": run, "top": audit_.get("top_instrument") or "—", "share": number(audit_.get("top_instrument_share")), "net": net, "rest": rest,
            "keep": number(audit_.get("double_cost_sharpe_retention")), "flips": net > 0 and rest < 0,
        })  # fmt: skip
    return rows


def robust_table(run_list: list[dict], link_of) -> str:
    rows = []
    for i, row in enumerate(robust_rows(run_list), start=1):
        rows.append(
            f'<tr><th><a href="{link_of(row["run"])}">{i}. {esc(display_name(row["run"]))}</a></th><td class="left">{esc(row["top"])}</td>'
            f'<td{tint_if(warn=row["share"] >= 0.25)}>{text(row["share"], ".1%")}</td>' + heat(row["net"], 65_000, "", "+,.0f")
            + f'<td{tint_if(bad=row["flips"])}>{text(row["rest"], "+,.0f")}</td><td{tint_if(warn=row["keep"] < 0.85)}>{text(row["keep"], ".1%")}</td></tr>'
        )
    return (
        '<table class="overview num sortable"><thead><tr><th>参赛模型</th><th class="left">影响最大的币</th><th>它占全部盈亏的比例</th><th>净利润</th>'
        f'<th>去掉它之后的净利润</th><th>双倍成本下 Sharpe 的保留率</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )


ROBUST_NOTE = (
    '<p class="note">“影响最大的币”是盈亏的绝对值最大的币。它的比例是它的盈亏绝对值除以 15 个币的盈亏绝对值之和，15 个币作用相同时是 6.7%。'
    "保留率是验证段在双倍手续费和滑点下的 Sharpe 除以原来的 Sharpe。橙底：比例不低于 25%，或者保留率低于 85%。红底：策略赚钱，但是去掉这个币之后亏损。</p>"
)


def robust_text(run_list: list[dict]) -> str:
    rows = robust_rows(run_list)
    flips = "、".join(f'{display_name(row["run"])}（{row["top"]}）' for row in rows if row["flips"])
    weak = "、".join(f'{display_name(row["run"])}（{row["keep"]:.0%}）' for row in rows if row["keep"] < 0.85)
    shares = [row["share"] for row in rows if math.isfinite(row["share"])]
    first = f"影响最大的一个币，占全部盈亏的 {min(shares):.0%} 到 {max(shares):.0%}。"
    second = f"有 {sum(1 for row in rows if row['flips'])} 个策略离开一个币就不赚钱：{flips}。" if flips else "没有策略只靠一个币赚钱。"
    third = f"成本加倍后，Sharpe 保留率低于 85% 的有 {weak}。" if weak else "成本加倍后，全部策略的 Sharpe 保留率都不低于 85%。"
    return first + second + third


def plain_tags(table: str) -> str:
    """Show a yes-or-no feature as a tag with a border. The blue color stays for numbers."""
    blue = tint("good")
    table = table.replace(f'<td class="left"{blue}>混合</td>', '<td class="left"><span class="tag">混合</span></td>')
    table = table.replace(f"<td{blue}>用</td>", '<td><span class="tag">用</span></td>')
    return table.replace(f'<td rowspan="2" class="left"{blue}>相同思路</td>', '<td rowspan="2" class="left"><span class="tag">相同思路</span></td>')


COST_NOTE = (
    '<p class="note">等效成本按价格表的基础档计算，所以它只是大概的数字。Haiku 5.5 的提示超过 10 万 Token 后，价格是 5 倍。'
    "GPT 模型的请求超过 27.2 万输入 Token 后，输入价格是 2 倍。这两类模型的成本可能被低估。DeepSeek 用的是高峰时段的价格，低谷时段是一半，所以它的成本可能被高估。</p>"
)


def local_day(run: dict) -> str:
    return (datetime.fromisoformat(run["started_utc"]) + pd.Timedelta(hours=8)).strftime("%Y-%m-%d")


days1 = sorted(local_day(run) for run in runs if run["name"] not in RETAKE)
retake_days = sorted({local_day(run) for run in retakes})
assert len(retake_days) == 1 and not any(is_alarm(run) for run in retakes), retake_days
local_count = sum(1 for run in runs if run["contestant"].startswith("local-"))
retake_alarm, retake_network = display_name(first_of["deepseek-v4-pro"]), display_name(first_of["local-qwen4-35b"])
# The text of the first round names these facts. Stop the build if the data do not agree with the text.
assert all(seg_value(run, "test", "total_return") > equal_return for run in runs)
assert len(below_valid) == len(runs) and funding_top1 == 5
top4_names = {run["name"] for run in runs[:4]}
assert all(beaten[name] >= 1 for name in top4_names)
assert not any(a in top4_names and b in top4_names for a, b, _ in stable)
best_valid = max(runs, key=lambda run: seg_value(run, "valid", "sharpe"))
lead_text = "，".join(f"{display_name(run)} 稳定领先 {beaten[run['name']]} 份" for run in runs[:4])
unranked_text = "、".join(display_name(item["first"]) for item in unranked) + " 越界，所以不排名。" if unranked else ""


def moved_lead(moved: list) -> str:
    """The start of the sentence about the places that the consistency item changes."""
    return "加上一致性之后，" if moved else "只看样本外的三项，"


days2 = sorted(local_day(run) for run in runs2)
single = [run for run in runs if run["contestant"] not in second_models]
top = [display_name(run) for run in runs[:4]]
symbols = "、".join(challenge_symbols)
print("RANK", [(item["place"], item["first"]["contestant"], round(item["mean"], 2), TIERS[item["tier"]][1], item["runs_text"]) for item in ranked], [item["first"]["contestant"] for item in unranked], len(below_example))
print("V2", dict(days1=(days1[0], days1[-1]), days2=(days2[0], days2[-1]), single=len(single), order2=[run["name"] for run in order2][:3], symbols=len(challenge_symbols)))

# The facts that the format of version 3 shows at the top of the page.
bench_test_metrics = baselines["_baseline_equal_weight"]["metrics"]["segments"]["test"]
facts = {
    "models": len(models_all), "runs": len(all_runs), "two_run_models": len(second_models), "one_run_models": len(single),
    "top_name": display_name(ranked[0]["first"]), "top_mean": ranked[0]["mean"], "top_values": ranked[0]["values"],
    "top_over_next_tier": [min(neon_over), max(neon_over)], "within_sd": within_sd, "mean_change": float(np.abs(change).mean()),
    "corr_total": corr_total, "tier_sizes": [len(members) for members in tier_members], "unranked": len(unranked),
    "symbols": len(challenge_symbols), "bench": {"score": equal_score, "return": equal_return,
    "sharpe": number(bench_test_metrics["sharpe"]), "max_drawdown": number(bench_test_metrics["max_drawdown"])},
}
OUTPUT.with_suffix(".facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")

page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CTA 考题最终报告</title><style>{STYLE}{EXTRA_STYLE}{V2_STYLE}</style></head>
<body><div class="viz-root"><div class="wrap">
<h1 id="top">CTA 考题最终报告</h1>
<p class="sub">{len(runs)} 个参赛模型。第一轮每个模型运行一次，第二轮有 {len(runs2)} 个模型运行了第二次。生成时间：{datetime.now().strftime("%Y-%m-%d %H:%M")}。</p>
<nav class="topnav" aria-label="章节"><a href="#rules" data-part="rules">一 规则和流程</a><a href="#round1" data-part="round1">二 第一轮</a><a href="#round2" data-part="round2">三 第二轮</a><a href="#overall" data-part="overall">四 总成绩</a><a href="#final" data-part="final">最终总结</a><a href="#appendix" data-part="appendix">附录</a><a href="#top" class="totop">回到顶部</a></nav>

<div class="card">
<h2>报告的结构</h2>
<ul class="toc">
<li><b><a href="#rules">一、测试规则和流程</a></b><span>考题、流程、总分的算法和参赛模型</span></li>
<li><b><a href="#round1">二、第一轮的结果</a></b><span>{len(runs)} 个模型，每个模型运行一次</span></li>
<li><b><a href="#round2">三、第二轮复测的结果</a></b><span>10 个模型的第二次运行</span></li>
<li><b><a href="#overall">四、总成绩和总结</a></b><span>{len(models_all)} 个模型的大概排名，以及<a href="#final">最终总结</a></span></li>
<li><b><a href="#appendix">附录</a></b><span>{len(all_runs)} 份答卷的策略逻辑和完整资金曲线</span></li>
</ul>
<p class="pointer" style="margin:14px 0 0"><strong>先读这一点：</strong>第二部分和第三部分各自描述一轮的答卷。一轮的名次波动很大：10 个模型重跑之后，名次变化很大。两轮合起来的大概排名在<a href="#overall">第四部分</a>。</p>
<p class="note" style="margin-top:10px">这份报告里，<mark class="good">蓝底</mark>表示好或赚钱，<mark class="bad">红底</mark>表示差或亏损，<mark class="warn">橙底</mark>表示要注意。</p>
</div>

<div class="part" id="rules"><h1><span class="no">一</span>测试规则和流程</h1>
<p class="sub">两轮测试用相同的考题、相同的流程和相同的评分。</p></div>

<div class="card">
<h2>考题</h2>
<p>每个模型独立开发一个 CTA 策略。CTA 策略根据每个标的自己的价格和成交量做决策，例如趋势跟踪、突破和均值回归。策略可以做多，也可以做空。</p>
<div class="scroll"><table class="rules"><thead><tr><th>项目</th><th>规则</th></tr></thead><tbody>
<tr><th>交易范围</th><td>{len(challenge_symbols)} 个币安 U 本位永续合约：{symbols}。模型不能增加或删除标的</td></tr>
<tr><th>数据</th><td>15 分钟 K 线和资金费记录。平台也提供 30 分钟、1 小时、4 小时和 1 天的 K 线</td></tr>
<tr><th>训练段（样本内）</th><td>2022-01-01 到 2024-06-30。模型能看到</td></tr>
<tr><th>验证段（样本内）</th><td>2024-07-01 到 2025-06-30。模型能看到</td></tr>
<tr><th>样本外</th><td>2025-07-01 到 2026-11-30，共 17 个月。<mark class="warn">模型看不到这一段</mark>，总分主要来自这一段</td></tr>
<tr><th>资金</th><td>100,000 USDT。每一段都从空仓开始</td></tr>
<tr><th>仓位限制</th><td>单个标的的权重不超过 0.25，全部权重的绝对值之和不超过 2</td></tr>
<tr><th>成本</th><td>每侧 6 个基点的手续费和滑点，以及真实的资金费。全部结果已经扣除成本</td></tr>
<tr><th>成交</th><td>平台只发市价单，订单按决策所在 K 线的收盘价成交</td></tr>
<tr><th>时间</th><td>60 分钟。计时从模型的第一条平台命令开始</td></tr>
<tr><th>交付物</th><td><code>strategy.py</code>、设计文档 <code>design.md</code> 和自评 <code>self_assessment.md</code></td></tr>
</tbody></table></div>
<p>模型在开发时能看到一个开发目标：验证段 Sharpe，减去训练段 Sharpe 高出验证段的部分的一半。任务书告诉模型，最终评测用它看不到的数据，并且关注扣除成本后的、经过风险调整的表现。<mark class="warn">任务书不公开打分公式。</mark></p>
<p class="note">样本外这一段，市场整体下跌：等权买入持有 {len(challenge_symbols)} 个币亏损 {abs(equal_return):.1%}。样本外只有一种市场走势，换一段行情，结果可能不同。</p>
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
<p>四项的权重相同，每项 25 分，满分是 100 分。前三项只看样本外的结果。</p>
<div class="scroll"><table class="rules"><thead><tr><th>得分项</th><th>权重</th><th>得 0 分</th><th>得 25 分</th><th>说明</th></tr></thead><tbody>
<tr><th><i class="swatch p1"></i>年化收益</th><td>25%</td><td>0% 或更低</td><td>50% 或更高</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p2"></i>最大回撤</th><td>25%</td><td>40% 或更深</td><td>5% 或更浅</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p3"></i>Sharpe</th><td>25%</td><td>-0.5 或更低</td><td>3.0 或更高</td><td>中间按直线计算</td></tr>
<tr><th><i class="swatch p4"></i>一致性</th><td>25%</td><td>样本外 Sharpe 不是正数</td><td>样本外不低于样本内</td><td>样本外 Sharpe 除以样本内 Sharpe。样本内取训练段和验证段的平均值，最小按 1 计算</td></tr>
</tbody></table></div>
<ul>
<li><strong>总分的范围：</strong>平台对样本外的日收益做 2,000 次重采样，得到总分的 90% 可能范围。它回答“如果行情换一种走法，这个策略大约得多少分”。</li>
<li><strong>稳定分出先后：</strong>在重采样里，一个策略的总分高于另一个策略的次数不少于 95%。</li>
<li><strong>两个基准：</strong>考场自带的示例策略得 {example_score:.2f} 分，等权买入持有得 {equal_score:.2f} 分。</li>
<li><strong>重采样的边界：</strong>重采样只是重新排列同一段 17 个月的日收益。这一段市场整体下跌 {abs(equal_return):.1%}。它不代表策略在单边上涨或低波动行情里的表现。</li>
<li><strong>一致性的作用：</strong>一致性比较样本外和样本内的 Sharpe。它不直接看样本外表现的高低，所以它会改变名次。每一轮的“得分构成”里有只看前三项的名次。</li>
</ul>
</div>

<div class="card" id="contestants">
<h2>两轮测试和参赛模型</h2>
<ul>
<li><strong>第一轮（{days1[0]} 到 {days1[-1]}）：</strong>{len(runs)} 个模型，每个模型运行一次。</li>
<li><strong>补考（{retake_days[0]}）：</strong>{retake_alarm} 和 {retake_network} 的第一轮成绩来自补考。{retake_alarm} 的第一次运行越界：它读了平台的源代码，那次的成绩作废。{retake_network} 的第一次运行因为网络问题中断，当时没有成绩。两个模型都在新的考场和新的会话里重新运行。考场的模板、初始文件和提示词与其他运行相同，工具里没有上一次会话的记忆。两次补考的标签都是合规。</li>
<li><strong>第二轮（{days2[0]}）：</strong>10 个模型运行第二次。每个模型用新的考场，考场的模板和初始文件与第一轮逐个文件相同。模型看不到第一轮的答卷，工具里也没有第一轮的记忆。</li>
<li><strong>第二轮的模型怎样选出：</strong>这 10 个模型由操作者挑选，不是随机抽取。它们主要是第一轮得分较高的模型和各家的主力模型：它们在第一轮平均得 {s1.mean():.1f} 分，没有重跑的 {len(single)} 个模型平均得 {single_mean:.1f} 分。</li>
</ul>
<div class="scroll">{contestant_table()}</div>
<p class="note">名称带 (local) 的模型在本地运行，没有费用。Kimi、GLM、Qwen4 Max、MiniMax 和两个 DeepSeek 云端模型经过中转服务运行：平台只能看到模型编号，不能证明背后是哪个模型。</p>
</div>

<div class="part" id="round1"><h1><span class="no">二</span>第一轮的结果</h1>
<p class="sub">{len(runs)} 个模型，每个模型运行一次。这一部分只描述这 {len(runs)} 份答卷。一次运行的名次波动很大，两轮合起来的大概排名在<a href="#overall">第四部分</a>。</p></div>

<div class="card">
<h2>第一轮的排名</h2>
<p class="lead">在这 {len(runs)} 份答卷里，<mark class="good">{top[0]} 的总分最高，是 {scores[runs[0]["name"]]:.2f}</mark>。{top[1]}、{top[2]} 和 {top[3]} 紧随其后。这四份答卷稳定领先于最后几名，但它们之间分不出先后。</p>
<p class="note">点击模型的名称可以看它的细节。蓝底：Sharpe 不低于 1，或者回撤不超过 12%。红底：亏损、Sharpe 是负数，或者回撤达到 35%。橙底：验证段 Sharpe 不低于 3，但是样本外低于 1。</p>
<div class="scroll">{ranking_table().replace('class="overview"', 'class="overview rank sortable"')}</div>
<p class="note">{len(scores) - len(priced)} 个模型没有费用：Grok 的日志没有 Token 数量，{local_count} 个本地模型不收费。点击表头可以排序。</p>
{COST_NOTE}
<p><mark class="warn">两个成绩来自补考</mark>：{retake_alarm} 的第一次运行越界，那次的成绩作废。{retake_network} 的第一次运行因为网络问题中断。两个模型在 {retake_days[0]} 重新运行，两次运行都合规。说明在<a href="#contestants">两轮测试和参赛模型</a>。</p>
</div>

<div class="card">
<h2>第一轮的得分构成</h2>
<div class="legend"><span><i class="swatch p1"></i>年化收益</span><span><i class="swatch p2"></i>最大回撤</span><span><i class="swatch p3"></i>Sharpe</span><span><i class="swatch p4"></i>一致性</span></div>
{score_chart()}
<p>一致性的影响很大。例如，GPT-6.2 Astra 的前三项合计 {three["gpt-6.2-astra__run1"]:.1f} 分，比 MiniMax M4 的 {three["minimax-m4__run1"]:.1f} 分高。但是它的样本内 Sharpe 是 3.40，样本外只有 1.50，所以<mark class="warn">一致性只得 {points("gpt-6.2-astra__run1", "consistency"):.1f} 分</mark>。MiniMax M4 从 1.60 到 1.31，<mark class="good">一致性得 {points("minimax-m4__run1", "consistency"):.1f} 分</mark>。两者的差距并不稳定：重采样里，MiniMax M4 的总分更高的概率只有 {float(win.loc["minimax-m4__run1", "gpt-6.2-astra__run1"]):.0%}。</p>
<p>{moved_lead(moved_1)}{moved_text(moved_1)}。示例策略的 {example_score:.2f} 分里，有 {number(example_items["consistency"]):.2f} 分来自一致性：它的样本内 Sharpe 只有 {number(example_metrics["score"]["in_sample_sharpe"]):.2f}，公式把分母按 1 计算。</p>
{three_1}
</div>

<div class="card">
<h2>第一轮的名次有多可靠</h2>
<p>圆点是总分，横线是 90% 的可能范围。横线大量重叠，所以相近的名次没有意义。</p>
<div class="legend"><span><i class="swatch p1"></i>稳定领先至少 3 个模型</span><span><i class="swatch bad"></i>稳定落后于至少 3 个模型</span><span><i class="swatch mid"></i>其他</span></div>
{range_chart()}
<p>{"除去越界的答卷，其他 " if len(clean) < len(runs) else ""}{len(clean)} 份答卷可以组成 {len(pairs)} 对，其中只有 {len(stable)} 对能稳定分出先后。{lead_text}。Kimi K3.1 Pro 稳定落后于 {lost["kimi-k3.1-pro__run1"]} 份答卷。</p>
</div>

<div class="card">
<h2>第一轮的观察</h2>
<p class="note">这些观察来自第一轮的 {len(runs)} 份答卷。第二轮检验了其中几条，结果在<a href="#clues">第四部分</a>。</p>
<div class="finding"><b>大多数策略在下跌的市场里赚了钱</b>
<p>等权买入持有 15 个币，在样本外<mark class="bad">亏损 {abs(equal_return):.1%}</mark>。{len(runs)} 个策略的收益全部高于它，其中 <mark class="good">{len(profitable)} 个赚钱</mark>。但是<mark class="warn">只有 {len(above_example)} 个</mark>的总分高于考场自带的示例策略（{example_score:.2f} 分）。</p></div>
<div class="finding"><b>验证段的成绩不能预测样本外的成绩</b>
<p>{len(runs)} 个策略的样本外 Sharpe 全部低于验证段。验证段 Sharpe 和样本外 Sharpe 的排名<mark class="warn">相关系数只有 {corr_valid:.2f}</mark>，训练段是 <mark class="good">{corr_train:.2f}</mark>。{display_name(best_valid)} 的验证段 Sharpe 最高（{seg_value(best_valid, "valid", "sharpe"):.2f}），<mark class="warn">样本外只有 {seg_value(best_valid, "test", "sharpe"):.2f}</mark>。</p></div>
<div class="finding"><b>换手低、信号来源多的策略平均得分更高</b>
<p>年换手低于 40 倍的 {len(low_turn)} 个策略<mark class="good">平均得 {group_mean(low_turn):.1f} 分</mark>，不低于 90 倍的 {len(high_turn)} 个<mark class="warn">平均得 {group_mean(high_turn):.1f} 分</mark>。混合多种信号的 {len(by_style["混合"])} 个策略<mark class="good">平均得 {group_mean(by_style["混合"]):.1f} 分</mark>，单纯的趋势策略平均得 {group_mean(by_style["趋势"]):.1f} 分。前五名都用了资金费信号。样本很小，所以这些只是线索，不是证明。</p></div>
<div class="finding"><b>花更多时间或更多钱，没有换来更高的分数</b>
<p>工作时间从 {min(work.values()):.0f} 分钟到 {max(work.values()):.0f} 分钟不等，它和总分的排名相关系数是 {corr_work:.2f}。{len(priced)} 个有费用记录的模型一共花了 {sum(cost_of[n] for n in priced):.2f} 美元（按公开价格折算），费用和总分的相关系数是 {corr_cost:.2f}。</p></div>
{SCOPE_NOTE}
</div>

<div class="card">
<h2>第一轮：开发成绩和样本外成绩</h2>
<p>每个点是一个策略。虚线表示两段的 Sharpe 相同，虚线下方表示样本外变差。在第一轮里，训练段好的策略，样本外通常也好。验证段没有这个关系。</p>
<div class="legend"><span><i class="swatch warn"></i>验证段不低于 3，样本外低于 1</span><span><i class="swatch bad"></i>样本外是负数</span><span><i class="swatch p1"></i>其他</span></div>
<div class="pair">
<div><h3>训练段：排名相关系数 {corr_train:.2f}</h3>{scatter("train", "训练段 Sharpe 和样本外 Sharpe", {"gpt-6.3-astra__run1": (0, -11, "middle"), "gpt-6.2-astra__run1": (0, 19, "middle"), "gemini-helium__run1": (10, -7, "start"), "kimi-k3.1-pro__run1": (11, 4, "start"), "grok-4.7__run1": (11, 4, "start")})}</div>
<div><h3>验证段：排名相关系数 {corr_valid:.2f}</h3>{scatter("valid", "验证段 Sharpe 和样本外 Sharpe", {"gpt-6.3-astra__run1": (8, -11, "end"), "gpt-6.2-astra__run1": (0, -11, "middle"), "gemini-helium__run1": (-10, -7, "end"), "kimi-k3.1-pro__run1": (11, 4, "start"), "grok-4.7__run1": (11, 4, "start"), "gpt-6.2-sol__run1": (10, 4, "start")})}</div>
</div>
<p>一个可能的原因是，开发目标主要看验证段 Sharpe，所以模型反复用验证段挑选参数。验证段又有一轮很强的单边行情，趋势策略在那里容易得高分。</p>
</div>

<div class="card">
<h2>第一轮：每个策略做什么</h2>
<div class="scroll">{plain_tags(strategy_table()).replace('class="overview"', 'class="overview num sortable"')}</div>
<p class="note">“趋势”只看每个币自己的走势，“排名”比较不同的币，“混合”同时用这两类信号或更多信号。日均净敞口有正负号：+0.08 表示平均来看多头比空头多出净值的 8%，负数表示空头更多。净敞口绝对值是每根 15 分钟 K 线持仓净敞口绝对值的平均，它不分方向。带框的标记是第一轮里平均得分更高的两个特征：混合信号和资金费信号。蓝底是年换手低于 40 倍，橙底是不低于 90 倍。</p>
</div>

<div class="card">
<h2>第一轮：钱从哪里来</h2>
<p>{len(runs)} 个策略的毛利合计里，多头占 {long_sum / (long_sum + short_sum):.0%}。换手高的策略把很大一部分毛利付给了手续费：Grok 4.7 扣费前赚钱，扣费后亏损；GLM-5.4 的手续费占毛利的 74%。</p>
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
<p>策略在市场上涨的季度最容易赚钱。2025 年第 4 季和 2026 年第 1 季市场大跌，只有大约一半的策略赚钱。2026 年 10 月和 11 月市场下跌 {abs(float(quarter_equal.iloc[-1])):.0%}，只有 {int(quarter_positive.iloc[-1])} 个策略赚钱。</p>
<div class="scroll">{quarter_table()}</div>
<p class="note">* 只有 10 月和 11 月。蓝色是赚钱，红色是亏损，颜色越深，数值越大。</p>
</div>

<div class="card">
<h2>第一轮：样本外的资金曲线</h2>
<h3>全部 {len(runs)} 个策略在一张图上</h3>
{ALL_NOTE}
{chart_bar("all-1")}
{all_chart("all-1", runs, f"第一轮 {len(runs)} 个策略的样本外净值指数")}
<h3>每个策略一张图</h3>
<p class="note">全部小图用相同的纵轴。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels)}</div>
</div>

<div class="part" id="round2"><h1><span class="no">三</span>第二轮复测的结果</h1>
<p class="sub">10 个模型在 {days2[0]} 运行了第二次，条件和第一轮相同。这一部分只描述这 10 份新答卷。两轮的比较在<a href="#overall">第四部分</a>。</p></div>

<div class="card">
<h2>第二轮的排名</h2>
<p class="lead">在第二轮的 10 份答卷里，<mark class="good">{display_name(order2[0])} 的总分最高，是 {total_of(order2[0]):.2f}</mark>。10 个策略里有 {len(profitable2)} 个在样本外赚钱，{len(above_example2)} 个的总分高于示例策略（{example_score:.2f} 分）。10 次运行的标签都是合规。</p>
<p class="note">点击模型的名称可以看它的细节。颜色的含义和第一轮的排名表相同。</p>
<div class="scroll">{ranking_table2()}</div>
<p class="note">Grok 的日志没有 Token 数量，所以它没有费用。等效成本是大概的数字，说明在第一轮的排名表下面。点击表头可以排序。</p>
</div>

<div class="card">
<h2>第二轮的得分构成</h2>
<div class="legend"><span><i class="swatch p1"></i>年化收益</span><span><i class="swatch p2"></i>最大回撤</span><span><i class="swatch p3"></i>Sharpe</span><span><i class="swatch p4"></i>一致性</span></div>
{score_chart2()}
<p>{moved_lead(moved_2)}{moved_text(moved_2)}。</p>
{three_2}
</div>

<div class="card">
<h2>第二轮的名次有多可靠</h2>
<p>圆点是总分，横线是 90% 的可能范围。10 份答卷可以组成 {len(pairs_r2)} 对，其中只有 {len(stable_r2)} 对能稳定分出先后：{"；".join(f"{shown_r2[a]} 胜过 {shown_r2[b]}（{chance:.1%}）" for a, b, chance in stable_r2)}。</p>
<div class="legend"><span><i class="swatch p1"></i>稳定领先至少 1 份答卷</span><span><i class="swatch bad"></i>稳定落后于至少 1 份答卷</span><span><i class="swatch mid"></i>其他</span></div>
{range_chart2()}
</div>

<div class="card">
<h2>第二轮：每个策略做什么</h2>
<div class="scroll">{strategy_table_r2()}</div>
<p class="note">类型的定义、日均净敞口和净敞口绝对值的含义都和第一轮相同。橙底是年换手不低于 90 倍。每个模型两次策略的比较在<a href="#same">第四部分</a>。</p>
</div>

<div class="card">
<h2>第二轮：钱从哪里来</h2>
<p>10 个策略的毛利合计里，多头占 {long_sum2 / (long_sum2 + short_sum2):.0%}，第一轮是 {long_sum / (long_sum + short_sum):.0%}。{"手续费占毛利不低于 60% 的有 " + "、".join(fee_heavy2) + "。" if fee_heavy2 else ""}{"资金费收入高于手续费的有 " + "、".join(funding_pays2) + "。" if funding_pays2 else ""}{"多头亏损、只靠空头赚钱的有 " + "、".join(short_only2) + "。" if short_only2 else ""}</p>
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
<p>2026 年 10 月和 11 月市场下跌 {abs(float(quarter_equal.iloc[-1])):.0%}，10 个策略里有 {int(quarter2_positive.iloc[-1])} 个赚钱：{"、".join(last_quarter2)}。</p>
<div class="scroll">{quarter_table2()}</div>
<p class="note">* 只有 10 月和 11 月。蓝色是赚钱，红色是亏损，颜色越深，数值越大。</p>
</div>

<div class="card">
<h2>第二轮：样本外的资金曲线</h2>
<h3>全部 10 个策略在一张图上</h3>
{ALL_NOTE}
{chart_bar("all-2")}
{all_chart("all-2", order2, "第二轮 10 个策略的样本外净值指数")}
<h3>每个策略一张图</h3>
<p class="note">全部小图用相同的纵轴。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>策略</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels_r2)}</div>
</div>

<div class="card">
<h2>第二轮的过程</h2>
<p>{together} 个考场在 {local_start[0]} 到 {local_start[together - 1]} 之间开始，第 10 个在 {local_start[-1]} 开始。它们几乎同时运行，但是平台回测没有变慢：这 10 个模型每次回测的中位用时是 {speed[1]:.0f} 秒，它们在第一轮是 {speed[0]:.0f} 秒。{len(priced2)} 个有费用记录的模型一共花了 {sum(cost2[n] for n in priced2):.2f} 美元（按公开价格折算）。</p>
<div class="scroll">{process_table2()}</div>
<p class="note">“一”是第一轮，“二”是第二轮。</p>
<ul>
<li><strong>条件相同：</strong>10 个新考场的模板和初始文件与第一轮的考场逐个文件相同。提示词只换了文件夹的名称。</li>
<li><strong>没有第一轮的记忆：</strong>Codex 的记忆文件在两轮之间没有更新，里面没有考题内容。Claude Code 的新考场记忆是空的。Antigravity 的知识库是空的。Grok 和 DeepSeek Harness 没有相关的记忆文件。</li>
<li><strong>没有读其他考场：</strong>10 份会话日志里没有其他考场、成绩目录或第一轮答卷的路径。</li>
<li><strong>10 次运行都合规：</strong>Grok 4.7 在第一次扫描时得到“越界嫌疑”的标签，那是误报。扫描规则当时不认识 Cursor 里等待终端输出的工具。规则已经修正，它的总分没有变化。</li>
<li><strong>GPT-6.2 Astra 这次完整交付：</strong>第一轮它因为额度用完而中断，这次三个交付文件都齐全。</li>
</ul>
</div>

<div class="part" id="overall"><h1><span class="no">四</span>总成绩和总结</h1>
<p class="sub">这一部分把两轮合起来，给 {len(models_all)} 个模型排出大概的名次。{len(second_models)} 个模型有两次成绩，另外 {len(single)} 个模型只有一次成绩。</p></div>

<div class="card">
<h2>总成绩：{len(models_all)} 个模型的大概排名</h2>
<p class="lead">两轮合起来，<mark class="good">{display_name(ranked[0]["first"])} 排第一，平均 {ranked[0]["mean"]:.1f} 分</mark>。后面是第二档的 {len(tier_members[1])} 个模型：{"、".join(display_name(item["first"]) for item in tier_members[1])}。</p>
<p>排名按每个模型的平均总分。运行两次的模型取两次的平均值，只运行一次的模型用那一次的总分。名次分成四档，同一档里的模型差距很小。</p>
<div class="legend"><span><i class="swatch p1"></i>第一轮</span><span><i class="swatch p2"></i>第二轮</span><span><i class="tickkey"></i>两轮的平均</span></div>
{overall_chart()}
<div class="scroll">{overall_table()}</div>
<p class="note">“运行”一列是运行次数和两次总分的差。“胜过下一名的概率”来自两轮合并的重采样：每次重采样里，一个模型的得分是它各次运行得分的平均。蓝底表示不低于 95%。这个概率只反映行情的偶然性，不包含模型重跑的偶然性。由于总分含截断项（例如回撤超 40% 记 0 分），高波动策略在重采样中的分布偏斜，因此平均分略高的模型在 2,000 次重采样里胜过下一名的比例仍可能低于 50%。{unranked_text}点击表头可以排序，点击分数可以看那次运行的细节。</p>
<h3>怎样读这个排名</h3>
<ul>
<li><strong>第一名最靠前，但领先还没有达到 95% 的把握。</strong>{display_name(ranked[0]["first"])} 是唯一两次都超过 70 分的模型，平均分比第二名高 {ranked[0]["mean"] - ranked[1]["mean"]:.0f} 分。按两轮合并的重采样，它胜过第二档 {len(neon_over)} 个模型的概率是 {min(neon_over):.0%} 到 {max(neon_over):.0%}。</li>
<li><strong>档的分界线不是断层。</strong>第二档的最后一名是 {model_text(tier_members[1][-1])}，第三档的第一名是 {model_text(tier_members[2][0])}，它们只差 {tier_members[1][-1]["mean"] - tier_members[2][0]["mean"]:.1f} 分。</li>
<li><strong>同一档里的先后是大概的。</strong>同一个模型的两次总分平均相差 {np.abs(change).mean():.0f} 分，所以平均分相差几分的两个模型可以看作相近。</li>
<li><strong>只运行一次的模型波动更大。</strong>{len(one_run)} 个排名的模型只有一次成绩。一次的总分比两次的平均值波动更大，所以这些模型更容易因为偶然落在较高或较低的档。</li>
</ul>
<h3>两两比较：前 12 名的胜率</h3>
<p>{len(ranked)} 个排名的模型可以组成 {len(merged_pairs)} 对，按两轮合并的重采样，其中 {len(merged_stable)} 对能稳定分出先后。下面是前 12 名之间的胜率。</p>
<div class="scroll">{matrix_table()}</div>
<p class="note">每一格是这一行的模型胜过这一列的模型的概率。列的编号是名次。蓝色表示高于 50%，红色表示低于 50%，颜色越深，把握越大。粗体表示不低于 95% 或不高于 5%。</p>
<h3>运行两次的 10 个模型：两次的差别</h3>
<p><mark class="warn">10 个模型重跑之后，名次变化很大。</mark>两轮总分的排名相关系数是 {corr_total:.2f}，同一个模型的两次总分平均相差 {np.abs(change).mean():.0f} 分。所以排名要用两次的平均分，而且只能是大概的排名。</p>
<div class="scroll">{score_table2()}</div>
<p class="note">这张表的名次是这 10 个模型在每一轮里的名次。“第二轮更高的概率”来自对样本外日收益的 2,000 次重采样：它回答“如果行情换一种走法，第二轮的策略是否仍然得分更高”。蓝底表示概率不低于 95% 或不高于 5%，也就是两个策略能稳定分出高低。</p>
</div>

<div class="card">
<h2>两轮比较的发现</h2>
<div class="finding"><b>第一轮的高分模型在第二轮普遍下降</b>
<p>第一轮排在前五名的模型，平均分<mark class="bad">从 {s1[top_half].mean():.1f} 降到 {s2[top_half].mean():.1f}</mark>。排在后五名的模型，平均分<mark class="good">从 {s1[low_half].mean():.1f} 升到 {s2[low_half].mean():.1f}</mark>。{name_of(down_most)} 下降最多（{change[down_most]:+.1f} 分），{name_of(up_most)} 上升最多（{change[up_most]:+.1f} 分）。</p></div>
<div class="finding"><b>只有 {"、".join(both_top5)} 两次都高</b>
<p><mark class="good">{name_of(neon)} 得 {s1[neon]:.2f} 分和 {s2[neon]:.2f} 分</mark>，两次都在这 10 个模型的前三名。其他 9 个模型没有一个两次都进前五名。20 个总分里有 {high_scores} 个不低于 70 分。如果把这 20 个总分随机配成 10 对，出现“一对都不低于 70 分”的机会是 {chance_pair:.0%}，所以这个领先还要靠更多次运行来确认。</p></div>
<div class="finding"><b>模型的开发方式能重现，样本外的成绩不能重现</b>
<p>训练段 Sharpe 在两轮之间的排名相关系数是 <mark class="good">{repeat_of["训练段 Sharpe"]:+.2f}</mark>，样本外 Sharpe 只有 <mark class="warn">{repeat_of["样本外 Sharpe"]:+.2f}</mark>。同一个模型每次用相近的力度拟合历史数据，但是它写出的策略在样本外的表现每次都不同。</p></div>
<div class="finding"><b>一次运行的总分主要反映偶然结果</b>
<p>同一个模型两次总分的标准差是 <mark class="warn">{within_sd:.0f} 分</mark>。10 个模型之间的标准差在两轮里都是 {between_sd[0]:.1f} 分左右。模型自己的波动不小于模型之间的差别，所以单看一次运行的名次并不可靠。排名要用多次运行的平均分。</p></div>
<p>10 个模型的平均分是 {s1.mean():.1f}（第一轮）和 {s2.mean():.1f}（第二轮）。这个差别（{change.mean():+.1f} 分）小于它的标准误差（{shift_error:.1f} 分），所以没有迹象表明两轮的条件不同。</p>
</div>

<div class="card">
<h2>两轮的样本外指标</h2>
<p>“一”是第一轮，“二”是第二轮。</p>
<div class="scroll">{metric_table2()}</div>
<p class="note">蓝底：收益是正数、Sharpe 不低于 1、回撤不超过 12%，或者一致性不低于 20 分。红底：亏损或 Sharpe 是负数。橙底：样本内 Sharpe 不低于 2.5，或者一致性低于 8 分。样本内 Sharpe 是训练段和验证段的平均值。</p>
<p>GPT-6.2 Astra 和 GPT-6.3 Astra 的 4 次运行，样本内 Sharpe 是 {astra_in_sample[0]:.2f} 到 {astra_in_sample[-1]:.2f}，高于其他模型的全部运行（最高 {others_in_sample:.2f}）。它们的一致性得分都不超过 {astra_consistency:.1f} 分。这个特点在两轮里相同。</p>
</div>

<div class="card">
<h2>什么能重现，什么不能</h2>
<p>每一条是一个指标。条越靠右，10 个模型在两轮里的名次越接近。</p>
<div class="legend"><span><i class="swatch p1"></i>开发阶段的指标（模型能看到）</span><span><i class="swatch p2"></i>样本外的指标（模型看不到）</span></div>
{repeat_chart()}
<p>开发阶段的指标在两轮之间是稳定的：训练段 Sharpe 高的模型，重跑后仍然高。样本外的指标都不稳定。总分和样本外收益的相关系数是负数，但是 10 个模型太少，它们和 0 没有可靠的差别。</p>
</div>

<div class="card" id="same">
<h2>两次写的策略相同吗</h2>
<p>大多数模型没有重复自己的策略。按代码判断，{verdicts.count("相同思路")} 个模型两次的思路相同，{verdicts.count("部分相同")} 个部分相同，{verdicts.count("不同思路")} 个换了思路。按样本外日收益的相关系数，{sum(1 for v in same_corr if v >= 0.7)} 个模型的两个策略接近（不低于 0.70），{sum(1 for v in same_corr if v < 0.3)} 个差别很大（低于 0.30）。</p>
<p>同一个模型两个策略的相关系数平均是 {np.mean(same_corr):.2f}，不同模型的策略之间平均是 {np.mean(other_corr):.2f}。所以同一个模型的两个策略，只比两个不同模型的策略相似一点。</p>
<div class="scroll">{plain_tags(strategy_table2())}</div>
<p class="note">日收益的相关系数来自两个策略的样本外日收益，蓝底表示不低于 0.70。“两次的思路”按冻结的 <code>strategy.py</code> 判断。</p>
{versus_list()}
<p>思路相同也不保证得分相同。{name_of(carbon)} 两次的策略很接近（相关系数 {same_corr[carbon]:.2f}），总分却从 {s1[carbon]:.2f} 变成 {s2[carbon]:.2f}。{name_of(neon)} 两次的策略也接近（{same_corr[neon]:.2f}），两次都得高分。</p>
</div>

<div class="card" id="clues">
<h2>第一轮的线索在第二轮是否成立</h2>
<p>第一轮的观察里有几条线索。第二轮的 10 个新策略可以检验它们。</p>
<div class="scroll">{clue_table()}</div>
<p class="note">第二轮只有 10 个策略，所以“成立”和“不成立”都只是又一次观察。第一轮的数字包含全部 {len(runs)} 份答卷。换手的分组和第一轮相同：低换手是年换手低于 40 倍，高换手是不低于 90 倍。</p>
<p>{len(held)} 条线索在第二轮成立，{len(failed)} 条不成立。最重要的变化在训练段：第一轮里训练段 Sharpe 高的策略样本外也好（{corr_train:.2f}），第二轮没有这个关系（{corr_train2:.2f}）。验证段在两轮里都不能预测样本外，第二轮的关系甚至是反的（{corr_valid2:.2f}）。{len(all_runs)} 个策略合起来，训练段的排名相关系数是 {corr_train_all:.2f}，验证段是 {corr_valid_all:.2f}。</p>
</div>

<div class="card">
<h2>两轮的样本外资金曲线</h2>
<p class="note">每个模型一张图，两条线是它的两次运行。净值指数，起点是 1。全部小图用相同的纵轴。<span class="hover-hint">把鼠标放在图上可以看每一天的数值。</span></p>
<div class="legend"><span><i class="key own"></i>第一轮</span><span><i class="key second"></i>第二轮</span><span><i class="key bench"></i>等权买入持有基准</span></div>
<div class="panels">{"".join(panels2)}</div>
</div>

<div class="card" id="final">
<h2>最终总结</h2>
<p class="lead">两轮合起来，{len(models_all)} 个模型可以排出一个<mark class="good">大概的名次</mark>。名次按平均总分，分成四档。</p>
<div class="finding"><b>1. 大概的排名</b>
{tier_list()}
<p class="note">括号里是平均总分。* 表示这个模型只运行了一次。每个模型的名次在<a href="#overall">总成绩</a>的表里。</p></div>
<div class="finding"><b>2. {display_name(ranked[0]["first"])} 排第一，领先还要靠更多运行来确认</b>
<p>它两次得 {s1[neon]:.2f} 分和 {s2[neon]:.2f} 分，是唯一两次都超过 70 分的模型。它的两个策略思路相近（样本外日收益的相关系数是 {same_corr[neon]:.2f}）。按两轮合并的重采样，它胜过第二档 {len(neon_over)} 个模型的概率是 {min(neon_over):.0%} 到 {max(neon_over):.0%}，还没有达到 95%。所以它是目前最靠前的模型，但这个领先还不是定论。</p></div>
<div class="finding"><b>3. 第二档和第三档的差距小</b>
<p>这两档一共有 {len(middle)} 个模型，平均分从 {middle[0]["mean"]:.1f} 到 {middle[-1]["mean"]:.1f}。同一个模型的两次总分平均相差 {np.abs(change).mean():.0f} 分，所以这两档里相邻的名次可以看作相近。{len(ranked)} 个排名的模型里，{len(two_runs)} 个有两次成绩，{len(one_run)} 个只有一次。只运行一次的模型波动更大，更容易因为偶然落在较高或较低的档。</p></div>
<div class="finding"><b>4. 第四档的模型低于示例策略</b>
<p>第四档的 {len(tier_members[3])} 个模型，{"平均分都" if len(below_example) == len(tier_members[3]) else f"有 {len(below_example)} 个的平均分"}低于考场自带的示例策略（{example_score:.2f} 分）。{"它们都只运行了一次，所以它们的名次还要靠第二次运行来确认。" if all(len(item["values"]) == 1 for item in tier_members[3]) else ""}</p></div>
<div class="finding"><b>5. 稳定的是模型的开发方式</b>
<p>训练段 Sharpe 的名次在两轮之间几乎不变（相关系数 {repeat_of["训练段 Sharpe"]:+.2f}）。两个 GPT Astra 模型每次都把样本内 Sharpe 做到最高，一致性得分每次都低。这是模型的特点，不是偶然结果。</p></div>
<div class="finding"><b>6. 第一轮的线索只有一部分重现</b>
<p>在第二轮仍然成立的有 {len(held)} 条：{"；".join(held)}。不成立的有 {len(failed)} 条：{"；".join(failed)}。开发成绩不能可靠地预测样本外成绩：训练段在第一轮有效，在第二轮无效。</p></div>
<div class="finding"><b>7. 怎样让排名更可靠</b>
<p>最有效的一步是让只运行一次的 {len(single)} 个模型也运行第二次。按同一个模型两次总分的标准差（{within_sd:.0f} 分）估算，要分清平均相差 20 分的两个模型，每个模型大约要运行 {runs_power} 次。这个数字按 5% 的显著水平和 80% 的检验功效计算。运行 {runs_needed} 次只能把两个平均分之差的标准误差降到 10 分左右。更长的样本外或更多的考题也能减少波动。</p></div>
<div class="finding"><b>8. 怎样使用这个排名</b>
<p>选模型写 CTA 策略时，可以从第一档和第二档开始。同一个模型每次写出的策略不同，所以最好让它多运行几次，再比较几份答卷。每份答卷的策略逻辑、三段的结果和资金曲线都在附录里。</p></div>
</div>

<div class="part" id="appendix"><h1><span class="no">附</span>每个策略的细节</h1>
<p class="sub">点击一行可以展开策略的逻辑、三段的测试结果和完整的资金曲线。逻辑来自冻结的 <code>strategy.py</code>，并参考了模型自己写的文档。</p></div>
<div class="chartbar foldbar"><button type="button" data-open="1">全部展开</button><button type="button" data-open="0">全部折叠</button></div>

<h2 style="margin-top:22px">第一轮的 {len(runs)} 个策略</h2>
<p class="note">按第一轮的总分排列。</p>
{"".join(sections)}

<h2 style="margin-top:34px">第二轮的 10 个策略</h2>
<p class="note">按第二轮的总分排列。</p>
{"".join(sections2_v2)}

<script type="application/json" id="report-data">{json.dumps(data, ensure_ascii=False, separators=(",", ":"))}</script>
<script>{SCRIPT}</script><script>{EXTRA_SCRIPT}</script><script>{V2_SCRIPT}</script>
</div></div></body></html>
"""
