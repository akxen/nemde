"""Unit tests for the local backtest harness (strip_outputs, evaluate_solution, scorecards, CLI)."""

import gzip
import json

import pytest
from click.testing import CliRunner

from nemde.backtest import (
    build_scorecard,
    compare_scorecards,
    evaluate_solution,
    load_cases_file,
    run_backtest,
    strip_casefile_outputs,
)
from nemde.cli import _load_casefile_path, _resolve_casefile_paths, main
from nemde.model_options import SolveOptions


def _synthetic_casefile_and_solution() -> tuple[dict, dict]:
    region_out = {
        "@RegionID": "NSW1",
        "@Intervention": "0",
        "@EnergyPrice": "50.0",
        "@FixedDemand": "7000.0",
        "@NetExport": "100.0",
        "@SurplusGeneration": "0.0",
        "@R1Dispatch": "0.0",
        "@R6Dispatch": "10.0",
        "@R60Dispatch": "20.0",
        "@R5Dispatch": "30.0",
        "@R5RegDispatch": "40.0",
        "@L1Dispatch": "0.0",
        "@L6Dispatch": "5.0",
        "@L60Dispatch": "15.0",
        "@L5Dispatch": "25.0",
        "@L5RegDispatch": "35.0",
        "@R1Price": "0.25",
        "@R6Price": "0.30",
        "@R60Price": "0.15",
        "@R5Price": "0.10",
        "@R5RegPrice": "9.20",
        "@L1Price": "0.05",
        "@L6Price": "0.10",
        "@L60Price": "0.28",
        "@L5Price": "0.09",
        "@L5RegPrice": "0.18",
    }
    ic_out = {
        "@InterconnectorID": "NSW1-QLD1",
        "@Intervention": "0",
        "@Flow": "100.0",
        "@Losses": "2.5",
        "@Deficit": "0.0",
    }
    trader_out = {
        "@TraderID": "BW01",
        "@Intervention": "0",
        "@EnergyTarget": "500.0",
        "@R1Target": "0.0",
        "@R6Target": "10.0",
        "@R60Target": "20.0",
        "@R5Target": "30.0",
        "@R5RegTarget": "40.0",
        "@L1Target": "0.0",
        "@L6Target": "5.0",
        "@L60Target": "15.0",
        "@L5Target": "25.0",
        "@L5RegTarget": "35.0",
        "@R6Violation": "0.0",
        "@R60Violation": "0.0",
        "@R5Violation": "0.0",
        "@R5RegViolation": "0.0",
        "@L6Violation": "0.0",
        "@L60Violation": "0.0",
        "@L5Violation": "0.0",
        "@L5RegViolation": "0.0",
    }
    period_out = {
        "@Intervention": "0",
        "@TotalObjective": "100000.0",
        "@TotalRampRateViolation": "0.0",
        "@TotalUnitMWCapacitySurplusViolation": "0.0",
        "@TotalUnitMWCapacityDeficitViolation": "0.0",
    }

    casefile = {
        "NEMSPDCaseFile": {
            "NemSpdInputs": {"Case": {"@CaseID": "20251130001"}},
            "NemSpdOutputs": {
                "PeriodSolution": period_out,
                "RegionSolution": [region_out],
                "InterconnectorSolution": [ic_out],
                "TraderSolution": [trader_out],
            },
        }
    }
    solution = {
        "PeriodSolution": dict(period_out),
        "RegionSolution": [
            {
                **region_out,
                "@ClearedDemand": "7000.0",
                "@DispatchedGeneration": "7100.0",
                "@DispatchedLoad": "0.0",
            }
        ],
        "InterconnectorSolution": [dict(ic_out)],
        "TraderSolution": [dict(trader_out)],
        "SolverInfo": {"termination_condition": "optimal", "solve_seconds": 1.25},
    }
    return casefile, solution


def test_strip_casefile_outputs_removes_outputs_without_mutating_original():
    casefile, _ = _synthetic_casefile_and_solution()
    stripped = strip_casefile_outputs(casefile)

    assert "NemSpdOutputs" not in stripped["NEMSPDCaseFile"]
    assert "NemSpdOutputs" in casefile["NEMSPDCaseFile"]


def test_run_backtest_rejects_strip_outputs_with_target_pinning():
    casefile, _ = _synthetic_casefile_and_solution()
    with pytest.raises(ValueError, match="strip_outputs"):
        run_backtest(
            casefile=casefile,
            options=SolveOptions(pin_trader_targets=True),
            strip_outputs=True,
        )


