"""Core Pyomo model components: sets, parameters, variables, expressions, constraints, objective."""

import logging
import time

import pyomo.environ as pyo

from nemde.fast_start import (
    get_mode_one_ramping_capability,
    get_mode_two_initial_mw,
    get_mode_two_ramping_capability,
)
from nemde.model.fast_start import define_fast_start_unit_inflexibility_constraints
from nemde.model.fcas import define_fcas_constraints
from nemde.model.losses import (
    define_loss_model_constraints,
    define_mnsp_constraints,
    define_mnsp_expressions,
)
from nemde.model.penalties import define_cv_penalty_expressions, define_cv_variables
from nemde.model_options import SolveOptions
from nemde.types import ENERGY_TRADE_TYPES, FCAS_TRADE_TYPES, TRADER_TARGET_KEYS, CaseData

logger = logging.getLogger(__name__)


def define_sets(m, data: CaseData):
    """Define sets"""

    # NEM regions
    m.S_REGIONS = pyo.Set(initialize=data.S_REGIONS)

    # Market participants (generators and loads)
    m.S_TRADERS = pyo.Set(initialize=data.S_TRADERS)

    # Semi-dispatchable traders
    m.S_TRADERS_SEMI_DISPATCH = pyo.Set(initialize=data.S_TRADERS_SEMI_DISPATCH)

    # Individual trader offer types - includes direction (DUID, offer_type, direction)
    m.S_TRADER_OFFERS = pyo.Set(initialize=data.S_TRADER_OFFERS)

    # Aggregate offer for each DUID and trade type (DUID, offer_type)
    m.S_TRADER_TOTAL_OFFERS = pyo.Set(initialize=data.S_TRADER_TOTAL_OFFERS)

    # Trader FCAS offers
    m.S_TRADER_FCAS_OFFERS = pyo.Set(initialize=data.S_TRADER_FCAS_OFFERS)

    # Trader energy offers
    m.S_TRADER_ENERGY_OFFERS = pyo.Set(initialize=data.S_TRADER_ENERGY_OFFERS)

    # FCAS joint ramping (raise)
    m.S_TRADER_FCAS_JOINT_RAMPING_RAISE_GENERATOR_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_RAMPING_RAISE_GENERATOR_INDEX
    )

    m.S_TRADER_FCAS_JOINT_RAMPING_RAISE_LOAD_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_RAMPING_RAISE_LOAD_INDEX
    )

    m.S_TRADER_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL_INDEX
    )

    # FCAS joint ramping (lower)
    m.S_TRADER_FCAS_JOINT_RAMPING_LOWER_GENERATOR_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_RAMPING_LOWER_GENERATOR_INDEX
    )

    m.S_TRADER_FCAS_JOINT_RAMPING_LOWER_LOAD_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_RAMPING_LOWER_LOAD_INDEX
    )

    m.S_TRADER_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL_INDEX
    )

    # FCAS joint capacity constraints (upper slope)
    m.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE_INDEX
    )

    # FCAS joint capacity constraints (lower slope)
    m.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE_INDEX
    )

    m.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE_INDEX
    )

    # Energy and regulating FCAS capacity constraints (upper slope)
    m.S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_GENERATOR_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_GENERATOR_INDEX
    )

    m.S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_LOAD_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_LOAD_INDEX
    )

    # Energy and regulating FCAS capacity constraints (lower slope)
    m.S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_GENERATOR_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_GENERATOR_INDEX
    )

    m.S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_LOAD_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_LOAD_INDEX
    )

    # BDU energy and regulating FCAS capacity constraints
    m.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_GEN_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_GEN_INDEX
    )

    m.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_LOAD_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_LOAD_INDEX
    )

    # BDU regulating FCAS SCADA ramping constraints
    m.S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_UP_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_UP_INDEX
    )

    m.S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_DOWN_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_DOWN_INDEX
    )

    # Enablement min and max FCAS sets
    m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_REGULATION_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_REGULATION_INDEX
    )

    m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_CONTINGENCY_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_CONTINGENCY_INDEX
    )

    m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_REGULATION_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_REGULATION_INDEX
    )

    m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_CONTINGENCY_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_CONTINGENCY_INDEX
    )

    m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_GEN_REGULATION_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_GEN_REGULATION_INDEX
    )

    m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_CONTINGENCY_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_CONTINGENCY_INDEX
    )

    m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_LOAD_REGULATION_INDEX = pyo.Set(
        initialize=data.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_LOAD_REGULATION_INDEX
    )

    # Trader fast start units TODO: check if '@FastStart'='0' should also be
    # included when constructing set
    m.S_TRADER_FAST_START = pyo.Set(initialize=data.S_TRADER_FAST_START)

    # Price tied bands
    m.S_TRADER_PRICE_TIED_GENERATORS = pyo.Set(initialize=data.S_TRADER_PRICE_TIED_GENERATORS)
    m.S_TRADER_PRICE_TIED_LOADS = pyo.Set(initialize=data.S_TRADER_PRICE_TIED_LOADS)

    # Generic constraints
    m.S_GENERIC_CONSTRAINTS = pyo.Set(initialize=data.S_GENERIC_CONSTRAINTS)

    # Generic constraints trader pyo.Variables
    m.S_GC_TRADER_VARS = pyo.Set(initialize=data.S_GC_TRADER_VARS)

    # Generic constraint interconnector pyo.Variables
    m.S_GC_INTERCONNECTOR_VARS = pyo.Set(initialize=data.S_GC_INTERCONNECTOR_VARS)

    # Generic constraint region pyo.Variables
    m.S_GC_REGION_VARS = pyo.Set(initialize=data.S_GC_REGION_VARS)

    # Price / quantity band index
    m.S_BANDS = pyo.RangeSet(1, 10, 1)

    # Market Network Service Providers (interconnectors that bid into the market)
    m.S_MNSPS = pyo.Set(initialize=data.S_MNSPS)

    # MNSP offer types
    m.S_MNSP_OFFERS = pyo.Set(initialize=data.S_MNSP_OFFERS)

    # All interconnectors (interconnector_id)
    m.S_INTERCONNECTORS = pyo.Set(initialize=data.S_INTERCONNECTORS)

    # Interconnector loss model breakpoints
    m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS = pyo.Set(
        initialize=data.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS
    )

    return m


