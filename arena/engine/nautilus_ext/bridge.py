"""The bridge between a contestant strategy and NautilusTrader.

The bridge is a NautilusTrader strategy. A timer starts it 1 nanosecond after each bar
close. At that moment all the bars of the timestamp are in the engine, and the engine
completed the funding settlement of the timestamp. Thus the old position pays the
funding, then the bridge sends the orders. The orders fill at the close of that bar.
"""

from __future__ import annotations

import time
import traceback
from collections.abc import Callable

import numpy as np
from nautilus_trader.core import UUID4
from nautilus_trader.model import ClientOrderId
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import MarketOrder
from nautilus_trader.model import OrderSide
from nautilus_trader.model import Quantity
from nautilus_trader.model import TimeInForce
from nautilus_trader.trading import Strategy
from nautilus_trader.trading import StrategyConfig

from arena.challenge import NANOS_PER_DAY
from arena.challenge import InstrumentSpec
from arena.challenge import Rules
from arena.engine.nautilus_ext.instruments import USDT
from arena.engine.nautilus_ext.instruments import VENUE
from arena.engine.template import NANOS_PER_MINUTE
from arena.engine.template import LoadedStrategy
from arena.engine.template import MarketData
from arena.engine.template import StrategyTimeout
from arena.engine.template import clean_weights

TIMER = "ARENA-TICK"


