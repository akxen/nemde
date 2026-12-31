"""
Serializer used to extract solution from Pyomo model and convert to JSON
"""

import pyomo.environ as pyo

from nemde.model.penalties import get_cv_penalty_breakdown
from nemde.types import (
    FCAS_SOLUTION_PRICE_FIELDS,
    FCAS_TRADE_TYPES,
    TRADER_TYPE_ENERGY_OFFER,
    TraderType,
)


def get_region_total_dispatch(m, region_id, trade_type):
    """
    Compute total dispatch in a given region rounded to two decimal places
    """

    total = sum(
        m.E_TRADER_TARGET[i, j].expr()
        for i, j in m.S_TRADER_TOTAL_OFFERS
        if (j == trade_type) and (m.P_TRADER_REGION[i] == region_id)
    )

    return total


def get_region_fcas_price(model, region_id, trade_type) -> float:
    """Return the regional FCAS clearing price ($/MW).

    Reads the dual of C_REGION_VARIABLE_LINK[region_id, trade_type], which
    equals the total shadow price of all binding FCAS/generic constraints
    affecting this region and service (weighted by each constraint's factor).
    It acts as the FCAS equivalent of C_POWER_BALANCE for energy.

    If (region_id, trade_type) has no link constraint (absent from
    S_GC_REGION_VARS), no generic constraint applies to it and it clears at 0.0.
    """

    if (region_id, trade_type) in model.C_REGION_VARIABLE_LINK:
        price = float(model.dual[model.C_REGION_VARIABLE_LINK[region_id, trade_type]])
        # Normalize IEEE-754 -0.0 from the solver to 0.0
        return 0.0 if price == 0.0 else price
    return 0.0


def get_trader_dispatch_target(model, trader_id, trade_type):
    """
    Extract dispatch target for a given unit. Return 0 trade_type doesn't
    exist for a given trader_id
    """

    if (trader_id, trade_type) in model.E_TRADER_TARGET.keys():
        return model.E_TRADER_TARGET[trader_id, trade_type].expr()
    else:
        return 0.0


def get_energy_offer(model, trader_id):
    """Get energy offer"""
    raw_type = model.P_TRADER_TYPE[trader_id]
    try:
        return TRADER_TYPE_ENERGY_OFFER[TraderType(raw_type)].value
    except (KeyError, ValueError) as exc:
        raise LookupError("P_TRADER_TYPE not recognised:", raw_type) from exc


def get_trader_violation(model, trader_id, trade_type):
    """Get trader violation"""

    if (trader_id, trade_type) in model.S_TRADER_TOTAL_OFFERS:
        return sum(
            model.V_CV_TRADER_OFFER[i, j, k, b].value
            for i, j, k in model.S_TRADER_OFFERS
            for b in range(1, 11)
            if (i == trader_id) and (j == trade_type)
        )
    else:
        return 0.0


def get_constraint_deficit(model, constraint_id):
    """Get constraint ID"""

    if model.P_GC_TYPE[constraint_id] == "EQ":
        return model.V_CV_RHS[constraint_id].value + model.V_CV_LHS[constraint_id].value
    elif model.P_GC_TYPE[constraint_id] in ["LE", "GE"]:
        return model.V_CV[constraint_id].value
    else:
        raise LookupError("Unrecognised constraint type:", model.P_GC_TYPE[constraint_id])


def get_total_uigf_violation(model):
    """Total UIGF violation for semi-scheduled plant"""

    return sum(v.value for v in model.V_CV_TRADER_UIGF_SURPLUS.values())


def get_total_interconnector_violation(model):
    """Total interconnector violation"""

    # Total forward and reverse interconnector violation
    forward = sum(v.value for v in model.V_CV_INTERCONNECTOR_FORWARD.values())
    reverse = sum(v.value for v in model.V_CV_INTERCONNECTOR_REVERSE.values())

    return forward + reverse