def define_parameters(m, data):
    """Define model parameters"""

    # Intervention status
    m.P_INTERVENTION_STATUS = pyo.Param(initialize=data.P_INTERVENTION_STATUS, within=pyo.Any)

    # Case ID
    m.P_CASE_ID = pyo.Param(initialize=data.P_CASE_ID, within=pyo.Any)

    # Price bands for traders (generators / loads)
    m.P_TRADER_PRICE_BAND = pyo.Param(
        m.S_TRADER_OFFERS, m.S_BANDS, initialize=data.P_TRADER_PRICE_BAND
    )

    # Quantity bands for traders (generators / loads)
    m.P_TRADER_QUANTITY_BAND = pyo.Param(
        m.S_TRADER_OFFERS, m.S_BANDS, initialize=data.P_TRADER_QUANTITY_BAND
    )

    # Max available output for given trader
    m.P_TRADER_MAX_AVAILABLE = pyo.Param(m.S_TRADER_OFFERS, initialize=data.P_TRADER_MAX_AVAIL)

    # Initial MW output for generators / loads
    m.P_TRADER_EFFECTIVE_INITIAL_MW = pyo.Param(
        m.S_TRADERS, initialize=data.P_TRADER_EFFECTIVE_INITIAL_MW
    )
    m.P_TRADER_SCADA_INITIAL_MW = pyo.Param(
        m.S_TRADERS, initialize=data.P_TRADER_SCADA_INITIAL_MW
    )

    # UIGF for semi-dispatchable plant
    m.P_TRADER_UIGF = pyo.Param(m.S_TRADERS_SEMI_DISPATCH, initialize=data.P_TRADER_UIGF)

    # Trader semi-dispatch status
    m.P_TRADER_SEMI_DISPATCH_STATUS = pyo.Param(
        m.S_TRADERS, initialize=data.P_TRADER_SEMI_DISPATCH_STATUS, within=pyo.Any
    )

    # Trader region
    m.P_TRADER_REGION = pyo.Param(m.S_TRADERS, initialize=data.P_TRADER_REGION, within=pyo.Any)

    # Trader FCAS max available
    m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL
    )

    # Trader FCAS enablement min
    m.P_TRADER_FCAS_ENABLEMENT_MIN = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_ENABLEMENT_MIN
    )

    m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_EFFECTIVE_ENABLEMENT_MIN
    )

    # Trader FCAS effective breakpoints
    m.P_TRADER_FCAS_EFFECTIVE_LOW_BREAKPOINT = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_EFFECTIVE_LOW_BREAKPOINT
    )

    m.P_TRADER_FCAS_EFFECTIVE_HIGH_BREAKPOINT = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_EFFECTIVE_HIGH_BREAKPOINT
    )

    # Trader FCAS enablement max
    m.P_TRADER_FCAS_ENABLEMENT_MAX = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_ENABLEMENT_MAX
    )

    m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_EFFECTIVE_ENABLEMENT_MAX
    )

    # Trader FCAS availability
    m.P_TRADER_FCAS_AVAILABILITY_STATUS = pyo.Param(
        m.S_TRADER_FCAS_OFFERS, initialize=data.P_TRADER_FCAS_AVAILABILITY_STATUS
    )

    # Lower energy bound for BDU GEN regulation enablement min constraint
    # Combined BDU (GEN + LOAD both available): EnablementMin_LOAD; GEN-only: EnablementMin_GEN
    m.P_TRADER_FCAS_BDU_GEN_REGULATION_LOWER_ENERGY_BOUND = pyo.Param(
        m.S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_GEN_REGULATION_INDEX,
        initialize=data.P_TRADER_FCAS_BDU_GEN_REGULATION_LOWER_ENERGY_BOUND,
    )

    # Trader type
    m.P_TRADER_TYPE = pyo.Param(m.S_TRADERS, initialize=data.P_TRADER_TYPE, within=pyo.Any)

    # Trader fast start parameters
    m.P_TRADER_MIN_LOADING_MW = pyo.Param(
        m.S_TRADER_FAST_START, initialize=data.P_TRADER_MIN_LOADING_MW
    )

    m.P_TRADER_CURRENT_MODE = pyo.Param(
        m.S_TRADER_FAST_START,
        initialize=data.P_TRADER_CURRENT_MODE,
        within=pyo.Integers,
        mutable=True,
    )

    m.P_TRADER_CURRENT_MODE_TIME = pyo.Param(
        m.S_TRADER_FAST_START,
        initialize=data.P_TRADER_CURRENT_MODE_TIME,
        mutable=True,
    )

    m.P_TRADER_T1 = pyo.Param(m.S_TRADER_FAST_START, initialize=data.P_TRADER_T1)
    m.P_TRADER_T2 = pyo.Param(m.S_TRADER_FAST_START, initialize=data.P_TRADER_T2)
    m.P_TRADER_T3 = pyo.Param(m.S_TRADER_FAST_START, initialize=data.P_TRADER_T3)
    m.P_TRADER_T4 = pyo.Param(m.S_TRADER_FAST_START, initialize=data.P_TRADER_T4)

    # Trader SCADA ramp up and down rates
    m.P_TRADER_SCADA_RAMP_UP_RATE = pyo.Param(
        m.S_TRADERS, initialize=data.P_TRADER_SCADA_RAMP_UP_RATE
    )

    m.P_TRADER_SCADA_RAMP_DOWN_RATE = pyo.Param(
        m.S_TRADERS, initialize=data.P_TRADER_SCADA_RAMP_DN_RATE
    )

    # Effective ramp rate - min of energy offer ramp rate and SCADA ramp rate
    m.P_TRADER_EFFECTIVE_RAMP_UP_RATE = pyo.Param(
        m.S_TRADERS, initialize=data.P_TRADER_EFFECTIVE_RAMP_UP_RATE
    )

    m.P_TRADER_OFFER_COST_FACTOR = pyo.Param(
        m.S_TRADER_OFFERS, initialize=data.P_TRADER_OFFER_COST_FACTOR
    )

    m.P_TRADER_EFFECTIVE_RAMP_DN_RATE = pyo.Param(
        m.S_TRADERS, initialize=data.P_TRADER_EFFECTIVE_RAMP_DN_RATE
    )

    # Actual energy/FCAS targets from NemSpdOutputs - used only when pinning targets
    if data.P_TRADER_TARGET:
        m.P_TRADER_TARGET = pyo.Param(
            m.S_TRADERS.cross(TRADER_TARGET_KEYS),
            initialize=data.P_TRADER_TARGET,
        )

    # Interconnector initial MW (WhatIfMW used if pricing run for intervention period)
    m.P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW = pyo.Param(
        m.S_INTERCONNECTORS, initialize=data.P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW
    )
    m.P_INTERCONNECTOR_SCADA_INITIAL_MW = pyo.Param(
        m.S_INTERCONNECTORS, initialize=data.P_INTERCONNECTOR_SCADA_INITIAL_MW
    )

    # Interconnector 'to' and 'from' regions
    m.P_INTERCONNECTOR_TO_REGION = pyo.Param(
        m.S_INTERCONNECTORS,
        initialize=data.P_INTERCONNECTOR_TO_REGION,
        within=pyo.Any,
    )

    m.P_INTERCONNECTOR_FROM_REGION = pyo.Param(
        m.S_INTERCONNECTORS,
        initialize=data.P_INTERCONNECTOR_FROM_REGION,
        within=pyo.Any,
    )

    # Interconnector lower and upper limits.
    # NOTE: these are absolute values -- the lower limit is positive.
    m.P_INTERCONNECTOR_LOWER_LIMIT = pyo.Param(
        m.S_INTERCONNECTORS, initialize=data.P_INTERCONNECTOR_LOWER_LIMIT
    )

    m.P_INTERCONNECTOR_UPPER_LIMIT = pyo.Param(
        m.S_INTERCONNECTORS, initialize=data.P_INTERCONNECTOR_UPPER_LIMIT
    )

    # Interconnector MNSP status
    m.P_INTERCONNECTOR_MNSP_STATUS = pyo.Param(
        m.S_INTERCONNECTORS,
        initialize=data.P_INTERCONNECTOR_MNSP_STATUS,
        within=pyo.Any,
    )

    # Interconnector loss share
    m.P_INTERCONNECTOR_LOSS_SHARE = pyo.Param(
        m.S_INTERCONNECTORS, initialize=data.P_INTERCONNECTOR_LOSS_SHARE
    )

    # Interconnector initial loss estimate
    m.P_INTERCONNECTOR_INITIAL_LOSS_ESTIMATE = pyo.Param(
        m.S_INTERCONNECTORS,
        initialize=data.P_INTERCONNECTOR_INITIAL_LOSS_ESTIMATE,
    )

    # Interconnector loss model segment limit
    m.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X = pyo.Param(
        m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS,
        initialize=data.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X,
    )

    # Interconnector loss model segment factor
    m.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_Y = pyo.Param(
        m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS,
        initialize=data.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_Y,
    )

    # Price bands for MNSPs
    m.P_MNSP_PRICE_BAND = pyo.Param(
        m.S_MNSP_OFFERS, m.S_BANDS, initialize=data.P_MNSP_PRICE_BAND
    )

    # Quantity bands for MNSPs
    m.P_MNSP_QUANTITY_BAND = pyo.Param(
        m.S_MNSP_OFFERS, m.S_BANDS, initialize=data.P_MNSP_QUANTITY_BAND
    )

    # Max available output for given MNSP
    m.P_MNSP_MAX_AVAILABLE = pyo.Param(m.S_MNSP_OFFERS, initialize=data.P_MNSP_MAX_AVAILABLE)

    # MNSP ramp rates (in offers)
    m.P_MNSP_RAMP_UP_RATE = pyo.Param(m.S_MNSP_OFFERS, initialize=data.P_MNSP_RAMP_UP_RATE)

    m.P_MNSP_RAMP_DOWN_RATE = pyo.Param(m.S_MNSP_OFFERS, initialize=data.P_MNSP_RAMP_DOWN_RATE)

    # MNSP 'to' and 'from' region loss factor
    m.P_MNSP_TO_REGION_LF_EXPORT = pyo.Param(
        m.S_MNSPS, initialize=data.P_MNSP_TO_REGION_LF_EXPORT
    )

    m.P_MNSP_TO_REGION_LF_IMPORT = pyo.Param(
        m.S_MNSPS, initialize=data.P_MNSP_TO_REGION_LF_IMPORT
    )

    m.P_MNSP_FROM_REGION_LF_EXPORT = pyo.Param(
        m.S_MNSPS, initialize=data.P_MNSP_FROM_REGION_LF_EXPORT
    )

    m.P_MNSP_FROM_REGION_LF_IMPORT = pyo.Param(
        m.S_MNSPS, initialize=data.P_MNSP_FROM_REGION_LF_IMPORT
    )

    # MNSP loss indicator
    m.P_MNSP_REGION_LOSS_INDICATOR = pyo.Param(
        m.S_MNSPS, m.S_REGIONS, initialize=data.P_MNSP_REGION_LOSS_INDICATOR
    )

    # Initial region demand
    m.P_REGION_INITIAL_DEMAND = pyo.Param(m.S_REGIONS, initialize=data.P_REGION_INITIAL_DEMAND)

    # Region aggregate dispatch error (ADE)
    m.P_REGION_ADE = pyo.Param(m.S_REGIONS, initialize=data.P_REGION_ADE)

    # Region demand forecast increment (DF)
    m.P_REGION_DF = pyo.Param(m.S_REGIONS, initialize=data.P_REGION_DF)

    # Generic constraint RHS
    m.P_GC_RHS = pyo.Param(m.S_GENERIC_CONSTRAINTS, initialize=data.P_GC_RHS)

    # Generic constraint type
    m.P_GC_TYPE = pyo.Param(m.S_GENERIC_CONSTRAINTS, initialize=data.P_GC_TYPE, within=pyo.Any)

    # Generic constraint violation factors
    m.P_CVF_GC = pyo.Param(m.S_GENERIC_CONSTRAINTS, initialize=data.P_CVF_GC)

    # Value of lost load
    m.P_CVF_VOLL = pyo.Param(initialize=data.P_CVF_VOLL)

    # Energy deficit price
    m.P_CVF_ENERGY_DEFICIT_PRICE = pyo.Param(initialize=data.P_CVF_ENERGY_DEFICIT_PRICE)
    m.P_CVF_ENERGY_SURPLUS_PRICE = pyo.Param(initialize=data.P_CVF_ENERGY_SURPLUS_PRICE)
    m.P_CVF_UIGF_SURPLUS_PRICE = pyo.Param(initialize=data.P_CVF_UIGF_SURPLUS_PRICE)
    m.P_CVF_RAMP_RATE_PRICE = pyo.Param(initialize=data.P_CVF_RAMP_RATE_PRICE)

    # Capacity price (assume for constraint ensuring max available capacity not
    # exceeded)
    m.P_CVF_CAPACITY_PRICE = pyo.Param(initialize=data.P_CVF_CAPACITY_PRICE)

    # Offer price (assume for constraint ensuring band offer amounts are not
    # exceeded)
    m.P_CVF_OFFER_PRICE = pyo.Param(initialize=data.P_CVF_OFFER_PRICE)

    # MNSP offer price (assumed for constraint ensuring MNSP band offers are
    # not exceeded)
    m.P_CVF_MNSP_OFFER_PRICE = pyo.Param(initialize=data.P_CVF_MNSP_OFFER_PRICE)

    # MNSP ramp rate price
    m.P_CVF_MNSP_RAMP_RATE_PRICE = pyo.Param(initialize=data.P_CVF_MNSP_RAMP_RATE_PRICE)

    # MNSP capacity price (assume for constraint ensuring max available
    # capacity not exceeded)
    m.P_CVF_MNSP_CAPACITY_PRICE = pyo.Param(initialize=data.P_CVF_MNSP_CAPACITY_PRICE)

    # Ancillary services violation prices
    m.P_CVF_AS_MAX_AVAIL_PRICE = pyo.Param(initialize=data.P_CVF_AS_MAX_AVAIL_PRICE)
    m.P_CVF_AS_ENABLEMENT_MIN_PRICE = pyo.Param(initialize=data.P_CVF_AS_ENABLEMENT_MIN_PRICE)
    m.P_CVF_AS_ENABLEMENT_MAX_PRICE = pyo.Param(initialize=data.P_CVF_AS_ENABLEMENT_MAX_PRICE)

    # Interconnector power flow violation price
    m.P_CVF_INTERCONNECTOR_PRICE = pyo.Param(initialize=data.P_CVF_INTERCONNECTOR_PRICE)

    # Trader fast start inflexibility constraint violation price
    m.P_CVF_FAST_START_PRICE = pyo.Param(initialize=data.P_CVF_FAST_START_PRICE)

    # Tie-break price
    m.P_TIE_BREAK_PRICE = pyo.Param(initialize=data.P_TIE_BREAK_PRICE)

    # Power output threshold used in two-pass fast start algorithm
    m.P_FAST_START_THRESHOLD = pyo.Param(initialize=data.P_FAST_START_THRESHOLD)

    return m


