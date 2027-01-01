"""Assemble typed CaseData from a normalised NEMDE casefile dict."""

import logging
from dataclasses import replace

from nemde.fcas import (
    fcas_is_available_and_has_energy_offer,
    has_trade_type,
    is_fcas_available,
)
from nemde.io import (
    get_case_parameters,
    get_generic_constraint_objects,
    get_interconnector_objects,
    get_price_tied_bands,
    get_region_objects,
    get_trader_objects,
    get_trader_target,
)
from nemde.losses import get_interconnector_loss_estimate, get_mnsp_region_loss_indicator
from nemde.ramping import (
    get_trader_effective_ramp_dn_rate,
    get_trader_effective_ramp_up_rate,
)
from nemde.rpn import RpnContext, build_rpn_context, evaluate_generic_constraint_rhs
from nemde.types import (
    CONTINGENCY_FCAS_TRADE_TYPES,
    ENERGY_TRADE_TYPES,
    FCAS_TRADE_TYPES,
    REGULATION_FCAS_TRADE_TYPES,
    Bid,
    BidDirection,
    CaseData,
    CaseParameters,
    GenericConstraint,
    Interconnector,
    Region,
    Trader,
    TraderType,
    TradeType,
)

logger = logging.getLogger(__name__)


def _effective_traders(traders: list[Trader], use_what_if: bool) -> list[Trader]:
    """Return traders with WhatIf initial conditions applied for pricing runs."""
    if not use_what_if:
        return traders
    return [
        t._replace(
            initial_mw=(
                t.what_if_initial_mw if t.what_if_initial_mw is not None else t.initial_mw
            ),
            initial_energy_storage=(
                t.what_if_initial_energy_storage
                if t.what_if_initial_energy_storage is not None
                else t.initial_energy_storage
            ),
            current_mode=(
                t.what_if_current_mode if t.what_if_current_mode is not None else t.current_mode
            ),
            current_mode_time=(
                t.what_if_current_mode_time
                if t.what_if_current_mode_time is not None
                else t.current_mode_time
            ),
        )
        for t in traders
    ]


def _effective_interconnectors(
    interconnectors: list[Interconnector], use_what_if: bool
) -> list[Interconnector]:
    """Return interconnectors with WhatIfInitialMW applied for pricing runs."""
    if not use_what_if:
        return interconnectors
    return [
        ic._replace(
            initial_mw=(
                ic.what_if_initial_mw if ic.what_if_initial_mw is not None else ic.initial_mw
            )
        )
        for ic in interconnectors
    ]


def _resolve_generic_constraint_rhs(
    generic_constraints: list[GenericConstraint],
    rpn_context_scada: RpnContext,
    rpn_context_whatif: RpnContext | None = None,
) -> dict[str, float]:
    """Evaluate generic constraint RHS values from NemSpdInputs.

    During an intervention pricing (what-if) run, constraints flagged with
    ``@Force_SCADA="True"`` evaluate against SCADA ``InitialMW`` while all
    others evaluate against ``WhatIfInitialMW``.
    """
    scada_cache: dict[str, float] = {}
    whatif_cache: dict[str, float] = {}
    resolved: dict[str, float] = {}
    for gc in generic_constraints:
        if rpn_context_whatif is not None and not gc.force_scada:
            resolved[gc.constraint_id] = evaluate_generic_constraint_rhs(
                gc, rpn_context_whatif, equation_cache=whatif_cache
            )
        else:
            resolved[gc.constraint_id] = evaluate_generic_constraint_rhs(
                gc, rpn_context_scada, equation_cache=scada_cache
            )
    return resolved