def get_total_generic_constraint_violation(model):
    """Get total generic constraint violation"""

    equality_lhs = sum(v.value for v in model.V_CV_LHS.values())
    equality_rhs = sum(v.value for v in model.V_CV_RHS.values())
    violation = sum(v.value for v in model.V_CV.values())

    return equality_lhs + equality_rhs + violation


def get_total_ramp_rate_violation(model):
    """Total ramp rate violation"""

    ramp_up = sum(v.value for v in model.V_CV_TRADER_RAMP_UP.values())
    ramp_dn = sum(v.value for v in model.V_CV_TRADER_RAMP_DOWN.values())

    return ramp_up + ramp_dn


def get_total_unit_mw_capacity_violation(model):
    """Total MW capacity violation for dispatchable plant"""

    return sum(v.value for v in model.V_CV_TRADER_CAPACITY.values())


def get_total_fast_start_violation(model):
    """Total fast start unit profile violation"""

    lhs = sum(v.value for v in model.V_CV_TRADER_INFLEXIBILITY_PROFILE_LHS.values())
    rhs = sum(v.value for v in model.V_CV_TRADER_INFLEXIBILITY_PROFILE_RHS.values())
    profile = sum(v.value for v in model.V_CV_TRADER_INFLEXIBILITY_PROFILE.values())

    return lhs + rhs + profile


def get_total_mnsp_ramp_rate_violation(model):
    """Get total MNSP ramp rate violation"""

    ramp_up = sum(v.value for v in model.V_CV_MNSP_RAMP_UP.values())
    ramp_down = sum(v.value for v in model.V_CV_MNSP_RAMP_DOWN.values())

    return ramp_up + ramp_down


def get_total_mnsp_offer_violation(model):
    """Get total MNSP offer violation"""

    return sum(v.value for v in model.V_CV_MNSP_OFFER.values())


def get_total_mnsp_capacity_violation(model):
    """Get total MNSP capacity violation"""

    return sum(v.value for v in model.V_CV_MNSP_CAPACITY.values())


def get_constraint_solution(model, constraint_id):
    """Extract generic constraint solution"""

    output = {
        "@ConstraintID": constraint_id,
        # "@Version": "20200817000000_1",
        # "@PeriodID": "2020-11-01T04:05:00+10:00",
        "@CaseID": model.P_CASE_ID.value,  # Not in NEMDE solution
        "@Intervention": model.P_INTERVENTION_STATUS.value,
        "@RHS": model.P_GC_RHS[constraint_id],
        # "@MarginalValue": "0",
        "@Deficit": get_constraint_deficit(model=model, constraint_id=constraint_id),
    }

    return output


