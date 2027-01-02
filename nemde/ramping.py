"""Effective and composite ramp-rate calculations for traders (including BDUs)."""

from nemde.fcas import _get_energy_bid
from nemde.types import BidDirection, Trader, TraderType, TradeType


def get_composite_up_ramp_rate(
    initial_mw: float,
    gen_bid_ramp_up_rate: float,
    load_bid_ramp_down_rate: float,
    dispatch_period: float = 5.0,
) -> float:
    """Calculate composite up ramp rate for bidirectional units.

    Bidirectional units can submit different ramp rates for generation and consumption sides.
    NEMDE uses a composite ramp rate when the unit may move between generation and consumption
    during a trading interval.

    Args:
        initial_mw: Initial MW output (positive for generation, negative for consumption)
        gen_bid_ramp_up_rate: Generation side ramp up rate (MW/h)
        load_bid_ramp_down_rate: Load side ramp down rate (MW/h)
        dispatch_period: Dispatch period in minutes (default: 5.0)

    Returns:
        Composite up ramp rate (MW/h)
    """
    period_hours = dispatch_period / 60.0
    if initial_mw >= 0:
        return gen_bid_ramp_up_rate
    elif load_bid_ramp_down_rate == 0:
        return 0
    elif abs(initial_mw / load_bid_ramp_down_rate) >= period_hours:
        return load_bid_ramp_down_rate
    else:
        return (
            (period_hours - abs(initial_mw / load_bid_ramp_down_rate)) * gen_bid_ramp_up_rate
            - initial_mw
        ) / period_hours


def get_composite_down_ramp_rate(
    initial_mw: float,
    gen_bid_ramp_down_rate: float,
    load_bid_ramp_up_rate: float,
    dispatch_period: float = 5.0,
) -> float:
    """Calculate composite down ramp rate for bidirectional units.

    Bidirectional units can submit different ramp rates for generation and consumption sides.
    NEMDE uses a composite ramp rate when the unit may move between generation and consumption
    during a trading interval.

    Args:
        initial_mw: Initial MW output (positive for generation, negative for consumption)
        gen_bid_ramp_down_rate: Generation side ramp down rate (MW/h)
        load_bid_ramp_up_rate: Load side ramp up rate (MW/h)
        dispatch_period: Dispatch period in minutes (default: 5.0)

    Returns:
        Composite down ramp rate (MW/h)
    """
    period_hours = dispatch_period / 60.0
    if initial_mw <= 0:
        return load_bid_ramp_up_rate
    elif gen_bid_ramp_down_rate == 0:
        return 0
    elif abs(initial_mw / gen_bid_ramp_down_rate) >= period_hours:
        return gen_bid_ramp_down_rate
    else:
        return (
            (period_hours - abs(initial_mw / gen_bid_ramp_down_rate)) * load_bid_ramp_up_rate
            + initial_mw
        ) / period_hours


def get_trader_effective_ramp_up_rate(trader: Trader) -> float | None:
    """
    Compute effective ramp-up rate. Min of energy offer ramp rate and SCADA
    ramp rate. Some traders do not have ramp rates specified and have None
    corresponding to their ramp rate.
    """

    if trader.trader_type == TraderType.Bidirectional:
        gen_offer = [
            i
            for i in trader.bids
            if i.trade_type == TradeType.BDOF and i.direction == BidDirection.Gen
        ][0]
        load_offer = [
            i
            for i in trader.bids
            if i.trade_type == TradeType.BDOF and i.direction == BidDirection.Load
        ][0]

        composite_ramp_up_rate = get_composite_up_ramp_rate(
            initial_mw=trader.initial_mw,
            gen_bid_ramp_up_rate=gen_offer.ramp_up_rate,
            load_bid_ramp_down_rate=load_offer.ramp_dn_rate,
        )
        return min(r for r in [composite_ramp_up_rate, trader.scada_ramp_up_rate] if r is not None)

    if trader.trader_type in [
        TraderType.Generator,
        TraderType.Load,
        TraderType.NormallyOnLoad,
        TraderType.Wdr,
    ]:
        energy_bid = _get_energy_bid(trader=trader)
        ramp_rates = [
            i
            for i in [
                energy_bid.ramp_up_rate if energy_bid else None,
                trader.scada_ramp_up_rate,
            ]
            if i is not None
        ]

        return min(ramp_rates) if ramp_rates else None

    raise Exception("Unhandled trader type")


def get_trader_effective_ramp_dn_rate(trader: Trader) -> float | None:
    """
    Compute effective ramp-down rate. Min of energy offer ramp rate and SCADA
    ramp rate. Some traders do not have ramp rates specified and have None
    corresponding to their ramp rate.
    """

    if trader.trader_type == TraderType.Bidirectional:
        gen_offer = [
            i
            for i in trader.bids
            if i.trade_type == TradeType.BDOF and i.direction == BidDirection.Gen
        ][0]
        load_offer = [
            i
            for i in trader.bids
            if i.trade_type == TradeType.BDOF and i.direction == BidDirection.Load
        ][0]

        composite_ramp_down_rate = get_composite_down_ramp_rate(
            initial_mw=trader.initial_mw,
            gen_bid_ramp_down_rate=gen_offer.ramp_dn_rate,
            load_bid_ramp_up_rate=load_offer.ramp_up_rate,
        )
        return min(
            r for r in [composite_ramp_down_rate, trader.scada_ramp_dn_rate] if r is not None
        )

    if trader.trader_type in [
        TraderType.Generator,
        TraderType.Load,
        TraderType.NormallyOnLoad,
        TraderType.Wdr,
    ]:
        energy_bid = _get_energy_bid(trader=trader)
        ramp_rates = [
            i
            for i in [
                energy_bid.ramp_dn_rate if energy_bid else None,
                trader.scada_ramp_dn_rate,
            ]
            if i is not None
        ]

        return min(ramp_rates) if ramp_rates else None

    raise Exception("Unhandled trader type")