def _build_fcas_index_sets(traders: list[Trader]) -> dict:
    """Build all FCAS constraint index sets (joint ramping, joint capacity, enablement)."""
    return {
        # FCAS joint ramping
        # AEMO fcas-model-in-nemde.pdf s6.1: joint ramping constraints are only
        # applied "if a unit has an energy bid, is enabled for regulating
        # services, and the AGC ramp up or down rate is greater than zero" --
        # traders missing (or with a non-positive) SCADA ramp rate for the
        # constraint's relevant direction must be excluded, otherwise
        # P_TRADER_SCADA_RAMP_UP/DN_RATE[i] is undefined at constraint build
        # time (that param dict only contains traders with a value).
        "S_TRADER_FCAS_JOINT_RAMPING_RAISE_GENERATOR_INDEX": [
            i.trader_id
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type == TradeType.R5RE
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
            and i.scada_ramp_up_rate is not None
            and i.scada_ramp_up_rate > 0
        ],
        "S_TRADER_FCAS_JOINT_RAMPING_RAISE_LOAD_INDEX": [
            i.trader_id
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type == TradeType.R5RE
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
            and i.scada_ramp_dn_rate is not None
            and i.scada_ramp_dn_rate > 0
        ],
        # Per AEMO FCAS Model in NEMDE s6.1, BDU joint ramping operates on the net
        # energy axis (E_BDOF + R5RE <= InitialMW + SCADARampUpRate/12 and
        # E_BDOF - L5RE >= InitialMW - SCADARampDnRate/12), deduplicated across
        # GEN/LOAD regulation bids.
        "S_TRADER_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL_INDEX": list(
            dict.fromkeys(
                i.trader_id
                for i in traders
                for b in i.bids
                if i.trader_type == TraderType.Bidirectional
                and b.trade_type == TradeType.R5RE
                and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
                and i.scada_ramp_up_rate is not None
                and i.scada_ramp_up_rate > 0
            )
        ),
        "S_TRADER_FCAS_JOINT_RAMPING_LOWER_GENERATOR_INDEX": [
            i.trader_id
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type == TradeType.L5RE
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
            and i.scada_ramp_dn_rate is not None
            and i.scada_ramp_dn_rate > 0
        ],
        "S_TRADER_FCAS_JOINT_RAMPING_LOWER_LOAD_INDEX": [
            i.trader_id
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type == TradeType.L5RE
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
            and i.scada_ramp_up_rate is not None
            and i.scada_ramp_up_rate > 0
        ],
        "S_TRADER_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL_INDEX": list(
            dict.fromkeys(
                i.trader_id
                for i in traders
                for b in i.bids
                if i.trader_type == TraderType.Bidirectional
                and b.trade_type == TradeType.L5RE
                and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
                and i.scada_ramp_dn_rate is not None
                and i.scada_ramp_dn_rate > 0
            )
        ),
        # FCAS joint capacity constraints (upper slope) -- per AEMO FCAS Model in
        # NEMDE s6.2, both upper and lower slope constraints apply to every enabled
        # contingency service (all 8 raise and lower contingency services).
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.ENOF, direction=None)
            and has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.ENOF, direction=None)
            and not has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.LDOF, direction=None)
            and has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.LDOF, direction=None)
            and not has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and (
                has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Load)
            )
            and (
                has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=BidDirection.Load)
            )
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and (
                has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Load)
            )
            and not (
                has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=BidDirection.Load)
            )
            and is_fcas_available(trader=i, bid=b)
        ],
        # FCAS joint capacity constraints (lower slope)
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.ENOF, direction=None)
            and has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.ENOF, direction=None)
            and not has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.LDOF, direction=None)
            and has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and has_trade_type(trader=i, trade_type=TradeType.LDOF, direction=None)
            and not has_trade_type(trader=i, trade_type=TradeType.R5RE, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and (
                has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Load)
            )
            and (
                has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=BidDirection.Load)
            )
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and (
                has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Load)
            )
            and not (
                has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=BidDirection.Gen)
                or has_trade_type(trader=i, trade_type=TradeType.L5RE, direction=BidDirection.Load)
            )
            and is_fcas_available(trader=i, bid=b)
        ],
        # Energy and regulating FCAS capacity constraints
        "S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_GENERATOR_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in [TradeType.R5RE, TradeType.L5RE]
            and has_trade_type(trader=i, trade_type=TradeType.ENOF, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_LOAD_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in [TradeType.R5RE, TradeType.L5RE]
            and has_trade_type(trader=i, trade_type=TradeType.LDOF, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_GENERATOR_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in [TradeType.R5RE, TradeType.L5RE]
            and has_trade_type(trader=i, trade_type=TradeType.ENOF, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_LOAD_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in [TradeType.R5RE, TradeType.L5RE]
            and has_trade_type(trader=i, trade_type=TradeType.LDOF, direction=None)
            and is_fcas_available(trader=i, bid=b)
        ],
        # BDU energy and regulating FCAS capacity constraints
        "S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_GEN_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.trade_type in [TradeType.R5RE, TradeType.L5RE]
            and b.direction == BidDirection.Gen
            and has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Gen)
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_LOAD_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.trade_type in [TradeType.R5RE, TradeType.L5RE]
            and b.direction == BidDirection.Load
            and has_trade_type(trader=i, trade_type=TradeType.BDOF, direction=BidDirection.Load)
            and is_fcas_available(trader=i, bid=b)
        ],
        # BDU regulating FCAS SCADA capacity constraints
        "S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_UP_INDEX": list(
            set(
                i.trader_id
                for i in traders
                for b in i.bids
                if i.trader_type == TraderType.Bidirectional
                and b.trade_type == TradeType.R5RE
                # TODO: check whether an energy offer is required here. The FCAS
                # docs say yes, but it is not obvious that it should be.
                and is_fcas_available(trader=i, bid=b)
            )
        ),
        "S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_DOWN_INDEX": list(
            set(
                i.trader_id
                for i in traders
                for b in i.bids
                if i.trader_type == TraderType.Bidirectional
                and b.trade_type == TradeType.L5RE
                # TODO: check whether an energy offer is required here. The FCAS
                # docs say yes, but it is not obvious that it should be.
                and is_fcas_available(trader=i, bid=b)
            )
        ),
        # Enablement min and max
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_REGULATION_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in REGULATION_FCAS_TRADE_TYPES
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_CONTINGENCY_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Generator
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_REGULATION_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in REGULATION_FCAS_TRADE_TYPES
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_CONTINGENCY_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type in [TraderType.Load, TraderType.NormallyOnLoad]
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and fcas_is_available_and_has_energy_offer(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_GEN_REGULATION_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.direction == BidDirection.Gen
            and b.trade_type in REGULATION_FCAS_TRADE_TYPES
            and is_fcas_available(trader=i, bid=b)
        ],
        # A BDU's contingency FCAS bid is "a bid for the entire unit"
        # (fcas-model-in-nemde.txt s2.4, Figure 5): one undirected trapezium whose
        # enablement limits sit on the unit's *net* energy axis, so the bid carries
        # no @Direction. Only regulation FCAS is split GEN/LOAD. Filtering these on
        # b.direction == GEN/LOAD (as this and its LOAD sibling used to) therefore
        # matched nothing, and BDU contingency offers got no enablement constraints
        # at all -- see C_FCAS_ENABLEMENT_{MIN,MAX}_BIDIRECTIONAL_CONTINGENCY.
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_CONTINGENCY_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.direction is None
            and b.trade_type in CONTINGENCY_FCAS_TRADE_TYPES
            and is_fcas_available(trader=i, bid=b)
        ],
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_LOAD_REGULATION_INDEX": [
            (i.trader_id, b.trade_type)
            for i in traders
            for b in i.bids
            if i.trader_type == TraderType.Bidirectional
            and b.direction == BidDirection.Load
            and b.trade_type in REGULATION_FCAS_TRADE_TYPES
            and is_fcas_available(trader=i, bid=b)
        ],
    }


