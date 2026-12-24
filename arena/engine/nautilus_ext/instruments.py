"""Instrument definitions for the Binance USDT-margined perpetual contracts."""

from __future__ import annotations

from nautilus_trader.model import AggregationSource
from nautilus_trader.model import BarAggregation
from nautilus_trader.model import BarSpecification
from nautilus_trader.model import BarType
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import Currency
from nautilus_trader.model import InstrumentId
from nautilus_trader.model import Price
from nautilus_trader.model import PriceType
from nautilus_trader.model import Quantity
from nautilus_trader.model import Symbol
from nautilus_trader.model import Venue

from arena.challenge import BASE_BAR_MINUTES

VENUE = Venue("BINANCE")
USDT = Currency.from_str("USDT")

# The backtest replays bars of this length.
BAR_MINUTES = BASE_BAR_MINUTES
BAR_NANOS = BAR_MINUTES * 60 * 1_000_000_000


def _increment(precision: int) -> str:
    """Return the smallest step for a precision. For example, 2 gives "0.01"."""
    if precision == 0:
        return "1"
    return "0." + "0" * (precision - 1) + "1"


def perpetual(base: str, price_precision: int, size_precision: int) -> CryptoPerpetual:
    """Make a linear perpetual contract that settles in USDT.

    The instrument has no margin rates. Thus the engine locks no margin, and it rejects
    no order because of margin. The platform limits the leverage with the target weights.
    """
    return CryptoPerpetual(
        instrument_id=InstrumentId.from_str(f"{base}USDT-PERP.{VENUE}"),
        raw_symbol=Symbol(f"{base}USDT"),
        base_currency=Currency.from_str(base),
        quote_currency=USDT,
        settlement_currency=USDT,
        is_inverse=False,
        price_precision=price_precision,
        size_precision=size_precision,
        price_increment=Price.from_str(_increment(price_precision)),
        size_increment=Quantity.from_str(_increment(size_precision)),
        ts_event=0,
        ts_init=0,
    )


def bar_type(instrument_id: InstrumentId) -> BarType:
    """Return the bar type that the backtest replays for an instrument."""
    spec = BarSpecification(BAR_MINUTES, BarAggregation.MINUTE, PriceType.LAST)
    return BarType(instrument_id, spec, AggregationSource.EXTERNAL)
