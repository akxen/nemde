"""Library module: fast-start two-pass solve orchestration with OCD pricing rerun."""

import time
from dataclasses import replace

import pyomo.environ as pyo
from pyomo.opt import SolverStatus, TerminationCondition

from nemde.case_builder import construct_cases
from nemde.io import CasefileInput, normalize_casefile
from nemde.model import construct_model
from nemde.model_options import SolveOptions
from nemde.ocd import (
    RELAXABLE_CONSTRAINT_CATEGORY,
    compute_relaxed_rhs,
    is_ocd_condition,
    merge_ocd_pricing_solution,
)
from nemde.solution import (
    get_nonzero_constraint_violations,
    get_objective_breakdown,
    get_solution,
)
from nemde.types import CaseData


class SolveFailure(RuntimeError):
    """The solver did not return an optimal solution.

    Raised rather than returning stale variable values, which would otherwise be
    reported downstream as a disagreement with NEMDE rather than as a failure to
    solve -- an expensive confusion during an accuracy investigation.
    """


def make_solver(time_limit: int = SolveOptions.solver_time_limit):
    """Build the CBC solver used by both passes."""

    opt = pyo.SolverFactory("cbc", solver_io="lp")

    # This build of CBC has no ASL interface, so pyomo's CBC plugin reports
    # sos2=False (that flag only reflects whether CBC's *ASL/.nl* mode can
    # read SOS sets) and its LP writer refuses to emit the loss model's
    # native SOS2 constraint. CBC's own LP-format reader (-import) does
    # support an LP-format SOS section independent of ASL, so override the
    # advertised capability rather than switch solver_io.
    opt._capabilities.sos2 = True

    options = {
        "sec": time_limit,
        "loglevel": 2,
        # Absolute-only MIP gap (ratio=0.0): CBC terminates when
        # incumbent - bound <= max(allow, ratio * |incumbent|). On intervals
        # with large CV penalties ($500M-$1.1B+ objectives, e.g. 20261107038
        # and 20261107153), even ratio=1e-8 leaves $5-$11 of slack, letting CBC
        # stop on an adjacent suboptimal SOS2 interconnector loss segment.
        # Driving termination purely by allow=0.05 keeps the gap CV-scale invariant.
        "ratio": 0.0,
        "allow": 0.05,
        "integerT": 1e-5,
        "primalT": 1e-6,
        "dualT": 1e-6,
        # Avoid spending >90% of B&B simplex iterations strong-branching across
        # 500+ SOS2 columns during negative-price non-physical-loss intervals,
        # and branch the MNSP flow-direction binary before spatial SOS2 bisection.
        "strong": 0,
        "costStrategy": "01first",
    }
    return opt, options


def solve_pass(model, opt, options, label: str, tee: bool = False) -> dict:
    """Solve `model` in place and return {termination_condition, solver_status,
    solve_seconds} for it.

    Raises SolveFailure unless the solve terminated optimally. An infeasible,
    unbounded or time-limited solve leaves Pyomo holding whatever variable
    values it last had; extracting those and comparing them against NEMDE
    produces a plausible-looking but meaningless discrepancy.
    """

    t0 = time.time()
    results = opt.solve(model, tee=tee, options=options, keepfiles=False)
    elapsed = time.time() - t0

    condition = results.solver.termination_condition
    status = results.solver.status
    info = {
        "termination_condition": str(condition),
        "solver_status": str(status),
        "solve_seconds": round(elapsed, 3),
    }

    if condition != TerminationCondition.optimal or status != SolverStatus.ok:
        raise SolveFailure(
            f"{label} pass did not solve to optimality: "
            f"termination_condition={condition}, status={status}, "
            f"elapsed={elapsed:.1f}s (limit {options['sec']}s)"
        )

    return info


_FAST_START_PASS1_RAMP_MODES = (0, 1, 2)
_FCAS_JOINT_RAMPING_CONSTRAINTS = (
    "C_FCAS_JOINT_RAMPING_RAISE_GENERATOR",
    "C_FCAS_JOINT_RAMPING_RAISE_LOAD",
    "C_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL",
    "C_FCAS_JOINT_RAMPING_LOWER_GENERATOR",
    "C_FCAS_JOINT_RAMPING_LOWER_LOAD",
    "C_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL",
)


