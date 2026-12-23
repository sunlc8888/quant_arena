"""A minimal example of the strategy interface. It is not a reference answer.

Rules of the interface:

- The file must define a class with the name ``Strategy``.
- ``rebalance_interval`` is one of: "15m", "30m", "1h", "4h", "1d".
- ``lookback_bars`` is the default number of bars for ``market.history``.
  The history cannot be longer than 200 days.
- ``on_rebalance(ts, market)`` returns the target weight of each instrument.
  A positive weight is a long position. A negative weight is a short position.
  An instrument that the result does not contain gets the weight 0.
  If the method returns ``None``, all the positions stay as they are.
- Get the market data only from ``market``. Do not read data files directly.
- Set a random seed if the code uses random numbers.
"""

import numpy as np


class Strategy:
    rebalance_interval = "4h"
    lookback_bars = 180  # 180 bars of 4 hours are 30 days

    def __init__(self):
        # Load files from the room here, if the strategy uses them.
        np.random.seed(0)

    def on_rebalance(self, ts, market):
        # A table of close prices. Index: close time of each bar. Columns: instrument codes.
        close = market.history("close")
        if len(close) < self.lookback_bars:
            return {}

        # Long if the last close is above the mean of the window, short if it is below.
        direction = np.sign(close.iloc[-1] - close.mean())
        weight = 1.0 / len(market.symbols)
        return {symbol: float(direction[symbol]) * weight for symbol in market.symbols}
