"""FCAS trapezium geometry, AGC/UIGF scaling, and availability flag logic."""

from nemde.types import (
    CONTINGENCY_FCAS_TRADE_TYPES,
    FCAS_TRADE_TYPES,
    REGULATION_FCAS_TRADE_TYPES,
    TRADER_TYPE_ENERGY_OFFER,
    Bid,
    BidDirection,
    FCASTrapezium,
    Line,
    Trader,
    TraderType,
    TradeType,
)


def get_line_from_slope_and_x_intercept(slope: float, x_intercept: float) -> Line:
    """Define line by its slope and x-intercept"""

    # y-intercept - set to None if slope undefined
    try:
        y_intercept = -slope * x_intercept
    except TypeError:
        y_intercept = None

    return Line(slope=slope, y_intercept=y_intercept, x_intercept=x_intercept)


def get_intersection(line_1: Line, line_2: Line) -> tuple:
    """Get point of intersection between two lines"""

    # Case 0 - both lines are horizontal
    if (line_1.slope == 0) and (line_2.slope == 0):
        return None

    # Case 1 - both slopes are defined
    if (line_1.slope is not None) and (line_2.slope is not None):
        x = (line_2.y_intercept - line_1.y_intercept) / (line_1.slope - line_2.slope)
        y = (line_1.slope * x) + line_1.y_intercept
        return x, y

    # Case 2 - line 1's slope is undefined, line 2's slope is defined
    elif (line_1.slope is None) and (line_2.slope is not None):
        x = line_1.x_intercept
        y = (line_2.slope * x) + line_2.y_intercept
        return x, y

    # Case 3 - line 1's slope is defined, line 2's slope is undefined
    elif (line_1.slope is not None) and (line_2.slope is None):
        x = line_2.x_intercept
        y = (line_1.slope * x) + line_1.y_intercept
        return x, y

    # Case 4 - both lines have undefined slopes - lines are either coincident or never intersect
    elif (line_1.slope is None) and (line_2.slope is None):
        return None

    else:
        raise Exception("Unhandled case")


def get_new_breakpoint(slope, x_intercept, max_available) -> float:
    """Compute new (lower/upper) breakpoint"""

    # Y-axis intercept
    try:
        y_intercept = -slope * x_intercept
        return (max_available - y_intercept) / slope

    # If line is vertical or horizontal, return original x-intercept
    except (TypeError, ZeroDivisionError):
        return x_intercept


# =============================================================================
# FCAS TRAPEZIUM SCALING
# =============================================================================


def apply_agc_enablement_limit_scaling(
    trapezium: FCASTrapezium, agc_enablement_min: float, agc_enablement_max: float
) -> FCASTrapezium:

    # New enablement min and max
    new_enablement_min = (
        trapezium.enablement_min
        if (agc_enablement_min is None)
        else max(trapezium.enablement_min, agc_enablement_min)
    )

    new_enablement_max = (
        trapezium.enablement_max
        if (agc_enablement_max is None)
        else min(trapezium.enablement_max, agc_enablement_max)
    )

    # Get lower slope of FCAS trapezium
    low_breakpoint_minus_enablement_min = trapezium.low_breakpoint - trapezium.enablement_min
    lower_slope = (
        None
        if low_breakpoint_minus_enablement_min == 0
        else trapezium.max_avail / low_breakpoint_minus_enablement_min
    )
    lower_slope_line = get_line_from_slope_and_x_intercept(
        slope=lower_slope, x_intercept=new_enablement_min
    )

    # Get upper slope of FCAS trapezium
    high_breakpoint_minus_enablement_max = trapezium.high_breakpoint - trapezium.enablement_max
    upper_slope = (
        None
        if high_breakpoint_minus_enablement_max == 0
        else trapezium.max_avail / high_breakpoint_minus_enablement_max
    )
    upper_slope_line = get_line_from_slope_and_x_intercept(
        slope=upper_slope, x_intercept=new_enablement_max
    )

    # Intersection between LHS and RHS lines
    intersection = get_intersection(line_1=lower_slope_line, line_2=upper_slope_line)

    new_max_avail = (
        min(intersection[1], trapezium.max_avail)
        if intersection is not None
        else trapezium.max_avail
    )

    # Calculate new low and high breakpoints
    new_low_breakpoint = get_new_breakpoint(
        slope=lower_slope_line.slope,
        x_intercept=lower_slope_line.x_intercept,
        max_available=new_max_avail,
    )

    new_high_breakpoint = get_new_breakpoint(
        slope=upper_slope_line.slope,
        x_intercept=upper_slope_line.x_intercept,
        max_available=new_max_avail,
    )

    new_trapezium = FCASTrapezium(
        trade_type=trapezium.trade_type,
        direction=trapezium.direction,
        enablement_min=new_enablement_min,
        enablement_max=new_enablement_max,
        low_breakpoint=new_low_breakpoint,
        high_breakpoint=new_high_breakpoint,
        max_avail=new_max_avail,
    )

    return new_trapezium


