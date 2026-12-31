"""Unit tests for Over-Constrained Dispatch (OCD) detection, relaxation, and merging."""

from types import SimpleNamespace

import pytest

from nemde.io import parse_generic_constraint
from nemde.ocd import (
    OCD_RELAXATION_OFFSET,
    compute_relaxed_rhs,
    is_ocd_condition,
    merge_ocd_pricing_solution,
)
from nemde.types import FCAS_SOLUTION_PRICE_FIELDS


def _region_solution(
    region_id: str = "TAS1",
    energy_price: float = 50.0,
    fcas_prices: dict[str, float] | None = None,
) -> dict:
    base = {
        "@RegionID": region_id,
        "@CaseID": "CASE1",
        "@Intervention": "0",
        "@EnergyPrice": energy_price,
        "@DispatchedGeneration": 100.0,
        "@DispatchedLoad": 20.0,
        "@ClearedDemand": 80.0,
        **{field: 0.0 for field in FCAS_SOLUTION_PRICE_FIELDS.values()},
    }
    if fcas_prices:
        base.update(fcas_prices)
    return base


def _solution(
    regions: list[dict],
    constraints: list[dict],
) -> dict:
    return {
        "CaseSolution": {"@InterventionStatus": "0", "@TotalGenericViolation": 1.0},
        "PeriodSolution": {"@TotalObjective": -1000.0},
        "RegionSolution": regions,
        "TraderSolution": [{"@TraderID": "GEN1", "@EnergyTarget": 100.0}],
        "InterconnectorSolution": [{"@InterconnectorID": "IC1", "@Flow": 10.0}],
        "ConstraintSolution": constraints,
    }


def _stub_var(value: float) -> SimpleNamespace:
    return SimpleNamespace(value=value)


def _stub_model(
    types: dict[str, str],
    cv: dict[str, float] | None = None,
    cv_lhs: dict[str, float] | None = None,
    cv_rhs: dict[str, float] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        S_GENERIC_CONSTRAINTS=list(types.keys()),
        P_GC_TYPE=types,
        V_CV={cid: _stub_var(val) for cid, val in (cv or {}).items()},
        V_CV_LHS={cid: _stub_var(val) for cid, val in (cv_lhs or {}).items()},
        V_CV_RHS={cid: _stub_var(val) for cid, val in (cv_rhs or {}).items()},
    )


class TestIsOcdCondition:
    def test_normal_solution_does_not_trigger(self):
        sol = _solution(
            regions=[_region_solution(energy_price=120.0)],
            constraints=[{"@ConstraintID": "C1", "@Deficit": 0.0}],
        )
        assert is_ocd_condition(sol, mpc=23200.0, mfp=-1000.0) is False

    def test_violated_constraint_below_mpc_does_not_trigger(self):
        sol = _solution(
            regions=[_region_solution(energy_price=1000.0)],
            constraints=[{"@ConstraintID": "C1", "@Deficit": 5.0}],
        )
        assert is_ocd_condition(sol, mpc=23200.0, mfp=-1000.0) is False

    def test_high_price_without_violation_does_not_trigger(self):
        sol = _solution(
            regions=[_region_solution(energy_price=23200.0)],
            constraints=[{"@ConstraintID": "C1", "@Deficit": 0.0}],
        )
        assert is_ocd_condition(sol, mpc=23200.0, mfp=-1000.0) is False

    def test_energy_at_mpc_with_relaxable_violation_triggers(self):
        sol = _solution(
            regions=[_region_solution(energy_price=23200.0)],
            constraints=[{"@ConstraintID": "C1", "@Deficit": 2.5}],
        )
        assert is_ocd_condition(sol, mpc=23200.0, mfp=-1000.0, relaxable_ids={"C1"}) is True

    def test_energy_at_mfp_with_relaxable_violation_triggers(self):
        sol = _solution(
            regions=[_region_solution(energy_price=-1000.0)],
            constraints=[{"@ConstraintID": "C1", "@Deficit": 2.5}],
        )
        assert is_ocd_condition(sol, mpc=23200.0, mfp=-1000.0, relaxable_ids={"C1"}) is True

    def test_fcas_at_mpc_with_relaxable_violation_triggers(self):
        sol = _solution(
            regions=[
                _region_solution(energy_price=120.0, fcas_prices={"@R6Price": 25000.0})
            ],
            constraints=[{"@ConstraintID": "C1", "@Deficit": 10.0}],
        )
        assert is_ocd_condition(sol, mpc=23200.0, mfp=-1000.0, relaxable_ids={"C1"}) is True

    def test_non_relaxable_constraint_violation_does_not_trigger(self):
        sol = _solution(
            regions=[_region_solution(energy_price=35000.0)],
            constraints=[{"@ConstraintID": "NON_RELAX", "@Deficit": 10.0}],
        )
        assert (
            is_ocd_condition(sol, mpc=23200.0, mfp=-1000.0, relaxable_ids={"OTHER"}) is False
        )