def _bdu_gen_regulation_lower_energy_bound(trader: Trader, gen_bid: Bid) -> float:
    """Compute the net-energy lower bound for a BDU with an available GEN regulation bid.

    - When the matching LOAD-side regulation bid also offers capacity (``load_bid.max_avail > 0``),
      the GEN and LOAD bids form a combined regulation trapezium from
      ``load_bid.scaled_fcas_trapezium.enablement_min`` up to
      ``gen_bid.scaled_fcas_trapezium.enablement_max`` — including cases where AGC
      ``LMW`` clips the LOAD side (e.g. ``LMW=0`` trapping net energy at ``>= 0.0``, or
      ``LMW=-20`` trapping net energy at ``>= -20.0``).
    - When the LOAD-side regulation bid is absent or disabled (``max_avail == 0``),
      AGC ``LMW < 0`` only clips LOAD-side regulation and does not constrain pure
      LOAD-side energy charging. If the GEN-side effective ``EnablementMin`` is
      positive (either from the bid or a positive ``LMW``), net energy must stay at
      ``>= gen_emin``; otherwise the unit may charge down to ``-load_energy_bid.max_avail``.
    """
    load_bid = next(
        (
            lb
            for lb in trader.bids
            if lb.direction == BidDirection.Load and lb.trade_type == gen_bid.trade_type
        ),
        None,
    )
    if load_bid is not None and load_bid.max_avail > 0:
        return load_bid.scaled_fcas_trapezium.enablement_min

    gen_emin = gen_bid.scaled_fcas_trapezium.enablement_min
    if gen_emin > 0:
        return gen_emin

    load_energy_bid = next(
        (
            b
            for b in trader.bids
            if b.trade_type == TradeType.BDOF and b.direction == BidDirection.Load
        ),
        None,
    )
    return -load_energy_bid.max_avail if load_energy_bid is not None else gen_emin


