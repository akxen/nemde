"""Fast formulation audit harness for hill-climbing NEMDE model updates.

Runs solver-free algebraic checks against NEMDE's published solution (FixedDemand
derivation, FCAS joint ramping and joint capacity constraints at NEMDE's targets),
plus an optional single-pass pinned-target LP solve (--pin) that reports the exact
non-zero V_CV* variables. Designed so an agent or developer can localize a
formulation mismatch in seconds before running full two-pass backtests.
"""

import glob
import json
import sys

import click

from nemde.case_builder import construct_cases
from nemde.file_service import LocalFileService
from nemde.io import get_generic_constraint_objects
from nemde.model import (
    construct_model,
    get_lower_slope_coefficient,
    get_upper_slope_coefficient,
)
from nemde.model_options import SolveOptions
from nemde.rpn import build_rpn_context, evaluate_generic_constraint_rhs
from nemde.run import SolveFailure, make_solver, solve_pass
from nemde.solution import get_nonzero_constraint_violations
from nemde.types import FCAS_SOLUTION_TARGET_FIELDS, CaseData, TradeType


def check_fixed_demand(
    casefile: dict, model, tol: float = 0.01, intervention: str = "0"
) -> dict:
    """Compare model E_REGION_FIXED_DEMAND against NEMDE's published @FixedDemand."""
    actual_by_region = {
        r["@RegionID"]: float(r["@FixedDemand"])
        for r in casefile["NEMSPDCaseFile"]["NemSpdOutputs"]["RegionSolution"]
        if str(r["@Intervention"]) == intervention
    }
    diffs = []
    max_err = 0.0
    for region_id in sorted(model.S_REGIONS):
        actual = actual_by_region[region_id]
        estimated = float(model.E_REGION_FIXED_DEMAND[region_id].expr())
        err = actual - estimated
        max_err = max(max_err, abs(err))
        if abs(err) > tol:
            diffs.append(
                {
                    "region_id": region_id,
                    "actual": round(actual, 4),
                    "estimated": round(estimated, 4),
                    "diff": round(err, 4),
                }
            )
    return {"passed": not diffs, "max_err": round(max_err, 5), "diffs": diffs}