def define_variables(m, options: SolveOptions | None = None):
    """Define model pyo.Variables"""
    options = options or SolveOptions()

    # Offers for each quantity band
    m.V_TRADER_OFFER = pyo.Var(m.S_TRADER_OFFERS, m.S_BANDS, within=pyo.NonNegativeReals)
    m.V_MNSP_OFFER = pyo.Var(m.S_MNSP_OFFERS, m.S_BANDS, within=pyo.NonNegativeReals)

    # Total offer amount for each band trade type and direction
    m.E_TRADER_TOTAL_OFFER = pyo.Expression(
        m.S_TRADER_OFFERS,
        rule=lambda m, i, j, k: sum(m.V_TRADER_OFFER[i, j, k, b] for b in m.S_BANDS),
    )

    def trader_target_rule(m, i, j):
        """Trader targets"""

        trader_type = m.P_TRADER_TYPE[i]
        if (trader_type == "BIDIRECTIONAL") and (j in ["BDOF"]):
            return m.E_TRADER_TOTAL_OFFER[i, j, "GEN"] - m.E_TRADER_TOTAL_OFFER[i, j, "LOAD"]
        if (trader_type == "BIDIRECTIONAL") and (j in ["L5RE", "R5RE"]):
            return m.E_TRADER_TOTAL_OFFER[i, j, "GEN"] + m.E_TRADER_TOTAL_OFFER[i, j, "LOAD"]
        else:
            return m.E_TRADER_TOTAL_OFFER[i, j, None]

    # Trader target amount for each DUID and offer type
    m.E_TRADER_TARGET = pyo.Expression(m.S_TRADER_TOTAL_OFFERS, rule=trader_target_rule)

    m.V_MNSP_TOTAL_OFFER = pyo.Var(m.S_MNSP_OFFERS, within=pyo.NonNegativeReals)

    # Generic constraint pyo.Variables
    m.V_GC_TRADER = pyo.Var(m.S_GC_TRADER_VARS)
    m.V_GC_INTERCONNECTOR = pyo.Var(m.S_GC_INTERCONNECTOR_VARS)
    m.V_GC_REGION = pyo.Var(m.S_GC_REGION_VARS)

    # MNSP loss model variables
    m.V_MNSP_TO_REGION_EXPORT = pyo.Var(m.S_MNSPS)
    m.V_MNSP_TO_REGION_IMPORT = pyo.Var(m.S_MNSPS)
    m.V_MNSP_FROM_REGION_EXPORT = pyo.Var(m.S_MNSPS)
    m.V_MNSP_FROM_REGION_IMPORT = pyo.Var(m.S_MNSPS)
    m.V_MNSP_FLOW_DIRECTION = pyo.Var(m.S_MNSPS, within=pyo.Binary)

    # Constraint violation variables (registered in nemde.penalties.PENALTY_SPECS)
    define_cv_variables(m)

    # Loss model breakpoints and intervals
    m.V_LOSS = pyo.Var(m.S_INTERCONNECTORS)
    m.V_LOSS_LAMBDA = pyo.Var(
        m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS, within=pyo.NonNegativeReals
    )

    # Trader tie-break slack variables (omitted when tie-breaking is disabled
    # so Pyomo does not construct or serialize thousands of unused columns).
    if options.tie_breaking:
        m.V_TRADER_SLACK_1_GENERATOR = pyo.Var(
            m.S_TRADER_PRICE_TIED_GENERATORS, within=pyo.NonNegativeReals
        )
        m.V_TRADER_SLACK_2_GENERATOR = pyo.Var(
            m.S_TRADER_PRICE_TIED_GENERATORS, within=pyo.NonNegativeReals
        )

        m.V_TRADER_SLACK_1_LOAD = pyo.Var(m.S_TRADER_PRICE_TIED_LOADS, within=pyo.NonNegativeReals)
        m.V_TRADER_SLACK_2_LOAD = pyo.Var(m.S_TRADER_PRICE_TIED_LOADS, within=pyo.NonNegativeReals)

    return m


