"""Baseline: buy all the instruments with equal weights at the start, then hold them."""


class Strategy:
    rebalance_interval = "1d"
    lookback_bars = 1

    def __init__(self):
        self._bought = False

    def on_rebalance(self, ts, market):
        if self._bought:
            # None means: keep all the positions.
            return None
        self._bought = True
        weight = 1.0 / len(market.symbols)
        return dict.fromkeys(market.symbols, weight)
