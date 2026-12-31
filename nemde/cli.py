"""Command-line entry points: `nemde-backtest` (model vs NEMDE) and
`nemde-solve` (solve and inspect, no comparison). A thin wrapper over
nemde.backtest and nemde.solution_report — argument parsing and terminal
output only, no comparison or reporting logic.
"""

import glob
import gzip
import json
import logging
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import click
from ulid import ULID

from nemde.backtest import (
    build_scorecard,
    compare_scorecards,
    load_cases_file,
    persist_backtest,
    run_backtest,
)
from nemde.file_service import LocalFileService
from nemde.io import normalize_casefile
from nemde.model_options import SolveOptions
from nemde.report import resolve_git_sha
from nemde.run import run_model
from nemde.solution_report import (
    build_solution_report,
    persist_solution,
    solution_context,
    solution_frames,
)


def _load_casefile_path(path: Path) -> dict:
    """Load and normalise a casefile from disk (supports .loaded/.xml/.json and .gz)."""
    raw = path.read_bytes()
    if path.name.endswith(".gz"):
        raw = gzip.decompress(raw)
    text = raw.decode("utf-8")
    if path.name.endswith(".json") or path.name.endswith(".json.gz"):
        return json.loads(text)
    return normalize_casefile(text)


def _resolve_casefile_paths(
    pattern: str | None,
    cases_file: str | None,
    max_casefiles: int | None,
) -> list[Path]:
    if not pattern and not cases_file:
        raise click.UsageError("Provide either a glob PATTERN or --cases-file PATH.")
    paths: list[Path] = []
    if cases_file:
        manifest_dir = Path(cases_file).resolve().parent
        for entry in load_cases_file(cases_file):
            candidate = Path(entry)
            if not candidate.is_absolute() and not candidate.exists():
                candidate = manifest_dir / entry
            paths.append(candidate)
    if pattern:
        paths.extend(Path(p) for p in sorted(glob.glob(pattern)))
    # Preserve order while deduplicating
    unique_paths = list(dict.fromkeys(paths))
    limit = max_casefiles if max_casefiles is not None else (None if cases_file else 10)
    return unique_paths[:limit] if limit is not None else unique_paths


def _run_one_backtest(args: tuple) -> tuple[str, dict, list[dict]]:
    """Worker entry point for parallel nemde-backtest runs."""
    (
        casefile_path,
        output_dir,
        git_sha,
        tolerance,
        obj_tolerance,
        energy_price_tolerance,
        fcas_price_tolerance,
        options,
        strip_outputs,
    ) = args
    run_id = str(ULID())
    file_service = LocalFileService(params={"output_dir": output_dir})
    data = _load_casefile_path(Path(casefile_path))
    backtest = run_backtest(
        casefile=data,
        run_id=run_id,
        git_sha=git_sha,
        tolerance=tolerance,
        obj_rel_tolerance=obj_tolerance,
        energy_price_tolerance=energy_price_tolerance,
        fcas_price_tolerance=fcas_price_tolerance,
        options=options,
        strip_outputs=strip_outputs,
    )
    persist_backtest(backtest=backtest, file_service=file_service)
    return run_id, backtest.result, backtest.summary.get("constraint_violations", [])