def define_cost_function_expressions(m):
    """Define expressions relating to trader and MNSP cost functions"""

    def trader_cost_function_rule(m, i, j, k):
        # NEMDE represents a bidirectional unit's LOAD bands as generation-equivalent
        # curtailment variables (BandAvail - V_LOAD >= 0) priced positively at PriceBand,
        # so the objective contribution is sum(p_b * (q_b - V_LOAD_b)) rather than
        # -sum(p_b * V_LOAD_b). The constant shift sum(p_b * q_b) does not change the
        # optimal dispatch, but accounts for the ~$4-5M objective difference on BDU intervals.
        if j == "BDOF" and k == "LOAD":
            return sum(
                m.P_TRADER_PRICE_BAND[i, j, k, b]
                * (m.P_TRADER_QUANTITY_BAND[i, j, k, b] - m.V_TRADER_OFFER[i, j, k, b])
                for b in m.S_BANDS
            )
        return sum(
            m.P_TRADER_OFFER_COST_FACTOR[i, j, k]
            * m.P_TRADER_PRICE_BAND[i, j, k, b]
            * m.V_TRADER_OFFER[i, j, k, b]
            for b in m.S_BANDS
        )

    # Trader cost functions
    m.E_TRADER_COST_FUNCTION = pyo.Expression(
        m.S_TRADER_OFFERS, rule=trader_cost_function_rule
    )

    def mnsp_cost_function_rule(m, i, j):
        """MNSP cost function"""

        return sum(m.P_MNSP_PRICE_BAND[i, j, b] * m.V_MNSP_OFFER[i, j, b] for b in m.S_BANDS)

    # MNSP cost functions
    m.E_MNSP_COST_FUNCTION = pyo.Expression(m.S_MNSP_OFFERS, rule=mnsp_cost_function_rule)

    return m


def define_generic_constraint_expressions(m, data):
    """Define generic constraint expressions"""

    # LHS terms in generic constraints
    terms = data.generic_constraint_lhs_terms

    def generic_constraint_lhs_terms_rule(m, i):
        """Get LHS expression for a given Generic Constraint"""

        # Trader terms
        t_terms = sum(
            m.V_GC_TRADER[index] * factor for index, factor in terms[i]["traders"].items()
        )

        # Interconnector terms
        i_terms = sum(
            m.V_GC_INTERCONNECTOR[index] * factor
            for index, factor in terms[i]["interconnectors"].items()
        )

        # Region terms
        r_terms = sum(
            m.V_GC_REGION[index] * factor for index, factor in terms[i]["regions"].items()
        )

        return t_terms + i_terms + r_terms

    # Generic constraint LHS terms
    m.E_GC_LHS_TERMS = pyo.Expression(
        m.S_GENERIC_CONSTRAINTS, rule=generic_constraint_lhs_terms_rule
    )

    return m


def define_constraint_violation_penalty_expressions(m):
    """Define expressions relating constraint violation penalties."""
    return define_cv_penalty_expressions(m)