def apply_agc_ramp_rate_scaling(
    trapezium: FCASTrapezium,
    scada_ramp_rate: float | None,
) -> FCASTrapezium:
    """Apply AGC ramp rate scaling to trapezium"""

    # Return input trapezium if scada_ramp_rate is None or 0 (from docs)
    if (scada_ramp_rate is None) or (scada_ramp_rate == 0):
        return trapezium

    new_max_avail = min([trapezium.max_avail, scada_ramp_rate / 12])

    # No scaling applied if max available is greater than or equal to the original max available
    if new_max_avail >= trapezium.max_avail:
        return trapezium

    # Low breakpoint calculation
    low_breakpoint_minus_enablement_min = trapezium.low_breakpoint - trapezium.enablement_min
    new_low_breakpoint = (
        get_new_breakpoint(
            slope=trapezium.max_avail / low_breakpoint_minus_enablement_min,
            x_intercept=trapezium.enablement_min,
            max_available=new_max_avail,
        )
        if low_breakpoint_minus_enablement_min != 0
        else trapezium.low_breakpoint
    )

    high_breakpoint_minus_enablement_max = trapezium.high_breakpoint - trapezium.enablement_max
    new_high_breakpoint = (
        get_new_breakpoint(
            slope=trapezium.max_avail / high_breakpoint_minus_enablement_max,
            x_intercept=trapezium.enablement_max,
            max_available=new_max_avail,
        )
        if high_breakpoint_minus_enablement_max != 0
        else trapezium.high_breakpoint
    )

    new_trapezium = FCASTrapezium(
        trade_type=trapezium.trade_type,
        direction=trapezium.direction,
        enablement_min=trapezium.enablement_min,
        enablement_max=trapezium.enablement_max,
        low_breakpoint=new_low_breakpoint,
        high_breakpoint=new_high_breakpoint,
        max_avail=new_max_avail,
    )

    return new_trapezium


def apply_uigf_scaling(trapezium: FCASTrapezium, uigf: float | None) -> FCASTrapezium:

    # No scaling applied if UIGF is absent
    if uigf is None:
        return trapezium

    new_enablement_max = min(trapezium.enablement_max, uigf)

    high_breakpoint_minus_enablement_max = trapezium.high_breakpoint - trapezium.enablement_max

    new_high_breakpoint = (
        get_new_breakpoint(
            slope=trapezium.max_avail / high_breakpoint_minus_enablement_max,
            x_intercept=new_enablement_max,
            max_available=trapezium.max_avail,
        )
        if high_breakpoint_minus_enablement_max != 0
        else trapezium.high_breakpoint
    )

    new_trapezium = FCASTrapezium(
        trade_type=trapezium.trade_type,
        direction=trapezium.direction,
        enablement_min=trapezium.enablement_min,
        enablement_max=new_enablement_max,
        low_breakpoint=trapezium.low_breakpoint,
        high_breakpoint=new_high_breakpoint,
        max_avail=trapezium.max_avail,
    )

    return new_trapezium