@click.command()
@click.argument("pattern", required=False, default=None)
@click.option(
    "--cases-file",
    default=None,
    type=click.Path(exists=True, dir_okay=False),
    help="Manifest file listing casefile paths (one per line, # comments allowed).",
)
@click.option(
    "--max",
    "max_casefiles",
    default=None,
    type=int,
    help=(
        "Maximum number of casefiles to run "
        "(defaults to 10 for glob patterns, all for --cases-file)."
    ),
)
@click.option(
    "--tolerance",
    default=0.1,
    show_default=True,
    help="Max allowed absolute error for MW quantities.",
)
@click.option(
    "--obj-tolerance",
    default=0.05,
    show_default=True,
    help="Max allowed relative error for objective function value.",
)
@click.option(
    "--energy-price-tolerance",
    default=1.0,
    show_default=True,
    help="Max allowed absolute error for energy price ($/MWh).",
)
@click.option(
    "--fcas-price-tolerance",
    default=1.0,
    show_default=True,
    help="Max allowed absolute error for regional FCAS prices ($/MW).",
)
@click.option(
    "--output-dir", default="data", show_default=True, help="Root directory for artefacts."
)
@click.option(
    "--strip-outputs",
    is_flag=True,
    help="Strip NemSpdOutputs before solving to prevent any leakage of published NEMDE outputs.",
)
@click.option(
    "--scorecard",
    "scorecard_path",
    default=None,
    type=click.Path(dir_okay=False),
    help="Write aggregate multi-casefile JSON scorecard to this path.",
)
@click.option(
    "--compare-baseline",
    "baseline_path",
    default=None,
    type=click.Path(exists=True, dir_okay=False),
    help="Compare run against a previously saved --scorecard JSON to flag regressions.",
)
@click.option(
    "--pin-trader-targets",
    is_flag=True,
    help="Pin trader energy targets to NEMDE's published values, then report which "
    "constraints are violated -- the primary diagnostic for localising a misformulation.",
)
@click.option(
    "--pin-fcas-targets",
    is_flag=True,
    help="Pin FCAS targets to NEMDE's published values. Combine with --pin-trader-targets "
    "to pin everything, then unpin progressively to isolate a constraint.",
)
@click.option(
    "--disable-constraint",
    "disable_constraints",
    multiple=True,
    metavar="NAME",
    help="Deactivate a constraint block by name, e.g. C_FCAS_JOINT_RAMPING_RAISE_"
    "BIDIRECTIONAL. Repeatable. Unknown names are an error, not a no-op.",
)
@click.option(
    "--no-tie-breaking", is_flag=True, help="Drop the price-tied energy tie-breaking constraints."
)
@click.option(
    "--solver-time-limit",
    default=SolveOptions.solver_time_limit,
    show_default=True,
    help="CBC time limit in seconds, per solve pass.",
)
@click.option(
    "--workers",
    default=1,
    show_default=True,
    type=click.IntRange(min=1),
    help="Number of parallel worker processes for batch backtesting.",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit a machine-readable JSON summary to stdout instead of formatted prose.",
)
@click.option(
    "-v",
    "--verbose",
    is_flag=True,
    help="Log model construction and solve timings, and stream CBC's solver log.",
)
def main(
    pattern: str | None,
    cases_file: str | None,
    max_casefiles: int | None,
    tolerance: float,
    obj_tolerance: float,
    energy_price_tolerance: float,
    fcas_price_tolerance: float,
    output_dir: str,
    strip_outputs: bool,
    scorecard_path: str | None,
    baseline_path: str | None,
    pin_trader_targets: bool,
    pin_fcas_targets: bool,
    disable_constraints: tuple[str, ...],
    no_tie_breaking: bool,
    solver_time_limit: int,
    workers: int,
    as_json: bool,
    verbose: bool,
):
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING, format="%(name)s: %(message)s"
    )

    if strip_outputs and (pin_trader_targets or pin_fcas_targets):
        raise click.UsageError("--strip-outputs cannot be combined with target pinning flags.")

    options = SolveOptions(
        pin_trader_targets=pin_trader_targets,
        pin_fcas_targets=pin_fcas_targets,
        disable_constraints=disable_constraints,
        tie_breaking=not no_tie_breaking,
        solver_time_limit=solver_time_limit,
        solver_log=verbose,
    )

    git_sha = resolve_git_sha()
    casefile_paths = _resolve_casefile_paths(pattern, cases_file, max_casefiles)

    if not casefile_paths:
        click.echo(f"No casefiles matched: {pattern or cases_file}", err=True)
        sys.exit(1)

    if not as_json:
        click.echo(
            f"\nRunning {len(casefile_paths)} casefile(s)  git={git_sha[:7] or 'unknown'}  "
            f"workers={workers}  strip_outputs={strip_outputs}  tolerance={tolerance}  "
            f"obj_tolerance={obj_tolerance:.0%}  energy_price_tolerance={energy_price_tolerance}  "
            f"fcas_price_tolerance={fcas_price_tolerance}\n"
        )

    def sym(ok: bool) -> str:
        return click.style("✓", fg="green") if ok else click.style("✗", fg="red")

    work_items = [
        (
            str(casefile_path),
            output_dir,
            git_sha,
            tolerance,
            obj_tolerance,
            energy_price_tolerance,
            fcas_price_tolerance,
            options,
            strip_outputs,
        )
        for casefile_path in casefile_paths
    ]

    if workers > 1 and len(work_items) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(work_items))) as pool:
            outcomes = list(pool.map(_run_one_backtest, work_items))
    else:
        outcomes = [_run_one_backtest(item) for item in work_items]

    results = []
    json_records = []
    for run_id, result, violations in outcomes:
        results.append(result)
        json_records.append({**result, "constraint_violations": violations})
        if as_json:
            continue

        verdict = (
            click.style("PASS", fg="green") if result["passed"] else click.style("FAIL", fg="red")
        )
        click.echo(f"\n{result['casefile_id']}")
        click.echo(f"  Run ID:       {run_id}")
        click.echo(f"  Region:       {sym(result['region'])} {result['region_max_err']:.4f} MW")
        click.echo(
            f"  Energy Price: {sym(result['energy_price'])} "
            f"{result['energy_price_max_err']:.4f} $/MWh"
        )
        click.echo(
            f"  FCAS Price:   {sym(result['fcas_price'])} "
            f"{result['fcas_price_max_err']:.4f} $/MW"
        )
        click.echo(f"  Trader:       {sym(result['trader'])} {result['trader_max_err']:.4f} MW")
        click.echo(
            f"  Interconnect: {sym(result['interconnect'])} {result['interconnect_max_err']:.4f} MW"
        )
        click.echo(f"  Objective:    {sym(result['objective'])} {result['obj_rel_diff']:.2%}")
        if violations:
            top_cv = ", ".join(
                f"{v['var']}[{v['index']}]={v['value']:.4f}" for v in violations[:5]
            )
            extra = f" (+{len(violations) - 5} more)" if len(violations) > 5 else ""
            click.echo(f"  CVs ({len(violations)}):      {top_cv}{extra}")
        click.echo(f"  Result:       {verdict}")

    scorecard = build_scorecard(json_records, git_sha=git_sha)
    baseline_diff = None
    if baseline_path:
        baseline = json.loads(Path(baseline_path).read_text(encoding="utf-8"))
        baseline_diff = compare_scorecards(baseline, scorecard)
        scorecard["baseline_diff"] = baseline_diff

    if scorecard_path:
        dest = Path(scorecard_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(scorecard, indent=2, default=float), encoding="utf-8")

    n_passed = scorecard["passed"]
    if as_json:
        click.echo(json.dumps(scorecard, indent=2, default=float))
    else:
        click.echo(
            f"\nOverall: {n_passed}/{len(results)} passed ({scorecard['pass_rate']:.1%})"
        )
        if baseline_diff:
            click.echo(
                f"Baseline diff ({baseline_diff['shared_cases']} shared): "
                f"+{len(baseline_diff['newly_passing'])} newly passing, "
                f"-{len(baseline_diff['newly_failing'])} newly failing"
            )
            if baseline_diff["newly_failing"]:
                click.echo(f"  Regressions: {', '.join(baseline_diff['newly_failing'])}")
            if baseline_diff["newly_passing"]:
                click.echo(f"  Fixed:       {', '.join(baseline_diff['newly_passing'])}")
        if scorecard_path:
            click.echo(f"Scorecard: {scorecard_path}")
        click.echo("")
    sys.exit(0 if n_passed == len(results) else 1)