def _build_trader_data(
    traders: list[Trader],
    raw_casefile: dict,
    run_intervention: str = "0",
    scada_traders: list[Trader] | None = None,
) -> dict:
    """Build trader sets, offer parameters, fast-start/FCAS attributes, and target map."""
    scada_by_id = {t.trader_id: t for t in (scada_traders or traders)}
    return {
        "S_TRADERS": [trader.trader_id for trader in traders],
        "S_TRADERS_SEMI_DISPATCH": [
            trader.trader_id for trader in traders if trader.semi_dispatch == "1"
        ],
        "S_TRADER_OFFERS": [
            (trader.trader_id, bid.trade_type, bid.direction)
            for trader in traders
            for bid in trader.bids
        ],
        "S_TRADER_TOTAL_OFFERS": [
            (trader.trader_id, bid.trade_type) for trader in traders for bid in trader.bids
        ],
        "S_TRADER_ENERGY_OFFERS": [
            (trader.trader_id, bid.trade_type, bid.direction)
            for trader in traders
            for bid in trader.bids
            if bid.trade_type in ENERGY_TRADE_TYPES
        ],
        "S_TRADER_FCAS_OFFERS": [
            (trader.trader_id, bid.trade_type, bid.direction)
            for trader in traders
            for bid in trader.bids
            if bid.trade_type in FCAS_TRADE_TYPES
        ],
        "S_TRADER_FAST_START": [
            trader.trader_id for trader in traders if trader.fast_start is not None
        ],
        "S_TRADER_PRICE_TIED_GENERATORS": get_price_tied_bands(
            raw_casefile,
            trade_type=(("ENOF", None), ("BDOF", "GEN"), ("DROF", None)),
        ),
        "S_TRADER_PRICE_TIED_LOADS": get_price_tied_bands(
            raw_casefile,
            trade_type=(("LDOF", None), ("BDOF", "LOAD")),
        ),
        "P_TRADER_PRICE_BAND": {
            (trader.trader_id, bid.trade_type, bid.direction, band.index): band.price
            for trader in traders
            for bid in trader.bids
            for band in bid.bid_bands
        },
        "P_TRADER_QUANTITY_BAND": {
            (trader.trader_id, bid.trade_type, bid.direction, band.index): band.quantity
            for trader in traders
            for bid in trader.bids
            for band in bid.bid_bands
        },
        # NOTE: for some reason DROF does not have a cost factor = -1
        "P_TRADER_OFFER_COST_FACTOR": {
            (trader.trader_id, bid.trade_type, bid.direction): (
                -1
                if (bid.trade_type in [TradeType.LDOF])
                or (bid.trade_type == TradeType.BDOF and bid.direction == BidDirection.Load)
                else 1
            )
            for trader in traders
            for bid in trader.bids
        },
        "P_TRADER_MAX_AVAIL": {
            (t.trader_id, i.trade_type, i.direction): i.max_avail for t in traders for i in t.bids
        },
        "P_TRADER_UIGF": {i.trader_id: i.uigf for i in traders if i.uigf is not None},
        "P_TRADER_SEMI_DISPATCH_STATUS": {i.trader_id: i.semi_dispatch for i in traders},
        "P_TRADER_REGION": {i.trader_id: i.region_id for i in traders},
        "P_TRADER_TYPE": {i.trader_id: i.trader_type for i in traders},
        "P_TRADER_SCADA_RAMP_UP_RATE": {
            i.trader_id: i.scada_ramp_up_rate for i in traders if i.scada_ramp_up_rate is not None
        },
        "P_TRADER_SCADA_RAMP_DN_RATE": {
            i.trader_id: i.scada_ramp_dn_rate for i in traders if i.scada_ramp_dn_rate is not None
        },
        "P_TRADER_MIN_LOADING_MW": {
            i.trader_id: i.min_loading_mw for i in traders if i.min_loading_mw is not None
        },
        "P_TRADER_CURRENT_MODE": {
            i.trader_id: i.current_mode for i in traders if i.current_mode is not None
        },
        "P_TRADER_CURRENT_MODE_TIME": {
            i.trader_id: i.current_mode_time for i in traders if i.current_mode_time is not None
        },
        "P_TRADER_T1": {i.trader_id: i.t1 for i in traders if i.t1 is not None},
        "P_TRADER_T2": {i.trader_id: i.t2 for i in traders if i.t2 is not None},
        "P_TRADER_T3": {i.trader_id: i.t3 for i in traders if i.t3 is not None},
        "P_TRADER_T4": {i.trader_id: i.t4 for i in traders if i.t4 is not None},
        "P_TRADER_ENABLEMENT_MIN": {
            (t.trader_id, i.trade_type, i.direction): i.enablement_min
            for t in traders
            for i in t.bids
            if i.enablement_min is not None
        },
        "P_TRADER_EFFECTIVE_ENABLEMENT_MIN": {
            (
                t.trader_id,
                i.trade_type,
                i.direction,
            ): i.scaled_fcas_trapezium.enablement_min
            for t in traders
            for i in t.bids
            if i.scaled_fcas_trapezium is not None
        },
        "P_TRADER_EFFECTIVE_LOW_BREAKPOINT": {
            (
                t.trader_id,
                i.trade_type,
                i.direction,
            ): i.scaled_fcas_trapezium.low_breakpoint
            for t in traders
            for i in t.bids
            if i.scaled_fcas_trapezium is not None
        },
        "P_TRADER_EFFECTIVE_HIGH_BREAKPOINT": {
            (
                t.trader_id,
                i.trade_type,
                i.direction,
            ): i.scaled_fcas_trapezium.high_breakpoint
            for t in traders
            for i in t.bids
            if i.scaled_fcas_trapezium is not None
        },
        "P_TRADER_ENABLEMENT_MAX": {
            (t.trader_id, i.trade_type, i.direction): i.enablement_max
            for t in traders
            for i in t.bids
            if i.enablement_max is not None
        },
        "P_TRADER_EFFECTIVE_ENABLEMENT_MAX": {
            (
                t.trader_id,
                i.trade_type,
                i.direction,
            ): i.scaled_fcas_trapezium.enablement_max
            for t in traders
            for i in t.bids
            if i.scaled_fcas_trapezium is not None
        },
        "P_TRADER_EFFECTIVE_INITIAL_MW": {t.trader_id: t.initial_mw for t in traders},
        "P_TRADER_SCADA_INITIAL_MW": {
            t.trader_id: scada_by_id[t.trader_id].initial_mw for t in traders
        },
        "P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL": {
            (t.trader_id, i.trade_type, i.direction): i.scaled_fcas_trapezium.max_avail
            for t in traders
            for i in t.bids
            if i.trade_type in FCAS_TRADE_TYPES
        },
        "P_TRADER_FCAS_AVAILABILITY_STATUS": {
            (t.trader_id, i.trade_type, i.direction): is_fcas_available(trader=t, bid=i)
            for t in traders
            for i in t.bids
            if i.trade_type in FCAS_TRADE_TYPES
        },
        "P_TRADER_FCAS_BDU_GEN_REGULATION_LOWER_ENERGY_BOUND": {
            (t.trader_id, b.trade_type): _bdu_gen_regulation_lower_energy_bound(t, b)
            for t in traders
            for b in t.bids
            if t.trader_type == TraderType.Bidirectional
            and b.direction == BidDirection.Gen
            and b.trade_type in REGULATION_FCAS_TRADE_TYPES
            and is_fcas_available(trader=t, bid=b)
        },
        "P_TRADER_EFFECTIVE_RAMP_UP_RATE": {
            k: v
            for k, v in {
                i.trader_id: get_trader_effective_ramp_up_rate(trader=i) for i in traders
            }.items()
            if v is not None
        },
        "P_TRADER_EFFECTIVE_RAMP_DN_RATE": {
            k: v
            for k, v in {
                i.trader_id: get_trader_effective_ramp_dn_rate(trader=i) for i in traders
            }.items()
            if v is not None
        },
        # NEMDE solution outputs. Used for backtesting and development
        "P_TRADER_TARGET": {
            k: v
            for t in [get_trader_target(trader=i, intervention=run_intervention) for i in traders]
            for k, v in t.items()
        },
    }


