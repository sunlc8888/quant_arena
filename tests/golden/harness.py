"""Shared parts of the golden tests: a small data set and a strategy that obeys a script.

The golden tests compare the engine results with values that a person calculated by hand.
All prices are round numbers, thus the arithmetic in the tests is easy to do again.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from datetime import datetime
from decimal import Decimal

from nautilus_trader.core import UUID4
from nautilus_trader.model import Bar
from nautilus_trader.model import ClientOrderId
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import MarketOrder
from nautilus_trader.model import OrderSide
from nautilus_trader.model import Price
from nautilus_trader.model import Quantity
from nautilus_trader.model import TimeInForce
from nautilus_trader.trading import Strategy
from nautilus_trader.trading import StrategyConfig

from arena.engine.nautilus_ext.instruments import BAR_NANOS
from arena.engine.nautilus_ext.instruments import USDT
from arena.engine.nautilus_ext.instruments import VENUE
from arena.engine.nautilus_ext.instruments import bar_type
from arena.engine.nautilus_ext.instruments import perpetual
from arena.engine.nautilus_ext.venue import ExecutionRules
from arena.engine.nautilus_ext.venue import funding_update
from arena.engine.nautilus_ext.venue import make_engine


def at(hour: int, minute: int) -> int:
    """Return the time 2024-01-01 hour:minute UTC in nanoseconds."""
    return int(datetime(2024, 1, 1, hour, minute, tzinfo=UTC).timestamp()) * 1_000_000_000


# The first bar closes at 07:15. Each subsequent bar closes 15 minutes later.
FIRST_CLOSE = at(7, 15)

# 21 closes for each instrument: 07:15, 07:30, ..., 12:15.
BTC_CLOSES = [
    40000, 40100, 40200, 40400,  # 07:15 07:30 07:45 08:00
    40300, 40500, 40600, 40800,  # 08:15 08:30 08:45 09:00
    40700, 40900, 41000, 41200,  # 09:15 09:30 09:45 10:00
    41100, 41000, 40900, 40800,  # 10:15 10:30 10:45 11:00
    41000, 41200, 41400, 41500,  # 11:15 11:30 11:45 12:00
    41600,                       # 12:15
]  # fmt: skip
ETH_CLOSES = [
    2000, 2010, 2020, 2040,  # 07:15 07:30 07:45 08:00
    2030, 2050, 2060, 2080,  # 08:15 08:30 08:45 09:00
    2070, 2090, 2100, 2120,  # 09:15 09:30 09:45 10:00
    2110, 2100, 2090, 2080,  # 10:15 10:30 10:45 11:00
    2100, 2120, 2140, 2150,  # 11:15 11:30 11:45 12:00
    2160,                    # 12:15
]  # fmt: skip


def make_bars(instrument: CryptoPerpetual, closes: list[int]) -> list[Bar]:
    """Make 15-minute bars. The two timestamps of a bar are its close time."""
    bars = []
    previous = closes[0]
    close_ns = FIRST_CLOSE
    for close in closes:
        precision = instrument.price_precision
        bars.append(
            Bar(
                bar_type(instrument.id),
                Price.from_decimal_dp(Decimal(previous), precision),
                Price.from_decimal_dp(Decimal(max(previous, close) + 5), precision),
                Price.from_decimal_dp(Decimal(min(previous, close) - 5), precision),
                Price.from_decimal_dp(Decimal(close), precision),
                Quantity.from_decimal_dp(Decimal(100), instrument.size_precision),
                close_ns,
                close_ns,
            ),
        )
        previous = close
        close_ns += BAR_NANOS
    return bars


@dataclass(frozen=True)
class Fill:
    """One fill, as the strategy received it."""

    code: str
    side: str
    quantity: Decimal
    price: Decimal
    fee: Decimal
    ts_event: int


@dataclass(frozen=True)
class SeenBar:
    """One bar, as the strategy received it."""

    clock_ns: int
    code: str
    ts_event: int
    ts_init: int
    close: Decimal


class ScriptedStrategy(Strategy):
    """Send market orders at the times that a script gives.

    The script maps (bar close time, instrument code) to a signed quantity.
    A positive quantity is a buy order. A negative quantity is a sell order.

    ``submit_mode`` selects the moment at which the strategy sends an order:

    - "on_bar": in the bar callback, at the close time of the bar.
    - "after_close": from a time alert, 1 nanosecond after the close time of the bar.
    """

    def __new__(cls, config: StrategyConfig, *_args: object, **_kwargs: object) -> ScriptedStrategy:
        # The base class is a PyO3 class. Its constructor accepts only the config.
        return super().__new__(cls, config)

    def __init__(
        self,
        config: StrategyConfig,
        instruments: dict[str, CryptoPerpetual],
        script: dict[tuple[int, str], Decimal],
        submit_mode: str = "on_bar",
    ) -> None:
        super().__init__(config)
        self._instruments = instruments
        self._script = script
        self._submit_mode = submit_mode
        self._pending: dict[str, tuple[str, Decimal]] = {}
        self._order_count = 0
        self.bars_seen: list[SeenBar] = []
        self.fills: list[Fill] = []

    def on_start(self) -> None:
        for instrument in self._instruments.values():
            self.subscribe_bars(bar_type(instrument.id))

    def on_bar(self, bar: Bar) -> None:
        code = _code(bar.bar_type.instrument_id)
        self.bars_seen.append(
            SeenBar(self.clock.timestamp_ns(), code, bar.ts_event, bar.ts_init, bar.close.as_decimal()),
        )
        quantity = self._script.get((bar.ts_init, code))
        if quantity is None:
            return
        if self._submit_mode == "on_bar":
            self._send(code, quantity)
        else:
            name = f"SEND-{bar.ts_init}-{code}"
            self._pending[name] = (code, quantity)
            self.clock.set_time_alert_ns(name, bar.ts_init + 1, self._on_alert)

    def _on_alert(self, event: object) -> None:
        code, quantity = self._pending.pop(event.name)
        self._send(code, quantity)

    def _send(self, code: str, quantity: Decimal) -> None:
        instrument = self._instruments[code]
        self._order_count += 1
        order = MarketOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy_id,
            instrument_id=instrument.id,
            client_order_id=ClientOrderId(f"O-{self._order_count}"),
            order_side=OrderSide.BUY if quantity > 0 else OrderSide.SELL,
            quantity=Quantity.from_decimal_dp(abs(quantity), instrument.size_precision),
            init_id=UUID4(),
            ts_init=self.clock.timestamp_ns(),
            time_in_force=TimeInForce.GTC,
            reduce_only=False,
            quote_quantity=False,
            contingency_type=None,
        )
        self.submit_order(order)

    def on_order_filled(self, event: object) -> None:
        self.fills.append(
            Fill(
                code=_code(event.instrument_id),
                side="BUY" if event.order_side == OrderSide.BUY else "SELL",
                quantity=event.last_qty.as_decimal(),
                price=event.last_px.as_decimal(),
                fee=event.commission.as_decimal(),
                ts_event=event.ts_event,
            ),
        )


def _code(instrument_id: object) -> str:
    """Return the base code of an instrument. For example, BTCUSDT-PERP.BINANCE gives BTC."""
    return str(instrument_id).split("USDT")[0]


@dataclass(frozen=True)
class RunResult:
    """The results of one backtest run."""

    fills: list[Fill]
    bars_seen: list[SeenBar]
    # The total balance after each account event, in the sequence of the events.
    balances: list[tuple[int, Decimal]]
    final_balance: Decimal
    final_equity: Decimal
    # Instrument code -> (signed quantity, average open price).
    open_positions: dict[str, tuple[Decimal, Decimal]]
    leverage: Decimal

    def balance_after(self, ts_ns: int) -> Decimal:
        """Return the total balance after the last account event at a time."""
        return [total for ts, total in self.balances if ts == ts_ns][-1]

    def balance_changes_at(self, ts_ns: int) -> list[Decimal]:
        """Return the balance change of each account event at a time."""
        changes = []
        previous = self.balances[0][1]
        for ts, total in self.balances[1:]:
            if ts == ts_ns:
                changes.append(total - previous)
            previous = total
        return changes


def run_scenario(
    script: dict[tuple[int, str], Decimal],
    funding: list[tuple[str, str, int, int]] | None = None,
    *,
    submit_mode: str = "on_bar",
    rules: ExecutionRules | None = None,
    btc_closes: list[int] | None = None,
    eth_closes: list[int] | None = None,
    eth_first: bool = False,
    tearsheet_path: str | None = None,
) -> RunResult:
    """Run one backtest on the small data set and collect the results.

    ``funding`` is a list of (instrument code, rate, settlement time, interval in hours).
    """
    instruments = {"BTC": perpetual("BTC", 2, 3), "ETH": perpetual("ETH", 2, 3)}
    engine = make_engine(
        rules or ExecutionRules(),
        list(instruments.values()),
        run_analysis=tearsheet_path is not None,
    )

    btc_bars = make_bars(instruments["BTC"], btc_closes or BTC_CLOSES)
    eth_bars = make_bars(instruments["ETH"], eth_closes or ETH_CLOSES)
    data: list[object] = eth_bars + btc_bars if eth_first else btc_bars + eth_bars
    for code, rate, settle_ns, interval_hours in funding or []:
        data.append(funding_update(instruments[code].id, Decimal(rate), settle_ns, interval_hours))
    engine.add_data(data)

    strategy = ScriptedStrategy(StrategyConfig(), instruments, script, submit_mode)
    engine.add_strategy(strategy)
    engine.run()

    if tearsheet_path is not None:
        from nautilus_trader.analysis.tearsheet import create_tearsheet

        create_tearsheet(engine, output_path=tearsheet_path)

    account = engine.cache.account_for_venue(VENUE)
    report = engine.generate_account_report(VENUE)
    result = RunResult(
        fills=list(strategy.fills),
        bars_seen=list(strategy.bars_seen),
        balances=[(index.value, Decimal(str(row.total))) for index, row in report.iterrows()],
        final_balance=account.balance_total(USDT).as_decimal(),
        final_equity=engine.portfolio.equity(VENUE)[USDT].as_decimal(),
        open_positions={
            _code(position.instrument_id): (
                Decimal(str(position.signed_qty)),
                Decimal(str(position.avg_px_open)),
            )
            for position in engine.cache.positions_open()
        },
        leverage=account.default_leverage,
    )
    engine.dispose()
    return result
