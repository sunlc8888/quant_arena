"""The simulated venue: the account, the cost rate, and the funding settlement."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from nautilus_trader.backtest import BacktestEngine
from nautilus_trader.backtest import BacktestEngineConfig
from nautilus_trader.execution import BestPriceFillModel
from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.model import AccountType
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import FundingRateUpdate
from nautilus_trader.model import InstrumentId
from nautilus_trader.model import Money
from nautilus_trader.model import OmsType

from arena.engine.nautilus_ext.instruments import USDT
from arena.engine.nautilus_ext.instruments import VENUE


@dataclass(frozen=True)
class ExecutionRules:
    """The execution rules of a challenge. The contestant models cannot change them."""

    # Initial capital in USDT.
    starting_balance: Decimal = Decimal("100000")
    # Cost for each side: fee 4 bps and slippage 2 bps, as one rate.
    cost_rate: Decimal = Decimal("0.0006")
    # Limit of the total leverage. The platform clips the target weights to this limit.
    leverage_limit: Decimal = Decimal("2")


def make_engine(
    rules: ExecutionRules,
    instruments: Sequence[CryptoPerpetual],
    *,
    run_analysis: bool = False,
) -> BacktestEngine:
    """Make a backtest engine with one venue that obeys the execution rules.

    The venue has a margin account with netting positions. A market order fills at the
    close of the bar that is current when the strategy sends the order.
    """
    engine = BacktestEngine(BacktestEngineConfig(bypass_logging=True, run_analysis=run_analysis))
    engine.add_venue(
        venue=VENUE,
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        starting_balances=[Money.from_str(f"{rules.starting_balance} USDT")],
        base_currency=USDT,
        # The engine uses 10 if this argument is not given. Always set it.
        default_leverage=rules.leverage_limit,
        # The template sends only market orders. Thus the maker rate has no effect.
        fee_model=MakerTakerFeeModel(rules.cost_rate, rules.cost_rate),
        # Fill all of an order at the close. The default model fills only a quarter of the
        # bar volume at the close and fills the remainder one tick worse.
        fill_model=BestPriceFillModel(prob_fill_on_limit=1.0, prob_slippage=0.0),
        bar_execution=True,
    )
    for instrument in instruments:
        engine.add_instrument(instrument)
    return engine


def funding_update(
    instrument_id: InstrumentId,
    rate: Decimal,
    settle_ns: int,
    interval_hours: int,
) -> FundingRateUpdate:
    """Make the funding data for one settlement.

    The engine settles at ``settle_ns``. A long position pays ``notional * rate``.
    A short position receives the same amount. The notional uses the last close.
    """
    return FundingRateUpdate(
        instrument_id,
        rate,
        settle_ns,
        settle_ns,
        interval=interval_hours * 60,
        next_funding_ns=settle_ns,
    )