class TestComputeRelaxedRhs:
    def test_relaxes_le_ge_eq_constraints_and_skips_non_relaxable(self):
        model = _stub_model(
            types={
                "C_LE": "LE",
                "C_GE": "GE",
                "C_EQ_LHS": "EQ",
                "C_EQ_RHS": "EQ",
                "C_OK": "LE",
                "C_TINY": "GE",
                "C_CAT2": "EQ",
            },
            cv={
                "C_LE": 58.898438,
                "C_GE": 5.033333,
                "C_OK": 0.0,
                "C_TINY": 1e-7,
            },
            cv_lhs={
                "C_EQ_LHS": 3.0,
                "C_EQ_RHS": 0.0,
                "C_CAT2": 34.601999,
            },
            cv_rhs={
                "C_EQ_LHS": 0.0,
                "C_EQ_RHS": 2.0,
                "C_CAT2": 0.0,
            },
        )
        original_rhs = {
            "C_LE": 144.0,
            "C_GE": 50.0,
            "C_EQ_LHS": 10.0,
            "C_EQ_RHS": 10.0,
            "C_OK": 100.0,
            "C_TINY": 20.0,
            "C_CAT2": 0.0,
        }
        categories = {
            "C_LE": "1",
            "C_GE": "1",
            "C_EQ_LHS": "1",
            "C_EQ_RHS": "1",
            "C_OK": "1",
            "C_TINY": "1",
            "C_CAT2": "2",
        }

        relaxed = compute_relaxed_rhs(model, original_rhs, categories)

        assert set(relaxed.keys()) == {"C_LE", "C_GE", "C_EQ_LHS", "C_EQ_RHS"}
        assert relaxed["C_LE"] == pytest.approx(144.0 + 58.898438 + OCD_RELAXATION_OFFSET)
        assert relaxed["C_GE"] == pytest.approx(50.0 - 5.033333 - OCD_RELAXATION_OFFSET)
        assert relaxed["C_EQ_LHS"] == pytest.approx(10.0 + 3.0 + OCD_RELAXATION_OFFSET)
        assert relaxed["C_EQ_RHS"] == pytest.approx(10.0 - 2.0 - OCD_RELAXATION_OFFSET)


class TestMergeOcdPricingSolution:
    def test_preserves_physical_targets_and_overwrites_prices(self):
        original = _solution(
            regions=[
                _region_solution(
                    region_id="TAS1",
                    energy_price=354030.70,
                    fcas_prices={"@R6Price": 185600.0, "@L5RegPrice": 10.0},
                )
            ],
            constraints=[{"@ConstraintID": "C1", "@RHS": 50.0, "@Deficit": 5.0}],
        )
        ocd_run = _solution(
            regions=[
                _region_solution(
                    region_id="TAS1",
                    energy_price=61632.8542,
                    fcas_prices={"@R6Price": 23190.0, "@L5RegPrice": 0.38},
                )
            ],
            constraints=[{"@ConstraintID": "C1", "@RHS": 44.95667, "@Deficit": 0.0}],
        )
        ocd_run["TraderSolution"] = [{"@TraderID": "GEN1", "@EnergyTarget": 999.0}]

        merged = merge_ocd_pricing_solution(original, ocd_run, {"C1": 44.95667})

        assert merged["CaseSolution"]["@CaseSubType"] == "OCD"
        assert "CaseSubType" not in original["CaseSolution"]
        assert "@CaseSubType" not in original["CaseSolution"]
        assert merged["TraderSolution"] == original["TraderSolution"]
        assert merged["ConstraintSolution"] == original["ConstraintSolution"]
        assert merged["InterconnectorSolution"] == original["InterconnectorSolution"]
        assert merged["PeriodSolution"] == original["PeriodSolution"]
        assert merged["OCDRelaxations"] == {"C1": 44.95667}
        assert merged["OCDConstraintSolution"] == ocd_run["ConstraintSolution"]

        rs = merged["RegionSolution"][0]
        assert rs["@EnergyPrice"] == 61632.8542
        assert rs["@R6Price"] == 23190.0
        assert rs["@L5RegPrice"] == 0.38
        assert rs["@DispatchedGeneration"] == 100.0
        assert rs["@ClearedDemand"] == 80.0


class TestParseGenericConstraintCategory:
    def test_parses_explicit_category_and_defaults_to_one(self):
        base = {
            "@ConstraintID": "C1",
            "@Intervention": "0",
            "@Type": "LE",
            "@ViolationPrice": "1000",
            "@RHS": "50",
            "LHSFactorCollection": {},
        }
        assert parse_generic_constraint(base).category == "1"
        assert parse_generic_constraint({**base, "@Category": "2"}).category == "2"