def _build_interconnector_and_mnsp_data(
    interconnectors: list[Interconnector],
    regions: list[Region],
    scada_interconnectors: list[Interconnector] | None = None,
) -> dict:
    """Build interconnector, SOS2 loss-model breakpoint, and MNSP sets/parameters."""
    loss_ic_by_id = {
        i.interconnector_id: i for i in (scada_interconnectors or interconnectors)
    }
    return {
        "S_INTERCONNECTORS": [
            interconnector.interconnector_id for interconnector in interconnectors
        ],
        "S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS": [
            (interconnector.interconnector_id, index)
            for interconnector in interconnectors
            for index in range(len(interconnector.loss_model_segments) + 1)
        ],
        "S_MNSPS": [
            interconnector.interconnector_id
            for interconnector in interconnectors
            if interconnector.mnsp_status == "1"
        ],
        "S_MNSP_OFFERS": [
            (interconnector.interconnector_id, bid.region_id)
            for interconnector in interconnectors
            for bid in interconnector.bids
            if interconnector.mnsp_status == "1"
        ],
        "P_INTERCONNECTOR_TO_REGION": {i.interconnector_id: i.to_region for i in interconnectors},
        "P_INTERCONNECTOR_FROM_REGION": {
            i.interconnector_id: i.from_region for i in interconnectors
        },
        "P_INTERCONNECTOR_LOWER_LIMIT": {
            i.interconnector_id: i.lower_limit for i in interconnectors
        },
        "P_INTERCONNECTOR_UPPER_LIMIT": {
            i.interconnector_id: i.upper_limit for i in interconnectors
        },
        "P_INTERCONNECTOR_MNSP_STATUS": {
            i.interconnector_id: i.mnsp_status for i in interconnectors
        },
        "P_INTERCONNECTOR_LOSS_SHARE": {i.interconnector_id: i.loss_share for i in interconnectors},
        "P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW": {
            i.interconnector_id: i.initial_mw for i in interconnectors
        },
        "P_INTERCONNECTOR_SCADA_INITIAL_MW": {
            i.interconnector_id: loss_ic_by_id[i.interconnector_id].initial_mw
            for i in interconnectors
        },
        # Regional fixed demand matches SCADA InitialMW across both pricing ("0")
        # and physical ("1") runs in NEMDE intervention intervals.
        "P_INTERCONNECTOR_INITIAL_LOSS_ESTIMATE": {
            i.interconnector_id: get_interconnector_loss_estimate(
                interconnector=i,
                flow=loss_ic_by_id[i.interconnector_id].initial_mw,
            )
            for i in interconnectors
        },
        "P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_Y": {
            # First segment corresponds to loss lower limit
            **{
                (i.interconnector_id, 0): get_interconnector_loss_estimate(
                    interconnector=i, flow=-i.loss_lower_limit
                )
                for i in interconnectors
            },
            # Subsequent segments used limits defined in loss model
            **{
                (i.interconnector_id, s.index + 1): get_interconnector_loss_estimate(
                    interconnector=i, flow=s.limit
                )
                for i in interconnectors
                for s in i.loss_model_segments
            },
        },
        "P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X": {
            # First segment corresponds to loss lower limit
            **{(i.interconnector_id, 0): -i.loss_lower_limit for i in interconnectors},
            # Subsequent segments used limits defined in loss model
            **{
                (i.interconnector_id, s.index + 1): s.limit
                for i in interconnectors
                for s in i.loss_model_segments
            },
        },
        "P_MNSP_PRICE_BAND": {
            (i.interconnector_id, bid.region_id, band.index): band.price
            for i in interconnectors
            for bid in i.bids
            for band in bid.bid_bands
            if i.mnsp_status == "1"
        },
        "P_MNSP_QUANTITY_BAND": {
            (i.interconnector_id, bid.region_id, band.index): band.quantity
            for i in interconnectors
            for bid in i.bids
            for band in bid.bid_bands
            if i.mnsp_status == "1"
        },
        "P_MNSP_MAX_AVAILABLE": {
            (i.interconnector_id, bid.region_id): bid.max_avail
            for i in interconnectors
            for bid in i.bids
            if i.mnsp_status == "1"
        },
        "P_MNSP_TO_REGION_LF": {
            i.interconnector_id: i.to_region_lf for i in interconnectors if i.mnsp_status == "1"
        },
        "P_MNSP_TO_REGION_LF_EXPORT": {
            i.interconnector_id: i.to_region_lf_export
            for i in interconnectors
            if i.mnsp_status == "1"
        },
        "P_MNSP_TO_REGION_LF_IMPORT": {
            i.interconnector_id: i.to_region_lf_import
            for i in interconnectors
            if i.mnsp_status == "1"
        },
        "P_MNSP_FROM_REGION_LF": {
            i.interconnector_id: i.from_region_lf for i in interconnectors if i.mnsp_status == "1"
        },
        "P_MNSP_FROM_REGION_LF_EXPORT": {
            i.interconnector_id: i.from_region_lf_export
            for i in interconnectors
            if i.mnsp_status == "1"
        },
        "P_MNSP_FROM_REGION_LF_IMPORT": {
            i.interconnector_id: i.from_region_lf_import
            for i in interconnectors
            if i.mnsp_status == "1"
        },
        "P_MNSP_RAMP_UP_RATE": {
            (i.interconnector_id, bid.region_id): bid.ramp_up_rate
            for i in interconnectors
            for bid in i.bids
            if i.mnsp_status == "1"
        },
        "P_MNSP_RAMP_DOWN_RATE": {
            (i.interconnector_id, bid.region_id): bid.ramp_dn_rate
            for i in interconnectors
            for bid in i.bids
            if i.mnsp_status == "1"
        },
        "P_MNSP_REGION_LOSS_INDICATOR": {
            (i.interconnector_id, region.region_id): get_mnsp_region_loss_indicator(
                interconnector=loss_ic_by_id[i.interconnector_id],
                region_id=region.region_id,
                use_what_if=False,
            )
            for i in interconnectors
            for region in regions
            if i.mnsp_status == "1"
        },
    }