def define_aggregate_power_expressions(m):
    """Compute aggregate demand and generation in each NEM region"""

    def region_dispatched_generation_rule(m, r):
        """Available energy offers in given region"""

        return sum(
            m.V_TRADER_OFFER[i, j, k, b]
            for i, j, k in m.S_TRADER_OFFERS
            for b in m.S_BANDS
            if ((j == "ENOF") or ((j == "BDOF") and (k == "GEN"))) and (m.P_TRADER_REGION[i] == r)
        )

    # Total generation dispatched in a given region
    m.E_REGION_DISPATCHED_GENERATION = pyo.Expression(
        m.S_REGIONS, rule=region_dispatched_generation_rule
    )

    def region_dispatched_load_rule(m, r):
        """Available load offers in given region"""

        return sum(
            m.V_TRADER_OFFER[i, j, k, b]
            for i, j, k in m.S_TRADER_OFFERS
            for b in m.S_BANDS
            if ((j in ["LDOF", "DROF"]) or ((j == "BDOF") and (k == "LOAD")))
            and (m.P_TRADER_REGION[i] == r)
        )

    # Total dispatched load in a given region
    m.E_REGION_DISPATCHED_LOAD = pyo.Expression(m.S_REGIONS, rule=region_dispatched_load_rule)

    def region_initial_scheduled_load(m, r):
        """Total initial scheduled load in a given region"""

        # NOTE: BIDIRECTIONAL is deliberately absent -- BDU initial MW is not
        # subtracted from InitialDemand when computing FixedDemand. We iterate
        # over S_TRADERS by trader type rather than S_TRADER_TOTAL_OFFERS because
        # a scheduled load (e.g. KEPBL1) can have non-zero InitialMW in an interval
        # where it only submitted FCAS bids and no LDOF energy bid.

        total = 0
        for i in m.S_TRADERS:
            if (
                m.P_TRADER_TYPE[i] in ["LOAD", "NORMALLY_ON_LOAD"]
                and (r == m.P_TRADER_REGION[i])
                and (m.P_TRADER_SEMI_DISPATCH_STATUS[i] == "0")
            ):
                total += m.P_TRADER_SCADA_INITIAL_MW[i]

        return total

    # Region initial scheduled load
    m.E_REGION_INITIAL_SCHEDULED_LOAD = pyo.Expression(
        m.S_REGIONS, rule=region_initial_scheduled_load
    )

    def region_initial_wdr(m, r):
        """Initial wholesale demand response (curtailment) in region.

        InitialDemand already reflects metered operational load after WDR
        curtailment, while WDR units are dispatched on the supply side (DROF),
        so FixedDemand adds InitialWDR back to restore gross demand.
        """
        total = 0
        for i in m.S_TRADERS:
            if (
                m.P_TRADER_TYPE[i] == "WDR"
                and (r == m.P_TRADER_REGION[i])
                and (m.P_TRADER_SEMI_DISPATCH_STATUS[i] == "0")
            ):
                total += m.P_TRADER_SCADA_INITIAL_MW[i]

        return total

    m.E_REGION_INITIAL_WDR = pyo.Expression(m.S_REGIONS, rule=region_initial_wdr)

    def region_initial_allocated_loss(m, r):
        """Losses allocated to region due to interconnector flow"""

        # Allocated interconnector losses
        region_interconnector_loss = 0

        for i in m.S_INTERCONNECTORS:
            from_region = m.P_INTERCONNECTOR_FROM_REGION[i]
            to_region = m.P_INTERCONNECTOR_TO_REGION[i]
            mnsp_status = m.P_INTERCONNECTOR_MNSP_STATUS[i]

            if r not in [from_region, to_region]:
                continue

            # Initial loss estimate over interconnector
            loss = m.P_INTERCONNECTOR_INITIAL_LOSS_ESTIMATE[i]
            loss_share = m.P_INTERCONNECTOR_LOSS_SHARE[i]
            initial_mw = m.P_INTERCONNECTOR_SCADA_INITIAL_MW[i]

            # Loss applied to sending end
            if (r == from_region) and (mnsp_status == "1") and (initial_mw >= 0):
                region_interconnector_loss += loss

            # Loss applied to sending end - negative flow means no loss allocated to FromRegion
            elif (r == from_region) and (mnsp_status == "1") and (initial_mw < 0):
                pass

            # Non-MNSP interconnector has loss allocated according to LossShare
            elif (r == from_region) and (mnsp_status == "0"):
                region_interconnector_loss += loss * loss_share

            # Flow is positive so loss applied to FromRegion
            elif (r == to_region) and (mnsp_status == "1") and (initial_mw >= 0):
                pass

            # Flow is negative so loss applied to ToRegion
            elif (r == to_region) and (mnsp_status == "1") and (initial_mw < 0):
                region_interconnector_loss += loss

            # Non-MNSP interconnector has loss allocated according to LossShare
            elif (r == to_region) and (mnsp_status == "0"):
                region_interconnector_loss += loss * (1 - loss_share)

            else:
                raise Exception("Unhandled case:", r, from_region, to_region)

        return region_interconnector_loss

    # Region initial allocated losses
    m.E_REGION_INITIAL_ALLOCATED_LOSS = pyo.Expression(
        m.S_REGIONS, rule=region_initial_allocated_loss
    )

    def region_allocated_loss_rule(m, r):
        """Interconnector loss allocated to given region"""

        # Allocated interconnector losses
        region_interconnector_loss = 0
        for i in m.S_INTERCONNECTORS:
            from_region = m.P_INTERCONNECTOR_FROM_REGION[i]
            to_region = m.P_INTERCONNECTOR_TO_REGION[i]
            mnsp_status = m.P_INTERCONNECTOR_MNSP_STATUS[i]

            if r not in [from_region, to_region]:
                continue

            # Interconnector flow from solution
            loss = m.V_LOSS[i]
            loss_share = m.P_INTERCONNECTOR_LOSS_SHARE[i]
            initial_mw = m.P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW[i]

            # Loss applied to sending end
            if (r == from_region) and (mnsp_status == "1") and (initial_mw >= 0):
                region_interconnector_loss += loss

            # Loss applied to sending end - negative flow means no loss
            # allocated to FromRegion
            elif (r == from_region) and (mnsp_status == "1") and (initial_mw < 0):
                pass

            # Non-MNSP interconnector has loss allocated according to LossShare
            elif (r == from_region) and (mnsp_status == "0"):
                region_interconnector_loss += loss * loss_share

            # Flow is positive so loss applied to FromRegion
            elif (r == to_region) and (mnsp_status == "1") and (initial_mw >= 0):
                pass

            # Flow is negative so loss applied to ToRegion
            elif (r == to_region) and (mnsp_status == "1") and (initial_mw < 0):
                region_interconnector_loss += loss

            # Non-MNSP interconnector has loss allocated according to LossShare
            elif (r == to_region) and (mnsp_status == "0"):
                region_interconnector_loss += loss * (1 - loss_share)

            else:
                raise Exception("Unhandled case:", r, from_region, to_region)

        return region_interconnector_loss

    # Region allocated loss at end of dispatch interval
    m.E_REGION_ALLOCATED_LOSS = pyo.Expression(m.S_REGIONS, rule=region_allocated_loss_rule)

    def region_initial_mnsp_loss(m, r):
        """
        Get estimate of MNSP loss allocated to given region

        MLFs used to compute loss. MLF equation: MLF = 1 + (DeltaLoss / DeltaLoad)
        where load is varied at the connection point. Must compute the load the
        connection point for the MNSP - this will be positive or negative
        (i.e. generation) depending on the direction of flow over the
        interconnector.

        From the MLF equation: DeltaLoss = (MLF - 1) x DeltaLoad. So need to
        compute the effective load at the connection point in order to compute
        the loss. Note the loss may be positive or negative depending on the
        MLF and the effective load at the connection point.
        """

        total = 0
        for i in m.S_MNSPS:
            from_region = m.P_INTERCONNECTOR_FROM_REGION[i]
            to_region = m.P_INTERCONNECTOR_TO_REGION[i]

            if r not in [from_region, to_region]:
                continue

            # Initial MW and solution flow
            initial_mw = m.P_INTERCONNECTOR_SCADA_INITIAL_MW[i]

            to_lf_export = m.P_MNSP_TO_REGION_LF_EXPORT[i]
            to_lf_import = m.P_MNSP_TO_REGION_LF_IMPORT[i]

            from_lf_import = m.P_MNSP_FROM_REGION_LF_IMPORT[i]
            from_lf_export = m.P_MNSP_FROM_REGION_LF_EXPORT[i]

            # Initial loss estimate over interconnector
            loss = m.P_INTERCONNECTOR_INITIAL_LOSS_ESTIMATE[i]

            if (r == from_region) and (initial_mw >= 0):
                export_flow = initial_mw + loss
                total += (from_lf_export - 1) * export_flow

            elif (r == from_region) and (initial_mw < 0):
                import_flow = initial_mw
                total += (from_lf_import - 1) * import_flow

            elif (r == to_region) and (initial_mw >= 0):
                import_flow = initial_mw
                total += (to_lf_import - 1) * import_flow * -1

            elif (r == to_region) and (initial_mw < 0):
                export_flow = initial_mw - loss
                total += (to_lf_export - 1) * export_flow * -1

            else:
                raise Exception("Unhandled case:", r, from_region, to_region, initial_mw)

        return total

    # Region initial allocated MNSP losses
    m.E_REGION_INITIAL_MNSP_LOSS = pyo.Expression(m.S_REGIONS, rule=region_initial_mnsp_loss)

    def region_mnsp_loss_rule(m, r):
        """
        Get estimate of MNSP loss allocated to given region

        MLFs used to compute loss. MLF equation: MLF = 1 + (DeltaLoss / DeltaLoad)
        where load is varied at the connection point. Must compute the load the
        connection point for the MNSP - this will be positive or negative
        (i.e. generation) depending on the direction of flow over the
        interconnector.

        From the MLF equation: DeltaLoss = (MLF - 1) x DeltaLoad. So need to
        compute the effective load at the connection point in order to compute
        the loss. Note the loss may be positive or negative depending on the
        MLF and the effective load at the connection point.
        """

        total = 0
        for i in m.S_MNSPS:
            from_region = m.P_INTERCONNECTOR_FROM_REGION[i]
            to_region = m.P_INTERCONNECTOR_TO_REGION[i]

            if r not in [from_region, to_region]:
                continue

            if r == from_region:
                total += m.E_MNSP_FROM_REGION_LOSS[i]

            elif r == to_region:
                total += m.E_MNSP_TO_REGION_LOSS[i]

            else:
                raise Exception("Unexpected region:", r)

        return total

    # Region MNSP loss at end of dispatch interval
    m.E_REGION_MNSP_LOSS = pyo.Expression(m.S_REGIONS, rule=region_mnsp_loss_rule)

    def region_fixed_demand_rule(m, r):
        """
        Check region fixed demand calculation - demand at start of dispatch
        interval
        """

        demand = (
            m.P_REGION_INITIAL_DEMAND[r]
            + m.P_REGION_ADE[r]
            + m.P_REGION_DF[r]
            - m.E_REGION_INITIAL_SCHEDULED_LOAD[r]
            + m.E_REGION_INITIAL_WDR[r]
            - m.E_REGION_INITIAL_ALLOCATED_LOSS[r]
            - m.E_REGION_INITIAL_MNSP_LOSS[r]
        )

        return demand

    # Region fixed demand at start of dispatch interval
    m.E_REGION_FIXED_DEMAND = pyo.Expression(m.S_REGIONS, rule=region_fixed_demand_rule)

    def region_cleared_demand_rule(m, r):
        """
        Region cleared demand rule - generation in region = cleared demand
        at end of dispatch interval
        """

        demand = (
            m.E_REGION_FIXED_DEMAND[r]
            + m.E_REGION_ALLOCATED_LOSS[r]
            + m.E_REGION_DISPATCHED_LOAD[r]
            + m.E_REGION_MNSP_LOSS[r]
        )

        return demand

    # Region cleared demand at end of dispatch interval
    m.E_REGION_CLEARED_DEMAND = pyo.Expression(m.S_REGIONS, rule=region_cleared_demand_rule)

    def region_interconnector_export(m, r):
        """
        Export from region - excludes MNSP and allocated interconnector
        losses
        """

        # Export out of region
        interconnector_export = 0
        for i in m.S_INTERCONNECTORS:
            from_region = m.P_INTERCONNECTOR_FROM_REGION[i]
            to_region = m.P_INTERCONNECTOR_TO_REGION[i]

            if r not in [from_region, to_region]:
                continue

            # Interconnector flow from solution
            flow = m.V_GC_INTERCONNECTOR[i]

            # Positive flow indicates export from FromRegion
            if r == from_region:
                interconnector_export += flow

            # Positive flow indicates import to ToRegion (take negative to get
            # export from ToRegion)
            elif r == to_region:
                interconnector_export -= flow

            else:
                pass

        return interconnector_export

    # Net export out of region over interconnector - excludes allocated losses
    m.E_REGION_INTERCONNECTOR_EXPORT = pyo.Expression(
        m.S_REGIONS, rule=region_interconnector_export
    )

    def region_net_export_rule(m, r):
        """
        Net export out of region including allocated losses

        NetExport = InterconnectorExport + RegionInterconnectorLoss + RegionMNSPLoss
        """

        return (
            m.E_REGION_INTERCONNECTOR_EXPORT[r]
            + m.E_REGION_ALLOCATED_LOSS[r]
            + m.E_REGION_MNSP_LOSS[r]
        )

    # Region net export - includes MNSP and allocated interconnector losses
    m.E_REGION_NET_EXPORT = pyo.Expression(m.S_REGIONS, rule=region_net_export_rule)

    return m