def check_fcas_at_nemde_targets(
    casefile: dict, serialized_case: CaseData, tol: float = 0.05, intervention: str = "0"
) -> dict:
    """Evaluate FCAS joint ramping, joint capacity, and BDU SCADA constraints at NEMDE targets."""
    sol_by_id = {
        x["@TraderID"]: x
        for x in casefile["NEMSPDCaseFile"]["NemSpdOutputs"]["TraderSolution"]
        if str(x["@Intervention"]) == intervention
    }
    sc = serialized_case
    violations = []

    def _target(trader_id: str, trade_type: str) -> float:
        field = FCAS_SOLUTION_TARGET_FIELDS[TradeType(trade_type)]
        return float(sol_by_id[trader_id].get(field, 0.0))

    # 1. Joint ramping
    for trader_id in sc.S_TRADER_FCAS_JOINT_RAMPING_RAISE_GENERATOR_INDEX:
        e = float(sol_by_id[trader_id]["@EnergyTarget"])
        r5 = _target(trader_id, "R5RE")
        rhs = (
            sc.P_TRADER_EFFECTIVE_INITIAL_MW[trader_id]
            + sc.P_TRADER_SCADA_RAMP_UP_RATE[trader_id] / 12.0
        )
        if e + r5 - rhs > tol:
            violations.append(
                {
                    "constraint": "C_FCAS_JOINT_RAMPING_RAISE_GENERATOR",
                    "trader_id": trader_id,
                    "violation": round(e + r5 - rhs, 4),
                }
            )

    for trader_id in sc.S_TRADER_FCAS_JOINT_RAMPING_LOWER_GENERATOR_INDEX:
        e = float(sol_by_id[trader_id]["@EnergyTarget"])
        l5 = _target(trader_id, "L5RE")
        rhs = (
            sc.P_TRADER_EFFECTIVE_INITIAL_MW[trader_id]
            - sc.P_TRADER_SCADA_RAMP_DN_RATE[trader_id] / 12.0
        )
        if rhs - (e - l5) > tol:
            violations.append(
                {
                    "constraint": "C_FCAS_JOINT_RAMPING_LOWER_GENERATOR",
                    "trader_id": trader_id,
                    "violation": round(rhs - (e - l5), 4),
                }
            )

    for trader_id in sc.S_TRADER_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL_INDEX:
        e = float(sol_by_id[trader_id]["@EnergyTarget"])
        r5 = _target(trader_id, "R5RE")
        rhs = (
            sc.P_TRADER_EFFECTIVE_INITIAL_MW[trader_id]
            + sc.P_TRADER_SCADA_RAMP_UP_RATE[trader_id] / 12.0
        )
        if e + r5 - rhs > tol:
            violations.append(
                {
                    "constraint": "C_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL",
                    "trader_id": trader_id,
                    "violation": round(e + r5 - rhs, 4),
                }
            )

    for trader_id in sc.S_TRADER_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL_INDEX:
        e = float(sol_by_id[trader_id]["@EnergyTarget"])
        l5 = _target(trader_id, "L5RE")
        rhs = (
            sc.P_TRADER_EFFECTIVE_INITIAL_MW[trader_id]
            - sc.P_TRADER_SCADA_RAMP_DN_RATE[trader_id] / 12.0
        )
        if rhs - (e - l5) > tol:
            violations.append(
                {
                    "constraint": "C_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL",
                    "trader_id": trader_id,
                    "violation": round(rhs - (e - l5), 4),
                }
            )

    # 2. Joint capacity (upper and lower slopes across all 8 contingency services)
    upper_specs = [
        ("S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE_INDEX", "R5RE"),
        ("S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE_INDEX", None),
        ("S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE_INDEX", "L5RE"),
        ("S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE_INDEX", None),
        ("S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE_INDEX", "R5RE"),
        ("S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE_INDEX", None),
    ]
    for set_name, reg_type in upper_specs:
        for trader_id, trade_type in getattr(sc, set_name):
            e = float(sol_by_id[trader_id]["@EnergyTarget"])
            c = _target(trader_id, trade_type)
            reg = _target(trader_id, reg_type) if reg_type else 0.0
            emax = sc.P_TRADER_EFFECTIVE_ENABLEMENT_MAX[(trader_id, trade_type, None)]
            hbp = sc.P_TRADER_EFFECTIVE_HIGH_BREAKPOINT[(trader_id, trade_type, None)]
            mavail = sc.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[(trader_id, trade_type, None)]
            usc = get_upper_slope_coefficient(emax, hbp, mavail)
            viol = e + usc * c + reg - emax
            if viol > tol:
                violations.append(
                    {
                        "constraint": set_name,
                        "trader_id": trader_id,
                        "trade_type": trade_type,
                        "violation": round(viol, 4),
                    }
                )

    lower_specs = [
        ("S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE_INDEX", "L5RE"),
        ("S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE_INDEX", None),
        ("S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE_INDEX", "R5RE"),
        ("S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE_INDEX", None),
        ("S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE_INDEX", "L5RE"),
        ("S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE_INDEX", None),
    ]
    for set_name, reg_type in lower_specs:
        for trader_id, trade_type in getattr(sc, set_name):
            e = float(sol_by_id[trader_id]["@EnergyTarget"])
            c = _target(trader_id, trade_type)
            reg = _target(trader_id, reg_type) if reg_type else 0.0
            emin = sc.P_TRADER_EFFECTIVE_ENABLEMENT_MIN[(trader_id, trade_type, None)]
            lbp = sc.P_TRADER_EFFECTIVE_LOW_BREAKPOINT[(trader_id, trade_type, None)]
            mavail = sc.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[(trader_id, trade_type, None)]
            lsc = get_lower_slope_coefficient(emin, lbp, mavail)
            viol = emin - (e - lsc * c - reg)
            if viol > tol:
                violations.append(
                    {
                        "constraint": set_name,
                        "trader_id": trader_id,
                        "trade_type": trade_type,
                        "violation": round(viol, 4),
                    }
                )

    return {"passed": not violations, "count": len(violations), "violations": violations}