def _build_region_data(regions: list[Region]) -> dict:
    """Build region set and demand parameters."""
    return {
        "S_REGIONS": [i.region_id for i in regions],
        "P_REGION_INITIAL_DEMAND": {i.region_id: i.initial_demand for i in regions},
        "P_REGION_ADE": {i.region_id: i.ade for i in regions},
        "P_REGION_DF": {i.region_id: i.df for i in regions},
    }


def _build_generic_constraint_data(
    generic_constraints: list[GenericConstraint],
    rpn_context_scada: RpnContext,
    rpn_context_whatif: RpnContext | None = None,
    rpn_context_scada_switch_off: RpnContext | None = None,
    rpn_context_whatif_switch_off: RpnContext | None = None,
) -> dict:
    """Build generic constraint sets, RHS/type/category/CVF params, and LHS tables.

    Expects ``generic_constraints`` to already be filtered to the active
    scenario (``intervention == "0"`` for pricing runs, ``"0"`` and ``"1"`` for
    physical intervention runs).
    """
    primary_rhs = _resolve_generic_constraint_rhs(
        generic_constraints,
        rpn_context_scada,
        rpn_context_whatif=rpn_context_whatif,
    )
    switch_off_rhs: dict[str, float] | None = None
    if rpn_context_scada_switch_off is not None:
        candidate_rhs = _resolve_generic_constraint_rhs(
            generic_constraints,
            rpn_context_scada_switch_off,
            rpn_context_whatif=rpn_context_whatif_switch_off,
        )
        if any(abs(candidate_rhs[cid] - primary_rhs[cid]) > 1e-9 for cid in primary_rhs):
            switch_off_rhs = candidate_rhs

    return {
        "S_GENERIC_CONSTRAINTS": [gc.constraint_id for gc in generic_constraints],
        "S_GC_TRADER_VARS": list(
            set(
                (trader.trader_id, trader.trade_type)
                for gc in generic_constraints
                for trader in gc.lhs_factor_collection.trader_factors
            )
        ),
        "S_GC_INTERCONNECTOR_VARS": list(
            set(
                interconnector.interconnector_id
                for gc in generic_constraints
                for interconnector in gc.lhs_factor_collection.interconnector_factors
            )
        ),
        "S_GC_REGION_VARS": list(
            set(
                (region.region_id, region.trade_type)
                for gc in generic_constraints
                for region in gc.lhs_factor_collection.region_factors
            )
        ),
        "P_GC_RHS": primary_rhs,
        "P_GC_RHS_SWITCH_OFF": switch_off_rhs,
        "P_GC_TYPE": {i.constraint_id: i.constraint_type for i in generic_constraints},
        "P_GC_CATEGORY": {i.constraint_id: i.category for i in generic_constraints},
        "P_CVF_GC": {i.constraint_id: i.violation_price for i in generic_constraints},
        "generic_constraint_lhs_terms": {
            c.constraint_id: {
                "traders": {
                    (t.trader_id, t.trade_type): t.factor
                    for t in c.lhs_factor_collection.trader_factors
                },
                "interconnectors": {
                    i.interconnector_id: i.factor
                    for i in c.lhs_factor_collection.interconnector_factors
                },
                "regions": {
                    (r.region_id, r.trade_type): r.factor
                    for r in c.lhs_factor_collection.region_factors
                },
            }
            for c in generic_constraints
        },
    }