def _tie_component_quantities(tie_set, quantity_param) -> dict[tuple, float]:
    """Map each tied band ``(trader, trade_type, direction, band)`` to the total
    offered quantity ``Q_G`` across its connected price-tie group.

    Weighting each pair ``(a, b)`` by ``Q_a * Q_b / Q_G`` makes the marginal
    tie-break derivative with respect to ``V_TRADER_OFFER[a]`` depend solely on
    the proportional dispatch ratio ``r_a = V_a / Q_a`` (independent of ``Q_a``)
    and bounds the maximum regional price shift to ``P_TIE_BREAK_PRICE * VOLL``.
    """
    from collections import defaultdict

    adj: dict[tuple, set[tuple]] = defaultdict(set)
    for t in tie_set:
        a, b = t[:4], t[4:]
        adj[a].add(b)
        adj[b].add(a)

    comp_q: dict[tuple, float] = {}
    seen: set[tuple] = set()
    for node in adj:
        if node in seen:
            continue
        stack = [node]
        comp = []
        seen.add(node)
        while stack:
            u = stack.pop()
            comp.append(u)
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        q_tot = sum(float(quantity_param[u]) for u in comp)
        for u in comp:
            comp_q[u] = q_tot
    return comp_q


def define_tie_breaking_expressions(m, options: SolveOptions | None = None):
    """Tie-breaking expressions"""
    options = options or SolveOptions()
    if not options.tie_breaking:
        m.E_TRADER_TIE_BREAK_COST_GENERATORS = pyo.Expression(expr=0.0)
        m.E_TRADER_TIE_BREAK_COST_LOADS = pyo.Expression(expr=0.0)
        return m

    gen_group_q = _tie_component_quantities(
        m.S_TRADER_PRICE_TIED_GENERATORS, m.P_TRADER_QUANTITY_BAND
    )
    load_group_q = _tie_component_quantities(
        m.S_TRADER_PRICE_TIED_LOADS, m.P_TRADER_QUANTITY_BAND
    )

    m.E_TRADER_TIE_BREAK_COST_GENERATORS = pyo.Expression(
        expr=sum(
            m.P_TIE_BREAK_PRICE
            * m.P_CVF_VOLL
            * (
                m.P_TRADER_QUANTITY_BAND[t[:4]]
                * m.P_TRADER_QUANTITY_BAND[t[4:]]
                / gen_group_q[t[:4]]
            )
            * (m.V_TRADER_SLACK_1_GENERATOR[t] + m.V_TRADER_SLACK_2_GENERATOR[t])
            for t in m.S_TRADER_PRICE_TIED_GENERATORS
            if gen_group_q.get(t[:4], 0.0) > 0.0
        )
    )

    m.E_TRADER_TIE_BREAK_COST_LOADS = pyo.Expression(
        expr=sum(
            m.P_TIE_BREAK_PRICE
            * m.P_CVF_VOLL
            * (
                m.P_TRADER_QUANTITY_BAND[t[:4]]
                * m.P_TRADER_QUANTITY_BAND[t[4:]]
                / load_group_q[t[:4]]
            )
            * (m.V_TRADER_SLACK_1_LOAD[t] + m.V_TRADER_SLACK_2_LOAD[t])
            for t in m.S_TRADER_PRICE_TIED_LOADS
            if load_group_q.get(t[:4], 0.0) > 0.0
        )
    )

    return m


def define_expressions(m, data, options: SolveOptions | None = None):
    """Define model expressions"""

    # Trader cost functions
    m = define_cost_function_expressions(m)

    # Generic constrain expressions
    m = define_generic_constraint_expressions(m, data)

    # Constraint violation penalties
    m = define_constraint_violation_penalty_expressions(m)

    # MNSP loss model expressions
    m = define_mnsp_expressions(m)

    # Aggregate power expressions
    m = define_aggregate_power_expressions(m)

    # Tie-breaking expressions
    m = define_tie_breaking_expressions(m, options)

    return m


def define_offer_constraints(m):
    """Ensure trader and MNSP bids don't exceed their specified bid bands"""

    def trader_offer_rule(m, i, j, k, b):
        """Band output must be non-negative and less than the max offered amount for that band"""

        return (
            m.V_TRADER_OFFER[i, j, k, b]
            <= m.P_TRADER_QUANTITY_BAND[i, j, k, b] + m.V_CV_TRADER_OFFER[i, j, k, b]
        )

    # Bounds on quantity band variables for traders
    m.C_TRADER_OFFER = pyo.Constraint(m.S_TRADER_OFFERS, m.S_BANDS, rule=trader_offer_rule)

    # Pre-IESS casefiles (e.g. 2021) populate @MaxAvail=0 on every semi-scheduled
    # ENOF offer and cap semi-scheduled output solely via UIGF. Once semi-scheduled
    # MaxAvail caps are active (2024/2025+, where semi-scheduled units submit
    # positive MaxAvail), NEMDE enforces both MaxAvail and UIGF independently.
    enforce_semi_dispatch_max_avail = any(
        float(m.P_TRADER_MAX_AVAILABLE[i, "ENOF", None]) > 0.0
        for i in m.S_TRADERS_SEMI_DISPATCH
        if (i, "ENOF", None) in m.S_TRADER_OFFERS
    )

    def trader_capacity_rule(m, i, j, k):
        """Constrain max available output"""

        if (
            not enforce_semi_dispatch_max_avail
            and (i in m.S_TRADERS_SEMI_DISPATCH)
            and (j == "ENOF")
        ):
            return (
                m.E_TRADER_TOTAL_OFFER[i, j, k]
                <= m.P_TRADER_UIGF[i] + m.V_CV_TRADER_UIGF_SURPLUS[i, j]
            )
        return (
            m.E_TRADER_TOTAL_OFFER[i, j, k]
            <= m.P_TRADER_MAX_AVAILABLE[i, j, k] + m.V_CV_TRADER_CAPACITY[i, j, k]
        )

    # Ensure dispatch is constrained by max available offer amount
    m.C_TRADER_MAX_AVAIL = pyo.Constraint(m.S_TRADER_OFFERS, rule=trader_capacity_rule)

    def trader_uigf_rule(m, i, j, k):
        """Constrain semi-scheduled generator energy output by UIGF in addition to MaxAvail."""

        if (
            enforce_semi_dispatch_max_avail
            and (i in m.S_TRADERS_SEMI_DISPATCH)
            and (j == "ENOF")
            and (i in m.P_TRADER_UIGF.keys())
        ):
            return (
                m.E_TRADER_TOTAL_OFFER[i, j, k]
                <= m.P_TRADER_UIGF[i] + m.V_CV_TRADER_UIGF_SURPLUS[i, j]
            )
        return pyo.Constraint.Skip

    m.C_TRADER_UIGF = pyo.Constraint(m.S_TRADER_OFFERS, rule=trader_uigf_rule)

    def mnsp_total_offer_rule(m, i, j):
        """Link quantity band offers to total offer made by MNSP for each offer type"""

        return m.V_MNSP_TOTAL_OFFER[i, j] == sum(m.V_MNSP_OFFER[i, j, k] for k in m.S_BANDS)

    # Linking individual quantity band offers to total amount offered by MNSP
    m.C_MNSP_TOTAL_OFFER = pyo.Constraint(m.S_MNSP_OFFERS, rule=mnsp_total_offer_rule)

    def mnsp_offer_rule(m, i, j, k):
        """Band output must be non-negative and less than the max offered amount for that band"""

        return (
            m.V_MNSP_OFFER[i, j, k] <= m.P_MNSP_QUANTITY_BAND[i, j, k] + m.V_CV_MNSP_OFFER[i, j, k]
        )

    # Bounds on quantity band variables for MNSPs
    m.C_MNSP_OFFER = pyo.Constraint(m.S_MNSP_OFFERS, m.S_BANDS, rule=mnsp_offer_rule)

    def mnsp_capacity_rule(m, i, j):
        """Constrain max available output"""

        return (
            m.V_MNSP_TOTAL_OFFER[i, j] <= m.P_MNSP_MAX_AVAILABLE[i, j] + m.V_CV_MNSP_CAPACITY[i, j]
        )

    # Ensure dispatch is constrained by max available offer amount
    m.C_MNSP_CAPACITY = pyo.Constraint(m.S_MNSP_OFFERS, rule=mnsp_capacity_rule)

    return m


