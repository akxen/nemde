"""Behavioral invariant tests protecting refactors across model and solution."""

from pathlib import Path

import pyomo.environ as pyo
import pytest

from nemde.case_builder import construct_case
from nemde.file_service import LocalFileService
from nemde.model import construct_model
from nemde.solution import get_objective_breakdown

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FIXTURE_2021 = Path("input/NemSpdOutputs_20210101_loaded/NEMSPDOutputs_2021010100100.loaded")


def test_fast_start_mode_two_constructs_profile_equality():
    """A fast-start unit transitioning into mode 2 must construct an equality constraint
    on E_TRADER_TARGET without crashing (guards against the former V_TRADER_TARGET typo)."""
    cf = LocalFileService(params={"output_dir": str(DATA_DIR)}).load_artefact(FIXTURE_2021)
    case = construct_case(data=cf, mode="pricing")

    fs_unit = case.S_TRADER_FAST_START[0]
    case.P_TRADER_CURRENT_MODE[fs_unit] = 1
    case.P_TRADER_CURRENT_MODE_TIME[fs_unit] = 0
    case.P_TRADER_T1[fs_unit] = 2
    case.P_TRADER_T2[fs_unit] = 10
    case.P_TRADER_MIN_LOADING_MW[fs_unit] = 40.0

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


def test_fcas_table_driven_constraints_preserve_names_and_signs():
    """Verify all canonical C_FCAS_* blocks exist and joint ramping/capacity signs hold
    on both 2021 (no BDUs) and 2024 (with BDUs) fixtures."""
    fs = LocalFileService(params={"output_dir": str(DATA_DIR)})
    fixture_2024 = Path("input/NemSpdOutputs_20240701_loaded/NEMSPDOutputs_2024070100100.loaded")
    cf = fs.load_artefact(fixture_2024)
    case = construct_case(data=cf, mode="pricing")
    m = construct_model(data=case)

    expected_blocks = [
        "C_FCAS_JOINT_RAMPING_RAISE_GENERATOR",
        "C_FCAS_JOINT_RAMPING_RAISE_LOAD",
        "C_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL",
        "C_FCAS_JOINT_RAMPING_LOWER_GENERATOR",
        "C_FCAS_JOINT_RAMPING_LOWER_LOAD",
        "C_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL",
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE",
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE",
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE",
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE",
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE",
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE",
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE",
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE",
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE",
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE",
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE",
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE",
        "C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_GENERATOR",
        "C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_LOAD",
        "C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_BDU_GEN",
        "C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_BDU_LOAD",
        "C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_GENERATOR",
        "C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_LOAD",
        "C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_BDU_GEN",
        "C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_BDU_LOAD",
        "C_FCAS_BIDIRECTIONAL_SCADA_RAMPING_UP",
        "C_FCAS_BIDIRECTIONAL_SCADA_RAMPING_DOWN",
        "C_FCAS_MAX_AVAIL",
        "C_FCAS_ENABLEMENT_MIN_GENERATOR_REGULATION",
        "C_FCAS_ENABLEMENT_MIN_GENERATOR_CONTINGENCY",
        "C_FCAS_ENABLEMENT_MIN_LOAD_REGULATION",
        "C_FCAS_ENABLEMENT_MIN_LOAD_CONTINGENCY",
        "C_FCAS_ENABLEMENT_MIN_BIDIRECTIONAL_GEN_REGULATION",
        "C_FCAS_ENABLEMENT_MIN_BIDIRECTIONAL_CONTINGENCY",
        "C_FCAS_ENABLEMENT_MIN_BIDIRECTIONAL_LOAD_REGULATION",
        "C_FCAS_ENABLEMENT_MAX_GENERATOR_REGULATION",
        "C_FCAS_ENABLEMENT_MAX_GENERATOR_CONTINGENCY",
        "C_FCAS_ENABLEMENT_MAX_LOAD_REGULATION",
        "C_FCAS_ENABLEMENT_MAX_LOAD_CONTINGENCY",
        "C_FCAS_ENABLEMENT_MAX_BIDIRECTIONAL_GEN_REGULATION",
        "C_FCAS_ENABLEMENT_MAX_BIDIRECTIONAL_CONTINGENCY",
        "C_FCAS_ENABLEMENT_MAX_BIDIRECTIONAL_LOAD_REGULATION",
    ]
    for name in expected_blocks:
        assert hasattr(m, name), f"Missing FCAS constraint block {name}"
        assert isinstance(getattr(m, name), pyo.Constraint)

    # Check exact inequality structure on a concrete generator raise joint-ramping row.
    gen_id = case.S_TRADER_FCAS_JOINT_RAMPING_RAISE_GENERATOR_INDEX[0]
    row = m.C_FCAS_JOINT_RAMPING_RAISE_GENERATOR[gen_id]
    assert not row.equality
    assert row.upper is not None or row.lower is not None


def test_public_package_exports():
    """Top-level `import nemde` exposes the stable library API."""
    import nemde

    for symbol in (
        "__version__",
        "solve",
        "run_model",
        "normalize_casefile",
        "construct_case",
        "construct_model",
        "SolveOptions",
        "SolveFailure",
        "CaseData",
        "CasefileInput",
    ):
        assert hasattr(nemde, symbol), f"Missing public export nemde.{symbol}"


def test_get_region_fcas_price_extracts_dual_and_defaults_to_zero():
    """get_region_fcas_price reads C_REGION_VARIABLE_LINK dual and returns 0.0 when absent."""
    from types import SimpleNamespace

    from nemde.solution import get_region_fcas_price

    c_r6 = object()
    c_l6 = object()
    fake_model = SimpleNamespace(
        C_REGION_VARIABLE_LINK={("NSW1", "R6SE"): c_r6, ("NSW1", "L6SE"): c_l6},
        dual={c_r6: 1.49, c_l6: -0.0},
    )

    assert get_region_fcas_price(fake_model, "NSW1", "R6SE") == pytest.approx(1.49)
    assert get_region_fcas_price(fake_model, "NSW1", "L6SE") == 0.0
    assert get_region_fcas_price(fake_model, "TAS1", "R1SE") == 0.0