def check_rpn_rhs(
    casefile: dict, tol: float = 1e-3, intervention: str = "0"
) -> dict:
    """Compare RPN-evaluated generic constraint RHS values against ConstraintSolution/@RHS."""
    from nemde.io import get_case_parameters

    case_params = get_case_parameters(casefile)
    use_what_if = case_params.intervention == "1" and intervention == "0"

    # NEMDE publishes ConstraintSolution/@RHS for the winning SwitchRunBestStatus
    # run. When a Basslink switch run selected status 0 (from initial status 1),
    # evaluate SpdType="W" at that published switch status when auditing RHS values.
    raw_period_out = casefile["NEMSPDCaseFile"].get("NemSpdOutputs", {}).get("PeriodSolution")
    period_rows = (
        raw_period_out
        if isinstance(raw_period_out, list)
        else ([raw_period_out] if raw_period_out else [])
    )
    period_out = next(
        (p for p in period_rows if str(p.get("@Intervention", "0")) == intervention),
        period_rows[0] if period_rows else None,
    )
    best_status_raw = period_out.get("@SwitchRunBestStatus") if period_out else None
    switch_run_override = (
        float(best_status_raw)
        if best_status_raw is not None
        and int(best_status_raw) != case_params.switch_run_initial_status
        else None
    )

    scada_context = build_rpn_context(
        casefile, use_what_if=False, switch_run_override=switch_run_override
    )
    whatif_context = (
        build_rpn_context(
            casefile,
            use_what_if=True,
            region_rhs_demand=scada_context.region_fixed_demand,
            switch_run_override=switch_run_override,
        )
        if use_what_if
        else None
    )
    generic_constraints = get_generic_constraint_objects(casefile)
    scada_cache: dict[str, float] = {}
    whatif_cache: dict[str, float] = {}
    checked = 0
    max_err = 0.0
    mismatches = []
    for gc in generic_constraints:
        if gc.nemde_solution is None:
            continue
        if intervention == "0" and gc.intervention != "0":
            continue
        if whatif_context is not None and not gc.force_scada:
            estimated = evaluate_generic_constraint_rhs(
                gc, whatif_context, equation_cache=whatif_cache
            )
        else:
            estimated = evaluate_generic_constraint_rhs(
                gc, scada_context, equation_cache=scada_cache
            )
        actual = gc.nemde_solution.rhs_solution
        err = abs(estimated - actual)
        checked += 1
        max_err = max(max_err, err)
        if err > tol:
            mismatches.append(
                {
                    "constraint_id": gc.constraint_id,
                    "actual": round(actual, 5),
                    "estimated": round(estimated, 5),
                    "diff": round(estimated - actual, 5),
                }
            )
    return {
        "passed": not mismatches,
        "checked": checked,
        "mismatch_count": len(mismatches),
        "max_err": round(max_err, 6),
        "mismatches": mismatches,
    }


def audit_casefile(
    casefile: dict,
    pin: bool = False,
    solver_time_limit: int = 60,
    fixed_demand_tol: float = 0.01,
    fcas_tol: float = 0.05,
    check_rpn: bool = False,
    rpn_tol: float = 1e-3,
) -> dict:
    """Run fast algebraic checks (and optional pinned-target LP solve) on one casefile.

    Audits every run defined in the casefile (just ``"0"`` on non-intervention
    casefiles, or both ``"0"`` and ``"1"`` on intervention casefiles).
    """
    case_id = casefile["NEMSPDCaseFile"]["NemSpdInputs"]["Case"]["@CaseID"]
    raw_period_out = casefile["NEMSPDCaseFile"]["NemSpdOutputs"]["PeriodSolution"]
    period_rows = raw_period_out if isinstance(raw_period_out, list) else [raw_period_out]
    cases = construct_cases(data=casefile)

    run_reports = []
    for serialized_case in cases:
        intervention = serialized_case.P_INTERVENTION_STATUS
        period_out = next(
            (p for p in period_rows if str(p.get("@Intervention")) == intervention),
            period_rows[0],
        )
        nemde_viols = {
            k: float(v) for k, v in period_out.items() if "Violation" in k and float(v) > 0
        }

        opts = (
            SolveOptions(pin_trader_targets=True, pin_fcas_targets=True, tie_breaking=False)
            if pin
            else SolveOptions(tie_breaking=False)
        )
        model = construct_model(data=serialized_case, options=opts)

        fd_check = check_fixed_demand(
            casefile, model, tol=fixed_demand_tol, intervention=intervention
        )
        fcas_check = check_fcas_at_nemde_targets(
            casefile, serialized_case, tol=fcas_tol, intervention=intervention
        )

        report = {
            "casefile_id": case_id,
            "intervention": intervention,
            "nemde_period_violations": nemde_viols,
            "fixed_demand": fd_check,
            "fcas_algebraic": fcas_check,
            "passed": fd_check["passed"] and fcas_check["passed"],
        }

        if check_rpn:
            rpn_check = check_rpn_rhs(casefile, tol=rpn_tol, intervention=intervention)
            report["rpn_rhs"] = rpn_check
            report["passed"] = report["passed"] and rpn_check["passed"]

        if pin:
            opt, solver_options = make_solver(solver_time_limit)
            solver_options["loglevel"] = 0
            try:
                info = solve_pass(model, opt, solver_options, label="pinned-audit")
                cvs = get_nonzero_constraint_violations(model)
                report["pinned_solve"] = {
                    "status": "optimal",
                    "solve_seconds": info["solve_seconds"],
                    "constraint_violations": cvs,
                }
            except SolveFailure as exc:
                report["pinned_solve"] = {"status": "failed", "error": str(exc)}
                report["passed"] = False

        run_reports.append(report)

    if len(run_reports) == 1:
        return run_reports[0]

    return {
        **run_reports[0],
        "passed": all(r["passed"] for r in run_reports),
        "runs": run_reports,
    }


