"""Declarative registry for constraint-violation (CV) variables, penalty expressions,
total CV penalty, and objective breakdown reporting.

Every CV family used to be repeated in four places (define_variables,
define_constraint_violation_penalty_expressions, E_CV_TOTAL_PENALTY, and
solution.get_objective_breakdown). Keeping a single ordered table makes it
impossible for those four sites to drift out of sync while preserving every
existing Pyomo component name (V_CV* and E_CV_*).
"""

from dataclasses import dataclass

import pyomo.environ as pyo


@dataclass(frozen=True)
class PenaltySpec:
    var_name: str
    expr_name: str
    index_sets: tuple[str, ...]
    price_param: str
    indexed_price: bool = False


# NOTE on FCAS violation pricing: every unit-FCAS violation below (except enablement
# min/max) is priced at P_CVF_AS_MAX_AVAIL_PRICE. The casefile also publishes
# P_CVF_AS_PROFILE_PRICE and P_CVF_AS_ENABLEMENT_{MIN,MAX}_PRICE; earlier revisions
# used those for the ramping/capacity/enablement families respectively (see git
# history). Which price NEMDE actually applies to each violation remains an open
# question for objective-gap investigations.
PENALTY_SPECS: tuple[PenaltySpec, ...] = (
    # Generic constraints
    PenaltySpec("V_CV", "E_CV_GC_PENALTY", ("S_GENERIC_CONSTRAINTS",), "P_CVF_GC", True),
    PenaltySpec("V_CV_LHS", "E_CV_GC_LHS_PENALTY", ("S_GENERIC_CONSTRAINTS",), "P_CVF_GC", True),
    PenaltySpec("V_CV_RHS", "E_CV_GC_RHS_PENALTY", ("S_GENERIC_CONSTRAINTS",), "P_CVF_GC", True),
    # Trader offer, capacity, UIGF, and ramp-rate constraints
    PenaltySpec(
        "V_CV_TRADER_OFFER",
        "E_CV_TRADER_OFFER_PENALTY",
        ("S_TRADER_OFFERS", "S_BANDS"),
        "P_CVF_OFFER_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_CAPACITY",
        "E_CV_TRADER_CAPACITY_PENALTY",
        ("S_TRADER_OFFERS",),
        "P_CVF_CAPACITY_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_UIGF_SURPLUS",
        "E_CV_TRADER_UIGF_SURPLUS_PENALTY",
        ("S_TRADER_TOTAL_OFFERS",),
        "P_CVF_UIGF_SURPLUS_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_RAMP_UP",
        "E_CV_TRADER_RAMP_UP_PENALTY",
        ("S_TRADERS",),
        "P_CVF_RAMP_RATE_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_RAMP_DOWN",
        "E_CV_TRADER_RAMP_DOWN_PENALTY",
        ("S_TRADERS",),
        "P_CVF_RAMP_RATE_PRICE",
    ),
    # FCAS constraints (BDU SCADA ramping, joint ramping, joint capacity, regulating, enablement)
    PenaltySpec(
        "V_CV_TRADER_FCAS_BDU_SCADA_RAMPING_UP",
        "E_CV_TRADER_FCAS_BDU_SCADA_RAMPING_UP_PENALTY",
        ("S_TRADERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_BDU_SCADA_RAMPING_DOWN",
        "E_CV_TRADER_FCAS_BDU_SCADA_RAMPING_DOWN_PENALTY",
        ("S_TRADERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_JOINT_RAMPING_UP",
        "E_CV_TRADER_FCAS_JOINT_RAMPING_UP",
        ("S_TRADER_TOTAL_OFFERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_JOINT_RAMPING_DOWN",
        "E_CV_TRADER_FCAS_JOINT_RAMPING_DOWN",
        ("S_TRADER_TOTAL_OFFERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_JOINT_CAPACITY_RHS",
        "E_CV_TRADER_FCAS_JOINT_CAPACITY_RHS",
        ("S_TRADER_OFFERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_JOINT_CAPACITY_LHS",
        "E_CV_TRADER_FCAS_JOINT_CAPACITY_LHS",
        ("S_TRADER_OFFERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_ENERGY_REGULATING_RHS",
        "E_CV_TRADER_FCAS_ENERGY_REGULATING_RHS",
        ("S_TRADER_OFFERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_ENERGY_REGULATING_LHS",
        "E_CV_TRADER_FCAS_ENERGY_REGULATING_LHS",
        ("S_TRADER_OFFERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_MAX_AVAILABLE",
        "E_CV_TRADER_FCAS_MAX_AVAILABLE",
        ("S_TRADER_OFFERS",),
        "P_CVF_AS_MAX_AVAIL_PRICE",
    ),
    # Fast-start inflexibility profile
    PenaltySpec(
        "V_CV_TRADER_INFLEXIBILITY_PROFILE",
        "E_CV_TRADER_INFLEXIBILITY_PROFILE",
        ("S_TRADER_FAST_START",),
        "P_CVF_FAST_START_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_INFLEXIBILITY_PROFILE_LHS",
        "E_CV_TRADER_INFLEXIBILITY_PROFILE_LHS",
        ("S_TRADER_FAST_START",),
        "P_CVF_FAST_START_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_INFLEXIBILITY_PROFILE_RHS",
        "E_CV_TRADER_INFLEXIBILITY_PROFILE_RHS",
        ("S_TRADER_FAST_START",),
        "P_CVF_FAST_START_PRICE",
    ),
    # FCAS enablement limits
    PenaltySpec(
        "V_CV_TRADER_FCAS_ENABLEMENT_MIN",
        "E_CV_TRADER_FCAS_ENABLEMENT_MIN",
        ("S_TRADER_OFFERS",),
        "P_CVF_AS_ENABLEMENT_MIN_PRICE",
    ),
    PenaltySpec(
        "V_CV_TRADER_FCAS_ENABLEMENT_MAX",
        "E_CV_TRADER_FCAS_ENABLEMENT_MAX",
        ("S_TRADER_OFFERS",),
        "P_CVF_AS_ENABLEMENT_MAX_PRICE",
    ),
    # MNSP offer, capacity, and ramp-rate constraints
    PenaltySpec(
        "V_CV_MNSP_OFFER",
        "E_CV_MNSP_OFFER_PENALTY",
        ("S_MNSP_OFFERS", "S_BANDS"),
        "P_CVF_MNSP_OFFER_PRICE",
    ),
    PenaltySpec(
        "V_CV_MNSP_CAPACITY",
        "E_CV_MNSP_CAPACITY_PENALTY",
        ("S_MNSP_OFFERS",),
        "P_CVF_MNSP_CAPACITY_PRICE",
    ),
    PenaltySpec(
        "V_CV_MNSP_RAMP_UP",
        "E_CV_MNSP_RAMP_UP_PENALTY",
        ("S_MNSP_OFFERS",),
        "P_CVF_MNSP_RAMP_RATE_PRICE",
    ),
    PenaltySpec(
        "V_CV_MNSP_RAMP_DOWN",
        "E_CV_MNSP_RAMP_DOWN_PENALTY",
        ("S_MNSP_OFFERS",),
        "P_CVF_MNSP_RAMP_RATE_PRICE",
    ),
    # Interconnector forward/reverse flow limits
    PenaltySpec(
        "V_CV_INTERCONNECTOR_FORWARD",
        "E_CV_INTERCONNECTOR_FORWARD_PENALTY",
        ("S_INTERCONNECTORS",),
        "P_CVF_INTERCONNECTOR_PRICE",
    ),
    PenaltySpec(
        "V_CV_INTERCONNECTOR_REVERSE",
        "E_CV_INTERCONNECTOR_REVERSE_PENALTY",
        ("S_INTERCONNECTORS",),
        "P_CVF_INTERCONNECTOR_PRICE",
    ),
    # Region energy surplus/deficit
    PenaltySpec(
        "V_CV_REGION_GENERATION_SURPLUS",
        "E_CV_REGION_SURPLUS_POWER",
        ("S_REGIONS",),
        "P_CVF_ENERGY_SURPLUS_PRICE",
    ),
    PenaltySpec(
        "V_CV_REGION_GENERATION_DEFICIT",
        "E_CV_REGION_DEFICIT_POWER",
        ("S_REGIONS",),
        "P_CVF_ENERGY_DEFICIT_PRICE",
    ),
)


def define_cv_variables(m):
    """Attach all non-negative constraint-violation variables (`V_CV*`) to `m`."""
    for spec in PENALTY_SPECS:
        sets = [getattr(m, s) for s in spec.index_sets]
        setattr(m, spec.var_name, pyo.Var(*sets, within=pyo.NonNegativeReals))
    return m


def _make_penalty_rule(var_name: str, price_param: str, indexed_price: bool):
    def rule(m, *idx):
        key = idx[0] if len(idx) == 1 else idx
        price_comp = getattr(m, price_param)
        price = price_comp[key] if indexed_price else price_comp
        return price * getattr(m, var_name)[key]

    return rule


def define_cv_penalty_expressions(m):
    """Attach all `E_CV_*` penalty expressions and `E_CV_TOTAL_PENALTY` to `m`."""
    total_terms = []
    for spec in PENALTY_SPECS:
        sets = [getattr(m, s) for s in spec.index_sets]
        expr = pyo.Expression(
            *sets,
            rule=_make_penalty_rule(spec.var_name, spec.price_param, spec.indexed_price),
        )
        setattr(m, spec.expr_name, expr)
        total_terms.append(sum(expr.values()))

    m.E_CV_TOTAL_PENALTY = pyo.Expression(expr=sum(total_terms))
    return m


def get_cv_penalty_breakdown(m) -> list[dict]:
    """Return ordered `[{"name": expr_name, "value": total}, ...]` for every CV penalty."""
    return [
        {
            "name": spec.expr_name,
            "value": sum(e.expr() for e in getattr(m, spec.expr_name).values()),
        }
        for spec in PENALTY_SPECS
    ]