def apply_fcas_trapezium_scaling(
    trapezium: FCASTrapezium,
    trader_type: TraderType,
    trade_type: TradeType,
    agc_enablement_min: float | None,
    agc_enablement_max: float | None,
    scada_ramp_up_rate: float | None,
    scada_ramp_dn_rate: float | None,
    uigf: float | None,
) -> FCASTrapezium:
    """Apply scaling to trapezium based on AGC enablement limits and UIGF"""

    # Apply scaling for regulation offers
    if trade_type in [TradeType.L5RE, TradeType.R5RE]:
        trapezium = apply_agc_enablement_limit_scaling(
            trapezium=trapezium,
            agc_enablement_min=agc_enablement_min,
            agc_enablement_max=agc_enablement_max,
        )

        # AGC ramp rate for generators, bi-diretional units, and wholesale
        # demand response units. Increasing generation increases frequency,
        # and reducing load increases frequency.
        if (trader_type in [TraderType.Generator, TraderType.Bidirectional, TraderType.Wdr]) and (
            trapezium.trade_type == TradeType.R5RE
        ):
            trapezium = apply_agc_ramp_rate_scaling(
                trapezium=trapezium, scada_ramp_rate=scada_ramp_up_rate
            )

        elif (
            (trader_type in [TraderType.Generator, TraderType.Bidirectional, TraderType.Wdr])
            and (trapezium.trade_type == TradeType.L5RE)
            or (trader_type in [TraderType.Load, TraderType.NormallyOnLoad])
            and (trapezium.trade_type == TradeType.R5RE)
        ):
            trapezium = apply_agc_ramp_rate_scaling(
                trapezium=trapezium, scada_ramp_rate=scada_ramp_dn_rate
            )

        elif (trader_type in [TraderType.Load, TraderType.NormallyOnLoad]) and (
            trapezium.trade_type == TradeType.L5RE
        ):
            trapezium = apply_agc_ramp_rate_scaling(
                trapezium=trapezium, scada_ramp_rate=scada_ramp_up_rate
            )

    # Apply UIGF scaling for both regulation and contingency offers
    trapezium = apply_uigf_scaling(trapezium=trapezium, uigf=uigf)

    return trapezium


# =============================================================================
# FCAS AVAILABILITY LOGIC
# =============================================================================


def _get_energy_bid(trader: Trader) -> Bid | None:
    """Get the energy max availability bid for a trader.

    Args:
        trader: Trader object containing bids

    Returns:
        Energy max availability bid (ENOF or LDOF) if found, None otherwise

    Raises:
        Exception: If multiple energy max availability bids are found
    """
    energy_bids = [
        i for i in trader.bids if i.trade_type in [TradeType.ENOF, TradeType.LDOF, TradeType.DROF]
    ]

    if len(energy_bids) > 1:
        raise Exception("Multiple energy max availability bids found")

    return energy_bids[0] if energy_bids else None


def _get_bidirectional_energy_bid(trader: Trader, direction: BidDirection) -> Bid:
    """Get the BDOF bid for a specific direction from a bidirectional trader.

    Args:
        trader: Bidirectional trader object
        direction: Bid direction (Load or Gen)

    Returns:
        BDOF bid for the specified direction

    Raises:
        Exception: If no BDOF bid found for the specified direction
    """
    bids = [i for i in trader.bids if i.trade_type == TradeType.BDOF and i.direction == direction]

    if not bids:
        raise Exception(f"No BDOF bid found for direction {direction}")

    if len(bids) > 1:
        raise Exception(f"Multiple BDOF bids found for direction {direction}")

    return bids[0]


def _check_energy_availability_constraint(trader: Trader, bid: Bid, use_uigf: bool = False) -> bool:
    """Check if energy max availability meets FCAS enablement requirement.

    For semi-scheduled generators, considers UIGF constraint. For other units,
    checks if energy max availability is sufficient for FCAS enablement.

    Args:
        trader: Trader object with energy and FCAS bids
        bid: FCAS bid to check
        use_uigf: Whether to apply UIGF constraint (for semi-scheduled generators)

    Returns:
        True if energy availability constraint is satisfied, False otherwise
    """
    energy_bid = _get_energy_bid(trader=trader)

    # Unit only has FCAS bids, no energy max availability bid
    if energy_bid is None:
        return True

    if use_uigf:
        effective_max_avail = min(energy_bid.max_avail, 0 if trader.uigf is None else trader.uigf)
    else:
        effective_max_avail = energy_bid.max_avail

    return effective_max_avail >= bid.scaled_fcas_trapezium.enablement_min


def _get_regulation_fcas_bid(trader: Trader, trade_type: TradeType, direction: BidDirection) -> Bid:
    """Get regulation FCAS bid for a specific direction and trade type.

    Args:
        trader: Trader object containing regulation FCAS bids
        trade_type: FCAS trade type (e.g., L5RE, R5RE)
        direction: Bid direction (Load or Gen)

    Returns:
        Regulation FCAS bid matching trade type and direction

    Raises:
        Exception: If multiple matching bids found or no bid found
    """
    bids = [i for i in trader.bids if i.direction == direction and i.trade_type == trade_type]

    if len(bids) > 1:
        raise Exception(f"Multiple {direction} bids found for trade type {trade_type}")

    if not bids:
        raise Exception(f"No {direction} bid found for trade type {trade_type}")

    return bids[0]


