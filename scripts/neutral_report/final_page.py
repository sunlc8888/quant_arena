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