def get_trader_solution(model, trader_id):
    """Extract solution for a given trader"""

    # Energy offer target
    energy_offer = get_energy_offer(model=model, trader_id=trader_id)
    energy_target = get_trader_dispatch_target(
        model=model, trader_id=trader_id, trade_type=energy_offer
    )

    # FCAS targets
    fcas = {
        i.value: get_trader_dispatch_target(model=model, trader_id=trader_id, trade_type=i.value)
        for i in FCAS_TRADE_TYPES
    }

    # FCAS violation
    violation = {
        i.value: get_trader_violation(model=model, trader_id=trader_id, trade_type=i.value)
        for i in FCAS_TRADE_TYPES
    }

    trader_solution = {
        "@TraderID": trader_id,
        # "@PeriodID": "2020-11-01T04:05:00+10:00",
        "@CaseID": model.P_CASE_ID.value,  # Not in NEMDE solution
        "@Intervention": model.P_INTERVENTION_STATUS.value,
        "@EnergyTarget": energy_target,
        "@R1Target": fcas["R1SE"],
        "@R6Target": fcas["R6SE"],
        "@R60Target": fcas["R60S"],
        "@R5Target": fcas["R5MI"],
        "@R5RegTarget": fcas["R5RE"],
        "@L1Target": fcas["L1SE"],
        "@L6Target": fcas["L6SE"],
        "@L60Target": fcas["L60S"],
        "@L5Target": fcas["L5MI"],
        "@L5RegTarget": fcas["L5RE"],
        # "@R6Price": "0",
        # "@R60Price": "0",
        # "@R5Price": "0",
        # "@R5RegPrice": "0",
        # "@L6Price": "0",
        # "@L60Price": "0",
        # "@L5Price": "0",
        # "@L5RegPrice": "0",
        "@R6Violation": violation["R6SE"],
        "@R60Violation": violation["R60S"],
        "@R5Violation": violation["R5MI"],
        "@R5RegViolation": violation["R5RE"],
        "@L6Violation": violation["L6SE"],
        "@L60Violation": violation["L60S"],
        "@L5Violation": violation["L5MI"],
        "@L5RegViolation": violation["L5RE"],
    }

    # Ramp rate information - not included for all traders
    if trader_id in model.P_TRADER_EFFECTIVE_RAMP_UP_RATE.keys():
        ramp_rates = {
            "@RampUpRate": model.P_TRADER_EFFECTIVE_RAMP_UP_RATE[trader_id],
            "@RampDnRate": model.P_TRADER_EFFECTIVE_RAMP_DN_RATE[trader_id],
            # "@RampPrice": "0",
            # "@RampDeficit": "0"
        }

    else:
        ramp_rates = {}

    # Fast start mode information - not included for all traders
    fs_mode = (
        pyo.value(model.P_TRADER_CURRENT_MODE[trader_id], exception=False)
        if trader_id in model.P_TRADER_CURRENT_MODE.keys()
        else None
    )
    if fs_mode is not None:
        fast_start = {
            "@FSTargetMode": fs_mode,
        }
    else:
        fast_start = {}

    return {**trader_solution, **ramp_rates, **fast_start}


def get_region_solution(model, region_id):
    """Extract solution for a given region"""

    dispatched_generation = model.E_REGION_DISPATCHED_GENERATION[region_id].expr()
    dispatched_load = model.E_REGION_DISPATCHED_LOAD[region_id].expr()
    fixed_demand = model.E_REGION_FIXED_DEMAND[region_id].expr()
    net_export = model.E_REGION_NET_EXPORT[region_id].expr()
    surplus_generation = model.V_CV_REGION_GENERATION_SURPLUS[region_id].value
    cleared_demand = model.E_REGION_CLEARED_DEMAND[region_id].expr()

    energy_price = model.dual[model.C_POWER_BALANCE[region_id]]

    # Total FCAS dispatch in each region
    trade_types = [
        "R1SE",
        "R6SE",
        "R60S",
        "R5MI",
        "R5RE",
        "L1SE",
        "L6SE",
        "L60S",
        "L5MI",
        "L5RE",
    ]
    fcas = {
        i: get_region_total_dispatch(m=model, region_id=region_id, trade_type=i)
        for i in trade_types
    }

    fcas_prices = {
        field: get_region_fcas_price(model=model, region_id=region_id, trade_type=trade_type.value)
        for trade_type, field in FCAS_SOLUTION_PRICE_FIELDS.items()
    }

    output = {
        "@RegionID": region_id,
        "@CaseID": model.P_CASE_ID.value,  # Not in NEMDE solution
        "@Intervention": model.P_INTERVENTION_STATUS.value,
        "@EnergyPrice": energy_price,
        "@DispatchedGeneration": dispatched_generation,
        "@DispatchedLoad": dispatched_load,
        "@FixedDemand": fixed_demand,
        "@NetExport": net_export,
        "@SurplusGeneration": surplus_generation,
        "@R1Dispatch": fcas["R1SE"],
        "@R6Dispatch": fcas["R6SE"],
        "@R60Dispatch": fcas["R60S"],
        "@R5Dispatch": fcas["R5MI"],
        "@R5RegDispatch": fcas["R5RE"],
        "@L1Dispatch": fcas["L1SE"],
        "@L6Dispatch": fcas["L6SE"],
        "@L60Dispatch": fcas["L60S"],
        "@L5Dispatch": fcas["L5MI"],
        "@L5RegDispatch": fcas["L5RE"],
        **fcas_prices,
        "@ClearedDemand": cleared_demand,
    }

    return output