def define_generic_constraints(m):
    """
    Construct generic constraints. Also include constraints linking variables
    in objective function to variables in Generic Constraints.
    """

    def trader_variable_link_rule(m, i, j):
        """
        Link generic constraint trader variables to objective function
        variables
        """

        # GC trader index may include IDs that are not in Trader-Offer index.
        # This seems logically inconsistent. If this occurs don't create linking
        # constraint - will raise KeyError otherwise.
        if (i, j) in m.E_TRADER_TARGET.keys():
            return m.E_TRADER_TARGET[i, j] == m.V_GC_TRADER[i, j]
        else:
            return pyo.Constraint.Skip

    # Link between total power output and quantity band output
    m.C_TRADER_VARIABLE_LINK = pyo.Constraint(m.S_GC_TRADER_VARS, rule=trader_variable_link_rule)

    def region_variable_link_rule(m, i, j):
        """Link total offer amount for each bid type to region variables"""

        return (
            sum(
                m.E_TRADER_TARGET[q, r]
                for q, r in m.S_TRADER_TOTAL_OFFERS
                if (m.P_TRADER_REGION[q] == i) and (r == j)
            )
            == m.V_GC_REGION[i, j]
        )

    # Link between region variables and the trader components constituting those variables
    m.C_REGION_VARIABLE_LINK = pyo.Constraint(m.S_GC_REGION_VARS, rule=region_variable_link_rule)

    def mnsp_variable_link_rule(m, i):
        """Link generic constraint MNSP variables to objective function variables"""

        # From and to regions for a given MNSP
        from_region = m.P_INTERCONNECTOR_FROM_REGION[i]
        to_region = m.P_INTERCONNECTOR_TO_REGION[i]

        # TODO: Taking difference between 'to' and 'from' region. Think this is correct.
        return (
            m.V_GC_INTERCONNECTOR[i]
            == m.V_MNSP_TOTAL_OFFER[i, to_region] - m.V_MNSP_TOTAL_OFFER[i, from_region]
        )

    # Link between total power output and quantity band output
    m.C_MNSP_VARIABLE_LINK = pyo.Constraint(m.S_MNSPS, rule=mnsp_variable_link_rule)

    def generic_constraint_rule(m, c):
        """NEMDE Generic Constraints"""

        # Type of generic constraint (LE, GE, EQ)
        if m.P_GC_TYPE[c] == "LE":
            return m.E_GC_LHS_TERMS[c] <= m.P_GC_RHS[c] + m.V_CV[c]
        elif m.P_GC_TYPE[c] == "GE":
            return m.E_GC_LHS_TERMS[c] + m.V_CV[c] >= m.P_GC_RHS[c]
        elif m.P_GC_TYPE[c] == "EQ":
            return m.E_GC_LHS_TERMS[c] + m.V_CV_LHS[c] == m.P_GC_RHS[c] + m.V_CV_RHS[c]
        else:
            raise Exception(f"Unexpected constraint type: {m.P_GC_TYPE[c]}")

    # Generic constraints
    m.C_GENERIC_CONSTRAINT = pyo.Constraint(m.S_GENERIC_CONSTRAINTS, rule=generic_constraint_rule)

    return m


def define_unit_constraints(m):
    """Construct ramp rate constraints for units"""

    def trader_ramp_up_rate_rule(m, i, j):
        """Ramp up rate limit for ENOF and LDOF offers"""

        # Only construct ramp-rate constraint for energy offers
        if j not in ENERGY_TRADE_TYPES:
            return pyo.Constraint.Skip

        # Unit on fixed startup profile. T2 ramp rate applies while in T2, then
        # SCADA ramp rate for rest of interval
        current_mode = (
            pyo.value(m.P_TRADER_CURRENT_MODE[i], exception=False)
            if i in m.P_TRADER_CURRENT_MODE.keys()
            else None
        )
        current_mode_time = (
            pyo.value(m.P_TRADER_CURRENT_MODE_TIME[i], exception=False)
            if i in m.P_TRADER_CURRENT_MODE_TIME.keys()
            else None
        )
        if (current_mode == 1) and (current_mode_time is not None):
            # Total ramp up capability when unit initially in mode 1
            ramp_up_capability = get_mode_one_ramping_capability(
                t1=m.P_TRADER_T1[i],
                t2=m.P_TRADER_T2[i],
                min_loading=m.P_TRADER_MIN_LOADING_MW[i],
                current_mode_time=current_mode_time,
                effective_ramp_rate=m.P_TRADER_EFFECTIVE_RAMP_UP_RATE[i],
            )

            # Note: InitialMW = 0 if CurrentMode is T1 (unit is synchronising)
            return m.E_TRADER_TARGET[i, j] <= ramp_up_capability + m.V_CV_TRADER_RAMP_UP[i]

        elif (current_mode == 2) and (current_mode_time is not None):
            # Initial MW and ramping capability if in mode 2
            initial_mw = get_mode_two_initial_mw(
                t2=m.P_TRADER_T2[i],
                min_loading=m.P_TRADER_MIN_LOADING_MW[i],
                current_mode_time=current_mode_time,
            )

            # Ramp up capability
            ramp_up_capability = get_mode_two_ramping_capability(
                t2=m.P_TRADER_T2[i],
                min_loading=m.P_TRADER_MIN_LOADING_MW[i],
                current_mode_time=current_mode_time,
                effective_ramp_rate=m.P_TRADER_EFFECTIVE_RAMP_UP_RATE[i],
            )

            return (
                m.E_TRADER_TARGET[i, j]
                <= initial_mw + ramp_up_capability + m.V_CV_TRADER_RAMP_UP[i]
            )

        else:
            return (
                m.E_TRADER_TARGET[i, j] - m.P_TRADER_EFFECTIVE_INITIAL_MW[i]
                <= (m.P_TRADER_EFFECTIVE_RAMP_UP_RATE[i] / 12) + m.V_CV_TRADER_RAMP_UP[i]
            )

    # Ramp up rate limit
    m.C_TRADER_RAMP_UP_RATE = pyo.Constraint(m.S_TRADER_TOTAL_OFFERS, rule=trader_ramp_up_rate_rule)

    def trader_ramp_down_rate_rule(m, i, j):
        """Ramp down rate limit for ENOF and LDOF offers"""

        # Only construct ramp-rate constraint for energy offers
        if j not in ENERGY_TRADE_TYPES:
            return pyo.Constraint.Skip

        return m.E_TRADER_TARGET[i, j] - m.P_TRADER_EFFECTIVE_INITIAL_MW[
            i
        ] + m.V_CV_TRADER_RAMP_DOWN[i] >= -(m.P_TRADER_EFFECTIVE_RAMP_DN_RATE[i] / 12)

    # Ramp down rate limit
    m.C_TRADER_RAMP_DOWN_RATE = pyo.Constraint(
        m.S_TRADER_TOTAL_OFFERS, rule=trader_ramp_down_rate_rule
    )

    return m