def test_evaluate_solution_computes_gates_and_fcas_html_report():
    casefile, solution = _synthetic_casefile_and_solution()
    bt = evaluate_solution(casefile=casefile, solution=solution, git_sha="abc1234", build_html=False)

    assert bt.html_report == ""
    assert bt.result["passed"] is True
    assert bt.result["casefile_id"] == "20251130001"
    assert bt.result["energy_price_max_err"] == 0.0
    assert bt.result["fcas_price"] is True
    assert bt.result["fcas_price_max_err"] == 0.0
    assert bt.result["obj_rel_diff"] == 0.0

    # Introduce an energy price error above tolerance
    solution_energy = json.loads(json.dumps(solution))
    solution_energy["RegionSolution"][0]["@EnergyPrice"] = "55.0"
    bt_fail = evaluate_solution(casefile=casefile, solution=solution_energy, build_html=False)
    assert bt_fail.result["passed"] is False
    assert bt_fail.result["energy_price"] is False
    assert bt_fail.result["energy_price_max_err"] == 5.0

    # Introduce an FCAS price error above tolerance and verify HTML report renders dedicated section
    solution_fcas = json.loads(json.dumps(solution))
    solution_fcas["RegionSolution"][0]["@R5RegPrice"] = "12.20"
    bt_fcas = evaluate_solution(
        casefile=casefile, solution=solution_fcas, fcas_price_tolerance=1.0, build_html=True
    )
    assert bt_fcas.result["passed"] is False
    assert bt_fcas.result["fcas_price"] is False
    assert bt_fcas.result["fcas_price_max_err"] == pytest.approx(3.0)
    assert "<h2>FCAS prices</h2>" in bt_fcas.html_report
    assert "FCAS price" in bt_fcas.html_report
    assert "fcas-price-plot" in bt_fcas.html_report
    assert "fcas-price-table" in bt_fcas.html_report


def test_evaluate_solution_handles_missing_fcas_price_columns_in_older_casefiles():
    casefile, solution = _synthetic_casefile_and_solution()
    # 2021 casefiles do not publish @R1Price / @L1Price in NemSpdOutputs
    del casefile["NEMSPDCaseFile"]["NemSpdOutputs"]["RegionSolution"][0]["@R1Price"]
    del casefile["NEMSPDCaseFile"]["NemSpdOutputs"]["RegionSolution"][0]["@L1Price"]

    bt = evaluate_solution(casefile=casefile, solution=solution, build_html=False)
    assert bt.result["passed"] is True
    assert bt.result["fcas_price"] is True
    assert bt.result["fcas_price_max_err"] == 0.0


def test_build_and_compare_scorecards():
    base_results = [
        {
            "casefile_id": "20251130001",
            "passed": True,
            "region": True,
            "energy_price": True,
            "fcas_price": True,
            "trader": True,
            "interconnect": True,
            "objective": True,
            "region_max_err": 0.01,
            "energy_price_max_err": 0.02,
            "fcas_price_max_err": 0.05,
            "trader_max_err": 0.03,
            "interconnect_max_err": 0.01,
            "obj_rel_diff": 0.001,
            "solve_seconds": 2.0,
        },
        {
            "casefile_id": "20251130002",
            "passed": False,
            "region": True,
            "energy_price": False,
            "fcas_price": False,
            "trader": True,
            "interconnect": True,
            "objective": True,
            "region_max_err": 0.02,
            "energy_price_max_err": 12.5,
            "fcas_price_max_err": 4.2,
            "trader_max_err": 0.05,
            "interconnect_max_err": 0.02,
            "obj_rel_diff": 0.004,
            "solve_seconds": 3.0,
        },
    ]
    curr_results = [
        {
            **base_results[0],
            "passed": False,
            "energy_price": False,
            "energy_price_max_err": 4.0,
        },
        {
            **base_results[1],
            "passed": True,
            "energy_price": True,
            "fcas_price": True,
            "energy_price_max_err": 0.1,
            "fcas_price_max_err": 0.2,
        },
    ]

    baseline = build_scorecard(base_results, git_sha="base111")
    current = build_scorecard(curr_results, git_sha="curr222")

    assert baseline["total"] == 2
    assert baseline["passed"] == 1
    assert baseline["pass_rate"] == 0.5
    assert baseline["gate_pass_counts"]["fcas_price"] == 1
    assert baseline["worst_cases"][0]["casefile_id"] == "20251130002"
    assert baseline["worst_cases"][0]["failed_gates"] == ["energy_price", "fcas_price"]

    diff = compare_scorecards(baseline, current)
    assert diff["shared_cases"] == 2
    assert diff["newly_passing"] == ["20251130002"]
    assert diff["newly_failing"] == ["20251130001"]
    assert diff["metric_deltas"]["energy_price_max_err"]["max"] == pytest.approx(-8.5)
    assert diff["metric_deltas"]["fcas_price_max_err"]["max"] == pytest.approx(-4.0)


def test_load_cases_file_and_resolve_paths(tmp_path):
    f1 = tmp_path / "a.loaded"
    f2 = tmp_path / "b.json.gz"
    f1.write_text("<NEMSPDCaseFile/>", encoding="utf-8")
    f2.write_bytes(gzip.compress(json.dumps({"NEMSPDCaseFile": {}}).encode("utf-8")))

    manifest = tmp_path / "cases.txt"
    manifest.write_text("# comment\n\na.loaded\n  b.json.gz  \n", encoding="utf-8")

    assert load_cases_file(manifest) == ["a.loaded", "b.json.gz"]
    resolved = _resolve_casefile_paths(pattern=None, cases_file=str(manifest), max_casefiles=None)
    assert resolved == [f1, f2]
    assert _load_casefile_path(f2) == {"NEMSPDCaseFile": {}}


def test_cli_validation_for_missing_inputs_and_conflicting_flags():
    runner = CliRunner()
    res_missing = runner.invoke(main, [])
    assert res_missing.exit_code != 0
    assert "Provide either" in res_missing.output

    res_conflict = runner.invoke(main, ["data/*.loaded", "--strip-outputs", "--pin-trader-targets"])
    assert res_conflict.exit_code != 0
    assert "--strip-outputs cannot be combined" in res_conflict.output
