#!/usr/bin/env python3
"""Build the combined Quant Arena report: reports/quant_arena_champion_report.html.

Title: 谁是量化世一模：21款大模型巅峰对决

Reads directly from:
  - ~/quant_arena_results/crypto_cta_v1
  - ~/quant_arena_results/crypto_neutral_v1
  - challenges/crypto_cta_v1.yaml, challenges/crypto_neutral_v1.yaml
  - arena/judge/scoring.py, arena/judge/labels.py, arena/board_data.py
  - reports/cta_final_report_v3.html & reports/neutral_final_report_v2.html
    (ONLY to reuse the verified one-line strategy type & core description strings).

Does NOT modify any existing report, result, or platform code.
"""

from __future__ import annotations

import html as htmllib
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.stats import spearmanr

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from arena.board_data import _pair_table, as_number, sample_scores, work_minutes
from arena.judge import labels as judge_labels
from arena.judge.scoring import ANNUAL_RETURN, CONSISTENCY, MAX_DRAWDOWN, SCORING_VERSION, SHARPE, in_sample_sharpe

RESULTS_ROOT = Path.home() / "quant_arena_results"
CTA_HTML_SRC = REPO / "reports" / "cta_final_report_v3.html"
NEU_HTML_SRC = REPO / "reports" / "neutral_final_report_v2.html"
OUT_HTML = REPO / "reports" / "quant_arena_champion_report.html"

PEAK_HOURS = ((1, 4), (6, 10))
QUARTER_BUCKETS = [
    ("2025-07", "2025-09", "2025Q3"),
    ("2025-10", "2025-12", "2025Q4"),
    ("2026-01", "2026-03", "2026Q1"),
    ("2026-04", "2026-06", "2026Q2"),
    ("2026-07", "2026-09", "2026Q3"),
    ("2026-10", "2026-11", "2026Q4*"),
]


def esc(s: object) -> str:
    return htmllib.escape(str(s), quote=True)


def model_family(name: str) -> str:
    n = name.lower()
    if "gemini" in n:
        return "gemini"
    if any(k in n for k in ("fable", "opus", "sonnet", "haiku")):
        return "claude"
    if "gpt" in n:
        return "gpt"
    if "deepseek" in n:
        return "deepseek"
    return "other"


def is_alarm_run(run: dict) -> bool:
    # After the 2026-12-26 CTA reruns, zero runs are excluded from ranking.
    # For Neutral, local-muse-1.5-30b__run1 was manually reviewed (only read docs before timer) and stays ranked.
    return False


def is_deepseek_run(run: dict) -> bool:
    return str(run.get("model_id") or "").startswith("deepseek") and math.isfinite(as_number((run.get("telemetry") or {}).get("equivalent_cost_usd")))


def peak_share(run: dict) -> float:
    tel = run.get("telemetry") or {}
    first, last = tel.get("first_utc"), tel.get("last_utc")
    if not first or not last:
        return 1.0
    s = datetime.fromisoformat(first.replace("Z", "+00:00"))
    e = datetime.fromisoformat(last.replace("Z", "+00:00"))
    mins = pd.date_range(s, e, freq="1min")
    if len(mins) == 0:
        mins = [s]
    inside = [m.weekday() < 5 and any(lo <= m.hour < hi for lo, hi in PEAK_HOURS) for m in mins]
    return sum(inside) / len(inside)


def load_challenge(cid: str) -> tuple[dict[str, dict], dict[str, dict]]:
    root = RESULTS_ROOT / cid
    runs: dict[str, dict] = {}
    baselines: dict[str, dict] = {}
    for p in sorted(root.glob("*/run.json")):
        rj = json.loads(p.read_text(encoding="utf-8"))
        mj = json.loads((p.parent / "metrics.json").read_text(encoding="utf-8"))
        rj["metrics"] = mj
        rj["directory"] = str(p.parent)
        rj["challenge"] = cid
        if rj.get("baseline"):
            baselines[rj["name"]] = rj
        else:
            runs[rj["name"]] = rj
    return runs, baselines