def _build_penalty_and_case_params(
    case_parameters: CaseParameters,
    run_intervention: str = "0",
) -> dict:
    """Build case metadata, constraint violation penalty factors, and global thresholds."""
    return {
        "P_CASE_ID": case_parameters.case_id,
        "P_INTERVENTION_STATUS": run_intervention,
        "P_SWITCH_RUN_INITIAL_STATUS": case_parameters.switch_run_initial_status,
        "P_CVF_VOLL": case_parameters.voll,
        "P_CVF_MPF": case_parameters.mpf,
        "P_CVF_ENERGY_DEFICIT_PRICE": case_parameters.energy_deficit_price,
        "P_CVF_ENERGY_SURPLUS_PRICE": case_parameters.energy_surplus_price,
        "P_CVF_UIGF_SURPLUS_PRICE": case_parameters.uigf_surplus_price,
        "P_CVF_RAMP_RATE_PRICE": case_parameters.ramp_rate_price,
        "P_CVF_CAPACITY_PRICE": case_parameters.capacity_price,
        "P_CVF_OFFER_PRICE": case_parameters.offer_price,
        "P_CVF_MNSP_OFFER_PRICE": case_parameters.mnsp_offer_price,
        "P_CVF_MNSP_RAMP_RATE_PRICE": case_parameters.mnsp_ramp_rate_price,
        "P_CVF_MNSP_CAPACITY_PRICE": case_parameters.mnsp_capacity_price,
        "P_CVF_AS_MAX_AVAIL_PRICE": case_parameters.as_max_avail_price,
        "P_CVF_AS_ENABLEMENT_MIN_PRICE": case_parameters.as_enablement_min_price,
        "P_CVF_AS_ENABLEMENT_MAX_PRICE": case_parameters.as_enablement_max_price,
        "P_CVF_INTERCONNECTOR_PRICE": case_parameters.interconnector_price,
        "P_CVF_FAST_START_PRICE": case_parameters.fast_start_price,
        "P_TIE_BREAK_PRICE": case_parameters.tie_break_price,
        "P_FAST_START_THRESHOLD": case_parameters.fast_start_threshold,
    }


