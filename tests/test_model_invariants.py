"""Behavioral invariant tests protecting refactors across model and solution."""

from pathlib import Path

import pyomo.environ as pyo
import pytest

from nemde.file_service import LocalFileService
from nemde.inputs import construct_case
from nemde.model import construct_model
from nemde.solution import get_objective_breakdown

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FIXTURE_2021 = Path("input/NemSpdOutputs_20210101_loaded/NEMSPDOutputs_2021010100100.loaded")


def test_fast_start_mode_two_constructs_profile_equality():
    """A fast-start unit transitioning into mode 2 must construct an equality constraint
    on E_TRADER_TARGET without crashing (guards against the former V_TRADER_TARGET typo)."""
    cf = LocalFileService(params={"output_dir": str(DATA_DIR)}).load_artefact(FIXTURE_2021)
    case = construct_case(data=cf, mode="pricing")

    fs_unit = case["S_TRADER_FAST_START"][0]
    case["P_TRADER_CURRENT_MODE"][fs_unit] = 1
    case["P_TRADER_CURRENT_MODE_TIME"][fs_unit] = 0
    case["P_TRADER_T1"][fs_unit] = 2
    case["P_TRADER_T2"][fs_unit] = 10
    case["P_TRADER_MIN_LOADING_MW"][fs_unit] = 40.0

    m = construct_model(data=case)
    row = m.C_TRADER_INFLEXIBILITY_PROFILE[fs_unit]
    assert row.equality
    # 5 min elapsed - T1 (2 min) = 3 min into T2 (10 min) -> 3/10 * 40 = 12 MW.
    for v in m.component_objects(pyo.Var, active=True):
        for vd in v.values():
            vd.set_value(0.0)
    assert abs(float(pyo.value(row.body))) == pytest.approx(12.0)
    m.V_TRADER_OFFER[fs_unit, "ENOF", None, 1].set_value(12.0)
    assert float(pyo.value(row.body)) == pytest.approx(0.0)


def test_cv_penalty_total_matches_objective_breakdown():
    """E_CV_TOTAL_PENALTY and get_objective_breakdown() must stay in exact sync."""
    cf = LocalFileService(params={"output_dir": str(DATA_DIR)}).load_artefact(FIXTURE_2021)
    case = construct_case(data=cf, mode="pricing")
    m = construct_model(data=case)

    # Set every variable to a deterministic non-zero value so any omitted CV term
    # immediately produces a non-zero discrepancy without needing a solver.
    for v in m.component_objects(pyo.Var, active=True):
        val = 1.0 if v.name.startswith("V_CV") else 0.0
        for vd in v.values():
            vd.set_value(val)

    breakdown = {row["name"]: row["value"] for row in get_objective_breakdown(m)}
    cv_sum = sum(v for k, v in breakdown.items() if k.startswith("E_CV_"))
    total_cv = float(m.E_CV_TOTAL_PENALTY.expr())
    assert total_cv == pytest.approx(cv_sum, rel=1e-9)
    assert total_cv > 0.0
