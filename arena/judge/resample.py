"""A range for the score of a run.

One out-of-sample segment gives one score. A part of that score comes from the days
that the segment happens to contain. This module makes many other segments from the
same days and calculates the score of each. The range of these scores shows how much
the score can change without a change of the strategy.

All the runs of a challenge get the same samples of days, because the seed is fixed.
Thus the scores of two runs in one sample are a pair, and the part of the samples in
which one run has the higher score is a fair comparison of the two runs.

The method is a circular block bootstrap of the daily returns. It takes blocks of
successive days, thus it keeps the relation between one day and the next days. It
takes the return of the benchmark of the same days. The range does not include the
effect of a different market period, and it does not include the selection of the
strategy on the development data.
"""

from __future__ import annotations

import math

import numpy as np

from arena.engine.nautilus_ext.export import BacktestOutput
from arena.judge.metrics import series_metrics
from arena.judge.scoring import score

SAMPLES = 2000
BLOCK_DAYS = 10
# The range contains this part of the scores of the samples.
LEVEL = 0.90
SEED = 20260101


def score_range(
    kind: str,
    output: BacktestOutput,
    benchmark: np.ndarray,
    metrics: dict[str, float],
    in_sample: float,
    *,
    low_activity: bool,
    samples: int = SAMPLES,
    block_days: int = BLOCK_DAYS,
    seed: int = SEED,
) -> dict[str, object]:
    """Return the range of the score of a run from a resample of its out-of-sample days.

    ``metrics`` are the metrics of the segment. A sample replaces those that come from
    the daily equity. The others stay, for example the exposure and the number of trades.
    ``in_sample`` is the in-sample Sharpe ratio of the run. It is the same for all the samples.
    """
    equity = output.equity["equity"].to_numpy(dtype="float64")
    days = len(equity) - 1
    record: dict[str, object] = {
        "method": "circular block bootstrap of the out-of-sample daily returns",
        "level": LEVEL,
        "samples": samples,
        "block_days": block_days,
        "seed": seed,
        "low": math.nan,
        "median": math.nan,
        "high": math.nan,
    }
    if days < 2 * block_days or not equity[0] > 0:
        return record
    previous = equity[:-1]
    safe = np.where(previous > 0, previous, 1.0)
    returns = np.where(previous > 0, equity[1:] / safe - 1.0, 0.0)
    months = output.equity["ts"].dt.strftime("%Y-%m").to_numpy()[:-1]
    traded = float(output.fills["value"].sum())

    generator = np.random.default_rng(seed)
    blocks = math.ceil(days / block_days)
    offsets = np.arange(block_days)
    totals = np.empty(samples)
    for number in range(samples):
        starts = generator.integers(0, days, size=blocks)
        index = ((starts[:, None] + offsets[None, :]) % days).ravel()[:days]
        path = equity[0] * np.concatenate(([1.0], np.cumprod(1.0 + returns[index])))
        sample = {**metrics, **series_metrics(path, months, benchmark[index], traded)}
        totals[number] = score(kind, sample, in_sample, low_activity=low_activity)["total"]
    tail = (1.0 - LEVEL) / 2.0
    low, median, high = np.quantile(totals, [tail, 0.5, 1.0 - tail])
    record.update(low=round(float(low), 4), median=round(float(median), 4), high=round(float(high), 4))
    # The score of each sample, in the sequence of the samples. The leaderboard compares two runs with them.
    record["scores"] = [round(float(value), 2) for value in totals]
    return record