@click.command()
@click.argument("pattern")
@click.option(
    "--max",
    "max_casefiles",
    default=10,
    show_default=True,
    help="Maximum number of casefiles to run.",
)
@click.option(
    "--output-dir", default="data", show_default=True, help="Root directory for artefacts."
)
@click.option(
    "--disable-constraint",
    "disable_constraints",
    multiple=True,
    metavar="NAME",
    help="Deactivate a constraint block by name. Repeatable. Unknown names are an error.",
)
@click.option(
    "--no-tie-breaking", is_flag=True, help="Drop the price-tied energy tie-breaking constraints."
)
@click.option(
    "--solver-time-limit",
    default=SolveOptions.solver_time_limit,
    show_default=True,
    help="CBC time limit in seconds, per solve pass.",
)
@click.option(
    "-v",
    "--verbose",
    is_flag=True,
    help="Log model construction and solve timings, and stream CBC's solver log.",
)
def solve_command(
    pattern: str,
    max_casefiles: int,
    output_dir: str,
    disable_constraints: tuple[str, ...],
    no_tie_breaking: bool,
    solver_time_limit: int,
    verbose: bool,
):
    """Solve casefiles and write the solution plus an HTML view of it.

    The backtest command's counterpart for an edited casefile: it never reads
    NemSpdOutputs' published solution, so nothing here depends on the casefile
    still describing the dispatch interval NEMDE actually ran.
    """

    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING, format="%(name)s: %(message)s"
    )

    options = SolveOptions(
        disable_constraints=disable_constraints,
        tie_breaking=not no_tie_breaking,
        solver_time_limit=solver_time_limit,
        solver_log=verbose,
    )

    git_sha = resolve_git_sha()
    file_service = LocalFileService(params={"output_dir": output_dir})

    relative_paths = sorted(p.replace(f"{output_dir}/", "") for p in glob.glob(pattern))[
        :max_casefiles
    ]

    if not relative_paths:
        click.echo(f"No casefiles matched: {pattern}", err=True)
        sys.exit(1)

    click.echo(f"\nSolving {len(relative_paths)} casefile(s)  git={git_sha[:7] or 'unknown'}\n")

    for relative_path in relative_paths:
        run_id = str(ULID())
        casefile = file_service.load_artefact(relative_path=relative_path)

        solution = run_model(casefile=casefile, options=options)
        context = solution_context(casefile)
        html_report = build_solution_report(
            solution=solution, context=context, run_id=run_id, git_sha=git_sha
        )
        run_dir = persist_solution(
            solution=solution,
            html_report=html_report,
            casefile_id=context["case_id"],
            run_id=run_id,
            file_service=file_service,
            frames=solution_frames(solution, context),
        )

        period = solution["PeriodSolution"]
        click.echo(f"\n{context['case_id']}  {context['period_id']}")
        click.echo(f"  Run ID:       {run_id}")
        click.echo(f"  Termination:  {solution['SolverInfo']['termination_condition']}")
        click.echo(f"  Objective:    {period['@TotalObjective']:,.2f}")
        click.echo(
            "  Prices:       "
            + "  ".join(
                f"{r['@RegionID']}={r['@EnergyPrice']:,.2f}"
                for r in sorted(solution["RegionSolution"], key=lambda i: i["@RegionID"])
            )
        )
        click.echo(f"  Report:       {output_dir}/output/{run_dir}/solution_report.html")

    click.echo("")


if __name__ == "__main__":
    main()