def _build_single_case(
    *,
    data: dict,
    case_parameters: CaseParameters,
    regions: list[Region],
    traders: list[Trader],
    interconnectors: list[Interconnector],
    generic_constraints: list[GenericConstraint],
    rpn_context_scada: RpnContext,
    rpn_context_whatif: RpnContext | None,
    run_intervention: str,
    use_what_if: bool,
    rpn_context_scada_switch_off: RpnContext | None = None,
    rpn_context_whatif_switch_off: RpnContext | None = None,
) -> CaseData:
    effective_traders = _effective_traders(traders, use_what_if=use_what_if)
    effective_interconnectors = _effective_interconnectors(
        interconnectors, use_what_if=use_what_if
    )
    active_constraints = (
        [gc for gc in generic_constraints if gc.intervention in ("0", "1")]
        if run_intervention == "1"
        else [gc for gc in generic_constraints if gc.intervention == "0"]
    )
    return CaseData(
        **_build_region_data(regions),
        **_build_trader_data(
            effective_traders,
            data,
            run_intervention=run_intervention,
            scada_traders=traders,
        ),
        **_build_fcas_index_sets(effective_traders),
        **_build_interconnector_and_mnsp_data(
            effective_interconnectors,
            regions,
            scada_interconnectors=interconnectors,
        ),
        **_build_generic_constraint_data(
            active_constraints,
            rpn_context_scada,
            rpn_context_whatif=rpn_context_whatif if use_what_if else None,
            rpn_context_scada_switch_off=rpn_context_scada_switch_off,
            rpn_context_whatif_switch_off=(rpn_context_whatif_switch_off if use_what_if else None),
        ),
        **_build_penalty_and_case_params(case_parameters, run_intervention=run_intervention),
    )


def construct_cases(data) -> list[CaseData]:
    """Assemble typed ``CaseData`` object(s) for every run defined in a casefile.

    Returns a single-element list ``[case_0]`` for non-intervention casefiles,
    or ``[case_0, case_1]`` when ``Case/@Intervention="True"`` or any generic
    constraint carries ``@Intervention="1"``:

    - ``case_0`` (``@Intervention="0"``): what-if pricing run using
      ``WhatIfInitialMW`` / ``WhatIfCurrentMode``, excluding
      ``@Intervention="1"`` constraints, and evaluating non-``@Force_SCADA``
      RHS expressions with ``WhatIfInitialMW``.
    - ``case_1`` (``@Intervention="1"``): physical dispatch run using SCADA
      ``InitialMW`` / ``CurrentMode``, including both ``"0"`` and ``"1"``
      constraints, and evaluating all RHS expressions with SCADA ``InitialMW``.
    """
    case_parameters = get_case_parameters(casefile=data)
    regions = get_region_objects(casefile=data)
    traders = get_trader_objects(casefile=data)
    interconnectors = get_interconnector_objects(casefile=data)
    generic_constraints = get_generic_constraint_objects(casefile=data)

    has_intervention = case_parameters.intervention == "1" or any(
        gc.intervention == "1" for gc in generic_constraints
    )

    rpn_context_scada = build_rpn_context(
        casefile=data,
        regions=regions,
        traders=traders,
        interconnectors=interconnectors,
        case_parameters=case_parameters,
        use_what_if=False,
    )
    rpn_context_scada_switch_off = (
        replace(rpn_context_scada, switch_run_override=0.0)
        if case_parameters.switch_run_initial_status == 1
        else None
    )
    if not has_intervention:
        return [
            _build_single_case(
                data=data,
                case_parameters=case_parameters,
                regions=regions,
                traders=traders,
                interconnectors=interconnectors,
                generic_constraints=generic_constraints,
                rpn_context_scada=rpn_context_scada,
                rpn_context_whatif=None,
                rpn_context_scada_switch_off=rpn_context_scada_switch_off,
                run_intervention="0",
                use_what_if=False,
            )
        ]

    rpn_context_whatif = build_rpn_context(
        casefile=data,
        regions=regions,
        traders=traders,
        interconnectors=interconnectors,
        case_parameters=case_parameters,
        region_rhs_demand=rpn_context_scada.region_fixed_demand,
        use_what_if=True,
    )
    rpn_context_whatif_switch_off = (
        replace(rpn_context_whatif, switch_run_override=0.0)
        if case_parameters.switch_run_initial_status == 1
        else None
    )
    case_0 = _build_single_case(
        data=data,
        case_parameters=case_parameters,
        regions=regions,
        traders=traders,
        interconnectors=interconnectors,
        generic_constraints=generic_constraints,
        rpn_context_scada=rpn_context_scada,
        rpn_context_whatif=rpn_context_whatif,
        rpn_context_scada_switch_off=rpn_context_scada_switch_off,
        rpn_context_whatif_switch_off=rpn_context_whatif_switch_off,
        run_intervention="0",
        use_what_if=True,
    )
    case_1 = _build_single_case(
        data=data,
        case_parameters=case_parameters,
        regions=regions,
        traders=traders,
        interconnectors=interconnectors,
        generic_constraints=generic_constraints,
        rpn_context_scada=rpn_context_scada,
        rpn_context_whatif=None,
        rpn_context_scada_switch_off=rpn_context_scada_switch_off,
        run_intervention="1",
        use_what_if=False,
    )
    return [case_0, case_1]


def construct_case(data) -> CaseData:
    """Assemble the primary (``@Intervention="0"``) typed CaseData from a casefile."""
    return construct_cases(data)[0]