def define_region_constraints(m):
    """Define power balance constraint for each region, and constrain flows on interconnectors"""

    def power_balance_rule(m, r):
        """
        Power balance for each region

        FixedDemand + DispatchedLoad + NetExport = DispatchedGeneration
        """

        return (
            m.E_REGION_DISPATCHED_GENERATION[r] + m.V_CV_REGION_GENERATION_DEFICIT[r]
            == m.E_REGION_FIXED_DEMAND[r]
            + m.E_REGION_DISPATCHED_LOAD[r]
            + m.E_REGION_NET_EXPORT[r]
            + m.V_CV_REGION_GENERATION_SURPLUS[r]
        )

    # Power balance in each region
    m.C_POWER_BALANCE = pyo.Constraint(m.S_REGIONS, rule=power_balance_rule)

    return m


def define_interconnector_constraints(m):
    """Define power flow limits on interconnectors"""

    def interconnector_forward_flow_rule(m, i):
        """Constrain forward power flow over interconnector"""

        return (
            m.V_GC_INTERCONNECTOR[i]
            <= m.P_INTERCONNECTOR_UPPER_LIMIT[i] + m.V_CV_INTERCONNECTOR_FORWARD[i]
        )

    # Forward power flow limit for interconnector
    m.C_INTERCONNECTOR_FORWARD_FLOW = pyo.Constraint(
        m.S_INTERCONNECTORS, rule=interconnector_forward_flow_rule
    )

    def interconnector_reverse_flow_rule(m, i):
        """Constrain reverse power flow over interconnector"""

        return (
            m.V_GC_INTERCONNECTOR[i] + m.V_CV_INTERCONNECTOR_REVERSE[i]
            >= -m.P_INTERCONNECTOR_LOWER_LIMIT[i]
        )

    # Forward power flow limit for interconnector
    m.C_INTERCONNECTOR_REVERSE_FLOW = pyo.Constraint(
        m.S_INTERCONNECTORS, rule=interconnector_reverse_flow_rule
    )

    return m



def define_tie_breaking_constraints(m):
    """Define tie-breaking constraints"""

    def generator_tie_breaking_rule(m, i, j, k, b, q, r, s, t):
        """Generator tie-breaking rule for price-tied energy offers"""

        if (m.P_TRADER_QUANTITY_BAND[i, j, k, b] == 0) or (
            m.P_TRADER_QUANTITY_BAND[q, r, s, t] == 0
        ):
            return pyo.Constraint.Skip

        return (m.V_TRADER_OFFER[i, j, k, b] / m.P_TRADER_QUANTITY_BAND[i, j, k, b]) - (
            m.V_TRADER_OFFER[q, r, s, t] / m.P_TRADER_QUANTITY_BAND[q, r, s, t]
        ) == m.V_TRADER_SLACK_1_GENERATOR[i, j, k, b, q, r, s, t] - m.V_TRADER_SLACK_2_GENERATOR[
            i, j, k, b, q, r, s, t
        ]

    # Generator tie-breaking rule
    m.C_TRADER_TIE_BREAK_GENERATORS = pyo.Constraint(
        m.S_TRADER_PRICE_TIED_GENERATORS, rule=generator_tie_breaking_rule
    )

    def load_tie_breaking_rule(m, i, j, k, b, q, r, s, t):
        """Load tie-breaking rule for price-tied energy offers"""

        if (m.P_TRADER_QUANTITY_BAND[i, j, k, b] == 0) or (
            m.P_TRADER_QUANTITY_BAND[q, r, s, t] == 0
        ):
            return pyo.Constraint.Skip

        return (m.V_TRADER_OFFER[i, j, k, b] / m.P_TRADER_QUANTITY_BAND[i, j, k, b]) - (
            m.V_TRADER_OFFER[q, r, s, t] / m.P_TRADER_QUANTITY_BAND[q, r, s, t]
        ) == m.V_TRADER_SLACK_1_LOAD[i, j, k, b, q, r, s, t] - m.V_TRADER_SLACK_2_LOAD[
            i, j, k, b, q, r, s, t
        ]

    # Load tie-breaking rule
    m.C_TRADER_TIE_BREAK_LOADS = pyo.Constraint(
        m.S_TRADER_PRICE_TIED_LOADS, rule=load_tie_breaking_rule
    )

    return m


def define_trader_target_pinning_constraints(m, options: SolveOptions):
    """Pin trader targets to NEMDE's published values -- the primary diagnostic for
    localising a misformulation. Enabled via SolveOptions.pin_trader_targets / pin_fcas_targets;
    with both off no constraint block is added at all.

    Solving with targets pinned turns "our dispatch disagrees with NEMDE" into
    "these constraints are violated at NEMDE's own dispatch", which localises a
    misformulation instead of only measuring it.
    """
    if not hasattr(m, "P_TRADER_TARGET"):
        raise ValueError(
            "Cannot pin trader or FCAS targets: casefile has no NemSpdOutputs section."
        )

    def trader_target_pinning_constraint(m, i, j):
        if options.pin_trader_targets and j in ENERGY_TRADE_TYPES:
            return m.E_TRADER_TARGET[i, j] == m.P_TRADER_TARGET[i, "ENERGY_TARGET"]

        if options.pin_fcas_targets and j in FCAS_TRADE_TYPES:
            return m.E_TRADER_TARGET[i, j] == m.P_TRADER_TARGET[i, j]

        return pyo.Constraint.Skip

    m.C_TRADER_TARGET_PINNING_CONSTRAINTS = pyo.Constraint(
        m.S_TRADER_TOTAL_OFFERS, rule=trader_target_pinning_constraint
    )

    return m


def define_constraints(m, options: SolveOptions):
    """Define model constraints"""

    t0 = time.time()

    # Ensure offer bands aren't violated
    logger.info("Starting to define constraints: %.2fs", time.time() - t0)
    m = define_offer_constraints(m)
    logger.info("Defined offer constraints: %.2fs", time.time() - t0)

    # Construct generic constraints and link variables to those found in objective
    m = define_generic_constraints(m)
    logger.info("Defined generic constraints: %.2fs", time.time() - t0)

    # Construct unit constraints (e.g. ramp rate constraints)
    m = define_unit_constraints(m)
    logger.info("Defined unit constraints: %.2fs", time.time() - t0)

    # Construct region power balance constraints
    m = define_region_constraints(m)
    logger.info("Defined region constraints: %.2fs", time.time() - t0)

    # Construct interconnector constraints
    m = define_interconnector_constraints(m)
    logger.info("Defined interconnector constraints: %.2fs", time.time() - t0)

    # MNSP constraints
    m = define_mnsp_constraints(m)
    logger.info("Defined MNSP constraints: %.2fs", time.time() - t0)

    # Construct FCAS constraints
    m = define_fcas_constraints(m)
    logger.info("Defined FCAS constraints: %.2fs", time.time() - t0)

    # SOS2 interconnector loss model constraints
    m = define_loss_model_constraints(m)
    logger.info("Defined loss model constraints: %.2fs", time.time() - t0)

    # Fast start unit inflexibility profile
    m = define_fast_start_unit_inflexibility_constraints(m)
    logger.info("Defined fast start unit inflexibility constraints: %.2fs", time.time() - t0)

    # Tie-breaking constraints
    if options.tie_breaking:
        m = define_tie_breaking_constraints(m)
        logger.info("Defined tie-break constraints: %.2fs", time.time() - t0)

    # Constraints pinning trader targets to NEMDE's -- off unless asked for
    if options.pin_trader_targets or options.pin_fcas_targets:
        m = define_trader_target_pinning_constraints(m, options)
        logger.info("Defined trader target pinning constraints: %.2fs", time.time() - t0)

    return m


def define_objective(m):
    """Define model objective"""

    # Total cost for energy and ancillary services
    m.OBJECTIVE = pyo.Objective(
        expr=sum(m.E_TRADER_COST_FUNCTION[t] for t in m.S_TRADER_OFFERS)
        + sum(m.E_MNSP_COST_FUNCTION[t] for t in m.S_MNSP_OFFERS)
        + m.E_CV_TOTAL_PENALTY
        + m.E_TRADER_TIE_BREAK_COST_GENERATORS
        + m.E_TRADER_TIE_BREAK_COST_LOADS,
        sense=pyo.minimize,
    )

    return m

