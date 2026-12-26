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
            + heat(t_return, 0.30, "strong") + f'<td{tint_if(t_sharpe >= 1, t_sharpe < 0)}>{t_sharpe:.2f}</td><td{tint_if(t_drop >= -0.12, t_drop <= -0.35)}>{t_drop:.1%}</td>'
            + f'<td>{seg_value(run, "train", "sharpe"):.2f}</td><td{tint_if(warn=v_sharpe >= 3 and t_sharpe < 1)}>{v_sharpe:.2f}</td>'
            + f'<td>{text(work2[name], ".0f")}</td><td>{text(cost2[name], ".2f")}</td><td class="labels">{pills(run)}</td></tr>'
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
        '<table class="overview rank sortable"><thead><tr><th>#</th><th>参赛模型</th><th>总分</th>'
        "<th>样本外收益</th><th>样本外 Sharpe</th><th>最大回撤</th><th>训练段 Sharpe</th><th>验证段 Sharpe</th><th>分钟</th><th>美元</th><th>标签</th></tr></thead>"
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def score_chart2() -> str:
    rows = [(f"{i}. {display_name(run)}", run["metrics"]["score"]) for i, run in enumerate(order2, start=1)]
    rows += [(title, baselines[name]["metrics"]["score"]) for name, title in BASELINE_ROWS]
    rows.sort(key=lambda item: -number(item[1]["total"]))
    width, left, right, step, top = 960, 250, 60, 27, 8
    height, unit = top + step * len(rows) + 26, (width - left - right) / 100
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="第二轮每个总分由四项组成">']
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
        for number_, (key, _) in enumerate(ITEMS, start=1):
            value = parts_of[key]
            if value * unit > 0.5:
                parts.append(f'<rect class="part p{number_}" x="{x:.1f}" y="{y + 4}" width="{max(0.5, value * unit - 2):.1f}" height="{step - 9}" rx="2"/>')
            if value >= 4.5:
                parts.append(f'<text class="partname" x="{x + (value * unit - 2) / 2:.1f}" y="{y + 17}" text-anchor="middle">{value:.1f}</text>')
            x += value * unit
        parts.append(f'<text class="endlabel" x="{x + 7:.1f}" y="{y + 17}">{number(item["total"]):.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


def strategy_table_r2() -> str:
    rows = "".join(
        strategy_row(run, f"#{anchor2[run['name']]}", f"{i}. {esc(display_name(run))}", low_turn2, high_turn2, funding2) for i, run in enumerate(order2, start=1)
    )
    return f'<table class="overview num sortable">{STRATEGY_HEAD}<tbody>{rows}</tbody></table>'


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
        f'<td>✓</td><td>{"✓" if run["contestant"] in second_models else "—"}</td></tr>'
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
TIERS = ((45, "第一档", "平均 45 分以上"), (30, "第二档", "30 到 45 分"), (15, "第三档", "15 到 30 分"), (-1000, "第四档", "15 分以下"))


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
                if is_low and value < 8:
                    # A label at the left of a point near zero is on the name of the row. Put it above the point.
                    parts.append(f'<text class="pointname" x="{x(value):.1f}" y="{y - 10}" text-anchor="middle">{value:.1f}</text>')
                    continue
                parts.append(f'<text class="pointname" x="{x(value) + (-11 if is_low else 11):.1f}" y="{y + 4}" text-anchor="{"end" if is_low else "start"}">{value:.1f}</text>')
        parts.append(f'<text class="endlabel" x="{width - right + 20}" y="{y + 4}">{item["mean"]:.2f}</text></g>')
    return f'<figure class="chart plain">{"".join(parts)}</svg><div class="tip" hidden></div></figure>'


# ---- the merged comparison of the models: for each resample, the score of a model is the mean of its runs
merged, merged_counts = board_data.participant_win_probability(board_runs, show_alarm=True)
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


def runs_for_power(sd: float, gap: float, alpha: float = 0.05, power: float = 0.80) -> int:
    """The runs of each model that a two-sample t test needs to find a gap between two mean totals."""
    from scipy.stats import nct
    from scipy.stats import t as t_dist

    for count in range(2, 500):
        freedom, shift = 2 * count - 2, gap / (sd * math.sqrt(2 / count))
        limit = t_dist.ppf(1 - alpha / 2, freedom)
        if 1 - nct.cdf(limit, freedom, shift) + nct.cdf(-limit, freedom, shift) >= power:
            return count
    raise ValueError("The gap is too small for 500 runs.")


runs_power = runs_for_power(within_sd, 20)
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
    rows += [(title, baselines[name]["metrics"], "bench") for name, title in BASELINE_ROWS]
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
        share = "—" if gross <= 0 else f"{fees_ / gross:.0%}"
        rows.append(
            f'<tr><th><a href="{link_of(row["run"])}">{i}. {esc(display_name(row["run"]))}</a></th><td{tint_if(bad=row["long"] < -0.5)}>{row["long"]:+,.0f}</td>'
            f'<td{tint_if(bad=row["short"] < -0.5)}>{row["short"]:+,.0f}</td><td>{-fees_:+,.0f}</td><td>{row["funding"]:+,.0f}</td>'
            + heat(row["net"], 30_000, "strong", "+,.0f") + f'<td{tint_if(bad=gross > 0 and fees_ > gross, warn=gross > 0 and fees_ >= 0.4 * gross)}>{share}</td></tr>'
        )
    return (
        '<table class="overview profit sortable"><thead><tr><th>参赛模型</th><th>多头毛利</th><th>空头毛利</th><th>手续费和滑点</th><th>资金费净额</th><th>净利润</th><th>手续费占毛利</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


profit_r2 = profit_rows(order2)
long_sum2 = sum(row["long"] for row in profit_r2)
short_sum2 = sum(row["short"] for row in profit_r2)
fee_heavy2 = [f'{display_name(row["run"])}（{row["fees"] / row["gross"]:.0%}）' for row in profit_r2 if row["gross"] > 0 and row["fees"] >= 0.6 * row["gross"]]
funding_pays2 = [row for row in profit_r2 if row["funding"] > row["fees"]]
funding_pays2_text = ""
if funding_pays2:
    funding_pays2_text = "资金费收入高于手续费的有 " + "、".join(
        f'{display_name(row["run"])}（资金费净额 {row["funding"]:+,.0f} USDT，手续费 {row["fees"]:,.0f} USDT）' for row in funding_pays2
    ) + "。"
    losers = [row for row in funding_pays2 if row["net"] < 0]
    if losers:
        funding_pays2_text += "但是 " + "、".join(
            f'{display_name(row["run"])} 的多空毛利合计是 {row["gross"]:+,.0f} USDT，净利润是 {row["net"]:+,.0f} USDT' for row in losers
        ) + "。资金费收入没有抵消两侧的亏损。"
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
            f'<td{tint_if(warn=row["share"] >= 0.25)}>{text(row["share"], ".1%")}</td>' + heat(row["net"], 30_000, "", "+,.0f")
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
    weak = "、".join(f'{display_name(row["run"])}（{row["keep"]:.1%}）' for row in rows if row["keep"] < 0.85)
    shares = [row["share"] for row in rows if math.isfinite(row["share"])]
    first = f"影响最大的一个币，占全部盈亏的 {min(shares):.0%} 到 {max(shares):.0%}。"
    second = f"有 {sum(1 for row in rows if row['flips'])} 个策略离开一个币就不赚钱：{flips}。" if flips else "没有策略只靠一个币赚钱。"
    third = f"成本加倍后，Sharpe 保留率低于 85% 的有 {weak}。" if weak else "成本加倍后，全部策略的 Sharpe 保留率都不低于 85%。"
    return first + second + third


def plain_tags(table: str) -> str:
    """Show a yes-or-no feature as a tag with a border. The blue color stays for numbers."""
    blue = tint("good")
    return table.replace(f'<td rowspan="2" class="left"{blue}>相同思路</td>', '<td rowspan="2" class="left"><span class="tag">相同思路</span></td>')




def utc_range(run: dict) -> str:
    start = datetime.fromisoformat(run["started_utc"])
    end = datetime.fromisoformat(run["telemetry"]["last_utc"].replace("Z", "+00:00"))
    return f"{start:%H:%M} 到 {end:%H:%M}"


def deepseek_text(off_peak: bool) -> str:
    """The DeepSeek runs in one price range: the name, the round, the hours in UTC, and the cost in the table."""
    return "、".join(
        f'{display_name(run)}（第{"一" if run.get("run") != 2 else "二"}轮，UTC {utc_range(run)}，表里是 {number(run["telemetry"]["equivalent_cost_usd"]):.2f} 美元）'
        for run in deepseek_runs if (peak_of[run["name"]] == 0.0) == off_peak
    )


assert deepseek_text(True) and deepseek_text(False), "The cost note needs a DeepSeek run in each price range."
assert all(run.get("run") != 2 for run in deepseek_runs if peak_of[run["name"]] == 0.0), "The cost note says that the off-peak runs are in the first round."
COST_NOTE = (
    '<p class="note">等效成本按价格表的基础档计算，所以它只是大概的数字。Haiku 5.5 的提示超过 10 万 Token 后，价格是 5 倍。'
    "GPT 模型的请求超过 27.2 万输入 Token 后，输入价格是 2 倍。这两类模型的成本可能被低估。</p>"
    '<p class="note">DeepSeek 的价格分两档：工作日的 UTC 01:00 到 04:00 和 06:00 到 10:00 是高峰时段，其余是低谷时段，低谷价格是一半。平台按高峰价格计算。'
    f"在低谷时段运行的有 {deepseek_text(True)}，它们的实际成本大约是表里的一半。在高峰时段运行的有 {deepseek_text(False)}，表里的数字不用调整。"
    f"按低谷价格计算，第一轮的总费用是 {sum(cost_low[n] for n in priced):.2f} 美元（表里合计 {sum(cost_of[n] for n in priced):.2f} 美元），"
    f"费用和总分的排名相关系数是 {corr_cost_low:.2f}（按表里的数字是 {corr_cost:.2f}）。</p>"
)


def local_day(run: dict) -> str:
    return (datetime.fromisoformat(run["started_utc"]) + pd.Timedelta(hours=8)).strftime("%Y-%m-%d")


days1 = sorted(local_day(run) for run in runs)
days2 = sorted(local_day(run) for run in runs2)
single = [run for run in runs if run["contestant"] not in second_models]
top = [display_name(run) for run in runs[:4]]
symbols = "、".join(challenge_symbols)
print("RANK", [(item["place"], item["first"]["contestant"], round(item["mean"], 2), TIERS[item["tier"]][1], item["runs_text"]) for item in ranked], [item["first"]["contestant"] for item in unranked], len(below_example))
print("V2", dict(days1=(days1[0], days1[-1]), days2=(days2[0], days2[-1]), single=len(single), order2=[run["name"] for run in order2][:3], symbols=len(challenge_symbols)))