def fcas_flag_condition_3(trader: Trader, bid: Bid) -> bool:
    """Condition 3 for FCAS flag determination.

    Checks if the FCAS trapezium straddles zero MW for regulation FCAS services.
    For bidirectional units, applies direction-specific constraints.

    Args:
        trader: Trader object with trader type information
        bid: FCAS bid to evaluate

    Returns:
        True if condition 3 is satisfied, False otherwise
    """

    if bid.trade_type not in REGULATION_FCAS_TRADE_TYPES:
        return True

    # For regulation FCAS bids on the load side of bi-directional units
    # - FCAS EnablementMin (load) <= 0
    if trader.trader_type == TraderType.Bidirectional and bid.direction == BidDirection.Load:
        return bid.enablement_min <= 0

    # For regulation FCAS bids on the generation side of bidirectional units,
    # and for all FCAS bids from non-bidirectional units
    # - FCAS EnablementMax >= 0
    if trader.trader_type == TraderType.Bidirectional and bid.direction == BidDirection.Gen:
        return bid.enablement_max >= 0

    if trader.trader_type != TraderType.Bidirectional:
        return bid.enablement_max >= 0

    # For regulation FCAS bids on the generation side from bidirectional units,
    # FCAS EnablementMin and FCAS EnablementMax may be negative, positive, or zero.
    raise Exception("Unhandled case")


def fcas_flag_condition_4(trader: Trader, bid: Bid) -> bool:
    """Condition 4 for FCAS flag determination.

    Checks if energy max availability allows the unit to operate within the FCAS
    trapezium for the service. For semi-scheduled generators, considers UIGF constraint.
    For bidirectional units, checks both load and generation side constraints.

    Args:
        trader: Trader object with energy bids and trader attributes
        bid: FCAS bid to evaluate

    Returns:
        True if condition 4 is satisfied, False otherwise
    """

    # Unit must be AGC enabled to be eligible for regulation FCAS
    if (trader.agc_status == "0") and (bid.trade_type in REGULATION_FCAS_TRADE_TYPES):
        return False

    # For scheduled generating units, scheduled loads, and wholesale demand response units:
    # - Energy Max Availability >= FCAS EnablementMin
    # For semi-scheduled generating units:
    # - min(Energy Max Availability, UIGF) >= FCAS EnablementMin
    if trader.trader_type in [
        TraderType.Generator,
        TraderType.Load,
        TraderType.NormallyOnLoad,
        TraderType.Wdr,
    ]:
        # Semi-scheduled generators need UIGF consideration
        use_uigf = trader.trader_type == TraderType.Generator and trader.semi_dispatch == "1"
        return _check_energy_availability_constraint(trader=trader, bid=bid, use_uigf=use_uigf)

    # For bidirectional units offering regulation FCAS on the load side:
    # - Energy Max Availability (load) <= FCAS Enablement Max (load)
    # For bidirectional units offering regulation FCAS on the generation side:
    # - Energy Max Availability (generation) >= FCAS Enablement Min (generation)
    if (
        trader.trader_type == TraderType.Bidirectional
        and bid.trade_type in REGULATION_FCAS_TRADE_TYPES
    ):
        if bid.direction == BidDirection.Load:
            load_bid = _get_bidirectional_energy_bid(trader=trader, direction=BidDirection.Load)
            return -load_bid.max_avail <= bid.scaled_fcas_trapezium.enablement_max
        else:  # GEN
            gen_bid = _get_bidirectional_energy_bid(trader=trader, direction=BidDirection.Gen)
            return gen_bid.max_avail >= bid.scaled_fcas_trapezium.enablement_min

    # For bidirectional units offering contingency FCAS:
    # - Energy Max Availability (load) <= FCAS Enablement Max
    # - Energy Max Availability (generation) >= FCAS Enablement Min
    if (
        trader.trader_type == TraderType.Bidirectional
        and bid.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
    ):
        load_bid = _get_bidirectional_energy_bid(trader=trader, direction=BidDirection.Load)
        gen_bid = _get_bidirectional_energy_bid(trader=trader, direction=BidDirection.Gen)

        return (
            -load_bid.max_avail <= bid.scaled_fcas_trapezium.enablement_max
            and gen_bid.max_avail >= bid.scaled_fcas_trapezium.enablement_min
        )

    raise Exception("Unhandled case")