@click.command()
@click.argument("pattern")
@click.option("--max", "max_casefiles", default=10, show_default=True)
@click.option("--output-dir", default="data", show_default=True)
@click.option(
    "--check-rpn",
    is_flag=True,
    help="Compare RPN-evaluated generic constraint RHS values against ConstraintSolution/@RHS.",
)
@click.option(
    "--rpn-tol",
    default=1e-3,
    show_default=True,
    type=float,
    help="Max allowed absolute RHS error for --check-rpn.",
)
@click.option(
    "--pin",
    is_flag=True,
    help="Also run a single-pass LP solve with energy + FCAS targets pinned to NEMDE's "
    "values and list all non-zero V_CV* variables.",
)
@click.option("--solver-time-limit", default=60, show_default=True)
@click.option("--json", "as_json", is_flag=True, help="Emit machine-readable JSON to stdout.")
def main(
    pattern: str,
    max_casefiles: int,
    output_dir: str,
    check_rpn: bool,
    rpn_tol: float,
    pin: bool,
    solver_time_limit: int,
    as_json: bool,
):
    """Audit NEMDE casefiles for formulation mismatches (fast, solver-free by default)."""
    file_service = LocalFileService(params={"output_dir": output_dir})
    relative_paths = sorted(p.replace(f"{output_dir}/", "") for p in glob.glob(pattern))[
        :max_casefiles
    ]
    if not relative_paths:
        click.echo(f"No casefiles matched: {pattern}", err=True)
        sys.exit(1)

    reports = []
    for relative_path in relative_paths:
        casefile = file_service.load_artefact(relative_path=relative_path)
        rep = audit_casefile(
            casefile,
            pin=pin,
            solver_time_limit=solver_time_limit,
            check_rpn=check_rpn,
            rpn_tol=rpn_tol,
        )
        reports.append(rep)
        if not as_json:
            status = (
                click.style("PASS", fg="green") if rep["passed"] else click.style("FAIL", fg="red")
            )
            rpn_part = ""
            if check_rpn and "rpn_rhs" in rep:
                rc = rep["rpn_rhs"]
                rpn_part = (
                    f"  rpn_rhs={rc['checked'] - rc['mismatch_count']}/{rc['checked']}"
                    f" (max_err={rc['max_err']:.5f})"
                )
            click.echo(
                f"{rep['casefile_id']}  {status}  "
                f"fixed_demand_max_err={rep['fixed_demand']['max_err']:.4f} MW  "
                f"fcas_viols={rep['fcas_algebraic']['count']}"
                f"{rpn_part}"
            )
            if check_rpn and "rpn_rhs" in rep and rep["rpn_rhs"]["mismatches"]:
                for mm in rep["rpn_rhs"]["mismatches"][:10]:
                    click.echo(
                        f"    RHS {mm['constraint_id']}: est={mm['estimated']} "
                        f"act={mm['actual']} diff={mm['diff']}"
                    )
            if pin and "pinned_solve" in rep:
                ps = rep["pinned_solve"]
                if ps["status"] == "optimal":
                    cvs = ps["constraint_violations"]
                    click.echo(
                        f"  pinned ({ps['solve_seconds']}s): {len(cvs)} non-zero CVs  "
                        f"(NEMDE period viols: {rep['nemde_period_violations']})"
                    )
                    for cv in cvs[:10]:
                        click.echo(f"    {cv['var']}[{cv['index']}] = {cv['value']}")
                else:
                    click.echo(f"  pinned FAILED: {ps['error']}")

    n_passed = sum(r["passed"] for r in reports)
    if as_json:
        payload = {"passed": n_passed, "total": len(reports), "reports": reports}
        click.echo(json.dumps(payload, indent=2))
    else:
        click.echo(f"\nAudit overall: {n_passed}/{len(reports)} passed")
    sys.exit(0 if n_passed == len(reports) else 1)


if __name__ == "__main__":
    main()
