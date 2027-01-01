"""Unit and integration tests for the Basslink Switch Run (`SwitchRunInitialStatus` / `SpdType="W"`)."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from nemde.audit import check_rpn_rhs
from nemde.backtest import run_backtest
from nemde.case_builder import construct_cases
from nemde.io import normalize_casefile
from nemde.model_options import SolveOptions
from nemde.run import _solve_case, run_model
from tests.test_intervention import _minimal_casefile

CASEFILE_2026_001 = Path(
    "data/input/NEMDE_2026_11/NEMDE_Market_Data/NEMDE_Files/"
    "NemSpdOutputs_20261101_loaded/NEMSPDOutputs_2026110100100.loaded"
)


def _switch_run_casefile(
    *,
    switch_run_initial_status: str = "1",
    w_scada_value: str = "1",
    w_multiplier: str = "80",
    gc_type: str = "GE",
    intervention: str = "False",
) -> dict:
    """Minimal normalized casefile with a single `SpdType="W"` generic constraint."""
    cf = _minimal_casefile(case_intervention=intervention)
    inputs = cf["NEMSPDCaseFile"]["NemSpdInputs"]
    inputs["Case"]["@SwitchRunInitialStatus"] = switch_run_initial_status

    # Replace the region demand with 20 MW so GEN1 (100 MW max, $10/MWh) wants to
    # generate 20 MW unless forced higher by the W-dependent constraint.
    region = inputs["RegionCollection"]["Region"][0]
    for ic in region["RegionInitialConditionCollection"]["RegionInitialCondition"]:
        if ic["@InitialConditionID"] == "InitialDemand":
            ic["@Value"] = "20"
    inputs["PeriodCollection"]["Period"]["RegionPeriodCollection"]["RegionPeriod"][0][
        "@InitialDemand"
    ] = "20"

    # Give GEN1 InitialMW=20 and ample ramp rate so both 20 MW and 80 MW are feasible.
    trader = inputs["TraderCollection"]["Trader"][0]
    trader["@FastStart"] = "0"
    for key in (
        "@MinLoadingMW",
        "@CurrentMode",
        "@CurrentModeTime",
        "@WhatIfCurrentMode",
        "@WhatIfCurrentModeTime",
        "@T1",
        "@T2",
        "@T3",
        "@T4",
    ):
        trader.pop(key, None)
    for ic in trader["TraderInitialConditionCollection"]["TraderInitialCondition"]:
        if ic["@InitialConditionID"] in ("InitialMW", "WhatIfInitialMW"):
            ic["@Value"] = "20.0"
        if ic["@InitialConditionID"] in ("SCADARampUpRate", "SCADARampDnRate"):
            ic["@Value"] = "1200.0"
    trade = inputs["PeriodCollection"]["Period"]["TraderPeriodCollection"]["TraderPeriod"][0][
        "TradeCollection"
    ]["Trade"][0]
    trade["@RampUpRate"] = "1200"
    trade["@RampDnRate"] = "1200"

    # Remove interconnector IC1 (references VIC1 which isn't in RegionCollection) so LP is clean.
    inputs["InterconnectorCollection"]["Interconnector"] = []
    inputs["PeriodCollection"]["Period"]["InterconnectorPeriodCollection"][
        "InterconnectorPeriod"
    ] = []

    # Add SCADA entry for SpdType="W"
    inputs["ConstraintScadaDataCollection"] = {
        "ConstraintScadaData": {
            "@SpdType": "W",
            "ScadaValuesCollection": {
                "ScadaValues": {
                    "@SpdID": "BL_FREQ_ONSTATUS",
                    "@Value": w_scada_value,
                    "@Est_Value": "0",
                    "@Can_Use_Value": "True",
                    "@Can_Use_Last_Good": "True",
                    "@Can_Use_Est_Value": "False",
                }
            },
        }
    }

    # Replace generic constraints with a single W-dependent constraint on GEN1
    gc_w = {
        "@ConstraintID": "GC_SWITCH_W",
        "@Version": "V1",
        "@Type": gc_type,
        "@ViolationPrice": "100000",
        "@RHS": "0",
        "@Force_SCADA": "False",
        "LHSFactorCollection": {
            "TraderFactor": {"@TraderID": "GEN1", "@TradeType": "ENOF", "@Factor": "1"}
        },
        "RHSTermCollection": {
            "RHSTerm": [
                {
                    "@TermID": "1",
                    "@SpdID": "BL_FREQ_ONSTATUS",
                    "@SpdType": "W",
                    "@Multiplier": w_multiplier,
                    "@Default": "1",
                }
            ]
        },
    }
    gcp_w = {
        "@ConstraintID": "GC_SWITCH_W",
        "@Version": "V1",
        "@Intervention": "0",
        "@Category": "1",
    }
    inputs["GenericConstraintCollection"]["GenericConstraint"] = [gc_w]
    inputs["PeriodCollection"]["Period"]["GenericConstraintPeriodCollection"][
        "GenericConstraintPeriod"
    ] = [gcp_w]

    cf["NEMSPDCaseFile"].pop("NemSpdOutputs", None)
    return cf


def _fake_solution(obj: float, *, region_price: float = 10.0, gc_deficit: float = 0.0) -> dict:
    return {
        "CaseSolution": {"@InterventionStatus": "0", "@TotalGenericViolation": gc_deficit},
        "PeriodSolution": {"@Intervention": "0", "@TotalObjective": obj},
        "RegionSolution": [{"@RegionID": "NSW1", "@EnergyPrice": region_price}],
        "TraderSolution": [{"@TraderID": "GEN1", "@EnergyTarget": 20.0}],
        "InterconnectorSolution": [],
        "ConstraintSolution": [{"@ConstraintID": "GC_SWITCH_W", "@Deficit": gc_deficit}],
        "ObjectiveBreakdown": [{"name": "OBJECTIVE", "value": obj}],
        "ConstraintViolations": [],
    }


class TestConstructCasesSwitchRunRhs:
    def test_initial_status_zero_leaves_switch_off_rhs_none(self):
        cf = _switch_run_casefile(switch_run_initial_status="0", w_scada_value="0")
        case = construct_cases(cf)[0]
        assert case.P_SWITCH_RUN_INITIAL_STATUS == 0
        assert case.P_GC_RHS["GC_SWITCH_W"] == pytest.approx(0.0)
        assert case.P_GC_RHS_SWITCH_OFF is None

    def test_initial_status_one_with_unchanged_rhs_leaves_switch_off_rhs_none(self):
        cf = _switch_run_casefile(
            switch_run_initial_status="1", w_scada_value="1", w_multiplier="0"
        )
        case = construct_cases(cf)[0]
        assert case.P_SWITCH_RUN_INITIAL_STATUS == 1
        assert case.P_GC_RHS["GC_SWITCH_W"] == pytest.approx(0.0)
        assert case.P_GC_RHS_SWITCH_OFF is None

    def test_initial_status_one_with_w_dependent_rhs_populates_switch_off_rhs(self):
        cf = _switch_run_casefile(
            switch_run_initial_status="1", w_scada_value="1", w_multiplier="80"
        )
        case = construct_cases(cf)[0]
        assert case.P_SWITCH_RUN_INITIAL_STATUS == 1
        assert case.P_GC_RHS["GC_SWITCH_W"] == pytest.approx(80.0)
        assert case.P_GC_RHS_SWITCH_OFF is not None
        assert case.P_GC_RHS_SWITCH_OFF["GC_SWITCH_W"] == pytest.approx(0.0)

    def test_intervention_casefile_populates_switch_off_rhs_for_both_runs(self):
        cf = _switch_run_casefile(
            switch_run_initial_status="1",
            w_scada_value="1",
            w_multiplier="80",
            intervention="True",
        )
        cases = construct_cases(cf)
        assert len(cases) == 2
        for case in cases:
            assert case.P_SWITCH_RUN_INITIAL_STATUS == 1
            assert case.P_GC_RHS["GC_SWITCH_W"] == pytest.approx(80.0)
            assert case.P_GC_RHS_SWITCH_OFF is not None
            assert case.P_GC_RHS_SWITCH_OFF["GC_SWITCH_W"] == pytest.approx(0.0)


class TestSolveCaseSwitchRunOrchestration:
    def _case(self, initial_status: int, switch_off_rhs: dict[str, float] | None):
        cf = _switch_run_casefile(switch_run_initial_status=str(initial_status))
        case = construct_cases(cf)[0]
        return replace(
            case,
            P_SWITCH_RUN_INITIAL_STATUS=initial_status,
            P_GC_RHS_SWITCH_OFF=switch_off_rhs,
        )

    def test_skips_switch_off_when_initial_status_is_zero(self):
        case = self._case(initial_status=0, switch_off_rhs={"GC_SWITCH_W": 0.0})
        info = {"solve_seconds": 1.0, "termination_condition": "optimal"}
        with patch("nemde.run._solve_dispatch") as mock_dispatch:
            mock_dispatch.return_value = (_fake_solution(500.0), SimpleNamespace(), case, [], info)
            sol = _solve_case(case, SolveOptions())

        assert mock_dispatch.call_count == 1
        assert sol["PeriodSolution"]["@SwitchRunBestStatus"] == "0"
        assert sol["SolverInfo"]["switch_run_initial_status"] == "0"
        assert sol["SolverInfo"]["switch_run_best_status"] == "0"
        assert "switch_run" not in sol["SolverInfo"]

    def test_skips_switch_off_when_switch_off_rhs_is_none(self):
        case = self._case(initial_status=1, switch_off_rhs=None)
        info = {"solve_seconds": 1.0, "termination_condition": "optimal"}
        with patch("nemde.run._solve_dispatch") as mock_dispatch:
            mock_dispatch.return_value = (_fake_solution(500.0), SimpleNamespace(), case, [], info)
            sol = _solve_case(case, SolveOptions())

        assert mock_dispatch.call_count == 1
        assert sol["PeriodSolution"]["@SwitchRunBestStatus"] == "1"
        assert "switch_run" not in sol["SolverInfo"]

    def test_skips_switch_off_when_disabled_in_options(self):
        case = self._case(initial_status=1, switch_off_rhs={"GC_SWITCH_W": 0.0})
        info = {"solve_seconds": 1.0, "termination_condition": "optimal"}
        with patch("nemde.run._solve_dispatch") as mock_dispatch:
            mock_dispatch.return_value = (_fake_solution(500.0), SimpleNamespace(), case, [], info)
            sol = _solve_case(case, SolveOptions(switch_run=False))

        assert mock_dispatch.call_count == 1
        assert sol["PeriodSolution"]["@SwitchRunBestStatus"] == "1"
        assert "switch_run" not in sol["SolverInfo"]

    def test_selects_switch_off_when_strictly_lower_objective(self):
        case = self._case(initial_status=1, switch_off_rhs={"GC_SWITCH_W": 0.0})
        info_init = {"solve_seconds": 1.2, "termination_condition": "optimal"}
        info_alt = {"solve_seconds": 1.5, "termination_condition": "optimal"}

        with patch("nemde.run._solve_dispatch") as mock_dispatch:
            mock_dispatch.side_effect = [
                (_fake_solution(800.0, region_price=50.0), SimpleNamespace(), case, [], info_init),
                (_fake_solution(200.0, region_price=10.0), SimpleNamespace(), case, [], info_alt),
            ]
            sol = _solve_case(case, SolveOptions())

        assert mock_dispatch.call_count == 2
        assert sol["PeriodSolution"]["@TotalObjective"] == 200.0
        assert sol["PeriodSolution"]["@SwitchRunBestStatus"] == "0"
        assert sol["RegionSolution"][0]["@EnergyPrice"] == 10.0
        assert sol["SolverInfo"]["switch_run_initial_status"] == "1"
        assert sol["SolverInfo"]["switch_run_best_status"] == "0"
        assert sol["SolverInfo"]["solve_seconds"] == pytest.approx(2.7)
        assert sol["SolverInfo"]["switch_run"]["initial_objective"] == 800.0
        assert sol["SolverInfo"]["switch_run"]["switch_off_objective"] == 200.0

    def test_keeps_initial_when_initial_objective_is_lower_or_tied(self):
        case = self._case(initial_status=1, switch_off_rhs={"GC_SWITCH_W": 0.0})
        info_init = {"solve_seconds": 1.1, "termination_condition": "optimal"}
        info_alt = {"solve_seconds": 1.3, "termination_condition": "optimal"}

        for alt_obj in (900.0, 500.0):
            with patch("nemde.run._solve_dispatch") as mock_dispatch:
                mock_dispatch.side_effect = [
                    (
                        _fake_solution(500.0, region_price=25.0),
                        SimpleNamespace(),
                        case,
                        [],
                        info_init,
                    ),
                    (
                        _fake_solution(alt_obj, region_price=40.0),
                        SimpleNamespace(),
                        case,
                        [],
                        info_alt,
                    ),
                ]
                sol = _solve_case(case, SolveOptions())

            assert mock_dispatch.call_count == 2
            assert sol["PeriodSolution"]["@TotalObjective"] == 500.0
            assert sol["PeriodSolution"]["@SwitchRunBestStatus"] == "1"
            assert sol["RegionSolution"][0]["@EnergyPrice"] == 25.0
            assert sol["SolverInfo"]["switch_run_best_status"] == "1"
            assert sol["SolverInfo"]["solve_seconds"] == pytest.approx(2.4)


class TestSwitchRunEndToEnd:
    def test_synthetic_lp_switches_off_for_lower_objective(self):
        # Demand is 20 MW, GEN1 bids $10/MWh. With W=1, GC_SWITCH_W requires GEN1 >= 80 MW
        # (incurring huge energy surplus penalty); with W=0, GC_SWITCH_W relaxes to GEN1 >= 0 MW
        # so GEN1 cleanly serves 20 MW at $200 total cost.
        cf = _switch_run_casefile(
            switch_run_initial_status="1",
            w_scada_value="1",
            w_multiplier="80",
            gc_type="GE",
        )
        sol = run_model(cf)
        assert sol["PeriodSolution"]["@SwitchRunBestStatus"] == "0"
        assert sol["PeriodSolution"]["@TotalObjective"] == pytest.approx(200.0, abs=1e-3)
        assert sol["TraderSolution"][0]["@EnergyTarget"] == pytest.approx(20.0, abs=1e-4)
        assert sol["SolverInfo"]["switch_run_best_status"] == "0"
        assert (
            sol["SolverInfo"]["switch_run"]["switch_off_objective"]
            < sol["SolverInfo"]["switch_run"]["initial_objective"]
        )

        # Disabling switch_run keeps W=1 and forces GEN1 >= 80 MW (much higher objective).
        sol_no_sw = run_model(cf, options=SolveOptions(switch_run=False))
        assert sol_no_sw["PeriodSolution"]["@SwitchRunBestStatus"] == "1"
        assert (
            sol_no_sw["PeriodSolution"]["@TotalObjective"]
            > sol["PeriodSolution"]["@TotalObjective"] + 1000.0
        )

    def test_check_rpn_rhs_uses_published_switch_run_best_status(self):
        cf = _switch_run_casefile(
            switch_run_initial_status="1",
            w_scada_value="1",
            w_multiplier="80",
        )
        cf["NEMSPDCaseFile"]["NemSpdOutputs"] = {
            "PeriodSolution": {
                "@Intervention": "0",
                "@SwitchRunBestStatus": "0",
                "@TotalObjective": "200.0",
            },
            "ConstraintSolution": [
                {
                    "@ConstraintID": "GC_SWITCH_W",
                    "@Version": "V1",
                    "@Intervention": "0",
                    "@RHS": "0.0",
                    "@MarginalValue": "0.0",
                    "@Deficit": "0.0",
                }
            ],
        }
        report = check_rpn_rhs(cf)
        assert report["passed"] is True
        assert report["mismatch_count"] == 0

    @pytest.mark.skipif(not CASEFILE_2026_001.exists(), reason="20261101001 casefile not present")
    def test_real_casefile_20261101001_selects_switch_off_and_passes_backtest(self):
        cf = normalize_casefile(CASEFILE_2026_001.read_text(encoding="utf-8-sig"))
        bt = run_backtest(casefile=cf, strip_outputs=True)
        assert bt.result["passed"] is True
        assert bt.result["energy_price_max_err"] < 0.01
        assert bt.result["fcas_price_max_err"] < 0.01
        assert bt.summary["solver"]["switch_run_initial_status"] == "1"
        assert bt.summary["solver"]["switch_run_best_status"] == "0"