def extract_strat_cores(html_path: Path) -> dict[tuple[str, int], tuple[str, str]]:
    """Extract {(display_model, run_num): (type, core_desc)} from existing verified report HTML."""
    src = html_path.read_text(encoding="utf-8")
    res: dict[tuple[str, int], tuple[str, str]] = {}
    for m in re.finditer(r'<table class="overview num sortable">(.*?)</table>', src, re.S):
        tb = m.group(1)
        if "策略的核心" not in tb:
            continue
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tb, re.S)[1:]
        rnd = 1 if len(rows) > 15 else 2
        for tr in rows:
            cs = [htmllib.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<(?:th|td)[^>]*>(.*?)</(?:th|td)>", tr, re.S)]
            disp = re.sub(r"^\d+\.\s*", "", cs[0])
            res[(disp, rnd)] = (cs[1], cs[2])
    return res


def load_daily_equity(run: dict, segment: str = "test") -> tuple[list[str], np.ndarray]:
    eq = pd.read_parquet(Path(run["directory"]) / "segments" / segment / "equity.parquet")
    ts = pd.to_datetime(eq["ts"], utc=True)
    days = [(t - pd.Timedelta(days=1)).strftime("%Y-%m-%d") for t in ts]
    vals = eq["equity"].to_numpy(dtype="float64")
    return days, vals / vals[0]


def signed_daily_net_exposure(run: dict) -> float:
    eq = pd.read_parquet(Path(run["directory"]) / "segments/test/equity.parquet")
    pos = pd.read_parquet(Path(run["directory"]) / "segments/test/positions.parquet")
    w = pos["weight"].to_numpy(dtype="float64").reshape(len(eq), -1)[1:]
    return float(w.sum(axis=1).mean())


def quarter_returns(run: dict) -> list[float]:
    eq = pd.read_parquet(Path(run["directory"]) / "segments/test/equity.parquet")
    ts = pd.to_datetime(eq["ts"], utc=True)
    days = (ts - pd.Timedelta(days=1)).iloc[1:].dt.strftime("%Y-%m").to_numpy()
    v = eq["equity"].to_numpy(dtype="float64")
    rets = v[1:] / v[:-1] - 1.0
    out = []
    for s_m, e_m, _ in QUARTER_BUCKETS:
        mask = (days >= s_m) & (days <= e_m)
        out.append(float(np.prod(1.0 + rets[mask]) - 1.0))
    return out


def fmt_signed_zero_pct(val_frac: float, digits: int = 2) -> str:
    pct = val_frac * 100.0
    if abs(pct) < 0.5 * (10.0 ** (-digits)):
        return f"{0.0:.{digits}f}%"
    return f"{pct:+.{digits}f}%"


def fmt_money(val: float) -> str:
    return f"{val:+,.0f}"


def color_bg(kind: str, strength: float = 0.22) -> str:
    if kind == "blue":
        return f"background:rgba(37,125,224,{strength:.3f})"
    if kind == "orange":
        return f"background:rgba(240,160,0,{strength:.3f})"
    if kind == "red":
        return f"background:rgba(220,60,61,{strength:.3f})"
    return ""


def heat_bg(val: float, scale: float) -> str:
    if not math.isfinite(val) or abs(val) < 1e-6:
        return ""
    alpha = min(0.46, max(0.05, abs(val) / scale * 0.44))
    rgb = "37,125,224" if val > 0 else "220,60,61"
    return f"background:rgba({rgb},{alpha:.3f})"


def prob_bg(p: float) -> str:
    dist = abs(p - 0.5)
    if dist < 0.015:
        return ""
    alpha = min(0.46, max(0.04, dist / 0.5 * 0.46))
    rgb = "37,125,224" if p > 0.5 else "220,60,61"
    return f"background:rgba({rgb},{alpha:.3f})"


def display_label(run: dict) -> tuple[str, str, str]:
    """Return (pill_class, short_text, tooltip_or_empty) following operator-confirmed policies."""
    name = run["name"]
    raw = run.get("labels") or []
    if name in ("deepseek-v4-pro__run1", "local-qwen4-35b__run1") and run["challenge"] == "crypto_cta_v1":
        if name == "deepseek-v4-pro__run1":
            return "ok", "合规*", "2026-12-26 补考合规（旧越界运行 5.57 已移出）"
        return "ok", "合规*", "2026-12-26 补考合规"
    if name == "local-muse-1.5-30b__run1" and run["challenge"] == "crypto_neutral_v1":
        return "warn", "越界（已核对）", "平台原始标签：🚨 越界嫌疑（仅读任务书，未读数据）"
    if name == "gpt-6.2-astra__run1" and run["challenge"] == "crypto_cta_v1":
        return "ok", "合规*", "平台原始标签：⚠️ 额度中断、⚠️ 交付物缺失（策略完整通过回测）"
    if name == "gpt-6.2-astra__run2" and run["challenge"] == "crypto_neutral_v1":
        return "ok", "合规*", "平台原始标签：⚠️ 额度中断、⚠️ 交付物缺失（策略完整通过 3 次回测）"
    if raw == ["⚠️ 档位不符"]:
        real_eff = ((run.get("telemetry") or {}).get("efforts_by_model") or {}).get(run.get("model_id"), ["?"])
        return "ok", "合规*", f"平台原始标签：⚠️ 档位不符（登记 {run.get('effort')}，实际 {'/'.join(real_eff)}）"
    if raw == ["✅ 完全合规"]:
        return "ok", "合规", ""
    return "warn", "、".join(raw), "平台原始标签：" + "、".join(raw)


def real_effort(run: dict) -> str:
    if (run.get("labels") or []) == ["⚠️ 档位不符"]:
        effs = ((run.get("telemetry") or {}).get("efforts_by_model") or {}).get(run.get("model_id"))
        if effs:
            return "/".join(effs)
    return str(run.get("effort") or "—")


def run_id_slug(run: dict) -> str:
    tag = "cta" if run["challenge"] == "crypto_cta_v1" else "neu"
    return f"arc-{tag}-{run['name']}"


def build_svg_all_curves(
    chart_id: str,
    title: str,
    runs_list: list[dict],
    bench_key: str,
    bench_end: float,
    ymin: float,
    ymax: float,
) -> str:
    """Build lightweight interactive multi-curve SVG frame (paths rendered dynamically from report-data)."""
    w, h = 980, 390
    x0, x1, y0, y1 = 50, 720, 22, 354

    def sy(v: float) -> float:
        return y0 + (ymax - v) / (ymax - ymin) * (y1 - y0)

    # Sorted by score for mode='score' top-4, by final equity for mode='equity' top-4
    scored = sorted(runs_list, key=lambda r: -r["metrics"]["score"]["total"])
    score_rank = {r["name"]: i + 1 for i, r in enumerate(scored[:4])}
    by_eq = sorted(runs_list, key=lambda r: -r["metrics"]["segments"]["test"]["final_equity"])
    eq_rank = {r["name"]: i + 1 for i, r in enumerate(by_eq[:4])}

    # Build entries: benchmark + all runs ordered by final equity descending for right labels
    entries = []
    for r in by_eq:
        ch_short = "CTA" if r["challenge"] == "crypto_cta_v1" else "中性"
        key = f"{ch_short}:{r['name']}"
        end_v = r["metrics"]["segments"]["test"]["final_equity"] / 100000.0
        lbl = f"{r['model']} R{r['run']}"
        entries.append((key, lbl, end_v, score_rank.get(r["name"], 0), eq_rank.get(r["name"], 0), False))
    entries.append((bench_key, "等权买入持有", bench_end, 0, 0, True))
    entries.sort(key=lambda e: -e[2])

    # Avoid label collisions on right side
    min_gap = 12.6 if len(entries) <= 24 else 10.6
    target_ys = [min(y1 + 2, max(y0 + 4, sy(e[2]))) for e in entries]
    label_ys = target_ys[:]
    for i in range(1, len(label_ys)):
        if label_ys[i] - label_ys[i - 1] < min_gap:
            label_ys[i] = label_ys[i - 1] + min_gap
    if label_ys[-1] > h - 10:
        shift = label_ys[-1] - (h - 10)
        label_ys = [y - shift for y in label_ys]
        for i in range(len(label_ys) - 2, -1, -1):
            if label_ys[i + 1] - label_ys[i] < min_gap:
                label_ys[i] = label_ys[i + 1] - min_gap

    # Grid lines
    grid_parts = []
    step = 0.25 if (ymax - ymin) <= 1.25 else (0.5 if (ymax - ymin) <= 2.6 else 1.0)
    tick = math.ceil(ymin / step) * step
    while tick <= ymax + 1e-6:
        yy = sy(tick)
        cls = "base" if abs(tick - 1.0) < 1e-6 else "grid"
        grid_parts.append(f'<line class="{cls}" x1="{x0}" x2="{x1}" y1="{yy:.1f}" y2="{yy:.1f}"/>')
        grid_parts.append(f'<text class="tick" x="{x0 - 8}" y="{yy + 4:.1f}" text-anchor="end">{tick:g}</text>')
        tick += step

    # X axis ticks (hardcoded trading month marks matching 519 days: 2025-06-30..2026-11-30)
    x_marks = [(1, "2025-07"), (93, "2025-10"), (185, "2026-01"), (275, "2026-04"), (366, "2026-07"), (458, "2026-10")]
    for idx, txt_m in x_marks:
        xx = x0 + (x1 - x0) * idx / 518.0
        grid_parts.append(f'<line class="xtick" x1="{xx:.1f}" x2="{xx:.1f}" y1="{y1}" y2="{y1 + 5}"/>')
        grid_parts.append(f'<text class="tick" x="{xx:.1f}" y="{y1 + 19}" text-anchor="middle">{txt_m}</text>')

    lines_svg = []
    labels_svg = []
    keys = []
    names = []
    for k_idx, (key, lbl, end_v, sr, er, is_bm) in enumerate(entries):
        keys.append(key)
        names.append(lbl)
        if is_bm:
            cls = "sline bm"
            lcls = "lab bm"
        else:
            cls = f"sline{' c' + str(sr) + ' col' if sr else ''}"
            lcls = f"lab{' c' + str(sr) + ' col' if sr else ''}"
        lines_svg.append(f'<path class="{cls}" data-key="{k_idx}" data-s="{sr}" data-e="{er}" d=""/>')
        ly = label_ys[k_idx]
        ty = target_ys[k_idx]
        lead = f'<path class="lead" d="M{x1:.1f},{ty:.1f} L{x1 + 8:.1f},{ly:.1f}"/>' if abs(ly - ty) > 2.5 else ""
        fs = 10.2 if len(entries) > 24 else 11.0
        labels_svg.append(
            f'<g class="{lcls}" data-key="{k_idx}">{lead}'
            f'<circle class="dotk" cx="{x1 + 12}" cy="{ly:.1f}" r="3"/>'
            f'<text x="{x1 + 19}" y="{ly + 3.5:.1f}" style="font-size:{fs}px">{esc(lbl)} {end_v:.2f}</text></g>'
        )

    cfg = {
        "keys": keys,
        "names": names,
        "order": list(range(len(entries))),
        "w": w,
        "x0": x0,
        "x1": x1,
        "y0": y0,
        "y1": y1,
        "ymin": ymin,
        "ymax": ymax,
    }
    return (
        f'<div class="chartbar" data-chart="{chart_id}">'
        '<button type="button" data-mode="score" class="on">按总分前 4 名着色</button>'
        '<button type="button" data-mode="equity">按期末净值前 4 名着色</button>'
        '<button type="button" class="clear" hidden>取消全部锁定</button>'
        "</div>"
        f'<div class="lockbar" data-lockbar="{chart_id}" hidden></div>'
        f'<figure class="all" id="{chart_id}" data-mode="score">'
        f'<svg viewBox="0 0 {w} {h}" tabindex="0" role="img" aria-label="{esc(title)}">'
        f'{"".join(grid_parts)}'
        f'<line class="axis" x1="{x0}" x2="{x0}" y1="{y0}" y2="{y1}"/>'
        f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>'
        f'<g class="lines">{"".join(lines_svg)}</g>'
        f'{"".join(labels_svg)}'
        f'<line class="cross" x1="{x0}" x2="{x0}" y1="{y0}" y2="{y1}" visibility="hidden"/>'
        '<circle class="adot" cx="0" cy="0" r="4.5" visibility="hidden"/>'
        "</svg>"
        '<div class="tip" hidden></div>'
        f'<script type="application/json">{json.dumps(cfg, ensure_ascii=False)}</script>'
        "</figure>"
    )


def build_quadrant_svg(dual: list[dict]) -> str:
    """Interactive scatter plot: X = CTA avg score, Y = Neutral avg score."""
    w, h = 920, 440
    x0, x1, y0, y1 = 62, 875, 28, 384
    xmin, xmax = 0.0, 82.0
    ymin, ymax = -2.0, 56.0
    cta_med = float(np.median([r["c_avg"] for r in dual]))
    neu_med = float(np.median([r["n_avg"] for r in dual]))

    def sx(v: float) -> float:
        return x0 + (v - xmin) / (xmax - xmin) * (x1 - x0)

    def sy(v: float) -> float:
        return y0 + (ymax - v) / (ymax - ymin) * (y1 - y0)

    parts = []
    # Quadrant subtle shading (top-right = all-rounder)
    qx, qy = sx(cta_med), sy(neu_med)
    parts.append(f'<rect x="{qx:.1f}" y="{y0}" width="{x1 - qx:.1f}" height="{qy - y0:.1f}" fill="rgba(37,99,235,0.06)"/>')
    parts.append(f'<text class="qlabel" x="{x1 - 10}" y="{y0 + 18}" text-anchor="end">双题强（全能象限）</text>')
    parts.append(f'<text class="qlabel" x="{x0 + 10}" y="{y0 + 18}" text-anchor="start">中性偏强 / CTA 偏弱</text>')
    parts.append(f'<text class="qlabel" x="{x1 - 10}" y="{y1 - 10}" text-anchor="end">CTA 偏强 / 中性偏弱</text>')
    parts.append(f'<text class="qlabel" x="{x0 + 10}" y="{y1 - 10}" text-anchor="start">双题偏弱</text>')

    # Grid
    for gx in range(0, 81, 10):
        xx = sx(gx)
        parts.append(f'<line class="grid" x1="{xx:.1f}" x2="{xx:.1f}" y1="{y0}" y2="{y1}"/>')
        parts.append(f'<text class="tick" x="{xx:.1f}" y="{y1 + 18}" text-anchor="middle">{gx}</text>')
    for gy in range(0, 55, 10):
        yy = sy(gy)
        parts.append(f'<line class="grid" x1="{x0}" x2="{x1}" y1="{yy:.1f}" y2="{yy:.1f}"/>')
        parts.append(f'<text class="tick" x="{x0 - 8}" y="{yy + 4:.1f}" text-anchor="end">{gy}</text>')

    # Median lines
    parts.append(f'<line class="medline" x1="{qx:.1f}" x2="{qx:.1f}" y1="{y0}" y2="{y1}"/>')
    parts.append(f'<line class="medline" x1="{x0}" x2="{x1}" y1="{qy:.1f}" y2="{qy:.1f}"/>')
    parts.append(f'<text class="tick" x="{qx + 4:.1f}" y="{y0 + 12}" text-anchor="start">CTA 中位 {cta_med:.1f}</text>')
    parts.append(f'<text class="tick" x="{x0 + 6}" y="{qy - 5:.1f}" text-anchor="start">中性中位 {neu_med:.1f}</text>')

    # Axis labels
    parts.append(f'<text class="tick" x="{(x0 + x1) / 2:.1f}" y="{h - 10}" text-anchor="middle">CTA 有效均分（满分 100）</text>')
    parts.append(f'<text class="tick" transform="translate(18,{(y0 + y1) / 2:.1f}) rotate(-90)" text-anchor="middle">中性有效均分（满分 100）</text>')

    # Tier colors
    t_color = {1: "var(--c1)", 2: "var(--c3)", 3: "var(--warn)", 4: "var(--mid)"}
    # Custom smart label offsets to eliminate overlaps among crowded models
    label_offsets = {
        "DeepSeek V4 Pro 0813": (9, -4, "start"),
        "Qwen4 35B (local)": (-9, -7, "end"),
        "Gemini Neon": (-9, -9, "end"),
        "GPT-6.2 Astra": (0, -11, "middle"),
        "Sonnet 5.6": (9, -7, "start"),
        "Fable 5.2": (9, 13, "start"),
        "GPT-6.3 Astra": (-9, 12, "end"),
        "Grok 4.7": (9, 10, "start"),
        "Opus 5.6": (-9, -6, "end"),
        "Gemini Helium": (0, 15, "middle"),
        "Gemini Carbon": (9, 4, "start"),
        "Muse 1.5 30B (local)": (-9, -7, "end"),
        "Qwen4 Max": (9, 3, "start"),
        "GPT-6.2 Sol": (-9, 12, "end"),
        "GPT-6.1 Terra": (10, -8, "start"),
        "MiniMax M4": (10, 11, "start"),
        "DeepSeek V4.1 Flash 1214": (-9, 4, "end"),
        "DeepSeek V4.1 Flash 1214 (local)": (-10, 4, "end"),
        "Kimi K3.1 Pro": (9, 3, "start"),
        "GLM-5.4": (9, 6, "start"),
        "Haiku 5.5": (-9, -6, "end"),
    }
    for r in dual:
        cx, cy = sx(r["c_avg"]), sy(r["n_avg"])
        col = t_color[r["tier"]]
        rad = 6.5 if r["c_runs"] == 2 and r["n_runs"] == 2 else 5.0
        tip = (
            f"{r['disp']}（第 {r['rank']} 名 · 第{('一二三四')[r['tier']-1]}档）\n"
            f"双题均分 {r['raw_avg']:.2f}｜CTA {r['c_avg']:.2f}（{r['c_runs']}次）｜中性 {r['n_avg']:.2f}（{r['n_runs']}次）"
        )
        dx, dy, anchor = label_offsets.get(r["disp"], (8, 4, "start"))
        short = (
            r["disp"]
            .replace("DeepSeek V4.1 Flash 1214", "DS V4.1F")
            .replace("DeepSeek V4 Pro 0813", "DS V4 Pro")
            .replace(" (local)", "(本)")
        )
        parts.append(
            f'<g class="mark" data-tip="{esc(tip)}" data-x="{cx:.1f}" data-y="{cy:.1f}" data-x0="{x0}" data-y1="{y1}">'
            f'<circle class="qdot" cx="{cx:.1f}" cy="{cy:.1f}" r="{rad}" fill="{col}" stroke="var(--surface-1)" stroke-width="2"/>'
            f'<text class="pointname" x="{cx + dx:.1f}" y="{cy + dy:.1f}" text-anchor="{anchor}">{esc(short)}</text>'
            "</g>"
        )

    return (
        '<figure class="chart plain quad">'
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="双题均分象限散点图">'
        f'{"".join(parts)}'
        f'<line class="axis" x1="{x0}" x2="{x0}" y1="{y0}" y2="{y1}"/>'
        f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>'
        "</svg>"
        '<div class="tip" hidden></div>'
        "</figure>"
    )


def build_repro_svg(cta_repro: list[tuple[str, float]], neu_repro: list[tuple[str, float]]) -> str:
    """Side-by-side paired horizontal bar chart comparing R1-vs-R2 Spearman reproducibility."""
    w, h = 920, 355
    x0, x1, y0, y1 = 195, 865, 28, 315
    row_h = (y1 - y0) / len(cta_repro)

    def sx(v: float) -> float:
        return x0 + (v + 0.6) / 1.6 * (x1 - x0)

    zx = sx(0.0)
    parts = []
    for tick in (-0.5, 0.0, 0.5, 1.0):
        xx = sx(tick)
        cls = "base" if tick == 0.0 else "grid"
        parts.append(f'<line class="{cls}" x1="{xx:.1f}" x2="{xx:.1f}" y1="{y0}" y2="{y1}"/>')
        parts.append(f'<text class="tick" x="{xx:.1f}" y="{y1 + 18}" text-anchor="middle">{tick:+.1f}</text>')
    parts.append(f'<text class="tick" x="{(x0 + x1) / 2:.1f}" y="{h - 6}" text-anchor="middle">两轮之间 Spearman 排名相关系数（+1 完全一致，0 无关系）</text>')

    for i, ((lbl, cv), (_, nv)) in enumerate(zip(cta_repro, neu_repro)):
        ym = y0 + (i + 0.5) * row_h
        parts.append(f'<text class="rowname" x="{x0 - 12}" y="{ym + 4:.1f}" text-anchor="end">{esc(lbl)}</text>')
        for off, val, cls, tag in [(-7, cv, "c1", "CTA"), (5, nv, "c3", "中性")]:
            x_a, x_b = min(zx, sx(val)), max(zx, sx(val))
            bw = max(1.5, x_b - x_a)
            tip = f"{lbl} · {tag} 两轮相关系数 {val:+.2f}"
            parts.append(
                f'<g class="mark" data-tip="{esc(tip)}">'
                f'<rect x="{x_a:.1f}" y="{ym + off - 4:.1f}" width="{bw:.1f}" height="8.5" rx="2.5" fill="var(--{cls})"/>'
                f'<text class="tick" x="{(x_b + 5) if val >= 0 else (x_a - 5):.1f}" y="{ym + off + 3.5:.1f}" '
                f'text-anchor="{"start" if val >= 0 else "end"}">{val:+.2f}</text></g>'
            )
    return (
        '<figure class="chart plain">'
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="两轮重现性对比图">'
        f'{"".join(parts)}'
        "</svg>"
        '<div class="tip" hidden></div>'
        "</figure>"
    )


def build_challenge_rank_table(runs_list: list[dict], cores: dict[tuple[str, int], tuple[str, str]], is_neutral: bool) -> str:
    """Compact high-density per-challenge sortable table combining metrics, exposure, profit & robustness."""
    tid = "tbl-neu" if is_neutral else "tbl-cta"
    rows = []
    ordered = sorted(runs_list, key=lambda r: -r["metrics"]["score"]["total"])
    for idx, r in enumerate(ordered, 1):
        m = r["metrics"]
        t = m["segments"]["test"]
        tr_s = m["segments"]["train"]["sharpe"]
        va_s = m["segments"]["valid"]["sharpe"]
        iss = in_sample_sharpe(tr_s, va_s)
        a = m["audit"]
        sc = m["score"]["total"]
        gross = a["long_profit"] + a["short_profit"]
        fee_ratio = (a["fees"] / gross * 100.0) if gross > 0 else math.nan
        top_sym = a["top_instrument"]
        top_pnl = next((x["net_profit"] for x in a["instrument_profit"] if x["symbol"] == top_sym), 0.0)
        arrow = "↑" if top_pnl >= 0 else "↓"
        net_p = t["final_equity"] - 100000.0
        wo_top = a["profit_without_top"]
        dc = a["double_cost_sharpe_retention"] * 100.0
        signed_ne = signed_daily_net_exposure(r)
        abs_ne = t["net_exposure"]
        typ, core = cores.get((r["model"], int(r["run"])), ("—", "—"))
        p_cls, p_txt, p_tip = display_label(r)
        lbl_html = f'<span class="pill {p_cls}"' + (f' title="{esc(p_tip)}"' if p_tip else "") + f">{esc(p_txt)}</span>"
        ret_bg = heat_bg(t["total_return"], 0.45)
        sh_bg = color_bg("blue" if t["sharpe"] >= 1.0 else ("red" if t["sharpe"] < 0 else ""))
        mdd_limit = -0.12 if is_neutral else -0.15
        mdd_bad = -0.30 if is_neutral else -0.35
        mdd_bg = color_bg("blue" if t["max_drawdown"] >= mdd_limit else ("red" if t["max_drawdown"] <= mdd_bad else ""))
        fee_bg = color_bg("red" if (math.isfinite(fee_ratio) and fee_ratio >= 100) else ("orange" if (math.isfinite(fee_ratio) and fee_ratio >= 40) else ""))
        wo_bg = color_bg("red" if (net_p > 0 and wo_top < 0) else "")
        dc_bg = color_bg("orange" if (math.isfinite(dc) and dc < 85) else "")
        ne_bg = color_bg("orange" if (is_neutral and abs_ne > 0.05) else "")
        fee_txt = f"{fee_ratio:.0f}%" if math.isfinite(fee_ratio) else "—"
        fee_ds = f"{fee_ratio:.2f}" if math.isfinite(fee_ratio) else ""
        dc_txt = f"{dc:.1f}%" if math.isfinite(dc) else "—"
        dc_ds = f"{dc:.2f}" if math.isfinite(dc) else ""
        slug = run_id_slug(r)
        rows.append(
            f'<tr data-fam="{model_family(r["model"])}" data-rnd="{r["run"]}">'
            f'<td data-sort="{idx}">{idx}</td>'
            f'<th><a href="#{slug}">{esc(r["model"])}</a> <span class="rtag">R{r["run"]}</span></th>'
            f'<td class="strong score-cell" style="--p:{sc:.1f}%" data-sort="{sc:.2f}">{sc:.2f}</td>'
            f'<td style="{ret_bg}" data-sort="{t["total_return"]*100:.2f}">{t["total_return"]*100:+.1f}%</td>'
            f'<td style="{sh_bg}" data-sort="{t["sharpe"]:.3f}">{t["sharpe"]:.2f}</td>'
            f'<td style="{mdd_bg}" data-sort="{t["max_drawdown"]*100:.2f}">{t["max_drawdown"]*100:.1f}%</td>'
            f'<td data-sort="{iss:.3f}">{iss:.2f}</td>'
            f'<td class="left" title="{esc(core)}"><span class="tag">{esc(typ)}</span></td>'
            f'<td data-sort="{t["turnover"]:.1f}">{t["turnover"]:.1f}</td>'
            f'<td data-sort="{signed_ne*100:.3f}">{fmt_signed_zero_pct(signed_ne, 2)}</td>'
            f'<td style="{ne_bg}" data-sort="{abs_ne*100:.3f}">{abs_ne*100:.2f}%</td>'
            f'<td data-sort="{t["beta"]:.3f}">{t["beta"]:+.2f}</td>'
            f'<td style="{fee_bg}" data-sort="{fee_ds}">{fee_txt}</td>'
            f'<td style="{wo_bg}" title="剔除 {top_sym} 后净利 {wo_top:+,.0f} USDT" data-sort="{a["top_instrument_share"]*100:.1f}">{top_sym}{arrow} {a["top_instrument_share"]*100:.0f}%</td>'
            f'<td style="{dc_bg}" data-sort="{dc_ds}">{dc_txt}</td>'
            f'<td class="labels">{lbl_html}</td>'
            "</tr>"
        )
    return (
        f'<div class="scroll"><table class="overview rank compact-wide sortable" id="{tid}">'
        "<thead><tr>"
        "<th>#</th><th>参赛模型</th><th>总分</th><th>收益</th><th>Sharpe</th><th>回撤</th><th>样本内Sh</th>"
        '<th class="left">类型</th><th>换手×</th><th>日均净</th><th>|净敞口|</th><th>Beta</th>'
        "<th>费/毛利</th><th>最大币</th><th>2×留存</th><th data-nosort>标签</th>"
        "</tr></thead>"
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def build_quarter_table(runs_list: list[dict], bm_run: dict) -> str:
    rows = []
    ordered = sorted(runs_list, key=lambda r: -r["metrics"]["score"]["total"])
    wins = [0] * len(QUARTER_BUCKETS)
    for idx, r in enumerate(ordered, 1):
        qs = quarter_returns(r)
        tds = []
        for qi, qv in enumerate(qs):
            if qv > 0:
                wins[qi] += 1
            tds.append(f'<td style="{heat_bg(qv, 0.35)}" data-sort="{qv*100:.2f}">{qv*100:+.1f}%</td>')
        rows.append(
            f'<tr><th><a href="#{run_id_slug(r)}">{idx}. {esc(r["model"])}</a> <span class="rtag">R{r["run"]}</span></th>{"".join(tds)}</tr>'
        )
    win_tds = "".join(f"<td>{w} / {len(ordered)}</td>" for w in wins)
    bm_qs = quarter_returns(bm_run)
    bm_tds = "".join(f'<td style="{heat_bg(qv, 0.45)}">{qv*100:+.1f}%</td>' for qv in bm_qs)
    hdr_qs = "".join(f"<th>{q[2]}</th>" for q in QUARTER_BUCKETS)
    return (
        f'<div class="scroll"><table class="heat sortable"><thead><tr><th>答卷</th>{hdr_qs}</tr></thead>'
        f'<tbody>{"".join(rows)}'
        f'<tr class="total"><th>盈利答卷数</th>{win_tds}</tr>'
        f'<tr class="total"><th>等权买入持有基准</th>{bm_tds}</tr>'
        "</tbody></table></div>"
    )


def build_archive_html(all_runs: list[dict], cta_cores: dict, neu_cores: dict) -> str:
    items = []
    for r in all_runs:
        is_neu = r["challenge"] == "crypto_neutral_v1"
        ch_code = "neu" if is_neu else "cta"
        ch_label = "中性" if is_neu else "CTA"
        cores = neu_cores if is_neu else cta_cores
        typ, core = cores.get((r["model"], int(r["run"])), ("—", "—"))
        m = r["metrics"]
        segs = m["segments"]
        sc = m["score"]["total"]
        it = m["score"]["items"]
        nf = m["score"]["neutral_factor"]
        sr = m["score_range"]
        t_ret = segs["test"]["total_return"]
        t_sh = segs["test"]["sharpe"]
        t_mdd = segs["test"]["max_drawdown"]
        p_cls, p_txt, p_tip = display_label(r)
        wm = work_minutes(r)
        cost = as_number((r.get("telemetry") or {}).get("equivalent_cost_usd"))
        ds_note = ""
        if is_deepseek_run(r):
            ps = peak_share(r)
            ds_note = "（低谷时段，实际约为一半）" if ps == 0.0 else ("（高峰时段，未高估）" if ps == 1.0 else "")
        cost_str = (f"${cost:.2f}{ds_note}" if math.isfinite(cost) else "无记录（本地/Cursor）")
        bt = r.get("backtests", 0)
        btp = r.get("backtests_passed", bt)
        bt_str = f"{bt} 次" if btp == bt else f"{bt} 次（{btp} 通过）"
        sp_path = Path(r["directory"]) / "room" / "strategy.py"
        sp_txt = sp_path.read_text(encoding="utf-8", errors="replace") if sp_path.is_file() else ""
        m_iv = re.search(r'rebalance_interval\s*=\s*["\']([^"\']+)["\']', sp_txt)
        iv_str = m_iv.group(1) if m_iv else "—"
        bt_str = f"{iv_str} / {bt_str}"
        trials = m["audit"].get("trials")
        trials_str = f"{trials:,}" if isinstance(trials, (int, float)) else "—"
        if r["name"] == "gpt-6.2-astra__run2" and is_neu:
            trials_str = "无自评文件"
        elif r["name"] == "gpt-6.2-astra__run1" and not is_neu:
            trials_str = "无自评文件"
        grok_note = "（日志无时间戳，按文件修改时间计）" if r["model"] == "Grok 4.7" else ""
        nf_note = f" × 中性折扣 {nf:.3f}" if abs(nf - 1.0) > 1e-6 else ""
        raw_lbl = "、".join(r.get("labels") or [])
        note_html = f'<div class="runnote{" alarm" if is_alarm_run(r) else ""}">{esc(p_tip)}</div>' if p_tip else ""

        def seg_row(label: str, fn) -> str:
            vals = [fn(segs[s]) for s in ("train", "valid", "test")]
            return f"<tr><th>{label}</th><td>{vals[0]}</td><td>{vals[1]}</td><td>{vals[2]}</td></tr>"

        tbl = (
            '<div class="scroll"><table class="results">'
            "<thead><tr><th>指标</th><th>训练段</th><th>验证段</th><th>样本外</th></tr></thead><tbody>"
            + seg_row("总收益", lambda s: f"{s['total_return']*100:+.1f}%")
            + seg_row("年化收益", lambda s: f"{s['annual_return']*100:+.1f}%")
            + seg_row("Sharpe", lambda s: f"{s['sharpe']:.2f}")
            + seg_row("最大回撤", lambda s: f"{s['max_drawdown']*100:.1f}%")
            + seg_row("年换手（倍）", lambda s: f"{s['turnover']:.1f}")
            + seg_row("15m 平均绝对净敞口", lambda s: f"{s['net_exposure']*100:.2f}%")
            + seg_row("平均总敞口", lambda s: f"{s['gross_exposure']:.2f}")
            + seg_row("对等权基准 Beta", lambda s: f"{s['beta']:+.3f}")
            + seg_row("手续费与滑点（USDT）", lambda s: f"{s['fees']:,.0f}")
            + seg_row("资金费净额（正=收到）", lambda s: f"{-s['funding_cost']:+,.0f}")
            + seg_row("期末净值（USDT）", lambda s: f"{s['final_equity']:,.0f}")
            + "</tbody></table></div>"
        )
        ret_cls = "b-pos" if t_ret > 0 else "b-neg"
        search_blob = f"{r['model']} {ch_label} R{r['run']} {typ} {core} {raw_lbl} {p_txt}".lower()
        items.append(
            f'<details class="run" id="{run_id_slug(r)}" data-ch="{ch_code}" data-rnd="{r["run"]}" data-q="{esc(search_blob)}">'
            f'<summary><span class="ch-pill {ch_code}">{ch_label}</span>'
            f'<b>{esc(r["model"])}</b><span class="rtag">R{r["run"]}</span>'
            f'<span class="sc-sum">{sc:.2f} 分 · {esc(typ)}</span>'
            f'<span class="rbadges">'
            f'<em class="rbadge {ret_cls}">{t_ret*100:+.1f}%</em>'
            f'<em class="rbadge">Sh {t_sh:.2f}</em>'
            f'<em class="rbadge">DD {t_mdd*100:.1f}%</em>'
            f'<em class="pill {p_cls}">{esc(p_txt)}</em>'
            "</span></summary>"
            f"{note_html}"
            f'<p class="core-line"><b>策略核心：</b>{esc(core)}</p>'
            '<dl class="facts">'
            f'<div><dt>工具与档位</dt><dd>{esc(r["tool"])}，{esc(real_effort(r))}</dd></div>'
            f'<div><dt>总分（90% 范围）</dt><dd>{sc:.2f}（{sr["low"]:.0f}–{sr["high"]:.0f}）{nf_note}</dd></div>'
            f'<div><dt>四项得分</dt><dd>年化 {it["annual_return"]:.1f} · 回撤 {it["max_drawdown"]:.1f} · Sharpe {it["sharpe"]:.1f} · 一致性 {it["consistency"]:.1f}</dd></div>'
            f'<div><dt>平台原始标签</dt><dd>{esc(raw_lbl)}</dd></div>'
            f'<div><dt>调仓 / 回测</dt><dd>{esc(bt_str)}</dd></div>'
            f'<div><dt>自报试验次数</dt><dd>{esc(trials_str)}</dd></div>'
            f'<div><dt>工作时间</dt><dd>{wm:.0f} 分钟{grok_note}</dd></div>'
            f'<div><dt>等效成本</dt><dd>{esc(cost_str)}</dd></div>'
            "</dl>"
            '<div class="csvbar"><button type="button" class="csv-btn">复制三段指标 CSV</button></div>'
            f"{tbl}"
            "</details>"
        )
    return "\n".join(items)


def main() -> None:
    cta_runs, cta_bm = load_challenge("crypto_cta_v1")
    neu_runs, neu_bm = load_challenge("crypto_neutral_v1")
    cta_cfg = yaml.safe_load((REPO / "challenges" / "crypto_cta_v1.yaml").read_text(encoding="utf-8"))
    neu_cfg = yaml.safe_load((REPO / "challenges" / "crypto_neutral_v1.yaml").read_text(encoding="utf-8"))
    cta_cores = extract_strat_cores(CTA_HTML_SRC)
    neu_cores = extract_strat_cores(NEU_HTML_SRC)

    # Assertions so rules are always synced to live challenge YAML
    assert list(cta_cfg["instruments"].keys()) == list(neu_cfg["instruments"].keys())
    syms = list(cta_cfg["instruments"].keys())

    # Valid lists
    cta_valid = [r for r in cta_runs.values() if not is_alarm_run(r)]
    neu_valid = list(neu_runs.values())

    # 21 models summary
    all_keys = sorted(set(k.split("__")[0] for k in list(cta_runs) + list(neu_runs)))
    model_rows = []
    for mk in all_keys:
        c_all = [r for r in cta_runs.values() if r["name"].split("__")[0] == mk]
        c_val = sorted([r for r in c_all if not is_alarm_run(r)], key=lambda r: r["run"])
        n_val = sorted([r for r in neu_runs.values() if r["name"].split("__")[0] == mk], key=lambda r: r["run"])
        disp = (c_all[0]["model"] if c_all else n_val[0]["model"])
        tool = (c_all[0]["tool"] if c_all else n_val[0]["tool"])
        c_sc = [r["metrics"]["score"]["total"] for r in c_val]
        n_sc = [r["metrics"]["score"]["total"] for r in n_val]
        c_o3 = [sum(r["metrics"]["score"]["items"][x] for x in ("annual_return", "max_drawdown", "sharpe")) * r["metrics"]["score"]["neutral_factor"] for r in c_val]
        n_o3 = [sum(r["metrics"]["score"]["items"][x] for x in ("annual_return", "max_drawdown", "sharpe")) * r["metrics"]["score"]["neutral_factor"] for r in n_val]
        c_samps = [sample_scores(r) for r in c_val]
        n_samps = [sample_scores(r) for r in n_val]
        costs = [as_number((r.get("telemetry") or {}).get("equivalent_cost_usd")) for r in c_val + n_val]
        # Note any raw platform labels across valid runs
        specials = []
        for tag, rs in (("CTA", c_all), ("中性", n_val)):
            for r in rs:
                _, pt, ptip = display_label(r)
                if ptip:
                    specials.append(f"{tag} R{r['run']} · {ptip}")
        model_rows.append({
            "key": mk,
            "disp": disp,
            "tool": tool,
            "fam": model_family(disp),
            "c_runs": len(c_val),
            "n_runs": len(n_val),
            "c_vals": c_sc,
            "n_vals": n_sc,
            "c_avg": float(np.mean(c_sc)) if c_sc else None,
            "n_avg": float(np.mean(n_sc)) if n_sc else None,
            "raw_avg": 0.5 * (float(np.mean(c_sc)) + float(np.mean(n_sc))) if (c_sc and n_sc) else None,
            "oos3_avg": 0.5 * (float(np.mean(c_o3)) + float(np.mean(n_o3))) if (c_o3 and n_o3) else None,
            "comb_samp": 0.5 * (np.mean(c_samps, axis=0) + np.mean(n_samps, axis=0)) if (c_samps and n_samps) else None,
            "avg_cost": float(np.nanmean(costs)) if any(np.isfinite(costs)) else None,
            "total_cost": float(np.nansum(costs)) if any(np.isfinite(costs)) else None,
            "avg_wm": float(np.mean([work_minutes(r) for r in c_val + n_val])),
            "specials": specials,
            "c_raw": c_all,
            "n_raw": n_val,
        })

    dual = sorted([r for r in model_rows if r["raw_avg"] is not None], key=lambda r: -r["raw_avg"])
    singles = sorted([r for r in model_rows if r["raw_avg"] is None], key=lambda r: -(r["n_avg"] or 0.0))

    # Distribution & alternative scoring methods
    c_arr = np.array([r["c_avg"] for r in dual])
    n_arr = np.array([r["n_avg"] for r in dual])
    cm, cs = float(c_arr.mean()), float(c_arr.std(ddof=1))
    nm, ns = float(n_arr.mean()), float(n_arr.std(ddof=1))
    c_max, n_max = float(c_arr.max()), float(n_arr.max())
    c_wt = cs / (cs + ns) * 100.0
    n_wt = ns / (cs + ns) * 100.0
    pwp_c = _pair_table({r["disp"]: np.mean([sample_scores(x) for x in r["c_raw"]], axis=0) for r in dual})
    pwp_n = _pair_table({r["disp"]: np.mean([sample_scores(x) for x in r["n_raw"]], axis=0) for r in dual})
    for i, r in enumerate(sorted(dual, key=lambda x: -x["c_avg"]), 1):
        r["c_rank"] = i
    for i, r in enumerate(sorted(dual, key=lambda x: -x["n_avg"]), 1):
        r["n_rank"] = i
    for i, r in enumerate(dual, 1):
        r["rank"] = i
        r["z_avg"] = 0.5 * ((r["c_avg"] - cm) / cs + (r["n_avg"] - nm) / ns)
        r["rank_avg"] = 0.5 * (r["c_rank"] + r["n_rank"])
        r["pct_max"] = 0.5 * (r["c_avg"] / c_max * 100.0 + r["n_avg"] / n_max * 100.0)
        r["geo_max"] = math.sqrt((r["c_avg"] / c_max * 100.0) * (r["n_avg"] / n_max * 100.0))
        wc = np.mean([pwp_c.loc[r["disp"], o["disp"]] for o in dual if o is not r])
        wn = np.mean([pwp_n.loc[r["disp"], o["disp"]] for o in dual if o is not r])
        r["win_ch_avg"] = 0.5 * (wc + wn) * 100.0
        r["sh_avg"] = 0.5 * (
            float(np.mean([x["metrics"]["segments"]["test"]["sharpe"] for x in r["c_raw"]]))
            + float(np.mean([x["metrics"]["segments"]["test"]["sharpe"] for x in r["n_raw"]]))
        )
        if r["raw_avg"] >= 41.0:
            r["tier"] = 1
        elif r["raw_avg"] >= 34.0:
            r["tier"] = 2
        elif r["raw_avg"] >= 20.0:
            r["tier"] = 3
        else:
            r["tier"] = 4

    rho_z = float(spearmanr([r["raw_avg"] for r in dual], [r["z_avg"] for r in dual]).statistic)
    rho_rk = float(spearmanr([r["raw_avg"] for r in dual], [-r["rank_avg"] for r in dual]).statistic)
    rho_o3 = float(spearmanr([r["raw_avg"] for r in dual], [r["oos3_avg"] for r in dual]).statistic)
    rho_geo = float(spearmanr([r["raw_avg"] for r in dual], [r["geo_max"] for r in dual]).statistic)
    rho_win = float(spearmanr([r["raw_avg"] for r in dual], [r["win_ch_avg"] for r in dual]).statistic)
    rho_cross = float(spearmanr([r["c_avg"] for r in dual], [r["n_avg"] for r in dual]).statistic)
    n_pairs_all = len(dual) * (len(dual) - 1) // 2

    # Build top-6 method comparison mini-table
    alt_methods = [
        ("双题均分 (主)", lambda x: x["raw_avg"], lambda x: f"{x['raw_avg']:.2f}"),
        ("Z-score 均分", lambda x: x["z_avg"], lambda x: f"{x['z_avg']:+.2f}"),
        ("占顶百分制", lambda x: x["pct_max"], lambda x: f"{x['pct_max']:.1f}"),
        ("几何占顶 (防偏科)", lambda x: x["geo_max"], lambda x: f"{x['geo_max']:.1f}"),
        ("分题均胜率", lambda x: x["win_ch_avg"], lambda x: f"{x['win_ch_avg']:.1f}%"),
        ("双题均 Sharpe", lambda x: x["sh_avg"], lambda x: f"{x['sh_avg']:+.2f}"),
        ("双题均名次", lambda x: -x["rank_avg"], lambda x: f"{x['rank_avg']:.1f}"),
    ]
    method_cmp_rows = []
    for mlabel, key_fn, fmt_fn in alt_methods:
        ranked_m = sorted(dual, key=key_fn, reverse=True)[:6]
        cells = "".join(
            f'<td><b>{esc(x["disp"].replace(" 0813", ""))}</b> <span class="subnum">{fmt_fn(x)}</span></td>'
            for x in ranked_m
        )
        method_cmp_rows.append(f"<tr><th>{mlabel}</th>{cells}</tr>")
    method_cmp_html = (
        '<div class="scroll" style="margin-top:10px"><table class="rules method-cmp">'
        "<thead><tr><th>合成方法</th><th>第 1 名</th><th>第 2 名</th><th>第 3 名</th><th>第 4 名</th><th>第 5 名</th><th>第 6 名</th></tr></thead>"
        f'<tbody>{"".join(method_cmp_rows)}</tbody></table></div>'
    )

    # Combined resample win probabilities (same seed 20260101, same 518 OOS days)
    pwp = _pair_table({r["disp"]: r["comb_samp"] for r in dual})
    pairs95 = sum(
        1 for i in range(len(dual)) for j in range(i + 1, len(dual)) if pwp.loc[dual[i]["disp"], dual[j]["disp"]] >= 0.95 or pwp.loc[dual[i]["disp"], dual[j]["disp"]] <= 0.05
    )

    # Reproducibility stats
    def repro_vector(runs_map: dict[str, dict]) -> list[tuple[str, float]]:
        d1 = {r["name"].split("__")[0]: r for r in runs_map.values() if r["run"] == 1 and not is_alarm_run(r)}
        d2 = {r["name"].split("__")[0]: r for r in runs_map.values() if r["run"] == 2 and not is_alarm_run(r)}
        ms = sorted(d2.keys())
        items = [
            ("样本内 Sharpe", lambda r: in_sample_sharpe(r["metrics"]["segments"]["train"]["sharpe"], r["metrics"]["segments"]["valid"]["sharpe"])),
            ("训练段 Sharpe", lambda r: r["metrics"]["segments"]["train"]["sharpe"]),
            ("验证段 Sharpe", lambda r: r["metrics"]["segments"]["valid"]["sharpe"]),
            ("样本外最大回撤", lambda r: r["metrics"]["segments"]["test"]["max_drawdown"]),
            ("样本外年换手", lambda r: r["metrics"]["segments"]["test"]["turnover"]),
            ("样本外 Sharpe", lambda r: r["metrics"]["segments"]["test"]["sharpe"]),
            ("一致性得分", lambda r: r["metrics"]["score"]["items"]["consistency"]),
            ("总分", lambda r: r["metrics"]["score"]["total"]),
            ("样本外收益", lambda r: r["metrics"]["segments"]["test"]["total_return"]),
        ]
        return [(lbl, float(spearmanr([fn(d1[m]) for m in ms], [fn(d2[m]) for m in ms]).statistic)) for lbl, fn in items]

    cta_repro = repro_vector(cta_runs)
    neu_repro = repro_vector(neu_runs)

    # Within-model SD
    def within_sd(runs_map: dict[str, dict]) -> tuple[float, float]:
        d1 = {r["name"].split("__")[0]: r["metrics"]["score"]["total"] for r in runs_map.values() if r["run"] == 1 and not is_alarm_run(r)}
        d2 = {r["name"].split("__")[0]: r["metrics"]["score"]["total"] for r in runs_map.values() if r["run"] == 2 and not is_alarm_run(r)}
        diffs = [d2[m] - d1[m] for m in d2]
        return math.sqrt(np.mean([d * d / 2.0 for d in diffs])), float(np.mean(np.abs(diffs)))

    cta_wsd, cta_mad = within_sd(cta_runs)
    neu_wsd, neu_mad = within_sd(neu_runs)
    se_22 = 0.5 * math.sqrt(cta_wsd**2 / 2.0 + neu_wsd**2 / 2.0)
    se_11 = 0.5 * math.sqrt(cta_wsd**2 + neu_wsd**2)

    # Market & aggregate facts
    cta_bm_eq = cta_bm["_baseline_equal_weight"]["metrics"]
    cta_bm_ex = cta_bm["_baseline_example"]["metrics"]
    neu_bm_eq = neu_bm["_baseline_equal_weight"]["metrics"]
    neu_bm_ex = neu_bm["_baseline_example"]["metrics"]
    cta_prof = sum(r["metrics"]["segments"]["test"]["total_return"] > 0 for r in cta_valid)
    neu_prof = sum(r["metrics"]["segments"]["test"]["total_return"] > 0 for r in neu_valid)
    cta_long = sum(r["metrics"]["audit"]["long_profit"] for r in cta_valid)
    cta_short = sum(r["metrics"]["audit"]["short_profit"] for r in cta_valid)
    neu_long = sum(r["metrics"]["audit"]["long_profit"] for r in neu_valid)
    neu_short = sum(r["metrics"]["audit"]["short_profit"] for r in neu_valid)
    cta_valid_over_oos = sum(r["metrics"]["segments"]["test"]["sharpe"] < r["metrics"]["segments"]["valid"]["sharpe"] for r in cta_valid)
    neu_valid_over_oos = sum(r["metrics"]["segments"]["test"]["sharpe"] < r["metrics"]["segments"]["valid"]["sharpe"] for r in neu_valid)
    neu_fund_cnt = sum(1 for r in neu_valid if "资金费" in neu_cores.get((r["model"], int(r["run"])), ("", ""))[1] or "funding" in (Path(r["directory"]) / "room/strategy.py").read_text(encoding="utf-8", errors="replace").lower())
    all_costs_sum = sum(as_number((r.get("telemetry") or {}).get("equivalent_cost_usd")) for r in cta_valid + neu_valid if math.isfinite(as_number((r.get("telemetry") or {}).get("equivalent_cost_usd"))))

    # Pairwise daily corr R1
    def r1_pair_corr(rs: list[dict]) -> float:
        r1 = [r for r in rs if r["run"] == 1]
        arr = []
        for r in r1:
            e = pd.read_parquet(Path(r["directory"]) / "segments/test/equity.parquet")["equity"].to_numpy(dtype="float64")
            arr.append(e[1:] / e[:-1] - 1.0)
        return float(np.mean([np.corrcoef(arr[i], arr[j])[0, 1] for i in range(len(arr)) for j in range(i + 1, len(arr))]))

    cta_corr1 = r1_pair_corr(cta_valid)
    neu_corr1 = r1_pair_corr(neu_valid)

    # Quarter wins 2026Q1
    cta_q1_wins = sum(quarter_returns(r)[2] > 0 for r in cta_valid)
    neu_q1_wins = sum(quarter_returns(r)[2] > 0 for r in neu_valid)

    # Build report-data JSON for dynamic SVG curves
    test_days, bench_cta_curve = load_daily_equity(cta_bm["_baseline_equal_weight"], "test")
    _, bench_neu_curve = load_daily_equity(neu_bm["_baseline_equal_weight"], "test")
    series_map: dict[str, list[float]] = {}
    meta_map: dict[str, dict[str, str]] = {}
    for ch_short, rlist in (("CTA", cta_valid), ("中性", neu_valid)):
        for r in rlist:
            k = f"{ch_short}:{r['name']}"
            _, curve = load_daily_equity(r, "test")
            series_map[k] = [round(float(x), 4) for x in curve]
            s = r["metrics"]["segments"]["test"]
            meta_map[k] = {
                "score": f"{r['metrics']['score']['total']:.2f}",
                "ret": f"{s['total_return']*100:+.1f}%",
                "sharpe": f"{s['sharpe']:.2f}",
                "mdd": f"{s['max_drawdown']*100:.1f}%",
            }
    meta_map["_bench_cta"] = {"score": f"{cta_bm_eq['score']['total']:.2f}", "ret": "-39.5%", "sharpe": "-0.31", "mdd": "-60.8%"}
    meta_map["_bench_neu"] = {"score": f"{neu_bm_eq['score']['total']:.2f}", "ret": "-39.5%", "sharpe": "-0.31", "mdd": "-60.8%"}

    report_data = {
        "test_days": test_days,
        "bench_cta": [round(float(x), 4) for x in bench_cta_curve],
        "bench_neu": [round(float(x), 4) for x in bench_neu_curve],
        "series": series_map,
        "meta": meta_map,
    }

    # Champion main table rows (all 21 dual-challenge models)
    tier_names = {1: "第一档", 2: "第二档", 3: "第三档", 4: "第四档"}
    by_key = {r["key"]: r for r in dual}
    c_repro_d = dict(cta_repro)
    n_repro_d = dict(neu_repro)
    verdicts = {
        "Gemini Neon": f"CTA 断层第 {by_key['gemini-neon']['c_rank']}，但中性二轮崩至 1.62；领跑未达 95% 门槛",
        "GPT-6.2 Astra": f"双题均衡稳定（{by_key['gpt-6.2-astra']['c_avg']:.1f} / {by_key['gpt-6.2-astra']['n_avg']:.1f}），纯样本外紧咬榜首",
        "DeepSeek V4 Pro 0813": f"中性第 {by_key['deepseek-v4-pro']['n_rank']}（{by_key['deepseek-v4-pro']['n_avg']:.1f}）+ CTA 第 {by_key['deepseek-v4-pro']['c_rank']}（{by_key['deepseek-v4-pro']['c_avg']:.1f}），低成本黑马",
        "Sonnet 5.6": f"双题前六（CTA #{by_key['claude-sonnet-5.6']['c_rank']} / 中性 #{by_key['claude-sonnet-5.6']['n_rank']}，$1.56/次），第一档中性价比最高",
        "Fable 5.2": "四次运行零崩盘、双题均衡，但单次成本最贵 ($6.01)",
        "GPT-6.3 Astra": f"中性第 {by_key['gpt-6.3-astra']['n_rank']}、均 Sharpe 第 3，被过高的样本内拖累一致性得分",
        "Grok 4.7": "双题成绩高度均衡（41.4 / 35.4），无 Token 成本记录",
        "Opus 5.6": "双题最稳健中坚之一（39.6 / 36.5），回撤控制出色",
        "Gemini Helium": f"典型偏科：CTA 第 {by_key['gemini-helium']['c_rank']}（{by_key['gemini-helium']['c_avg']:.1f}），中性二轮回升仍偏低",
        "Gemini Carbon": "CTA 中上、中性中游；高杠杆风格导致回撤偏大",
        "Muse 1.5 30B (local)": "本地 30B 表现亮眼，R2 波动剧烈",
        "Qwen4 Max": "仅 1+1 单轮样本；CTA 中游（41.7），中性靠后",
        "GPT-6.2 Sol": "仅 1+1 单轮样本；双题中游偏均衡（37.4 / 17.9）",
        "GPT-6.1 Terra": "仅 1+1 单轮样本；CTA 达 45.1，中性亏损严重",
        "MiniMax M4": "满跑 2+2 仍重偏科：CTA 可用，中性两次皆亏",
        "Qwen4 35B (local)": f"两题得分几乎持平（23.5 / 23.4），CTA 均分第 {by_key['local-qwen4-35b']['c_rank']}",
        "DeepSeek V4.1 Flash 1214": "仅 1+1 单轮样本；极低成本 ($0.11/次)，中性拖后腿",
        "DeepSeek V4.1 Flash 1214 (local)": "仅 1+1 单轮样本；本地版两题均明显弱于云端",
        "Kimi K3.1 Pro": "中性 R1 达 27.4，但 CTA 仅 0.40 且档位为 max",
        "GLM-5.4": "仅 1+1 单轮样本；中性 0 分，档位为 xhigh",
        "Haiku 5.5": "仅 1+1 单轮样本；成本最低 ($0.07/次)，两题均垫底",
    }

    champ_rows = []
    prev_tier = None
    fam_counts_all = Counter(r["fam"] for r in dual)
    runs_4_cnt = sum(1 for r in dual if r["c_runs"] == 2 and r["n_runs"] == 2)
    runs_lt4_cnt = len(dual) - runs_4_cnt
    for i, r in enumerate(dual):
        t_start = " tierstart" if (prev_tier is not None and prev_tier != r["tier"]) else ""
        prev_tier = r["tier"]
        p_next = pwp.loc[r["disp"], dual[i + 1]["disp"]] * 100.0 if i < len(dual) - 1 else None
        p_next_html = f"{p_next:.1f}%" if p_next is not None else "—"
        p_next_ds = f"{p_next:.1f}" if p_next is not None else ""
        p_next_bg = color_bg("blue") if (p_next is not None and p_next >= 95) else ""
        cost_txt = f"${r['avg_cost']:.2f}" if r["avg_cost"] is not None else "—"
        cost_ds = f"{r['avg_cost']:.2f}" if r["avg_cost"] is not None else ""
        c_tip = " / ".join(f"{v:.2f}" for v in r["c_vals"])
        n_tip = " / ".join(f"{v:.2f}" for v in r["n_vals"])
        sup = ""
        if r["specials"]:
            st = esc("；".join(r["specials"]))
            sup = f'<sup class="lbl-mark" title="{st}" aria-label="{st}">*</sup>'
        rank_cls = "rankno top" if i == 0 else "rankno"
        grp = "4" if (r["c_runs"] == 2 and r["n_runs"] == 2) else "lt4"
        champ_rows.append(
            f'<tr class="tier-{r["tier"]}{t_start}" data-fam="{r["fam"]}" data-grp="{grp}">'
            f'<td data-sort="{r["rank"]}"><span class="{rank_cls}">{r["rank"]}</span></td>'
            f'<th>{esc(r["disp"])}{sup}</th>'
            f'<td data-sort="{r["tier"]}">{tier_names[r["tier"]]}</td>'
            f'<td class="strong score-cell" style="--p:{r["raw_avg"]:.1f}%" data-sort="{r["raw_avg"]:.2f}">{r["raw_avg"]:.2f}</td>'
            f'<td title="各次得分：{c_tip}" data-sort="{r["c_avg"]:.2f}">{r["c_avg"]:.1f} <span class="subnum">({r["c_runs"]})</span></td>'
            f'<td title="各次得分：{n_tip}" data-sort="{r["n_avg"]:.2f}">{r["n_avg"]:.1f} <span class="subnum">({r["n_runs"]})</span></td>'
            f'<td data-sort="{r["c_runs"]+r["n_runs"]}">{r["c_runs"]}+{r["n_runs"]}</td>'
            f'<td data-sort="{r["rank_avg"]:.2f}">{r["rank_avg"]:.1f}</td>'
            f'<td data-sort="{r["oos3_avg"]:.2f}">{r["oos3_avg"]:.2f}</td>'
            f'<td data-sort="{cost_ds}">{cost_txt}</td>'
            f'<td style="{p_next_bg}" data-sort="{p_next_ds}">{p_next_html}</td>'
            f'<td class="left wrapcell verdict">{esc(verdicts.get(r["disp"], ""))}</td>'
            "</tr>"
        )

    tail_11_cnt = sum(1 for r in dual[10:] if r["c_runs"] == 1 and r["n_runs"] == 1)
    # Full CTA & Neutral tables + quarter tables
    cta_tbl_html = build_challenge_rank_table(cta_valid, cta_cores, is_neutral=False)
    neu_tbl_html = build_challenge_rank_table(neu_valid, neu_cores, is_neutral=True)
    cta_q_html = build_quarter_table(cta_valid, cta_bm["_baseline_equal_weight"])
    neu_q_html = build_quarter_table(neu_valid, neu_bm["_baseline_equal_weight"])

    cta_all_svg = build_svg_all_curves(
        "all-cta", f"CTA 赛场 {len(cta_valid)} 份有效答卷样本外净值指数", cta_valid, "_bench_cta",
        cta_bm_eq["segments"]["test"]["final_equity"] / 100000.0, 0.50, 1.80,
    )
    neu_all_svg = build_svg_all_curves(
        "all-neu", f"中性赛场 {len(neu_valid)} 份有效答卷样本外净值指数", neu_valid, "_bench_neu",
        neu_bm_eq["segments"]["test"]["final_equity"] / 100000.0, 0.50, 1.50,
    )

    quad_svg = build_quadrant_svg(dual)
    repro_svg = build_repro_svg(cta_repro, neu_repro)

    # Archive: CTA (31 valid) + Neutral (33 valid)
    all_archive = sorted(list(cta_runs.values()) + list(neu_runs.values()), key=lambda r: (0 if r["challenge"] == "crypto_cta_v1" else 1, -r["metrics"]["score"]["total"]))
    archive_html = build_archive_html(all_archive, cta_cores, neu_cores)

    # DeepSeek stats for accurate footnote
    ds_off_notes = []
    for ch_lbl, rm in (("CTA", cta_runs), ("中性", neu_runs)):
        for r in sorted(rm.values(), key=lambda x: x["name"]):
            if is_deepseek_run(r) and not is_alarm_run(r):
                ps = peak_share(r)
                c = r["telemetry"]["equivalent_cost_usd"]
                ds_off_notes.append(f"{r['model']} {ch_lbl} R{r['run']}（${c:.2f}，{'低谷约半价' if ps == 0 else '高峰原价'}）")

    # Quick facts for hero & copy
    d0, d1, d2, d3, d4, d5 = dual[0], dual[1], dual[2], dual[3], dual[4], dual[5]
    p_1v2 = pwp.loc[d0["disp"], d1["disp"]] * 100.0
    p_1v3 = pwp.loc[d0["disp"], d2["disp"]] * 100.0
    p_1v4 = pwp.loc[d0["disp"], d3["disp"]] * 100.0
    p_1v5 = pwp.loc[d0["disp"], d4["disp"]] * 100.0
    p_1v6 = pwp.loc[d0["disp"], d5["disp"]] * 100.0
    total_valid_runs = len(cta_valid) + len(neu_valid)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    css = r"""
:root{color-scheme:light;--plane:#f6f7f9;--surface-1:#ffffff;--surface-2:#f1f3f6;--thead-bg:#f8fafc;
--nav-bg:rgba(246,247,249,.88);--text-primary:#14171a;--text-secondary:#5b6470;--grid:#e5e7eb;--axis:#c4cad3;
--border:rgba(15,23,42,.09);--band:rgba(15,23,42,.032);--series-1:#2563eb;
--c1:#2563eb;--c2:#ea580c;--c3:#0d9488;--c4:#eab308;--bad:#dc2626;--warn:#d97706;--mid:#94a3b8;
--shadow-sm:0 1px 2px rgba(15,23,42,.04),0 2px 8px rgba(15,23,42,.03);
--shadow-nav:0 6px 20px rgba(15,23,42,.07)}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){color-scheme:dark;--plane:#0d1015;
--surface-1:#151a22;--surface-2:#1c222d;--thead-bg:#1a202b;--nav-bg:rgba(13,16,21,.86);
--text-primary:#edf1f7;--text-secondary:#9aa5b5;--grid:#27303d;--axis:#414d5f;
--border:rgba(255,255,255,.09);--band:rgba(255,255,255,.04);--series-1:#3b82f6;
--c1:#3b82f6;--c2:#f97316;--c3:#14b8a6;--c4:#facc15;--bad:#f87171;--warn:#fbbf24;--mid:#64748b;
--shadow-sm:0 1px 3px rgba(0,0,0,.3);--shadow-nav:0 8px 24px rgba(0,0,0,.45)}}
:root[data-theme="dark"]{color-scheme:dark;--plane:#0d1015;--surface-1:#151a22;--surface-2:#1c222d;
--thead-bg:#1a202b;--nav-bg:rgba(13,16,21,.86);--text-primary:#edf1f7;--text-secondary:#9aa5b5;
--grid:#27303d;--axis:#414d5f;--border:rgba(255,255,255,.09);--band:rgba(255,255,255,.04);--series-1:#3b82f6;
--c1:#3b82f6;--c2:#f97316;--c3:#14b8a6;--c4:#facc15;--bad:#f87171;--warn:#fbbf24;--mid:#64748b;
--shadow-sm:0 1px 3px rgba(0,0,0,.3);--shadow-nav:0 8px 24px rgba(0,0,0,.45)}
*{box-sizing:border-box}
body{margin:0;background:var(--plane);color:var(--text-primary);font:15px/1.65 system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1240px;margin:0 auto;padding:24px 20px 56px}
a{color:inherit;text-decoration:underline;text-decoration-color:var(--axis);text-underline-offset:3px}
code{font:12.5px ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--band);padding:1px 5px;border-radius:4px}
kbd{font:11px ui-monospace,SFMono-Regular,Menlo,monospace;padding:1px 5px;border-radius:4px;border:1px solid var(--axis);background:var(--surface-2);color:var(--text-primary);margin:0 1px}
h1{font-size:29px;line-height:1.25;letter-spacing:-.02em;margin:0 0 6px}
h2{font-size:20px;margin:0 0 10px;line-height:1.35}
h3{font-size:15.5px;margin:20px 0 8px;padding-top:12px;border-top:1px solid var(--grid)}
p{margin:6px 0}
ul{margin:4px 0;padding-left:20px}
li{margin:3px 0}
.sub,.note,.muted{color:var(--text-secondary)}
.note{font-size:13px;line-height:1.55}
.eyebrow{font-size:11.5px;font-weight:700;letter-spacing:.09em;color:var(--series-1);text-transform:uppercase;margin-bottom:4px}
.hero{margin:0 0 16px}
.kpi-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:14px 0 12px}
.kpi{background:var(--surface-1);border:1px solid var(--border);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow-sm);display:flex;flex-direction:column;gap:3px;transition:border-color .15s}
.kpi:hover{border-color:var(--axis)}
.kpi.accent{border-color:rgba(37,99,235,.35);background:linear-gradient(180deg,rgba(37,99,235,.07),var(--surface-1) 62%)}
.kpi-label{font-size:12px;color:var(--text-secondary);font-weight:500}
.kpi-val{font-size:24px;line-height:1.2;font-weight:750;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.kpi-val small{font-size:13px;font-weight:600;color:var(--text-secondary);letter-spacing:0}
.kpi-sub{font-size:12px;color:var(--text-secondary);line-height:1.4}
.pointer{margin:0;padding:10px 14px;border-left:3px solid var(--series-1);background:var(--band);border-radius:0 8px 8px 0;font-size:14px;line-height:1.6}
.topnav{position:sticky;top:8px;z-index:20;display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px;align-items:center;
margin:0 0 20px;padding:8px 10px;background:var(--nav-bg);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);
border:1px solid var(--border);border-radius:12px;box-shadow:var(--shadow-nav)}
.read-progress{position:absolute;left:0;right:0;top:0;height:2px;border-radius:12px 12px 0 0;overflow:hidden;pointer-events:none}
.read-progress::after{content:"";display:block;height:100%;width:var(--read-pct,0%);background:var(--series-1);transition:width .08s linear}
.nav-links,.nav-actions{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.topnav a{padding:4px 11px;border-radius:999px;font-size:13px;font-weight:500;text-decoration:none;color:var(--text-secondary)}
.topnav a:hover{color:var(--text-primary);background:var(--band)}
.topnav a.on{background:var(--series-1);color:#fff}
.theme-btn{font:inherit;font-size:12.5px;font-weight:500;padding:4px 10px;border-radius:999px;border:1px solid var(--border);background:var(--surface-1);color:var(--text-secondary);cursor:pointer}
.theme-btn:hover{color:var(--text-primary);border-color:var(--axis)}
.part{margin:38px 0 8px;padding-top:16px;border-top:2px solid var(--axis);scroll-margin-top:72px}
.part h1{font-size:23px;margin:0 0 3px}
.part .no{display:inline-block;min-width:32px;text-align:center;margin-right:10px;padding:0 7px;border-radius:8px;background:var(--series-1);color:#fff;font-size:17px;line-height:30px;vertical-align:2px}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:14px;padding:22px 24px;margin:14px 0;box-shadow:var(--shadow-sm);scroll-margin-top:72px}
.lead{font-size:16px;line-height:1.68;margin:4px 0 10px}
mark{color:inherit;font-weight:600;padding:1px 5px;border-radius:4px}
mark.good{background:rgba(37,125,224,.20)}mark.warn{background:rgba(240,160,0,.24)}mark.bad{background:rgba(220,60,61,.22)}
.grid-2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.grid-3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.finding{padding:13px 15px;background:var(--surface-2);border:1px solid var(--border);border-left:3px solid var(--series-1);border-radius:10px}
.finding.accent-g{border-left-color:var(--c3)}
.finding.accent-w{border-left-color:var(--warn)}
.finding.accent-r{border-left-color:var(--bad)}
.finding>b{display:block;font-size:14.5px;margin-bottom:4px}
.finding p{font-size:13.6px;color:var(--text-secondary);line-height:1.58;margin:0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1}
th,td{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:right;white-space:nowrap}
thead th{background:var(--thead-bg);color:var(--text-secondary);font-weight:600;font-size:12.5px;border-bottom:1px solid var(--axis);padding:7px 8px}
tbody th,table.rank thead th:nth-child(2),td.left,th.left,td.labels{text-align:left}
table.results thead th:first-child{text-align:left}
tbody th{font-weight:550}
table.rules td,table.rules th{text-align:left;white-space:normal;padding:7px 10px;vertical-align:top}
table.rules tbody th{white-space:nowrap;width:128px;color:var(--text-primary)}
table.method-cmp th,table.method-cmp td{font-size:12px;padding:5px 7px;white-space:nowrap}
table.method-cmp td .subnum{display:block;margin-top:1px}
table.method-cmp tbody th{width:118px;background:var(--thead-bg);vertical-align:middle}
td.strong{font-weight:700}
td.score-cell{padding-bottom:9px;background:linear-gradient(90deg,var(--series-1) var(--p),rgba(148,163,184,.18) var(--p)) left bottom / 100% 3px no-repeat}
td.wrapcell{white-space:normal;min-width:165px;max-width:240px;font-size:12.2px;color:var(--text-secondary);line-height:1.42}
.subnum{color:var(--text-secondary);font-size:11.5px;font-weight:400}
.rtag{font-size:11.5px;color:var(--text-secondary);font-weight:500;margin-left:2px}
table.overview tbody tr:nth-child(even):not(.total):not(.single-ref) td:not([style*="background"]),
table.overview tbody tr:nth-child(even):not(.total):not(.single-ref) th{background-color:rgba(15,23,42,.018)}
:root[data-theme="dark"] table.overview tbody tr:nth-child(even):not(.total):not(.single-ref) td:not([style*="background"]),
:root[data-theme="dark"] table.overview tbody tr:nth-child(even):not(.total):not(.single-ref) th{background-color:rgba(255,255,255,.022)}
@media (prefers-color-scheme:dark){
  :root:where(:not([data-theme="light"])) table.overview tbody tr:nth-child(even):not(.total):not(.single-ref) td:not([style*="background"]),
  :root:where(:not([data-theme="light"])) table.overview tbody tr:nth-child(even):not(.total):not(.single-ref) th{background-color:rgba(255,255,255,.022)}
}
table.overview tbody tr:hover:not(.total) th,
table.overview tbody tr:hover:not(.total) td:not([style*="background"]){background-color:var(--surface-2)}
table.rank tr.tierstart td,table.rank tr.tierstart th{border-top:2px solid var(--axis)}
table.rank tr.fixed-bottom td,table.rank tr.fixed-bottom th{border-top:2px dashed var(--axis);background-color:var(--band)}
table#tbl-champion tbody tr.tier-1 td:first-child{border-left:3px solid var(--c1)}
table#tbl-champion tbody tr.tier-2 td:first-child{border-left:3px solid var(--c3)}
table#tbl-champion tbody tr.tier-3 td:first-child{border-left:3px solid var(--warn)}
table#tbl-champion tbody tr.tier-4 td:first-child{border-left:3px solid var(--mid)}
table.compact-wide{font-size:12.6px}
table.compact-wide th,table.compact-wide td{padding:5px 6px}
table.sortable thead th:not([data-nosort]){cursor:pointer;user-select:none}
table.sortable thead th:not([data-nosort]):hover{color:var(--text-primary)}
table.sortable thead th:not([data-nosort])::after{content:" ⇅";font-size:9.5px;opacity:.38;font-weight:400}
table.sortable thead th[aria-sort="ascending"]::after{content:" ▲";font-size:9.5px;opacity:1;color:var(--series-1)}
table.sortable thead th[aria-sort="descending"]::after{content:" ▼";font-size:9.5px;opacity:1;color:var(--series-1)}
table.sorted tr.tierstart td,table.sorted tr.tierstart th{border-top:none}
table.stale-next td:nth-child(11),table.stale-next thead th:nth-child(11){opacity:.38}
.scroll table.rank thead th:first-child,.scroll table.rank tbody td:first-child{position:sticky;left:0;z-index:2;width:38px;min-width:38px;text-align:center;background:var(--surface-1)}
.scroll table.rank thead th:nth-child(2),.scroll table.rank tbody th:nth-child(2){position:sticky;left:38px;z-index:2;background:var(--surface-1);box-shadow:1px 0 0 var(--grid)}
.scroll table.rank thead th:first-child,.scroll table.rank thead th:nth-child(2){background:var(--thead-bg);z-index:3}
table.heat thead th:first-child,table.heat tbody th:first-child,
table.matrix thead th:first-child,table.matrix tbody th:first-child{text-align:left;position:sticky;left:0;z-index:2;background:var(--surface-1);box-shadow:1px 0 0 var(--grid)}
table.heat thead th:first-child,table.matrix thead th:first-child{background:var(--thead-bg);z-index:3}
table.heat tr.total th,table.heat tr.total td{background:var(--thead-bg);font-weight:600;border-top:2px solid var(--axis)}
table.matrix td,table.matrix thead th{text-align:right;padding:5px 6px;font-size:12.5px}
table.matrix td.self{color:var(--text-secondary)}
.rankno{display:inline-block;min-width:23px;line-height:23px;border-radius:6px;text-align:center}
.rankno.top{background:var(--series-1);color:#fff;font-weight:700}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11.8px;white-space:nowrap}
.pill.ok{background:rgba(16,185,129,.15);color:#065f46;border:1px solid rgba(16,185,129,.28)}
.pill.warn{background:rgba(245,158,11,.18);color:#92400e;border:1px solid rgba(245,158,11,.34)}
.pill.bad{background:rgba(239,68,68,.18);color:#991b1b;border:1px solid rgba(239,68,68,.34);font-weight:600}
@media (prefers-color-scheme:dark){
  :root:where(:not([data-theme="light"])) .pill.ok{background:rgba(16,185,129,.18);color:#6ee7b7;border-color:rgba(16,185,129,.34)}
  :root:where(:not([data-theme="light"])) .pill.warn{background:rgba(245,158,11,.20);color:#fcd34d;border-color:rgba(245,158,11,.36)}
  :root:where(:not([data-theme="light"])) .pill.bad{background:rgba(239,68,68,.22);color:#fca5a5;border-color:rgba(239,68,68,.38)}
}
:root[data-theme="dark"] .pill.ok{background:rgba(16,185,129,.18);color:#6ee7b7;border-color:rgba(16,185,129,.34)}
:root[data-theme="dark"] .pill.warn{background:rgba(245,158,11,.20);color:#fcd34d;border-color:rgba(245,158,11,.36)}
:root[data-theme="dark"] .pill.bad{background:rgba(239,68,68,.22);color:#fca5a5;border-color:rgba(239,68,68,.38)}
.ch-pill{display:inline-block;padding:1px 7px;border-radius:5px;font-size:11.5px;font-weight:650}
.ch-pill.cta{background:rgba(37,99,235,.14);color:var(--c1)}
.ch-pill.neu{background:rgba(13,148,136,.15);color:var(--c3)}
.tag{display:inline-block;padding:0 7px;border:1px solid var(--axis);border-radius:999px;font-size:11.5px;line-height:19px}
.lbl-mark{color:var(--warn);font-weight:800;margin-left:2px;font-size:11px;cursor:help}
.filterbar,.chartbar,.tabs{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0 8px}
.filterbar .flabel{font-size:12.5px;color:var(--text-secondary);font-weight:500}
.filterbar .fsep,.chartbar .fsep{width:1px;height:16px;background:var(--grid);margin:0 3px}
.filterbar button,.chartbar button,.tabs button{font:inherit;font-size:12.5px;padding:4px 11px;border-radius:999px;border:1px solid var(--border);background:var(--surface-2);color:var(--text-secondary);cursor:pointer;transition:all .15s}
.filterbar button:hover:not(.on),.chartbar button:hover:not(.on),.tabs button:hover:not(.on){color:var(--text-primary);border-color:var(--axis)}
.filterbar button.on,.chartbar button.on,.tabs button.on{background:var(--series-1);border-color:var(--series-1);color:#fff}
.tabs button{font-size:13.5px;font-weight:600;padding:6px 16px}
.fcount,.app-stat{margin-left:auto;font-size:12.5px;color:var(--text-secondary);font-variant-numeric:tabular-nums}
.tab-panel[hidden]{display:none}
figure.chart,figure.all{margin:0;position:relative}
figure.chart svg,figure.all svg{display:block;width:100%;height:auto;outline:none}
figure.all svg{cursor:pointer}
svg .grid{stroke:var(--grid);stroke-width:1}
svg .base,svg .axis,svg .xtick{stroke:var(--axis);stroke-width:1}
svg .medline{stroke:var(--axis);stroke-width:1.2;stroke-dasharray:4 4}
svg .tick{fill:var(--text-secondary);font-size:11px;font-variant-numeric:tabular-nums}
svg .qlabel{fill:var(--text-secondary);font-size:11.5px;font-weight:600;opacity:.72}
svg .rowname{fill:var(--text-primary);font-size:12.5px}
svg .pointname{fill:var(--text-primary);font-size:10.8px}
svg .pointname.muted-lbl{fill:var(--bad)}
svg .mark{cursor:pointer}
svg .mark:hover .qdot{stroke:var(--text-primary);stroke-width:2.5}
svg .proj{stroke:var(--series-1);stroke-width:1;stroke-dasharray:3 3;opacity:.7;pointer-events:none}
figure.all svg .sline{fill:none;stroke:var(--mid);stroke-width:1.2;opacity:.5;stroke-linejoin:round;stroke-linecap:round}
figure.all svg .sline.c1{stroke:var(--c1)}figure.all svg .sline.c2{stroke:var(--c2)}figure.all svg .sline.c3{stroke:var(--c3)}figure.all svg .sline.c4{stroke:var(--c4)}
figure.all svg .sline.col{opacity:1;stroke-width:2}
figure.all svg .sline.bm{stroke:var(--text-primary);stroke-dasharray:5 4;stroke-width:1.6;opacity:.85}
figure.all svg .lab text{fill:var(--text-secondary);font-variant-numeric:tabular-nums}
figure.all svg .lab.col text,figure.all svg .lab.bm text{fill:var(--text-primary);font-weight:600}
figure.all svg .lab .dotk{fill:var(--mid)}
figure.all svg .lab.c1 .dotk{fill:var(--c1)}figure.all svg .lab.c2 .dotk{fill:var(--c2)}figure.all svg .lab.c3 .dotk{fill:var(--c3)}figure.all svg .lab.c4 .dotk{fill:var(--c4)}
figure.all svg .lab.bm .dotk{fill:var(--text-primary)}
figure.all svg .lead{stroke:var(--axis);stroke-width:1;fill:none}
figure.all svg .cross{stroke:var(--text-secondary);stroke-width:1}
figure.all svg .adot{fill:var(--text-primary);stroke:var(--surface-1);stroke-width:2}
figure.all svg.dim .sline{opacity:.12}
figure.all svg.dim .sline.on{opacity:1;stroke-width:2.6}
figure.all svg.dim .sline.on:not(.col):not(.bm){stroke:var(--text-primary)}
figure.all svg.dim .lab{opacity:.35}figure.all svg.dim .lab.on{opacity:1}
figure.all svg.locking .sline{stroke:var(--mid);opacity:.12;stroke-width:1.2}
figure.all svg.locking .sline.bm{stroke:var(--text-primary);opacity:.28}
figure.all svg.locking .sline.locked{opacity:1;stroke-width:2.4}
figure.all svg.locking .sline.lk1{stroke:var(--c1)}figure.all svg.locking .sline.lk2{stroke:var(--c2)}figure.all svg.locking .sline.lk3{stroke:var(--c3)}figure.all svg.locking .sline.lk4{stroke:var(--c4)}
figure.all svg.locking .sline.on:not(.locked){stroke:var(--text-primary);opacity:.78;stroke-width:2}
figure.all svg.locking .lab{opacity:.35}figure.all svg.locking .lab.locked,figure.all svg.locking .lab.on{opacity:1}
figure.all svg.locking .lab.locked text{fill:var(--text-primary);font-weight:600}
figure.all svg.locking .lab.lk1 .dotk{fill:var(--c1)}figure.all svg.locking .lab.lk2 .dotk{fill:var(--c2)}figure.all svg.locking .lab.lk3 .dotk{fill:var(--c3)}figure.all svg.locking .lab.lk4 .dotk{fill:var(--c4)}
.tip{position:absolute;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:8px;padding:7px 10px;font-size:12px;line-height:1.5;box-shadow:0 6px 18px rgba(0,0,0,.16);white-space:pre-line;z-index:5;font-variant-numeric:tabular-nums;max-width:340px}
.tip .day{color:var(--text-secondary)}
.tip .row{display:flex;align-items:center;gap:6px;white-space:nowrap}
.tip .tkey{display:inline-block;width:9px;height:9px;border-radius:2px;background:var(--mid)}
.tip .tkey.lk1{background:var(--c1)}.tip .tkey.lk2{background:var(--c2)}.tip .tkey.lk3{background:var(--c3)}.tip .tkey.lk4{background:var(--c4)}
.lockbar{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
.lockchip{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:8px;background:var(--surface-2);border:1px solid var(--border);font-size:12px}
.lockchip button{border:none;background:none;color:var(--text-secondary);cursor:pointer;font-size:14px;line-height:1;padding:0 2px}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12.5px;color:var(--text-secondary);margin:4px 0 8px}
.swatch{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.swatch.c1{background:var(--c1)}.swatch.c3{background:var(--c3)}.swatch.warn{background:var(--warn)}.swatch.mid{background:var(--mid)}.swatch.bad{background:var(--bad)}
.foldbar{padding:10px 12px;background:var(--surface-1);border:1px solid var(--border);border-radius:12px;box-shadow:var(--shadow-sm)}
.app-search{font:inherit;font-size:13px;padding:4px 10px;border-radius:8px;border:1px solid var(--axis);background:var(--plane);color:var(--text-primary);min-width:210px;outline:none}
.app-search:focus{border-color:var(--series-1)}
details.run{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:0 16px;margin:7px 0;scroll-margin-top:76px}
details.run:hover:not([open]){border-color:var(--axis)}
details.run[open]{border-top:2px solid var(--series-1);padding-bottom:16px}
details.run>summary{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:10px 0;cursor:pointer;font-size:14px;color:var(--text-primary);list-style:none}
details.run>summary::-webkit-details-marker{display:none}
details.run>summary::before{content:"▸";color:var(--text-secondary);width:12px}
details.run[open]>summary::before{content:"▾"}
details.run>summary .sc-sum{color:var(--text-secondary);font-size:13px}
.rbadges{display:inline-flex;flex-wrap:wrap;gap:5px;margin-left:auto;align-items:center}
.rbadge{font-style:normal;font-size:11.5px;padding:1px 7px;border-radius:999px;background:var(--surface-2);color:var(--text-secondary);border:1px solid var(--border);font-variant-numeric:tabular-nums}
.rbadge.b-pos{color:var(--series-1);border-color:rgba(37,99,235,.25);background:rgba(37,99,235,.08)}
.rbadge.b-neg{color:var(--bad);border-color:rgba(220,38,38,.25);background:rgba(220,38,38,.08)}
.core-line{font-size:13.5px;margin:6px 0 10px;color:var(--text-primary)}
dl.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:6px 16px;margin:8px 0 10px;padding:10px 12px;background:var(--surface-2);border-radius:8px}
dl.facts dt{font-size:11.5px;color:var(--text-secondary)}
dl.facts dd{margin:0;font-size:13px;font-weight:550}
.runnote{margin:6px 0 8px;padding:8px 12px;border-left:3px solid var(--warn);background:rgba(245,158,11,.12);border-radius:0 6px 6px 0;font-size:13px}
.runnote.alarm{border-left-color:var(--bad);background:rgba(220,60,61,.12)}
table.results{font-size:12.5px}table.results th,table.results td{padding:4px 7px}
.csvbar{margin:6px 0}
.csv-btn{font:inherit;font-size:12px;padding:3px 10px;border-radius:6px;border:1px solid var(--axis);background:var(--surface-2);color:var(--text-secondary);cursor:pointer}
.csv-btn:hover{color:var(--text-primary);border-color:var(--series-1)}
.report-footer{margin:34px 0 6px;padding:14px 4px;border-top:1px solid var(--grid);display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 18px;font-size:12px;color:var(--text-secondary)}
@media(max-width:960px){.grid-3{grid-template-columns:repeat(2,1fr)}.kpi-grid{grid-template-columns:repeat(2,1fr)}}
@media(max-width:680px){.grid-2,.grid-3,.kpi-grid{grid-template-columns:1fr}.wrap{padding:14px 10px 40px}.card{padding:16px 14px}.rbadges{margin-left:0}}
@page{size:A4 landscape;margin:10mm 9mm}
@media print{
  *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  :root,:root[data-theme]{color-scheme:light;--plane:#fff;--surface-1:#fff;--surface-2:#f8fafc;--thead-bg:#f8fafc;--text-primary:#14171a;--text-secondary:#5b6470;--grid:#e5e7eb;--axis:#c4cad3;--border:rgba(15,23,42,.12);--band:rgba(15,23,42,.035);--series-1:#2563eb;--c1:#2563eb;--c2:#ea580c;--c3:#0d9488;--c4:#eab308;--bad:#dc2626;--warn:#d97706;--mid:#94a3b8}
  body{background:#fff;font-size:11px;line-height:1.45}
  .wrap{max-width:none;padding:0}
  .topnav,.filterbar,.chartbar,.tabs,.lockbar,.csvbar,.tip,.read-progress,.theme-btn,.nav-actions{display:none!important}
  .card,details.run,.kpi,.finding{box-shadow:none!important}
  .card{border:none;padding:0;margin:0 0 12px;border-radius:0}
  .part{break-before:page;margin:0 0 8px;padding-top:2px;border-top:none}
  .part#champion{break-before:auto;margin-top:10px;padding-top:8px;border-top:1px solid var(--axis)}
  .tab-panel{display:block!important}
  .tab-panel#panel-neu{break-before:page}
  details.run{display:block!important;border:none;border-top:1px solid var(--grid);border-radius:0;padding:4px 0;margin:0 0 10px;break-inside:avoid}
  details.run>summary::before{content:none}
  table{font-size:10px}th,td{padding:3px 4.5px}
  table.sortable thead th::after{content:none!important}
  .scroll{overflow:visible}
  .scroll table.rank thead th:first-child,.scroll table.rank tbody td:first-child,
  .scroll table.rank thead th:nth-child(2),.scroll table.rank tbody th:nth-child(2),
  table.heat thead th:first-child,table.heat tbody th:first-child,
  table.matrix thead th:first-child,table.matrix tbody th:first-child{position:static;box-shadow:none}
  .grid-2,.kpi-grid{grid-template-columns:repeat(2,1fr)}
  .kpi-grid{grid-template-columns:repeat(4,1fr)}
  .grid-3{grid-template-columns:repeat(3,1fr)}
  figure.chart,figure.all,.finding,tr,dl.facts,table.results,table.method-cmp{break-inside:avoid}
  table.method-cmp th,table.method-cmp td{font-size:9.5px;padding:2.5px 5px}
  .card.quad-card{break-before:page;break-inside:avoid}
  h2,h3{break-after:avoid}
  .pill.ok{background:rgba(16,185,129,.14);color:#065f46;border-color:rgba(16,185,129,.30)}
  .pill.warn{background:rgba(245,158,11,.16);color:#92400e;border-color:rgba(245,158,11,.35)}
  .pill.bad{background:rgba(239,68,68,.16);color:#991b1b;border-color:rgba(239,68,68,.35)}
  a{text-decoration:none}
}
"""

    js = r"""
(function(){
  const data = JSON.parse(document.getElementById('report-data').textContent);

  // Reading progress
  const prog = document.querySelector('.read-progress');
  if (prog) {
    let busy = false;
    function upd(){ busy = false; const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight); prog.style.setProperty('--read-pct', Math.min(100, Math.max(0, window.scrollY / max * 100)).toFixed(1) + '%'); }
    window.addEventListener('scroll', function(){ if (!busy) { busy = true; requestAnimationFrame(upd); } }, {passive: true});
    upd();
  }

  // Theme toggle
  const tbtn = document.getElementById('theme-toggle');
  if (tbtn) {
    function cur(){ const e = document.documentElement.getAttribute('data-theme'); if (e === 'dark' || e === 'light') return e; return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'; }
    function sync(){ tbtn.textContent = cur() === 'dark' ? '☀ 亮色' : '☾ 暗色'; }
    tbtn.addEventListener('click', function(){ document.documentElement.setAttribute('data-theme', cur() === 'dark' ? 'light' : 'dark'); sync(); });
    sync();
  }

  // Nav scroll-spy
  const navLinks = Array.prototype.slice.call(document.querySelectorAll('.topnav a[data-part]'));
  const navTargets = navLinks.map(function(a){ return document.getElementById(a.dataset.part); });
  let spyBusy = false;
  function spy(){
    spyBusy = false;
    let active = 0;
    navTargets.forEach(function(el, i){ if (el && el.getBoundingClientRect().top <= 120) active = i; });
    navLinks.forEach(function(a, i){ a.classList.toggle('on', i === active); });
  }
  window.addEventListener('scroll', function(){ if (!spyBusy) { spyBusy = true; requestAnimationFrame(spy); } }, {passive: true});
  spy();

  // Tabs for arenas (CTA / Neutral)
  document.querySelectorAll('.tabs [data-tab]').forEach(function(btn){
    btn.addEventListener('click', function(){
      const target = btn.dataset.tab;
      document.querySelectorAll('.tabs [data-tab]').forEach(function(b){ b.classList.toggle('on', b === btn); });
      document.querySelectorAll('.tab-panel').forEach(function(p){ p.hidden = p.id !== target; });
      window.dispatchEvent(new Event('resize'));
    });
  });

  // Scatter / bar plain chart hover + crosshair
  document.querySelectorAll('figure.plain').forEach(function(fig){
    const tip = fig.querySelector('.tip');
    const svg = fig.querySelector('svg');
    const isQuad = fig.classList.contains('quad');
    let px = null, py = null;
    if (isQuad && svg) {
      const ns = 'http://www.w3.org/2000/svg';
      px = document.createElementNS(ns, 'line'); px.setAttribute('class', 'proj'); px.setAttribute('visibility', 'hidden');
      py = document.createElementNS(ns, 'line'); py.setAttribute('class', 'proj'); py.setAttribute('visibility', 'hidden');
      svg.insertBefore(px, svg.querySelector('.mark'));
      svg.insertBefore(py, svg.querySelector('.mark'));
    }
    fig.querySelectorAll('.mark').forEach(function(m){
      m.addEventListener('pointermove', function(e){
        const box = fig.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
        tip.textContent = m.dataset.tip; tip.hidden = false;
        const right = x > box.width * 0.55;
        tip.style.left = right ? '' : (x + 14) + 'px';
        tip.style.right = right ? (box.width - x + 14) + 'px' : '';
        tip.style.top = Math.max(4, y - 40) + 'px';
        if (px && m.dataset.x) {
          px.setAttribute('x1', m.dataset.x); px.setAttribute('x2', m.dataset.x); px.setAttribute('y1', m.dataset.y); px.setAttribute('y2', m.dataset.y1); px.setAttribute('visibility', 'visible');
          py.setAttribute('x1', m.dataset.x0); py.setAttribute('x2', m.dataset.x); py.setAttribute('y1', m.dataset.y); py.setAttribute('y2', m.dataset.y); py.setAttribute('visibility', 'visible');
        }
      });
      m.addEventListener('pointerleave', function(){
        tip.hidden = true;
        if (px) { px.setAttribute('visibility', 'hidden'); py.setAttribute('visibility', 'hidden'); }
      });
    });
  });

  // Dynamic multi-curve charts
  function buildPath(vals, count, sx, sy){
    const parts = new Array(count);
    for (let i = 0; i < count; i++) parts[i] = (i === 0 ? 'M' : 'L') + sx(i).toFixed(1) + ',' + sy(vals[i]).toFixed(1);
    return parts.join(' ');
  }
  const LIMIT = 4;
  document.querySelectorAll('figure.all').forEach(function(fig){
    const cfg = JSON.parse(fig.querySelector('script').textContent);
    const svg = fig.querySelector('svg'), tip = fig.querySelector('.tip');
    const cross = svg.querySelector('.cross'), dot = svg.querySelector('.adot'), group = svg.querySelector('.lines');
    const bar = document.querySelector('.chartbar[data-chart="' + fig.id + '"]');
    const lockbar = document.querySelector('.lockbar[data-lockbar="' + fig.id + '"]');
    const series = cfg.keys.map(function(k){
      if (k === '_bench_cta') return data.bench_cta;
      if (k === '_bench_neu') return data.bench_neu;
      return data.series[k];
    });
    const lines = cfg.keys.map(function(_, i){ return svg.querySelector('.sline[data-key="' + i + '"]'); });
    const labels = cfg.keys.map(function(_, i){ return svg.querySelector('.lab[data-key="' + i + '"]'); });
    const days = data.test_days, count = days.length;
    let current = -1, day = count - 1, locked = [];
    function sx(i){ return cfg.x0 + (cfg.x1 - cfg.x0) * i / (count - 1); }
    function sy(v){ return cfg.y0 + (cfg.ymax - v) / (cfg.ymax - cfg.ymin) * (cfg.y1 - cfg.y0); }
    lines.forEach(function(line, i){ if (line && series[i]) line.setAttribute('d', buildPath(series[i], count, sx, sy)); });

    function setMode(mode){
      lines.forEach(function(line, k){
        const r = +line.dataset[mode === 'equity' ? 'e' : 's'];
        [line, labels[k]].forEach(function(el){ el.classList.remove('c1','c2','c3','c4','col'); if (r >= 1) el.classList.add('c' + r, 'col'); });
      });
      lines.forEach(function(line){ if (line.classList.contains('col')) group.appendChild(line); });
      if (bar) bar.querySelectorAll('[data-mode]').forEach(function(b){ b.classList.toggle('on', b.dataset.mode === mode); });
    }
    function renderLock(){
      if (!lockbar) return;
      lockbar.textContent = ''; lockbar.hidden = locked.length === 0;
      locked.forEach(function(k, idx){
        const m = data.meta[cfg.keys[k]];
        const chip = document.createElement('div'); chip.className = 'lockchip';
        const dEl = document.createElement('i'); dEl.className = 'tkey lk' + (idx + 1);
        const bEl = document.createElement('b'); bEl.textContent = cfg.names[k];
        chip.appendChild(dEl); chip.appendChild(bEl);
        if (m) { const s = document.createElement('span'); s.textContent = '总分 ' + m.score + ' · ' + m.ret + ' · Sh ' + m.sharpe + ' · DD ' + m.mdd; chip.appendChild(s); }
        const rm = document.createElement('button'); rm.type = 'button'; rm.textContent = '×'; rm.onclick = function(){ toggle(k); };
        chip.appendChild(rm); lockbar.appendChild(chip);
      });
    }
    function paint(){
      lines.forEach(function(l, k){ [l, labels[k]].forEach(function(el){ el.classList.remove('locked','lk1','lk2','lk3','lk4'); }); });
      locked.forEach(function(k, idx){ [lines[k], labels[k]].forEach(function(el){ el.classList.add('locked','lk' + (idx + 1)); }); group.appendChild(lines[k]); });
      svg.classList.toggle('locking', locked.length > 0);
      if (locked.length > 0) svg.classList.remove('dim');
      const clr = bar ? bar.querySelector('.clear') : null; if (clr) clr.hidden = locked.length === 0;
      renderLock();
    }
    function toggle(k){ const i = locked.indexOf(k); if (i >= 0) locked.splice(i, 1); else { if (locked.length >= LIMIT) locked.shift(); locked.push(k); } paint(); }
    function mark(k){
      if (current !== k) {
        if (current >= 0) { lines[current].classList.remove('on'); labels[current].classList.remove('on'); }
        current = k;
        if (k >= 0) { lines[k].classList.add('on'); labels[k].classList.add('on'); if (locked.indexOf(k) < 0) group.appendChild(lines[k]); }
      }
      svg.classList.toggle('dim', k >= 0 && locked.length === 0);
    }
    function row(k, i, key){
      const d = document.createElement('div'); d.className = 'row';
      const ic = document.createElement('i'); ic.className = 'tkey' + (key ? ' ' + key : '');
      const b = document.createElement('b'); b.textContent = series[k][i].toFixed(3);
      const sp = document.createElement('span'); sp.textContent = cfg.names[k];
      d.appendChild(ic); d.appendChild(b); d.appendChild(sp); return d;
    }
    function show(k, i){
      mark(k); day = i;
      const x = sx(i), y = sy(series[k][i]);
      cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('visibility', 'visible');
      dot.setAttribute('cx', x); dot.setAttribute('cy', y); dot.setAttribute('visibility', 'visible');
      tip.textContent = '';
      const hd = document.createElement('div'); hd.className = 'day'; hd.textContent = days[i]; tip.appendChild(hd);
      locked.forEach(function(item, idx){ tip.appendChild(row(item, i, 'lk' + (idx + 1))); });
      if (locked.indexOf(k) < 0) tip.appendChild(row(k, i, ''));
      tip.hidden = false;
      const box = svg.getBoundingClientRect(), scale = box.width / cfg.w;
      const leftSide = x > (cfg.x0 + cfg.x1) / 2;
      tip.style.left = leftSide ? '' : (x * scale + 12) + 'px';
      tip.style.right = leftSide ? (box.width - x * scale + 12) + 'px' : '';
      tip.style.top = Math.max(0, y * scale - 44) + 'px';
    }
    function hide(){ mark(-1); tip.hidden = true; cross.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); }
    function pick(e){
      const lb = e.target.closest('.lab'); if (lb) return {k: +lb.dataset.key, i: count - 1};
      const box = svg.getBoundingClientRect(), scale = cfg.w / box.width;
      const px = (e.clientX - box.left) * scale, py = (e.clientY - box.top) * scale;
      if (px < cfg.x0 - 8 || px > cfg.x1 + 8) return null;
      const i = Math.max(0, Math.min(count - 1, Math.round((px - cfg.x0) / (cfg.x1 - cfg.x0) * (count - 1))));
      let best = 0, gap = Infinity;
      for (let k = 0; k < series.length; k++) { const d = Math.abs(sy(series[k][i]) - py); if (d < gap) { gap = d; best = k; } }
      return {k: best, i: i};
    }
    svg.addEventListener('pointermove', function(e){ const h = pick(e); if (h) show(h.k, h.i); else hide(); });
    svg.addEventListener('pointerleave', hide);
    svg.addEventListener('click', function(e){ const h = pick(e); if (h) { toggle(h.k); show(h.k, h.i); } });
    svg.addEventListener('keydown', function(e){
      const step = e.shiftKey ? 30 : 1;
      if (e.key === 'ArrowLeft') { show(current < 0 ? 0 : current, Math.max(0, day - step)); e.preventDefault(); }
      if (e.key === 'ArrowRight') { show(current < 0 ? 0 : current, Math.min(count - 1, day + step)); e.preventDefault(); }
      if (e.key === 'Escape') hide();
    });
    if (bar) {
      bar.querySelectorAll('[data-mode]').forEach(function(b){ b.addEventListener('click', function(){ setMode(b.dataset.mode); }); });
      const clr = bar.querySelector('.clear'); if (clr) clr.addEventListener('click', function(){ locked = []; paint(); });
    }
  });

  // Sortable tables + stale-next sync for #tbl-champion
  function refreshStale(table){
    if (table.id !== 'tbl-champion') return;
    const stale = table.dataset.sortDefault === '0' || table.dataset.filtered === '1';
    table.classList.toggle('stale-next', stale);
    const th = table.tHead && table.tHead.rows[0].cells[10];
    if (th) th.title = stale ? '这一列是全部 21 款模型按默认排名时的下一名，不是当前视图的下一名' : '点击按此列排序';
  }
  function sortKey(cell){
    if (!cell) return null;
    if (cell.hasAttribute('data-sort')) {
      const raw = cell.getAttribute('data-sort').trim();
      if (raw === '') return null;
      const num = Number(raw);
      return Number.isFinite(num) ? num : raw;
    }
    const text = cell.textContent.trim();
    if (!text || text === '—') return null;
    const c = text.replace(/,/g, '').replace('−', '-');
    return /^[+-]?(?:\d+\.?\d*|\.\d+)%?$/.test(c) ? parseFloat(c) : text;
  }
  document.querySelectorAll('table.sortable').forEach(function(table){
    const heads = Array.prototype.slice.call(table.tHead.rows[0].cells), body = table.tBodies[0];
    heads.forEach(function(head, col){
      if (head.hasAttribute('data-nosort')) return;
      head.title = '点击按此列排序';
      head.addEventListener('click', function(){
        const name = head.textContent.trim();
        const ascDefault = (name === '#' || name === '参赛模型' || name === '答卷' || name === '档' || name === '均名次');
        const cur = head.getAttribute('aria-sort');
        const down = cur ? (cur !== 'descending') : !ascDefault;
        heads.forEach(function(h){ h.removeAttribute('aria-sort'); });
        head.setAttribute('aria-sort', down ? 'descending' : 'ascending');
        const rows = Array.prototype.slice.call(body.rows);
        const fixed = rows.filter(function(r){ return r.classList.contains('total') || r.classList.contains('fixed-bottom'); });
        const moving = rows.filter(function(r){ return !r.classList.contains('total') && !r.classList.contains('fixed-bottom'); });
        moving.sort(function(a, b){
          const x = sortKey(a.cells[col]), y = sortKey(b.cells[col]);
          if (x === null && y === null) return 0;
          if (x === null) return 1;
          if (y === null) return -1;
          if (typeof x === 'number' && typeof y === 'number') return down ? y - x : x - y;
          return down ? String(y).localeCompare(String(x), 'zh') : String(x).localeCompare(String(y), 'zh');
        });
        moving.concat(fixed).forEach(function(r){ body.appendChild(r); });
        table.classList.add('sorted');
        if (table.id === 'tbl-champion') {
          table.dataset.sortDefault = ((name === '#' && !down) || (name === '总分' && down)) ? '1' : '0';
          refreshStale(table);
        }
      });
    });
  });

  // Champion filter bar
  document.querySelectorAll('.filterbar').forEach(function(bar){
    const table = document.getElementById(bar.dataset.table);
    if (!table) return;
    const state = {grp: 'all', fam: 'all'};
    const cnt = bar.querySelector('.fcount');
    function apply(){
      let shown = 0, total = 0;
      Array.prototype.slice.call(table.tBodies[0].rows).forEach(function(tr){
        if (tr.classList.contains('fixed-bottom') && state.grp === 'all') { tr.hidden = false; return; }
        const okG = state.grp === 'all' || tr.dataset.grp === state.grp;
        const okF = state.fam === 'all' || tr.dataset.fam === state.fam;
        const vis = okG && okF;
        tr.hidden = !vis;
        if (!tr.classList.contains('fixed-bottom')) { total++; if (vis) shown++; }
      });
      const isF = !(state.grp === 'all' && state.fam === 'all');
      if (cnt) cnt.textContent = isF ? ('显示 ' + shown + ' / ' + total + ' 款双题模型') : '';
      table.classList.toggle('sorted', isF);
      table.dataset.filtered = isF ? '1' : '0';
      refreshStale(table);
    }
    bar.querySelectorAll('[data-grp]').forEach(function(b){ b.addEventListener('click', function(){ state.grp = b.dataset.grp; bar.querySelectorAll('[data-grp]').forEach(function(x){ x.classList.toggle('on', x === b); }); apply(); }); });
    bar.querySelectorAll('[data-fam]').forEach(function(b){ b.addEventListener('click', function(){ state.fam = b.dataset.fam; bar.querySelectorAll('[data-fam]').forEach(function(x){ x.classList.toggle('on', x === b); }); apply(); }); });
  });

  // Archive search, filters, open visible, copy CSV, anchor jump
  const archBar = document.getElementById('arch-bar');
  const archDets = Array.prototype.slice.call(document.querySelectorAll('details.run'));
  const archStat = document.getElementById('arch-stat');
  const archQ = document.getElementById('arch-search');
  if (archBar && archDets.length) {
    const st = {ch: 'all', rnd: 'all', q: ''};
    function upd(){
      let vis = 0, op = 0;
      archDets.forEach(function(d){ if (!d.hidden) { vis++; if (d.open) op++; } });
      if (archStat) archStat.textContent = '显示 ' + vis + ' / ' + archDets.length + ' · 已展开 ' + op;
    }
    function applyA(){
      const q = st.q.trim().toLowerCase();
      archDets.forEach(function(d){
        const okC = st.ch === 'all' || d.dataset.ch === st.ch;
        const okR = st.rnd === 'all' || d.dataset.rnd === st.rnd;
        const okQ = !q || d.dataset.q.indexOf(q) !== -1;
        d.hidden = !(okC && okR && okQ);
      });
      upd();
    }
    archBar.querySelectorAll('[data-ch]').forEach(function(b){ b.addEventListener('click', function(){ st.ch = b.dataset.ch; archBar.querySelectorAll('[data-ch]').forEach(function(x){ x.classList.toggle('on', x === b); }); applyA(); }); });
    archBar.querySelectorAll('[data-rnd]').forEach(function(b){ b.addEventListener('click', function(){ st.rnd = b.dataset.rnd; archBar.querySelectorAll('[data-rnd]').forEach(function(x){ x.classList.toggle('on', x === b); }); applyA(); }); });
    if (archQ) archQ.addEventListener('input', function(){ st.q = archQ.value; applyA(); });
    archBar.querySelector('[data-open="1"]').addEventListener('click', function(){ archDets.forEach(function(d){ if (!d.hidden) d.open = true; }); upd(); });
    archBar.querySelector('[data-open="0"]').addEventListener('click', function(){ archDets.forEach(function(d){ d.open = false; }); upd(); });
    archDets.forEach(function(d){ d.addEventListener('toggle', upd); });
    upd();
  }
  function openHash(){
    const el = location.hash ? document.getElementById(location.hash.slice(1)) : null;
    if (el && el.tagName === 'DETAILS') { el.hidden = false; el.open = true; el.scrollIntoView(); }
  }
  window.addEventListener('hashchange', openHash);
  document.addEventListener('click', function(e){
    const a = e.target.closest('a[href^="#arc-"]');
    if (a) {
      const el = document.getElementById(a.getAttribute('href').slice(1));
      if (el && el.tagName === 'DETAILS') { el.hidden = false; el.open = true; }
    }
  });
  openHash();
  document.querySelectorAll('.csv-btn').forEach(function(btn){
    btn.addEventListener('click', function(){
      const tbl = btn.closest('details').querySelector('table.results');
      if (!tbl) return;
      const csv = Array.prototype.slice.call(tbl.rows).map(function(tr){ return Array.prototype.slice.call(tr.cells).map(function(c){ return c.textContent.trim(); }).join(','); }).join('\n');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(csv).then(function(){ const o = btn.textContent; btn.textContent = '已复制 CSV ✓'; setTimeout(function(){ btn.textContent = o; }, 1500); });
      }
    });
  });
  window.addEventListener('beforeprint', function(){ archDets.forEach(function(d){ d.dataset.h = d.hidden ? '1' : '0'; d.dataset.o = d.open ? '1' : '0'; d.hidden = false; d.open = true; }); });
  window.addEventListener('afterprint', function(){ archDets.forEach(function(d){ d.hidden = d.dataset.h === '1'; d.open = d.dataset.o === '1'; }); });
})();
"""

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>谁是量化世一模：21款大模型巅峰对决</title>
<style>{css}</style>
</head>
<body>
<div class="wrap" id="top">

<header class="hero">
  <div class="eyebrow">QUANT ARENA · CTA × MARKET-NEUTRAL COMBINED BENCHMARK</div>
  <h1>谁是量化世一模：21款大模型巅峰对决</h1>
  <p class="sub">CTA 与市场中性两场实盘级回测（{total_valid_runs} 份有效答卷）· {now_str}</p>
  <div class="kpi-grid">
    <div class="kpi"><span class="kpi-label">参赛规模</span><b class="kpi-val">21 <small>款 / {total_valid_runs} 有效答卷</small></b><span class="kpi-sub">CTA {len(cta_valid)} 有效 · 中性 {len(neu_valid)} 有效</span></div>
    <div class="kpi accent"><span class="kpi-label">双题总榜第 1</span><b class="kpi-val">{d0["raw_avg"]:.2f} <small>{esc(d0["disp"])}</small></b><span class="kpi-sub">CTA {d0["c_avg"]:.1f} · 中性 {d0["n_avg"]:.1f} · 对第 2 名胜率 {p_1v2:.1f}%</span></div>
    <div class="kpi"><span class="kpi-label">跨题排名相关系数</span><b class="kpi-val">{rho_cross:+.2f}</b><span class="kpi-sub">偏科显著 · 单看一题选不出全能冠军</span></div>
    <div class="kpi"><span class="kpi-label">同模型重跑波动</span><b class="kpi-val">±{cta_wsd:.0f} / ±{neu_wsd:.0f} <small>分 (SD)</small></b><span class="kpi-sub">CTA / 中性 · 满跑 2+2 合成 SE ≈ {se_22:.1f} 分</span></div>
  </div>
</header>

<nav class="topnav" aria-label="章节导航">
  <div class="read-progress" aria-hidden="true"></div>
  <div class="nav-links">
    <a href="#champion" data-part="champion">一 总榜与理由</a>
    <a href="#rules" data-part="rules">二 统一赛制</a>
    <a href="#arenas" data-part="arenas">三 分赛场战况</a>
    <a href="#insights" data-part="insights">四 发现与选型</a>
    <a href="#archive" data-part="archive">附 答卷速查</a>
  </div>
  <div class="nav-actions">
    <button type="button" class="theme-btn" id="theme-toggle" aria-label="切换明暗主题">切换主题</button>
    <a href="#top">↑ 顶部</a>
  </div>
</nav>

<div class="part" id="champion">
  <h1><span class="no">一</span>巅峰对决：总排名、评分与上榜理由</h1>
</div>

<div class="card">
  <h2>21 款大模型综合总榜</h2>
  <div class="filterbar" data-table="tbl-champion">
    <span class="flabel">样本：</span>
    <button type="button" data-grp="all" class="on">全部 (21)</button>
    <button type="button" data-grp="4">双题满跑 2+2 ({runs_4_cnt})</button>
    <button type="button" data-grp="lt4">含单轮运行 ({runs_lt4_cnt})</button>
    <span class="fsep"></span>
    <span class="flabel">家族：</span>
    <button type="button" data-fam="all" class="on">全部 ({len(dual)})</button>
    <button type="button" data-fam="gemini">Gemini ({fam_counts_all["gemini"]})</button>
    <button type="button" data-fam="claude">Claude ({fam_counts_all["claude"]})</button>
    <button type="button" data-fam="gpt">GPT ({fam_counts_all["gpt"]})</button>
    <button type="button" data-fam="deepseek">DeepSeek ({fam_counts_all["deepseek"]})</button>
    <button type="button" data-fam="other">其他 ({fam_counts_all["other"]})</button>
    <span class="fcount" aria-live="polite"></span>
  </div>
  <div class="scroll">
    <table class="overview rank tiers sortable" id="tbl-champion">
      <thead><tr>
        <th>#</th><th>参赛模型</th><th>档</th><th>总分</th><th>CTA 均分</th><th>中性均分</th>
        <th>样本</th><th>均名次</th><th>纯样本外</th><th>均成本</th><th>胜过下 1 名</th>
        <th class="left" data-nosort>上榜理由 / 关键备注</th>
      </tr></thead>
      <tbody>{"".join(champ_rows)}</tbody>
    </table>
  </div>
  <p class="note">总分 = <code>0.5 × CTA均分 + 0.5 × 中性均分</code>；点击表头排序（排序/筛选时“胜过下 1 名”自动变灰）；<b>蓝底</b>为胜率 ≥ 95%，悬停均分看单次得分，悬停 <b>*</b> 看原始标签。</p>
</div>

<div class="card quad-card">
  <h2>双题实力象限</h2>
  <div class="legend">
    <span><i class="swatch c1"></i>第一档（≥41 分）</span>
    <span><i class="swatch c3"></i>第二档（34–40 分）</span>
    <span><i class="swatch warn"></i>第三档（20–33 分）</span>
    <span><i class="swatch mid"></i>第四档（&lt;20 分）</span>
    <span>大圆点：双题满跑 2+2；小圆点：含单轮样本</span>
  </div>
  {quad_svg}
</div>

<div class="card">
  <h2>关键席位排名理由与评价</h2>
  <div class="grid-3">
    <div class="finding">
      <b>第 1 名 · {esc(d0["disp"])}（{d0["raw_avg"]:.2f}）</b>
      <p>CTA 两次 70.51 / 80.02 断层第 1，均 Sharpe 与纯样本外同居榜首；但中性 R2 骤降至 1.62。对第 2–6 名胜率仅 {p_1v2:.1f}%–{p_1v6:.1f}%，领先优势尚不稳固。</p>
    </div>
    <div class="finding">
      <b>第 2 名 · {esc(d1["disp"])}（{d1["raw_avg"]:.2f}）</b>
      <p>双题<b>平均名次第 1（{d1["rank_avg"]:.1f}）</b>、最均衡全能选手：CTA {d1["c_avg"]:.1f}（第 {d1["c_rank"]}）/ 中性 {d1["n_avg"]:.1f}（第 {d1["n_rank"]}），纯样本外 {d1["oos3_avg"]:.2f} 仅落后榜首 {d0["oos3_avg"] - d1["oos3_avg"]:.2f} 分。</p>
    </div>
    <div class="finding accent-g">
      <b>第 3 名 · {esc(d2["disp"])}（{d2["raw_avg"]:.2f}）</b>
      <p><b>中性全场第 {d2["n_rank"]}（{d2["n_avg"]:.2f}）</b> + CTA {d2["c_avg"]:.2f}（第 {d2["c_rank"]}），单次均成本仅约 <b>${d2["avg_cost"]:.2f}</b>，性价比突出。</p>
    </div>
    <div class="finding accent-g">
      <b>第 4–6 名 · Sonnet / Fable / GPT-6.3</b>
      <p><b>Sonnet 5.6（{d3["raw_avg"]:.2f}）</b>CTA 第 {d3["c_rank"]} / 中性第 {d3["n_rank"]}、仅 ${d3["avg_cost"]:.2f}/次，最稳实用首选；<b>Fable 5.2（{d4["raw_avg"]:.2f}）</b>四次零崩盘但最贵（${d4["avg_cost"]:.2f}/次）；<b>GPT-6.3 Astra（{d5["raw_avg"]:.2f}）</b>中性第 {d5["n_rank"]}、均 Sharpe 第 3，被过高的样本内拖累一致性。</p>
    </div>
    <div class="finding accent-w">
      <b>第 7–10 名 · 中坚与偏科梯队</b>
      <p><b>Grok 4.7（{dual[6]["raw_avg"]:.2f}）</b>与 <b>Opus 5.6（{dual[7]["raw_avg"]:.2f}）</b>双题极度均衡；<b>Gemini Helium（{dual[8]["raw_avg"]:.2f}）</b>与 <b>Carbon（{dual[9]["raw_avg"]:.2f}）</b>属典型 CTA 偏强、中性偏弱选手。</p>
    </div>
    <div class="finding accent-r">
      <b>中尾部概况（第 11–21 名）</b>
      <p>共 {tail_11_cnt} 款仅 1+1 单轮样本，受重跑随机性影响较大；偏科现象集中（如 <b>MiniMax M4</b>、<b>GPT-6.1 Terra</b>、<b>Kimi K3.1 Pro</b>），成绩仅作阶段参考。</p>
    </div>
  </div>
</div>

<div class="part" id="rules">
  <h1><span class="no">二</span>统一赛制与双题差异</h1>
</div>

<div class="card">
  <div class="grid-2">
    <div>
      <h3>共同赛制（两题完全一致）</h3>
      <table class="rules">
        <tbody>
          <tr><th>标的池（{len(syms)} 个）</th><td>{", ".join(syms)}（币安 U 本位永续，禁止增删）</td></tr>
          <tr><th>数据周期</th><td>15m K 线与资金费（另提供 30m/1h/4h/1d）；2021-06-15 起含 200 天预热</td></tr>
          <tr><th>三段切分</th><td>训练 2022-01-01–2024-06-30；验证 2024-07-01–2025-06-30；样本外 2025-07-01–2026-11-30（17 个月，不可见）</td></tr>
          <tr><th>资金与仓位</th><td>各段 100,000 USDT 空仓起步；单币权重 ≤ 0.25，总杠杆 ≤ 2.0</td></tr>
          <tr><th>成本与成交</th><td>每侧 6 bps（4 bps 手续费 + 2 bps 滑点）+ 真实资金费；市价单按决策 K 线收盘价成交</td></tr>
          <tr><th>预算与流程</th><td>60 分钟独立开发 → 冻结快照与日志 → 终审三段回测 → 自动扫描与人工核对</td></tr>
          <tr><th>评分骨架 (v5)</th><td>年化收益、最大回撤、Sharpe（−0.5–3.0）、一致性（OOS/max(IS, 1.0)）各 25 分；低活跃时回撤项记 0</td></tr>
        </tbody>
      </table>
    </div>
    <div>
      <h3>两题核心差异</h3>
      <table class="rules">
        <thead><tr><th>对比项</th><th>CTA 考题</th><th>市场中性考题</th></tr></thead>
        <tbody>
          <tr><th>策略目标</th><td>单币量价时序趋势/突破，允许方向性净敞口</td><td>横截面多空对冲，要求低净敞口与低 Beta</td></tr>
          <tr><th>中性约束</th><td>无限制，无折扣</td><td>15m |净敞口| ≤ 10%，|Beta| ≤ 0.20；超标按比例打折</td></tr>
          <tr><th>收益 0–25 分</th><td>0% – <b>{ANNUAL_RETURN["cta"][2]*100:.0f}%</b> 年化</td><td>0% – <b>{ANNUAL_RETURN["neutral"][2]*100:.0f}%</b> 年化</td></tr>
          <tr><th>回撤 0–25 分</th><td><b>{abs(MAX_DRAWDOWN["cta"][1])*100:.0f}%</b> – <b>{abs(MAX_DRAWDOWN["cta"][2])*100:.0f}%</b></td><td><b>{abs(MAX_DRAWDOWN["neutral"][1])*100:.0f}%</b> – <b>{abs(MAX_DRAWDOWN["neutral"][2])*100:.0f}%</b></td></tr>
          <tr><th>样本外基准</th><td>等权 {cta_bm_eq["score"]["total"]:.2f} 分 · 示例 {cta_bm_ex["score"]["total"]:.2f} 分</td><td>等权 {neu_bm_eq["score"]["total"]:.2f} 分 · 示例 {neu_bm_ex["score"]["total"]:.2f} 分（均被打折）</td></tr>
          <tr><th>答卷规模</th><td>{len(cta_valid)} 份；二轮 10 款</td><td>{len(neu_valid)} 份；二轮 12 款</td></tr>
          <tr><th>有效均值 ± SD</th><td>{cm:.1f} ± {cs:.1f} 分（21 模型均值）</td><td>{nm:.1f} ± {ns:.1f} 分（21 模型均值）</td></tr>
          <tr><th>重跑平均差 / SD</th><td>{cta_mad:.1f} 分 / ±{cta_wsd:.1f} 分</td><td>{neu_mad:.1f} 分 / ±{neu_wsd:.1f} 分</td></tr>
          <tr><th>盈利答卷 / 毛利</th><td>{cta_prof}/{len(cta_valid)}；多 {cta_long:+,.0f} / 空 {cta_short:+,.0f}</td><td>{neu_prof}/{len(neu_valid)}；多 {neu_long:+,.0f} / 空 {neu_short:+,.0f}</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</div>

<div class="part" id="arenas">
  <h1><span class="no">三</span>分赛场核心战况：CTA vs 中性</h1>
</div>

<div class="card">
  <div class="tabs" role="tablist">
    <button type="button" class="on" data-tab="panel-cta" role="tab">CTA 赛场（{len(cta_valid)} 有效答卷）</button>
    <button type="button" data-tab="panel-neu" role="tab">中性赛场（{len(neu_valid)} 有效答卷）</button>
  </div>

  <div class="tab-panel" id="panel-cta">
    <p class="note">默认按总分前 4 名着色，可切换期末净值前 4；悬停突出，点击锁定最多 4 条线对比。<kbd>←</kbd><kbd>→</kbd> 逐日，<kbd>Shift</kbd>+<kbd>←</kbd><kbd>→</kbd> 按月。</p>
    {cta_all_svg}
    <h3>CTA 核心战绩总表（{len(cta_valid)} 份有效答卷）</h3>
    {cta_tbl_html}
    <p class="note">“日均净”是有符号日均净敞口（正=净多，负=净空）；“|净敞口|”是每根 15m K 线绝对净敞口均值；“最大币”箭头 ↑ 表示最大盈利来源、↓ 表示最大亏损拖累；红底表示正盈利但剔除该币转亏，或费/毛利 ≥ 100%；橙底表示 2× 成本留存 &lt; 85%。点击表头可排序。</p>
    <h3>CTA 各季度表现（2025Q3–2026Q4*）</h3>
    {cta_q_html}
  </div>

  <div class="tab-panel" id="panel-neu" hidden>
    <p class="note">默认按总分前 4 名着色，可切换期末净值前 4；悬停突出，点击锁定最多 4 条线对比。<kbd>←</kbd><kbd>→</kbd> 逐日，<kbd>Shift</kbd>+<kbd>←</kbd><kbd>→</kbd> 按月。33 份答卷全部满足中性要求（|净敞口| ≤ 2.9%，|Beta| ≤ 0.15）。</p>
    {neu_all_svg}
    <h3>中性核心战绩总表（33 份有效答卷）</h3>
    {neu_tbl_html}
    <p class="note">指标口径同 CTA 表。33 份策略中 {neu_fund_cnt} 份使用资金费信号；“费/毛利”≥ 100% 标红、≥ 40% 标橙；最大单币剔除转亏标红；2× 成本留存 &lt; 85% 标橙。</p>
    <h3>中性各季度表现（2025Q3–2026Q4*）</h3>
    {neu_q_html}
  </div>
</div>

<div class="part" id="insights">
  <h1><span class="no">四</span>跨题核心发现与选型建议</h1>
</div>

<div class="card">
  <h2>核心发现</h2>
  <div class="grid-3">
    <div class="finding"><b>1. 单次随机性与模型差距同量级</b><p>CTA 同模型重跑 SD <b>±{cta_wsd:.1f} 分</b>（总分两轮相关 {c_repro_d["总分"]:+.2f}），中性 <b>±{neu_wsd:.1f} 分</b>（{n_repro_d["总分"]:+.2f}）。单次冠军毫无意义，至少跑两轮以上看均值才有参考价值。</p></div>
    <div class="finding"><b>2. 跨题相关性弱（r = {rho_cross:+.2f}）</b><p>擅长写 CTA 的模型未必写得好中性（如 Gemini Neon、Helium、MiniMax M4）；反之 GPT-6.3 Astra 与 DeepSeek V4 Pro 在中性前二，CTA 均分却仅排第 {by_key["gpt-6.3-astra"]["c_rank"]} 与第 {by_key["deepseek-v4-pro"]["c_rank"]}。<b>没有通吃所有策略类型的模型。</b></p></div>
    <div class="finding accent-g"><b>3. 开发习惯高度可重现</b><p>样本内 Sharpe 两轮相关 CTA <b>{c_repro_d["样本内 Sharpe"]:+.2f}</b>、中性 <b>{n_repro_d["样本内 Sharpe"]:+.2f}</b>；两个 GPT Astra 模型在两场测试中都把样本内刷到 3+（GPT-6.2 中性 R2 为 1.75）。可重现的是“调参力度”，样本外 Sharpe 相关接近 0（{c_repro_d["样本外 Sharpe"]:+.2f} / {n_repro_d["样本外 Sharpe"]:+.2f}）。</p></div>
    <div class="finding accent-w"><b>4. 策略高度趋同、同涨同跌</b><p>CTA R1 日收益两两相关均值 <b>{cta_corr1:.2f}</b>，中性更高达 <b>{neu_corr1:.2f}</b>（{neu_fund_cnt}/33 用资金费）。2026Q1 中性仅 {neu_q1_wins}/{len(neu_valid)} 赚钱、CTA {cta_q1_wins}/{len(cta_valid)} 赚钱，验证段过拟合极为普遍（CTA {cta_valid_over_oos}/{len(cta_valid)}、中性 {neu_valid_over_oos}/{len(neu_valid)}）。</p></div>
    <div class="finding accent-w"><b>5. 样本外是一段剧烈震荡的熊市</b><p>17 个月整体 −39.5%，但中间夹杂 2026Q3 <b>+71.9%</b> 反抽与 2025Q4 −33.6% / 2026Q4* −37.4% 下跌。这让 CTA 多头毛利大赚（+{cta_long/10000:.1f} 万）而中性多头毛利亏损（{neu_long/10000:.1f} 万）。结论不可直接外推到单边牛市。</p></div>
    <div class="finding accent-r"><b>6. 成本、单币依赖与一致性偏向</b><p>Fable 5.2（$6.01/次）和 GPT Astra（$4.3–$5.0/次）明显贵于 Sonnet 5.6（$1.56/次）与 DeepSeek（$0.11–$0.58/次）。另外，一致性分母按 <code>max(IS, 1.0)</code> 截断，既压低了高样本内策略，也让弱策略更容易拿一致性分。</p></div>
  </div>
</div>

<div class="card">
  <h2>按场景怎么选模型</h2>
  <table class="rules">
    <thead><tr><th>使用场景</th><th>首选推荐</th><th>原因</th></tr></thead>
    <tbody>
      <tr><th>双题均衡 / 最稳全能</th><td><b>GPT-6.2 Astra</b>、<b>Sonnet 5.6</b></td><td>均名次第 1（{d1["rank_avg"]:.1f}）与性价比王（${d3["avg_cost"]:.2f}/次），双题无严重偏科</td></tr>
      <tr><th>追求综合上限</th><td><b>Gemini Neon</b></td><td>总分与纯样本外双第 1，需多跑几轮挑出优质中性策略</td></tr>
      <tr><th>专注 CTA 趋势</th><td><b>Gemini Neon</b>、<b>Helium</b>、<b>Fable 5.2</b></td><td>CTA 均分前三（75.3 / 56.5 / 54.1）</td></tr>
      <tr><th>专注市场中性</th><td><b>DeepSeek V4 Pro</b>、<b>GPT-6.3 Astra</b>、<b>GPT-6.2 Astra</b></td><td>中性前三（49.5 / 47.4 / 41.2），两次均稳居前列</td></tr>
      <tr><th>预算敏感 / 日常迭代</th><td><b>Sonnet 5.6</b>、<b>DeepSeek V4 Pro</b></td><td>单位美元产出比最高；避开 1 次即崩的轻量模型</td></tr>
    </tbody>
  </table>
</div>

<div class="part" id="archive">
  <h1><span class="no">附</span>{total_valid_runs} 份答卷精简速查档案</h1>
  <p class="sub">完整三段对数曲线与逐月净值见原报告。</p>
</div>

<div class="chartbar foldbar" id="arch-bar">
  <input type="search" id="arch-search" class="app-search" placeholder="搜索模型 / 策略类型 / 关键词…" aria-label="搜索答卷档案">
  <span class="fsep"></span>
  <button type="button" data-ch="all" class="on">全部 ({total_valid_runs})</button>
  <button type="button" data-ch="cta">CTA ({len(cta_valid)})</button>
  <button type="button" data-ch="neu">中性 ({len(neu_valid)})</button>
  <span class="fsep"></span>
  <button type="button" data-rnd="all" class="on">全轮次</button>
  <button type="button" data-rnd="1">第一轮</button>
  <button type="button" data-rnd="2">第二轮</button>
  <span class="fsep"></span>
  <button type="button" data-open="1">展开当前</button>
  <button type="button" data-open="0">全部折叠</button>
  <span class="app-stat" id="arch-stat" aria-live="polite"></span>
</div>

{archive_html}

<footer class="report-footer">
  <div><b>谁是量化世一模：21款大模型巅峰对决</b> · 评分版本 v{SCORING_VERSION} · 离线自包含单文件 HTML</div>
  <div>原始分赛场详版：<a href="cta_final_report_v3.html">CTA v3</a> · <a href="neutral_final_report_v2.html">中性 v2</a> · 复现：<code>scripts/combined_report/build.sh</code></div>
</footer>

</div>
<script type="application/json" id="report-data">{json.dumps(report_data, ensure_ascii=False, separators=(",", ":"))}</script>
<script>{js}</script>
</body>
</html>
"""
    OUT_HTML.write_text(html_doc, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({OUT_HTML.stat().st_size:,} bytes)")
    print(f"  dual={len(dual)}, singles={len(singles)}, archive={len(all_archive)}")
    print(f"  top5={[(r['disp'], round(r['raw_avg'], 2)) for r in dual[:5]]}")


if __name__ == "__main__":
    main()