def get_interconnector_solution(model, interconnector_id):
    """Extract interconnector solution"""

    flow = model.V_GC_INTERCONNECTOR[interconnector_id].value
    losses = model.V_LOSS[interconnector_id].value
    deficit = model.V_CV_INTERCONNECTOR_REVERSE[interconnector_id].value

    output = {
        "@InterconnectorID": interconnector_id,
        # "@PeriodID": "2020-11-01T04:05:00+10:00",
        "@CaseID": model.P_CASE_ID.value,  # Not in NEMDE solution
        "@Intervention": model.P_INTERVENTION_STATUS.value,
        "@Flow": flow,
        "@Losses": losses,
        "@Deficit": deficit,
        # "@Price": "0",
        # "@IdealLosses": "-0.59167",
        # "@NPLExists": "0",
        # "@InterRegionalLossFactor": "0.989524"
    }

    return output


def get_case_solution(model):
    """Extract case solution attributes"""

    interconnector_violation = get_total_interconnector_violation(model=model)
    generic_constraint_violation = get_total_generic_constraint_violation(model=model)
    ramp_rate_violation = get_total_ramp_rate_violation(model=model)
    unit_mw_capacity_violation = get_total_unit_mw_capacity_violation(model=model)
    fast_start_violation = get_total_fast_start_violation(model=model)
    uigf_violation = get_total_uigf_violation(model=model)

    output = {
        # "@SolverStatus": "0",
        # "@Terminal": "NORREWMDS1A",
        "@InterventionStatus": model.P_INTERVENTION_STATUS.value,
        # "@SolverVersion": "3.3.15",
        # "@NPLStatus": "0",
        # "@TotalObjective": "-42158401.095",
        # "@TotalAreaGenViolation": "0",
        "@TotalInterconnectorViolation": interconnector_violation,
        "@TotalGenericViolation": generic_constraint_violation,
        "@TotalRampRateViolation": ramp_rate_violation,
        "@TotalUnitMWCapacityViolation": unit_mw_capacity_violation,
        # "@TotalEnergyConstrViolation": "0",
        # "@TotalEnergyOfferViolation": "0",
        # "@TotalASProfileViolation": "0",
        "@TotalFastStartViolation": fast_start_violation,
        # "@NumberOfDegenerateLPsSolved": "0",
        "@TotalUIGFViolation": uigf_violation,
        # "@OCD_Status": "Not_OCD"
    }

    return output