def fcas_flag_condition_5(trader: Trader, bid: Bid) -> bool:
    """Condition 5 for FCAS flag determination.

    Checks if the unit is operating between FCAS enablement min and max at the
    start of the interval. Units "stranded outside" the FCAS trapezium cannot
    be enabled for FCAS.

    Args:
        trader: Trader object with initial MW
        bid: FCAS bid to evaluate

    Returns:
        True if condition 5 is satisfied, False otherwise
    """

    # The unit is operating between FCAS enablement min and max at the start of the interval.

    # For scheduled and semi-scheduled generating units, scheduled loads, and wholesale
    # demand response units:
    # - FCAS Enablement Min <= Max(Initial MW, 0) <= FCAS Enablement Max
    if trader.trader_type in [TraderType.Generator, TraderType.Load, TraderType.Wdr]:
        return (
            bid.scaled_fcas_trapezium.enablement_min
            <= max(trader.initial_mw, 0)
            <= bid.scaled_fcas_trapezium.enablement_max
        )

    # For bidirectional units offering regulation FCAS on both the generation and load sides:
    # - FCAS Enablement Min (load) <= InitialMW <= FCAS Enablement Max (generation)
    if (
        trader.trader_type == TraderType.Bidirectional
        and bid.trade_type in REGULATION_FCAS_TRADE_TYPES
    ):
        load_bid = _get_regulation_fcas_bid(
            trader=trader, trade_type=bid.trade_type, direction=BidDirection.Load
        )
        gen_bid = _get_regulation_fcas_bid(
            trader=trader, trade_type=bid.trade_type, direction=BidDirection.Gen
        )

        if (
            gen_bid.scaled_fcas_trapezium.max_avail > 0
            and load_bid.scaled_fcas_trapezium.max_avail > 0
        ):
            return (
                load_bid.scaled_fcas_trapezium.enablement_min
                <= trader.initial_mw
                <= gen_bid.scaled_fcas_trapezium.enablement_max
            )

    # For all other types of FCAS bids from bidirectional units:
    # - FCAS Enablement Min <= InitialMW <= FCAS Enablement Max

    # If the unit is operating at energy level outside the Enablement Min and Enablement Max
    # of an FCAS trapezium at the start of an interval cannot be enabled for FCAS. This is
    # referred to as being "stranded outside" the FCAS trapezium.
    return (
        bid.scaled_fcas_trapezium.enablement_min
        <= trader.initial_mw
        <= bid.scaled_fcas_trapezium.enablement_max
    )


def is_fcas_available(trader: Trader, bid: Bid) -> int:
    """Determine if FCAS service is available for a trader's bid.

    Evaluates all five NEMDE FCAS flag conditions to determine if the trader
    can be enabled for the specified FCAS service. Returns the logical AND of
    all five conditions.

    The five conditions are:
    1. Maximum availability > 0
    2. At least one bid band has capacity > 0
    3. FCAS trapezium straddles zero MW (for regulation services)
    4. Energy max availability allows operation within FCAS trapezium
    5. Unit is operating within FCAS trapezium at interval start

    Args:
        trader: Trader object with bids and attributes
        bid: Bid to evaluate for FCAS availability

    Returns:
        True if FCAS is available, False otherwise, or None if not an FCAS trade type
    """

    if bid.trade_type not in FCAS_TRADE_TYPES:
        return None

    # After FCAS trapezium scaling, a scheduled or semi-scheduled generating unit,
    # scheduled bidirectional unit, scheduled load, or wholesale demand response unit
    # is considered for enablement for a particular FCAS service if the following
    # conditions are met:

    # Condition 1
    # Maximum availability is greater than zero
    condition_1 = bid.max_avail > 0

    # Condition 2
    # At least one of the bid price bands has capacity greater than zero
    condition_2 = any(band.quantity > 0 for band in bid.bid_bands)

    condition_3 = fcas_flag_condition_3(trader=trader, bid=bid)

    condition_4 = fcas_flag_condition_4(trader=trader, bid=bid)

    condition_5 = fcas_flag_condition_5(trader=trader, bid=bid)

    return condition_1 and condition_2 and condition_3 and condition_4 and condition_5



def fcas_is_available_and_has_energy_offer(trader: Trader, bid: Bid) -> bool:
    """Check if trader has an energy offer and FCAS is available for the given bid."""
    try:
        energy_offer_trade_type = TRADER_TYPE_ENERGY_OFFER[TraderType(trader.trader_type)]
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Unhandled trader type: {trader.trader_type!r}") from exc

    has_energy_offer = any(b.trade_type == energy_offer_trade_type for b in trader.bids)
    fcas_available = is_fcas_available(trader=trader, bid=bid)
    return has_energy_offer and fcas_available


def has_trade_type(trader: Trader, trade_type: TradeType, direction: BidDirection) -> bool:
    return (
        len([b for b in trader.bids if b.trade_type == trade_type and b.direction == direction]) > 0
    )