def _deactivate_fast_start_pass1_constraints(model) -> None:
    """Relax fast-start constraints for the Step-1 commitment solve.

    Per AEMO's Fast Start Inflexibility Profile two-pass procedure:
    - All dispatch inflexibility profile constraints are deactivated.
    - Energy ramp-rate and FCAS joint-ramping constraints are ignored for
      fast-start units starting the interval in Mode 0, 1, or 2 so that a
      synchronising or ramping fast-start unit (e.g. Mode 0/1/2) is evaluated
      at full offer availability and does not falsely trigger higher-priced
      offline fast-start units to commit.
    """
    model.C_TRADER_INFLEXIBILITY_PROFILE.deactivate()

    mode_012_units = {
        i
        for i in model.S_TRADER_FAST_START
        if i in model.P_TRADER_CURRENT_MODE.sparse_keys()
        and pyo.value(model.P_TRADER_CURRENT_MODE[i], exception=False)
        in _FAST_START_PASS1_RAMP_MODES
    }
    if not mode_012_units:
        return

    for i, j, _k in model.S_TRADER_ENERGY_OFFERS:
        if i not in mode_012_units:
            continue
        if (i, j) in model.C_TRADER_RAMP_UP_RATE:
            model.C_TRADER_RAMP_UP_RATE[i, j].deactivate()
        if (i, j) in model.C_TRADER_RAMP_DOWN_RATE:
            model.C_TRADER_RAMP_DOWN_RATE[i, j].deactivate()

    for cname in _FCAS_JOINT_RAMPING_CONSTRAINTS:
        con = getattr(model, cname, None)
        if con is None:
            continue
        for i in mode_012_units:
            if i in con:
                con[i].deactivate()


def solve_without_inflexibility_profile(model, options: SolveOptions) -> tuple[list, dict]:
    """First pass: solve with fast-start inflexibility-profile constraints and
    Mode 0/1/2 fast-start ramp-rate constraints deactivated, purely to discover
    which offline fast-start units come online. Those units' CurrentMode is then
    updated for the second pass.

    Note: There is sometimes a problem with CBC that makes it difficult to
    deactivate a constraint block (e.g. model.C_TRADER_INFLEXIBILITY_PROFILE)
    and then solve the model. Running inside Docker container seems to fix
    this issue for now.

    Returns (fast_start_units_coming_online, solver_info).
    """

    opt, solver_options = make_solver(options.solver_time_limit)

    _deactivate_fast_start_pass1_constraints(model)
    info = solve_pass(
        model,
        opt,
        solver_options,
        label="first (no inflexibility profile)",
        tee=options.solver_log,
    )

    starting = [
        i
        for i, j, k in model.S_TRADER_ENERGY_OFFERS
        if (i in model.S_TRADER_FAST_START)
        and (i in model.P_TRADER_CURRENT_MODE.sparse_keys())
        and (model.E_TRADER_TARGET[i, j].expr() > model.P_FAST_START_THRESHOLD.value)
        and (pyo.value(model.P_TRADER_CURRENT_MODE[i], exception=False) == 0)
    ]
    return starting, info


def solve_with_inflexibility_profile(model, starting, options: SolveOptions) -> dict:
    """Second pass: mark the units found by the first pass as starting, then
    solve with the inflexibility-profile constraints active. Returns solver_info.
    """

    opt, solver_options = make_solver(options.solver_time_limit)

    for i in starting:
        model.P_TRADER_CURRENT_MODE[i] = 1
        model.P_TRADER_CURRENT_MODE_TIME[i] = 0

    return solve_pass(
        model,
        opt,
        solver_options,
        label="second (with inflexibility profile)",
        tee=options.solver_log,
    )


SWITCH_RUN_OBJECTIVE_TOL = 1e-6