class WeightBridge(Strategy):
    """Call the contestant strategy at each rebalance time and trade to its target weights."""

    def __new__(cls, config: StrategyConfig, **_kwargs: object) -> WeightBridge:
        # The base class is a PyO3 class. Its constructor accepts only the config.
        return super().__new__(cls, config)

    def __init__(
        self,
        config: StrategyConfig,
        *,
        contestant: LoadedStrategy,
        market: object,
        set_market_state: Callable[[int, dict[str, float], float], None],
        data: MarketData,
        instruments: dict[str, CryptoPerpetual],
        specs: dict[str, InstrumentSpec],
        rules: Rules,
        start_ns: int,
        end_ns: int,
        bar_minutes: int,
        deadline: float | None = None,
    ) -> None:
        super().__init__(config)
        # A value of time.monotonic(). After it, the run stops with an error.
        self._deadline = deadline
        self._contestant = contestant
        self._market = market
        self._set_market_state = set_market_state
        self._data = data
        self._symbols = data.symbols
        self._instruments = [instruments[code] for code in self._symbols]
        self._index = {str(instrument.id): index for index, instrument in enumerate(self._instruments)}
        self._rules = rules
        self._start_ns = start_ns
        self._end_ns = end_ns
        self._bar_ns = bar_minutes * NANOS_PER_MINUTE
        self._interval_ns = contestant.interval_minutes * NANOS_PER_MINUTE

        base = data.bars(f"{bar_minutes}m")
        self._row0 = int(np.searchsorted(base.ts_ns, start_ns))
        if self._row0 >= len(base.ts_ns) or base.ts_ns[self._row0] != start_ns:
            raise ValueError("The market data has no bar that closes at the start of the segment.")
        end_row = self._row0 + (end_ns - start_ns) // self._bar_ns
        if end_row >= len(base.ts_ns) or base.ts_ns[end_row] != end_ns:
            raise ValueError("The market data has no bar that closes at the end of the segment.")
        self._close = base.values["close"]
        self._gap = base.is_gap
        self._funding_row = {
            int(ts): row for row, ts in enumerate(data.funding_ts_ns) if start_ns < ts <= end_ns
        }
        self._precision = [specs[code].size_precision for code in self._symbols]
        self._scale = np.array([10.0**precision for precision in self._precision])
        self._min_notional = np.array([float(specs[code].min_notional) for code in self._symbols])
        self._qty = np.zeros(len(self._symbols))
        self._order_count = 0

        # Records. The runner reads them after the run.
        self.day_ts: list[int] = []
        self.day_equity: list[float] = []
        self.day_qty: list[np.ndarray] = []
        self.fills: list[tuple[int, int, float, float, float]] = []  # time, instrument, signed qty, price, fee
        self.rebalances = 0
        self.invalid_weights = 0
        self.limited_rebalances = 0
        self.skipped_gap = 0
        self.skipped_small = 0
        self.rejected: list[str] = []
        self.fees = 0.0
        self.funding_cost = 0.0  # a positive value is a cost
        # Profit from price changes, divided by the side of the position. Without fees and funding.
        self.long_profit = 0.0
        self.short_profit = 0.0
        # The same profit and the funding cost, for each instrument.
        self.price_profit = np.zeros(len(self._symbols))
        self.funding_costs = np.zeros(len(self._symbols))
        self._last_close: np.ndarray | None = None
        # Exposure of the position that the account held through each base bar of the segment.
        self.exposure_bars = 0
        self.active_bars = 0
        self.net_exposure_sum = 0.0  # sum of |net weight|
        self.gross_exposure_sum = 0.0  # sum of the gross weight
        self.busted_at: int | None = None
        self.error: tuple[Exception, str] | None = None

    @property
    def quantities(self) -> np.ndarray:
        """Return the signed quantity of each instrument."""
        return self._qty.copy()

    def _add_price_profit(self, close: np.ndarray) -> None:
        """Add the profit of the positions since the last bar to the records, for each side."""
        if self._last_close is not None:
            profit = self._qty * (close - self._last_close)
            self.long_profit += float(profit[self._qty > 0].sum())
            self.short_profit += float(profit[self._qty < 0].sum())
            self.price_profit += profit
        self._last_close = close

    def _add_exposure(self, close: np.ndarray, equity: float) -> None:
        """Add the position that the account held through the bar that just closed to the exposure records.

        A sample for each base bar gives the true time in the market. One sample for each
        day at 00:00 does not: it cannot see a position that opens and closes in the day.
        """
        weights = self._qty * close / equity
        gross = float(np.abs(weights).sum())
        self.exposure_bars += 1
        self.active_bars += int(gross > 1e-9)
        self.net_exposure_sum += abs(float(weights.sum()))
        self.gross_exposure_sum += gross

    def finish(self, final_equity: float) -> None:
        """Complete the records for the last instant of the segment.

        The engine does the last bar and the last settlement, but no timer event comes then.
        ``final_equity`` is the equity of the engine after that bar.
        """
        if self.busted_at is not None:
            return
        close = self._close[self._row0 + (self._end_ns - self._start_ns) // self._bar_ns]
        self._add_price_profit(close)
        funding_row = self._funding_row.get(self._end_ns)
        if funding_row is not None:
            rates = np.nan_to_num(self._data.funding_rates[funding_row])
            self.funding_cost += float(np.dot(self._qty * close, rates))
            self.funding_costs += self._qty * close * rates
        if final_equity <= 0.0:
            # The equity went to zero in the last bar. No timer event came to record that.
            self.busted_at = self._end_ns
        else:
            self._add_exposure(close, final_equity)

    def on_start(self) -> None:
        # The first event is at start + 1 ns. Then one event comes for each bar.
        self.clock.set_timer_ns(
            TIMER,
            self._bar_ns,
            start_time_ns=self._start_ns + 1 - self._bar_ns,
            callback=self._on_timer,
            allow_past=True,
        )

    def _on_timer(self, _event: object) -> None:
        if self.error is not None or self.busted_at is not None:
            return
        try:
            self._tick(self.clock.timestamp_ns() - 1)
        except Exception as error:  # noqa: BLE001  The runner reports the error after the run.
            self.error = (error, traceback.format_exc())
            self.clock.cancel_timer(TIMER)

    def _tick(self, now_ns: int) -> None:
        """Do the work for the bar that closed at ``now_ns``."""
        if self._deadline is not None and time.monotonic() > self._deadline:
            raise StrategyTimeout("The backtest took more time than the limit.")
        row = self._row0 + (now_ns - self._start_ns) // self._bar_ns
        close = self._close[row]
        equity = self.portfolio.equity(VENUE)[USDT].as_double()
        self._add_price_profit(close)

        funding_row = self._funding_row.get(now_ns)
        if funding_row is not None:
            # The engine completed this settlement. Calculate the same amount for the records.
            rates = np.nan_to_num(self._data.funding_rates[funding_row])
            self.funding_cost += float(np.dot(self._qty * close, rates))
            self.funding_costs += self._qty * close * rates

        busted = equity <= 0.0
        if (now_ns - self._start_ns) % NANOS_PER_DAY == 0:
            self.day_ts.append(now_ns)
            self.day_equity.append(equity)
            # After the equity is zero or less, the platform closes all the positions.
            self.day_qty.append(np.zeros_like(self._qty) if busted else self._qty.copy())

        if busted:
            self._stop_after_bust(now_ns)
            return
        if now_ns > self._start_ns:
            # The position before the rebalance of this bar is the position of the bar that closed.
            self._add_exposure(close, equity)
        if now_ns % self._interval_ns == 0:
            self._rebalance(now_ns, row, close, equity)

    def _rebalance(self, now_ns: int, row: int, close: np.ndarray, equity: float) -> None:
        weights = self._qty * close / equity
        self._set_market_state(now_ns, dict(zip(self._symbols, weights.tolist(), strict=True)), equity)
        raw = self._contestant.instance.on_rebalance(self._market.ts, self._market)
        self.rebalances += 1
        if raw is None:
            # None means: keep all the positions.
            return

        target_weights, invalid, limited = clean_weights(
            raw,
            self._symbols,
            self._rules.max_weight,
            self._rules.max_leverage,
        )
        self.invalid_weights += invalid
        self.limited_rebalances += limited

        # Round each quantity toward zero. The small term prevents an error from float arithmetic.
        exact = target_weights * equity / close * self._scale
        target = np.trunc(exact + np.sign(exact) * 1e-6) / self._scale
        delta = np.round((target - self._qty) * self._scale) / self._scale
        for index in np.flatnonzero(delta):
            change = float(delta[index])
            if self._gap[row, index]:
                # The instrument did not trade in this bar.
                self.skipped_gap += 1
            elif abs(change) * close[index] < self._min_notional[index] and target[index] != 0.0:
                # The exchange refuses an order this small. A full close is always permitted.
                self.skipped_small += 1
            else:
                self._send(index, change)

    def _send(self, index: int, change: float) -> None:
        instrument = self._instruments[index]
        self._order_count += 1
        order = MarketOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy_id,
            instrument_id=instrument.id,
            client_order_id=ClientOrderId(f"O-{self._order_count}"),
            order_side=OrderSide.BUY if change > 0 else OrderSide.SELL,
            quantity=Quantity(abs(change), self._precision[index]),
            init_id=UUID4(),
            ts_init=self.clock.timestamp_ns(),
            time_in_force=TimeInForce.GTC,
            reduce_only=False,
            quote_quantity=False,
            contingency_type=None,
        )
        self.submit_order(order)

    def _stop_after_bust(self, now_ns: int) -> None:
        """Stop the trading because the equity is zero or less. The engine does not stop itself."""
        self.busted_at = now_ns
        self.clock.cancel_timer(TIMER)
        for index in np.flatnonzero(self._qty):
            self._send(index, -float(self._qty[index]))

    def on_order_filled(self, event: object) -> None:
        try:
            self._record_fill(event)
        except Exception as error:  # noqa: BLE001  The time limit can stop the code at this point.
            if self.error is None:
                self.error = (error, traceback.format_exc())

    def _record_fill(self, event: object) -> None:
        index = self._index[str(event.instrument_id)]
        quantity = event.last_qty.as_double()
        signed = quantity if event.order_side == OrderSide.BUY else -quantity
        fee = event.commission.as_double()
        self._qty[index] = round((self._qty[index] + signed) * self._scale[index]) / self._scale[index]
        self.fills.append((event.ts_event, index, signed, event.last_px.as_double(), fee))
        self.fees += fee

    def on_order_rejected(self, event: object) -> None:
        self.rejected.append(str(event.reason))

    def on_order_denied(self, event: object) -> None:
        self.rejected.append(str(event.reason))
