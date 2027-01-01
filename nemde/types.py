"""Canonical NEMDE domain enums, trade-type tables, parsed entity types, and CaseData."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal, NamedTuple


class TradeType(str, Enum):
    BDOF = "BDOF"
    ENOF = "ENOF"
    LDOF = "LDOF"
    DROF = "DROF"
    L1SE = "L1SE"
    L6SE = "L6SE"
    L60S = "L60S"
    L5MI = "L5MI"
    L5RE = "L5RE"
    R1SE = "R1SE"
    R6SE = "R6SE"
    R60S = "R60S"
    R5MI = "R5MI"
    R5RE = "R5RE"


TRADE_TYPES = [i.value for i in TradeType]

ENERGY_TRADE_TYPES = [
    TradeType.ENOF,
    TradeType.LDOF,
    TradeType.DROF,
    TradeType.BDOF,
]

FCAS_TRADE_TYPES = [
    TradeType.L1SE,
    TradeType.L6SE,
    TradeType.L60S,
    TradeType.L5MI,
    TradeType.L5RE,
    TradeType.R1SE,
    TradeType.R6SE,
    TradeType.R60S,
    TradeType.R5MI,
    TradeType.R5RE,
]

FCASTradeType = Literal[
    TradeType.L1SE,
    TradeType.L6SE,
    TradeType.L60S,
    TradeType.L5MI,
    TradeType.L5RE,
    TradeType.R1SE,
    TradeType.R6SE,
    TradeType.R60S,
    TradeType.R5MI,
    TradeType.R5RE,
]

REGULATION_FCAS_TRADE_TYPES = [TradeType.L5RE, TradeType.R5RE]

RegulationFCASTradeType = Literal[TradeType.L5RE, TradeType.R5RE]

CONTINGENCY_FCAS_TRADE_TYPES = [
    TradeType.L1SE,
    TradeType.L6SE,
    TradeType.L60S,
    TradeType.L5MI,
    TradeType.R1SE,
    TradeType.R6SE,
    TradeType.R60S,
    TradeType.R5MI,
]

CONTINGENCY_RAISE_FCAS_TRADE_TYPES = [
    TradeType.R1SE,
    TradeType.R6SE,
    TradeType.R60S,
    TradeType.R5MI,
]

CONTINGENCY_LOWER_FCAS_TRADE_TYPES = [
    TradeType.L1SE,
    TradeType.L6SE,
    TradeType.L60S,
    TradeType.L5MI,
]

ContingencyFCASTradeType = Literal[
    TradeType.L1SE,
    TradeType.L6SE,
    TradeType.L60S,
    TradeType.L5MI,
    TradeType.R1SE,
    TradeType.R6SE,
    TradeType.R60S,
    TradeType.R5MI,
]

REGION_IDS = [
    "SA1",
    "VIC1",
    "NSW1",
    "TAS1",
    "QLD1",
]

RegionId = Literal["SA1", "VIC1", "NSW1", "TAS1", "QLD1"]


class TraderType(str, Enum):
    Generator = "GENERATOR"
    Load = "LOAD"
    NormallyOnLoad = "NORMALLY_ON_LOAD"
    Bidirectional = "BIDIRECTIONAL"
    Wdr = "WDR"


TRADER_TYPES = [t.value for t in TraderType]

TRADER_TYPE_ENERGY_OFFER: dict[TraderType, TradeType] = {
    TraderType.Generator: TradeType.ENOF,
    TraderType.Load: TradeType.LDOF,
    TraderType.NormallyOnLoad: TradeType.LDOF,
    TraderType.Wdr: TradeType.DROF,
    TraderType.Bidirectional: TradeType.BDOF,
}


class BidDirection(str, Enum):
    Load = "LOAD"
    Gen = "GEN"


TRADE_TYPE_DIRECTIONS = [d.value for d in BidDirection] + [None]

TradeTypeDirection = BidDirection | None

FCAS_FLAG_MAP = {
    "@R1Flags": TradeType.R1SE,
    "@R6Flags": TradeType.R6SE,
    "@R60Flags": TradeType.R60S,
    "@R5Flags": TradeType.R5MI,
    "@R5RegFlags": TradeType.R5RE,
    "@L1Flags": TradeType.L1SE,
    "@L6Flags": TradeType.L6SE,
    "@L60Flags": TradeType.L60S,
    "@L5Flags": TradeType.L5MI,
    "@L5RegFlags": TradeType.L5RE,
}

FCAS_SOLUTION_TARGET_FIELDS: dict[TradeType, str] = {
    TradeType.R1SE: "@R1Target",
    TradeType.R6SE: "@R6Target",
    TradeType.R60S: "@R60Target",
    TradeType.R5MI: "@R5Target",
    TradeType.R5RE: "@R5RegTarget",
    TradeType.L1SE: "@L1Target",
    TradeType.L6SE: "@L6Target",
    TradeType.L60S: "@L60Target",
    TradeType.L5MI: "@L5Target",
    TradeType.L5RE: "@L5RegTarget",
}

FCAS_SOLUTION_PRICE_FIELDS: dict[TradeType, str] = {
    TradeType.R1SE: "@R1Price",
    TradeType.R6SE: "@R6Price",
    TradeType.R60S: "@R60Price",
    TradeType.R5MI: "@R5Price",
    TradeType.R5RE: "@R5RegPrice",
    TradeType.L1SE: "@L1Price",
    TradeType.L6SE: "@L6Price",
    TradeType.L60S: "@L60Price",
    TradeType.L5MI: "@L5Price",
    TradeType.L5RE: "@L5RegPrice",
}

TRADER_TARGET_KEYS: list[str] = [
    "ENERGY_TARGET",
    TradeType.R1SE.value,
    TradeType.R6SE.value,
    TradeType.R60S.value,
    TradeType.R5MI.value,
    TradeType.R5RE.value,
    TradeType.L1SE.value,
    TradeType.L6SE.value,
    TradeType.L60S.value,
    TradeType.L5MI.value,
    TradeType.L5RE.value,
]


class FCASTrapezium(NamedTuple):
    trade_type: TradeType
    direction: TradeTypeDirection
    enablement_min: float
    enablement_max: float
    low_breakpoint: float
    high_breakpoint: float
    max_avail: float


class BidBand(NamedTuple):
    index: int
    price: float
    quantity: float


class Bid(NamedTuple):
    trade_type: TradeType
    direction: TradeTypeDirection
    ramp_up_rate: float | None
    ramp_dn_rate: float | None
    max_avail: float
    enablement_min: float | None
    enablement_max: float | None
    low_breakpoint: float | None
    high_breakpoint: float | None
    bid_bands: list[BidBand]
    scaled_fcas_trapezium: FCASTrapezium | None


class NEMDETraderSolution(NamedTuple):
    intervention: str
    energy_target: float
    r1_target: float
    r6_target: float
    r60_target: float
    r5_target: float
    r5_reg_target: float
    l1_target: float
    l6_target: float
    l60_target: float
    l5_target: float
    l5_reg_target: float
    ramp_up_rate: float | None
    ramp_dn_rate: float | None
    r1_flags: float | None
    r6_flags: float | None
    r60_flags: float | None
    r5_flags: float | None
    r5_reg_flags: float | None
    l1_flags: float | None
    l6_flags: float | None
    l60_flags: float | None
    l5_flags: float | None
    l5_reg_flags: float | None


class Trader(NamedTuple):
    trader_id: str
    trader_type: TraderType
    region_id: RegionId
    semi_dispatch: str
    agc_status: str
    hmw: float | None
    initial_energy_storage: float | None
    initial_mw: float | None
    lmw: float | None
    uigf: float | None
    scada_ramp_dn_rate: float | None
    scada_ramp_up_rate: float | None
    what_if_initial_energy_storage: float | None
    what_if_initial_mw: float | None
    import_efficiency_factor: float | None
    export_efficiency_factor: float | None
    min_energy_limit: float | None
    max_energy_limit: float | None
    max_storage_capacity: float | None
    bids: list[Bid]
    fast_start: float | None
    min_loading_mw: float | None
    current_mode: int | None
    current_mode_time: float | None
    t1: float | None
    t2: float | None
    t3: float | None
    t4: float | None
    # Used for backtesting and development (e.g. pinning solutions)
    nemde_solution: list[NEMDETraderSolution] | None
    what_if_current_mode: int | None = None
    what_if_current_mode_time: float | None = None


class Region(NamedTuple):
    region_id: str
    ade: float
    initial_demand: float
    df: float


class InterconnectorBid(NamedTuple):
    region_id: str
    max_avail: float
    ramp_up_rate: float
    ramp_dn_rate: float
    bid_bands: list[BidBand]


class LossModelSegment(NamedTuple):
    index: int
    limit: float
    factor: float


class NEMDEInterconnectorSolution(NamedTuple):
    intervention: str
    flow: float
    losses: float
    deficit: float
    price: float
    ideal_losses: float


class Interconnector(NamedTuple):
    interconnector_id: str
    from_region: str
    to_region: str
    initial_mw: float
    what_if_initial_mw: float | None
    lower_limit: float
    upper_limit: float
    mnsp_status: str
    loss_share: float
    loss_lower_limit: float
    loss_model_segments: list[LossModelSegment]
    bids: list[InterconnectorBid]
    # Only applicable for MNSP interconnectors
    to_region_lf: float | None
    to_region_lf_import: float | None
    to_region_lf_export: float | None
    from_region_lf: float | None
    from_region_lf_import: float | None
    from_region_lf_export: float | None
    # NEMDE solution used for backtesting and development (e.g. pinning solutions)
    nemde_solution: list[NEMDEInterconnectorSolution] | None


class TraderFactor(NamedTuple):
    trader_id: str
    trade_type: str
    factor: float


class InterconnectorFactor(NamedTuple):
    interconnector_id: str
    factor: float


class RegionFactor(NamedTuple):
    region_id: str
    trade_type: str
    factor: float


class LHSFactorCollection(NamedTuple):
    trader_factors: list[TraderFactor]
    interconnector_factors: list[InterconnectorFactor]
    region_factors: list[RegionFactor]


class NEMDEConstraintSolution(NamedTuple):
    marginal_value: float
    deficit: float
    rhs_solution: float


class RHSTerm(NamedTuple):
    term_id: int
    spd_id: str
    spd_type: str
    multiplier: float
    default: float
    operation: str | None = None
    group_term: int | None = None


class GenericConstraint(NamedTuple):
    constraint_id: str
    intervention: str
    constraint_type: str
    violation_price: float
    lhs_factor_collection: LHSFactorCollection
    rhs: float
    nemde_solution: NEMDEConstraintSolution | None
    rhs_terms: tuple[RHSTerm, ...] = ()
    category: str = "1"
    force_scada: bool = False


class CaseParameters(NamedTuple):
    case_id: str
    case_type: str
    intervention: str
    voll: float
    mpf: float
    energy_deficit_price: float
    energy_surplus_price: float
    ramp_rate_price: float
    interconnector_price: float
    capacity_price: float
    min_energy_limit_price: float
    max_energy_limit_price: float
    offer_price: float
    tie_break_price: float
    generic_constraint_price: float
    npl_threshold: float
    mnsp_losses_price: float
    mnsp_offer_price: float
    mnsp_ramp_rate_price: float
    mnsp_capacity_price: float
    fast_start_price: float
    satisfactory_network_price: float
    fast_start_threshold: float
    switch_run_initial_status: int
    uigf_surplus_price: float
    uigf_atime: str
    use_sos2_loss_model: bool
    energy_limit_price: float
    as_profile_price: float
    as_max_avail_price: float
    as_enablement_min_price: float
    as_enablement_max_price: float


class Line(NamedTuple):
    slope: float
    y_intercept: float | None
    x_intercept: float | None


@dataclass
class CaseData:
    """Typed contract between casefile parsing and Pyomo model construction.

    Field names match the corresponding Pyomo Set (`S_*`) and Param (`P_*`)
    components 1-to-1 so model construction has zero string-key indirection.
    """

    # Core index sets
    S_REGIONS: list[str]
    S_TRADERS: list[str]
    S_TRADERS_SEMI_DISPATCH: list[str]
    S_TRADER_OFFERS: list[tuple[str, str, str | None]]
    S_TRADER_TOTAL_OFFERS: list[tuple[str, str]]
    S_TRADER_ENERGY_OFFERS: list[tuple[str, str, str | None]]
    S_TRADER_FCAS_OFFERS: list[tuple[str, str, str | None]]
    S_TRADER_FAST_START: list[str]

    # FCAS constraint index sets
    S_TRADER_FCAS_JOINT_RAMPING_RAISE_GENERATOR_INDEX: list[str]
    S_TRADER_FCAS_JOINT_RAMPING_RAISE_LOAD_INDEX: list[str]
    S_TRADER_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL_INDEX: list[str]
    S_TRADER_FCAS_JOINT_RAMPING_LOWER_GENERATOR_INDEX: list[str]
    S_TRADER_FCAS_JOINT_RAMPING_LOWER_LOAD_INDEX: list[str]
    S_TRADER_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL_INDEX: list[str]
    S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_GENERATOR_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_LOAD_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_GENERATOR_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_LOAD_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_GEN_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_LOAD_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_UP_INDEX: list[str]
    S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_DOWN_INDEX: list[str]
    S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_REGULATION_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_CONTINGENCY_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_REGULATION_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_CONTINGENCY_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_GEN_REGULATION_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_CONTINGENCY_INDEX: list[tuple[str, str]]
    S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_LOAD_REGULATION_INDEX: list[tuple[str, str]]

    # Tie-breaking, generic constraint, interconnector, and MNSP sets
    S_TRADER_PRICE_TIED_GENERATORS: list[tuple[str, str, str | None, int]]
    S_TRADER_PRICE_TIED_LOADS: list[tuple[str, str, str | None, int]]
    S_GENERIC_CONSTRAINTS: list[str]
    S_GC_TRADER_VARS: list[tuple[str, str]]
    S_GC_INTERCONNECTOR_VARS: list[str]
    S_GC_REGION_VARS: list[tuple[str, str]]
    S_INTERCONNECTORS: list[str]
    S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS: list[tuple[str, int]]
    S_MNSPS: list[str]
    S_MNSP_OFFERS: list[tuple[str, str]]

    # Case metadata
    P_CASE_ID: str
    P_INTERVENTION_STATUS: str

    # Trader parameters
    P_TRADER_PRICE_BAND: dict[tuple[str, str, str | None, int], float]
    P_TRADER_QUANTITY_BAND: dict[tuple[str, str, str | None, int], float]
    P_TRADER_OFFER_COST_FACTOR: dict[tuple[str, str, str | None], int]
    P_TRADER_MAX_AVAIL: dict[tuple[str, str, str | None], float]
    P_TRADER_UIGF: dict[str, float]
    P_TRADER_SEMI_DISPATCH_STATUS: dict[str, str]
    P_TRADER_REGION: dict[str, str]
    P_TRADER_TYPE: dict[str, str]
    P_TRADER_SCADA_RAMP_UP_RATE: dict[str, float | None]
    P_TRADER_SCADA_RAMP_DN_RATE: dict[str, float | None]
    P_TRADER_MIN_LOADING_MW: dict[str, float | None]
    P_TRADER_CURRENT_MODE: dict[str, int | None]
    P_TRADER_CURRENT_MODE_TIME: dict[str, float | None]
    P_TRADER_T1: dict[str, float | None]
    P_TRADER_T2: dict[str, float | None]
    P_TRADER_T3: dict[str, float | None]
    P_TRADER_T4: dict[str, float | None]
    P_TRADER_ENABLEMENT_MIN: dict[tuple[str, str, str | None], float]
    P_TRADER_EFFECTIVE_ENABLEMENT_MIN: dict[tuple[str, str, str | None], float]
    P_TRADER_EFFECTIVE_LOW_BREAKPOINT: dict[tuple[str, str, str | None], float]
    P_TRADER_EFFECTIVE_HIGH_BREAKPOINT: dict[tuple[str, str, str | None], float]
    P_TRADER_ENABLEMENT_MAX: dict[tuple[str, str, str | None], float]
    P_TRADER_EFFECTIVE_ENABLEMENT_MAX: dict[tuple[str, str, str | None], float]
    P_TRADER_EFFECTIVE_INITIAL_MW: dict[str, float | None]
    P_TRADER_SCADA_INITIAL_MW: dict[str, float | None]
    P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL: dict[tuple[str, str, str | None], float]
    P_TRADER_FCAS_AVAILABILITY_STATUS: dict[tuple[str, str, str | None], bool]
    P_TRADER_FCAS_BDU_GEN_REGULATION_LOWER_ENERGY_BOUND: dict[tuple[str, str], float]
    P_TRADER_EFFECTIVE_RAMP_UP_RATE: dict[str, float]
    P_TRADER_EFFECTIVE_RAMP_DN_RATE: dict[str, float]

    # Interconnector and MNSP parameters
    P_INTERCONNECTOR_TO_REGION: dict[str, str]
    P_INTERCONNECTOR_FROM_REGION: dict[str, str]
    P_INTERCONNECTOR_LOWER_LIMIT: dict[str, float]
    P_INTERCONNECTOR_UPPER_LIMIT: dict[str, float]
    P_INTERCONNECTOR_MNSP_STATUS: dict[str, str]
    P_INTERCONNECTOR_LOSS_SHARE: dict[str, float]
    P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW: dict[str, float]
    P_INTERCONNECTOR_SCADA_INITIAL_MW: dict[str, float]
    P_INTERCONNECTOR_INITIAL_LOSS_ESTIMATE: dict[str, float]
    P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_Y: dict[tuple[str, int], float]
    P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X: dict[tuple[str, int], float]
    P_MNSP_PRICE_BAND: dict[tuple[str, str, int], float]
    P_MNSP_QUANTITY_BAND: dict[tuple[str, str, int], float]
    P_MNSP_MAX_AVAILABLE: dict[tuple[str, str], float]
    P_MNSP_TO_REGION_LF: dict[str, float]
    P_MNSP_TO_REGION_LF_EXPORT: dict[str, float]
    P_MNSP_TO_REGION_LF_IMPORT: dict[str, float]
    P_MNSP_FROM_REGION_LF: dict[str, float]
    P_MNSP_FROM_REGION_LF_EXPORT: dict[str, float]
    P_MNSP_FROM_REGION_LF_IMPORT: dict[str, float]
    P_MNSP_RAMP_UP_RATE: dict[tuple[str, str], float]
    P_MNSP_RAMP_DOWN_RATE: dict[tuple[str, str], float]
    P_MNSP_REGION_LOSS_INDICATOR: dict[tuple[str, str], int]

    # Region parameters
    P_REGION_INITIAL_DEMAND: dict[str, float]
    P_REGION_ADE: dict[str, float]
    P_REGION_DF: dict[str, float]

    # Generic constraint parameters and LHS factor tables
    P_GC_RHS: dict[str, float]
    P_GC_TYPE: dict[str, str]
    P_GC_CATEGORY: dict[str, str]
    P_CVF_GC: dict[str, float]
    generic_constraint_lhs_terms: dict[str, dict[str, dict[Any, float]]]

    # Constraint violation penalty factors and global thresholds
    P_CVF_VOLL: float
    P_CVF_MPF: float
    P_CVF_ENERGY_DEFICIT_PRICE: float
    P_CVF_ENERGY_SURPLUS_PRICE: float
    P_CVF_UIGF_SURPLUS_PRICE: float
    P_CVF_RAMP_RATE_PRICE: float
    P_CVF_CAPACITY_PRICE: float
    P_CVF_OFFER_PRICE: float
    P_CVF_MNSP_OFFER_PRICE: float
    P_CVF_MNSP_RAMP_RATE_PRICE: float
    P_CVF_MNSP_CAPACITY_PRICE: float
    P_CVF_AS_MAX_AVAIL_PRICE: float
    P_CVF_AS_ENABLEMENT_MIN_PRICE: float
    P_CVF_AS_ENABLEMENT_MAX_PRICE: float
    P_CVF_INTERCONNECTOR_PRICE: float
    P_CVF_FAST_START_PRICE: float
    P_TIE_BREAK_PRICE: float
    P_FAST_START_THRESHOLD: float

    # Optional NEMDE solution targets (populated only when NemSpdOutputs is present)
    P_TRADER_TARGET: dict[tuple[str, str], float]

    # Basslink Switch Run initial status (Case/@SwitchRunInitialStatus) and
    # alternative generic constraint RHS table evaluated with SpdType="W"
    # overridden to 0.0 when initial status is 1 and at least one RHS changes.
    P_SWITCH_RUN_INITIAL_STATUS: int = 0
    P_GC_RHS_SWITCH_OFF: dict[str, float] | None = None