def get_period_solution(model):
    """Extract period solution"""

    objective = model.OBJECTIVE.expr()
    interconnector_violation = get_total_interconnector_violation(model=model)
    generic_constraint_violation = get_total_generic_constraint_violation(model=model)
    ramp_rate_violation = get_total_ramp_rate_violation(model=model)
    unit_mw_capacity_violation = get_total_unit_mw_capacity_violation(model=model)
    fast_start_violation = get_total_fast_start_violation(model=model)
    mnsp_ramp_rate_violation = get_total_mnsp_ramp_rate_violation(model=model)
    mnsp_offer_violation = get_total_mnsp_offer_violation(model=model)
    mnsp_capacity_violation = get_total_mnsp_capacity_violation(model=model)
    uigf_violation = get_total_uigf_violation(model=model)

    output = {
        # "@PeriodID": "2020-11-01T04:05:00+10:00",
        "@CaseID": model.P_CASE_ID.value,  # Not in NEMDE solution
        "@Intervention": model.P_INTERVENTION_STATUS.value,
        # "@SwitchRunBestStatus": "1",
        "@TotalObjective": objective,
        # "@SolverStatus": "0",
        # "@NPLStatus": "0",
        # "@TotalAreaGenViolation": "0",
        "@TotalInterconnectorViolation": interconnector_violation,
        "@TotalGenericViolation": generic_constraint_violation,
        "@TotalRampRateViolation": ramp_rate_violation,
        "@TotalUnitMWCapacityViolation": unit_mw_capacity_violation,
        # "@TotalEnergyConstrViolation": "0",
        # "@TotalEnergyOfferViolation": "0",
        # "@TotalASProfileViolation": "0",
        "@TotalFastStartViolation": fast_start_violation,
        "@TotalMNSPRampRateViolation": mnsp_ramp_rate_violation,
        "@TotalMNSPOfferViolation": mnsp_offer_violation,
        "@TotalMNSPCapacityViolation": mnsp_capacity_violation,
        "@TotalUIGFViolation": uigf_violation,
    }

    return output


def get_solution(model):
    """Extract model solution solution"""

    output = {
        "CaseSolution": get_case_solution(model=model),
        "PeriodSolution": get_period_solution(model=model),
        "RegionSolution": [get_region_solution(model=model, region_id=i) for i in model.S_REGIONS],
        "TraderSolution": [get_trader_solution(model=model, trader_id=i) for i in model.S_TRADERS],
        "InterconnectorSolution": [
            get_interconnector_solution(model=model, interconnector_id=i)
            for i in model.S_INTERCONNECTORS
        ],
        "ConstraintSolution": [
            get_constraint_solution(model=model, constraint_id=i)
            for i in model.S_GENERIC_CONSTRAINTS
        ],
    }

    return output


def get_objective_breakdown(m) -> list[dict]:
    """Term-by-term decomposition of the solved objective: the trader/MNSP cost
    functions and every constraint-violation penalty expression, evaluated at the
    solution.

    Returned as structured data on the solution dict rather than written to a CSV,
    so it can be diffed across runs and read by the objective-gap investigation
    without re-parsing a file. (This used to write a timestamped CSV into a
    hard-coded, CWD-relative data/debug/ on every single solve.)
    """

    return [
        {"name": "OBJECTIVE", "value": m.OBJECTIVE.expr()},
        {
            "name": "E_TRADER_COST_FUNCTION",
            "value": sum(m.E_TRADER_COST_FUNCTION[t].expr() for t in m.S_TRADER_OFFERS),
        },
        {
            "name": "E_MNSP_COST_FUNCTION",
            "value": sum(m.E_MNSP_COST_FUNCTION[t].expr() for t in m.S_MNSP_OFFERS),
        },
        *get_cv_penalty_breakdown(m),
    ]


def get_nonzero_constraint_violations(m, tol: float = 1e-4) -> list[dict]:
    """Return every active V_CV* variable with |value| > tol, sorted descending.

    Unlike get_objective_breakdown() (which aggregates penalties by constraint
    family), this pinpoints the exact variable and entity index (e.g.
    V_CV_TRADER_RAMP_UP[SWAN_E]) violating a constraint -- essential when
    diagnosing misformulations with --pin-trader-targets / --pin-fcas-targets.
    """
    import pyomo.environ as pyo

    violations = []
    for var in m.component_objects(pyo.Var, active=True):
        if not var.name.startswith("V_CV"):
            continue
        for idx, vardata in var.items():
            val = pyo.value(vardata, exception=False)
            if val is not None and abs(val) > tol:
                violations.append(
                    {
                        "var": var.name,
                        "index": list(idx) if isinstance(idx, tuple) else idx,
                        "value": round(float(val), 6),
                    }
                )
    violations.sort(key=lambda item: abs(item["value"]), reverse=True)
    return violations
