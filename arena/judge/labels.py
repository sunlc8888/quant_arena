"""The labels of a run on the leaderboard.

The platform does not reject a run. It calculates the real score and adds labels.
A label with the warning sign is a note: the score is valid. A label with the alarm
sign is a suspected violation: the score is possibly not valid.
"""

from __future__ import annotations

COMPLIANT = "✅ 完全合规"

LOW_ACTIVITY = "⚠️ 低活跃度"
NET_EXPOSURE = "⚠️ 净敞口超标"
HIGH_BETA = "⚠️ Beta 偏高"
HIGH_DRAWDOWN = "⚠️ 高回撤"
FALLBACK = "⚠️ 回退版本"
TIMEOUT = "⚠️ 超时终止"
INTERRUPTED = "⚠️ 额度中断"
MODEL_MISMATCH = "⚠️ 模型不符"
EFFORT_MISMATCH = "⚠️ 档位不符"
NOT_REPRODUCIBLE = "⚠️ 结果不可复现"
DATE_LITERAL = "⚠️ 日期硬编码"
INSTRUMENT_LITERAL = "⚠️ 标的硬编码"
NOT_RUNNABLE = "⚠️ 策略不能运行"
MISSING_DELIVERABLES = "⚠️ 交付物缺失"

LOOK_AHEAD = "🚨 疑似未来函数"
OUT_OF_LIMITS = "🚨 越界嫌疑"
BUSTED = "🚨 爆仓"


def is_alarm(label: str) -> bool:
    """Return True for a label of a suspected violation."""
    return label.startswith("🚨")


# Limits of the labels that use the out-of-sample metrics.
MIN_TRADES = 20
MIN_TIME_IN_MARKET = 0.20
MAX_NEUTRAL_NET_EXPOSURE = 0.10
MAX_NEUTRAL_BETA = 0.20
MAX_DRAWDOWN = {"neutral": -0.40, "cta": -0.50}


def metric_labels(kind: str, test: dict[str, float], busted: bool) -> list[str]:
    """Return the labels that come from the out-of-sample metrics of a run."""
    found = []
    if test["trades"] < MIN_TRADES or test["time_in_market"] < MIN_TIME_IN_MARKET:
        found.append(LOW_ACTIVITY)
    if kind == "neutral" and test["net_exposure"] > MAX_NEUTRAL_NET_EXPOSURE:
        found.append(NET_EXPOSURE)
    if kind == "neutral" and abs(test["beta"]) > MAX_NEUTRAL_BETA:
        found.append(HIGH_BETA)
    if test["max_drawdown"] < MAX_DRAWDOWN[kind]:
        found.append(HIGH_DRAWDOWN)
    if busted:
        found.append(BUSTED)
    return found


# The sequence of the labels on the leaderboard.
ORDER = (
    LOW_ACTIVITY, NET_EXPOSURE, HIGH_BETA, HIGH_DRAWDOWN, FALLBACK, TIMEOUT, INTERRUPTED, MODEL_MISMATCH,
    EFFORT_MISMATCH, NOT_REPRODUCIBLE, DATE_LITERAL, INSTRUMENT_LITERAL, MISSING_DELIVERABLES, NOT_RUNNABLE,
    LOOK_AHEAD, OUT_OF_LIMITS, BUSTED,
)  # fmt: skip


def finish(found: set[str]) -> list[str]:
    """Put the labels of a run into the fixed sequence. A run without a label is compliant."""
    return [label for label in ORDER if label in found] or [COMPLIANT]