def _solve_dispatch(serialized_case: CaseData, options: SolveOptions) -> tuple:
    """Run the two-pass fast-start dispatch solve for a single ``CaseData``."""

    # Two full construct+solve passes are required, not one reused model: the
    # first solve (with inflexibility constraints deactivated) only determines
    # which fast-start units come online, which then changes CurrentMode/
    # CurrentModeTime inputs and reactivates a different constraint block for
    # the second solve. Rebuilding from serialized_case is simpler and more
    # robust than mutating model_1's active constraint set in place (see the
    # CBC deactivate/resolve caveat noted in the docstrings below).
    model_1 = construct_model(data=serialized_case, options=options)
    units_starting, info_1 = solve_without_inflexibility_profile(model=model_1, options=options)

    # Propagate pass-1 fast-start commitments into CaseData *before* constructing
    # model_2 (and any subsequent OCD rerun): C_TRADER_INFLEXIBILITY_PROFILE and
    # C_TRADER_RAMP_UP_RATE bake P_TRADER_CURRENT_MODE / P_TRADER_CURRENT_MODE_TIME
    # into their constraint expressions at construction time, so mutating the Pyomo
    # Param after construct_model() leaves starting units locked at 0 MW (mode 0).
    second_pass_case = (
        replace(
            serialized_case,
            P_TRADER_CURRENT_MODE={
                **serialized_case.P_TRADER_CURRENT_MODE,
                **{u: 1 for u in units_starting},
            },
            P_TRADER_CURRENT_MODE_TIME={
                **serialized_case.P_TRADER_CURRENT_MODE_TIME,
                **{u: 0.0 for u in units_starting},
            },
        )
        if units_starting
        else serialized_case
    )
    model_2 = construct_model(data=second_pass_case, options=options)
    info_2 = solve_with_inflexibility_profile(
        model=model_2, starting=units_starting, options=options
    )

    solution = get_solution(model=model_2)
    solution["ObjectiveBreakdown"] = get_objective_breakdown(model_2)
    solution["ConstraintViolations"] = get_nonzero_constraint_violations(model_2)

    dispatch_info = {
        "first_pass": info_1,
        "second_pass": info_2,
        "fast_start_units_starting": sorted(units_starting),
        "solve_seconds": round(info_1["solve_seconds"] + info_2["solve_seconds"], 3),
        "termination_condition": info_2["termination_condition"],
    }
    return solution, model_2, second_pass_case, units_starting, dispatch_info


def _solve_case(serialized_case: CaseData, options: SolveOptions) -> dict:
    """Solve a single pre-built NEMDE ``CaseData`` run (with fast-start,
    Basslink switch run, and OCD passes).
    """

    solution, model_2, second_pass_case, units_starting, dispatch_info = _solve_dispatch(
        serialized_case=serialized_case, options=options
    )

    initial_status = serialized_case.P_SWITCH_RUN_INITIAL_STATUS
    best_status = str(initial_status)
    solver_info = {
        **dispatch_info,
        "switch_run_initial_status": str(initial_status),
        "switch_run_best_status": best_status,
    }

    # Basslink Switch Run: when the frequency controller starts ON (status 1)
    # and switching SpdType="W" to 0 alters at least one generic constraint RHS,
    # NEMDE solves the switched-off dispatch as well and picks whichever run
    # achieves the strictly lower total objective.
    if (
        options.switch_run
        and initial_status == 1
        and serialized_case.P_GC_RHS_SWITCH_OFF is not None
    ):
        switch_off_case = replace(
            serialized_case,
            P_GC_RHS=serialized_case.P_GC_RHS_SWITCH_OFF,
            P_GC_RHS_SWITCH_OFF=None,
        )
        (
            alt_solution,
            alt_model_2,
            alt_second_pass_case,
            alt_units_starting,
            alt_info,
        ) = _solve_dispatch(serialized_case=switch_off_case, options=options)

        init_obj = float(solution["PeriodSolution"]["@TotalObjective"])
        alt_obj = float(alt_solution["PeriodSolution"]["@TotalObjective"])
        total_seconds = round(dispatch_info["solve_seconds"] + alt_info["solve_seconds"], 3)
        switch_run_info = {
            "initial_objective": init_obj,
            "switch_off_objective": alt_obj,
            "initial_pass": dispatch_info,
            "switch_off_pass": alt_info,
        }

        if alt_obj < init_obj - SWITCH_RUN_OBJECTIVE_TOL:
            solution = alt_solution
            model_2 = alt_model_2
            second_pass_case = alt_second_pass_case
            units_starting = alt_units_starting
            best_status = "0"
            winning_info = alt_info
        else:
            winning_info = dispatch_info

        solver_info = {
            **winning_info,
            "switch_run_initial_status": str(initial_status),
            "switch_run_best_status": best_status,
            "switch_run": switch_run_info,
            "solve_seconds": total_seconds,
        }

    solution["PeriodSolution"]["@SwitchRunBestStatus"] = best_status

    relaxable_ids = {
        cid
        for cid, category in second_pass_case.P_GC_CATEGORY.items()
        if category == RELAXABLE_CONSTRAINT_CATEGORY
    }
    if not (options.pin_trader_targets or options.pin_fcas_targets) and is_ocd_condition(
        solution,
        mpc=second_pass_case.P_CVF_VOLL,
        mfp=second_pass_case.P_CVF_MPF,
        relaxable_ids=relaxable_ids,
    ):
        relaxed = compute_relaxed_rhs(
            model=model_2,
            original_rhs=second_pass_case.P_GC_RHS,
            categories=second_pass_case.P_GC_CATEGORY,
        )
        if relaxed:
            ocd_case = replace(
                second_pass_case,
                P_GC_RHS={**second_pass_case.P_GC_RHS, **relaxed},
            )
            model_ocd = construct_model(data=ocd_case, options=options)
            info_ocd = solve_with_inflexibility_profile(
                model=model_ocd, starting=units_starting, options=options
            )
            ocd_sol = get_solution(model=model_ocd)
            solution = merge_ocd_pricing_solution(solution, ocd_sol, relaxed)
            solver_info["ocd_pass"] = info_ocd
            solver_info["ocd_status"] = "OCD"
            solver_info["ocd_relaxed_constraints"] = sorted(relaxed)
            solver_info["solve_seconds"] = round(
                solver_info["solve_seconds"] + info_ocd["solve_seconds"], 3
            )

    solution["SolverInfo"] = solver_info
    return solution


