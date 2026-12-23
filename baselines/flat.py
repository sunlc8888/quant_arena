"""Baseline: no position at all times."""


class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def on_rebalance(self, ts, market):
        return {}