def _merge_intervention_solutions(pricing_sol: dict, physical_sol: dict) -> dict:
    """Combine pricing (`@Intervention="0"`) and physical (`@Intervention="1"`) runs
    into the dual-run shape published by NEMDE ``NemSpdOutputs``.
    """

    merged: dict = {
        "CaseSolution": {
            **physical_sol["CaseSolution"],
            "@InterventionStatus": "1",
        },
        "PeriodSolution": [pricing_sol["PeriodSolution"], physical_sol["PeriodSolution"]],
        "RegionSolution": pricing_sol["RegionSolution"] + physical_sol["RegionSolution"],
        "TraderSolution": pricing_sol["TraderSolution"] + physical_sol["TraderSolution"],
        "InterconnectorSolution": (
            pricing_sol["InterconnectorSolution"] + physical_sol["InterconnectorSolution"]
        ),
        "ConstraintSolution": (
            pricing_sol["ConstraintSolution"] + physical_sol["ConstraintSolution"]
        ),
        "ObjectiveBreakdown": physical_sol["ObjectiveBreakdown"],
        "ConstraintViolations": (
            pricing_sol["ConstraintViolations"] + physical_sol["ConstraintViolations"]
        ),
        "SolverInfo": {
            "intervention": True,
            "pricing_run": pricing_sol["SolverInfo"],
            "physical_run": physical_sol["SolverInfo"],
            "solve_seconds": round(
                pricing_sol["SolverInfo"]["solve_seconds"]
                + physical_sol["SolverInfo"]["solve_seconds"],
                3,
            ),
            "termination_condition": physical_sol["SolverInfo"]["termination_condition"],
        },
    }
    if pricing_sol["CaseSolution"].get("@CaseSubType") == "OCD":
        merged["CaseSolution"]["@CaseSubType"] = "OCD"
        merged["OCDRelaxations"] = pricing_sol["OCDRelaxations"]
        merged["OCDConstraintSolution"] = pricing_sol["OCDConstraintSolution"]
    return merged


def run_model(casefile, options: SolveOptions | None = None):
    """Construct and solve every run defined in one casefile.

    Non-intervention casefiles run a single ``@Intervention="0"`` solve.
    Intervention casefiles (``Case/@Intervention="True"`` or containing any
    ``@Intervention="1"`` generic constraint) solve both ``@Intervention="0"``
    (what-if pricing) and ``@Intervention="1"`` (physical dispatch) and return
    the combined dual-run solution matching ``NemSpdOutputs``.

    Parameters
    ----------
    casefile : dict
        xmltodict-shaped NEMDE casefile, as produced by casefile_io.normalize_casefile.
    options : SolveOptions, optional
        Debugging/solver switches -- target pinning, constraint disabling, time
        limit. See nemde/model_options.py.

    Returns
    -------
    dict
        NEMDE-shaped solution, plus a "SolverInfo" key carrying each pass's
        termination condition and wall-time.
    """

    options = options or SolveOptions()
    solutions = [
        _solve_case(serialized_case=case, options=options)
        for case in construct_cases(data=casefile)
    ]
    if len(solutions) == 1:
        return solutions[0]
    return _merge_intervention_solutions(solutions[0], solutions[1])


def solve(casefile: CasefileInput, options: SolveOptions | None = None) -> dict:
    """Normalize a raw XML/JSON casefile and run the model."""

    return run_model(casefile=normalize_casefile(casefile), options=options)
