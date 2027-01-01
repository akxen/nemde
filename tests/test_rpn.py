"""Unit and fixture tests for the generic constraint RHS RPN evaluator."""

import math
from pathlib import Path

import pytest

from nemde.audit import check_rpn_rhs
from nemde.case_builder import construct_case
from nemde.io import normalize_casefile
from nemde.rpn import (
    RpnContext,
    ScadaEntry,
    evaluate_rhs_terms,
    resolve_scada_value,
)
from nemde.types import RHSTerm

FIXTURE_2021 = Path("data/input/NemSpdOutputs_20210101_loaded/NEMSPDOutputs_2021010100100.loaded")
FIXTURE_2024 = Path("data/input/NemSpdOutputs_20240701_loaded/NEMSPDOutputs_2024070100100.loaded")
FIXTURE_2025 = Path("data/input/NemSpdOutputs_20251130_loaded/NEMSPDOutputs_2025113000100.loaded")
FIXTURE_2025_011 = Path(
    "data/input/NemSpdOutputs_20251130_loaded/NEMSPDOutputs_2025113001100.loaded"
)
FIXTURE_2026_027 = Path(
    "data/input/NEMDE_2026_11/NEMDE_Market_Data/NEMDE_Files/"
    "NemSpdOutputs_20261104_loaded/NEMSPDOutputs_2026110402700.loaded"
)
FIXTURE_2026_028 = Path(
    "data/input/NEMDE_2026_11/NEMDE_Market_Data/NEMDE_Files/"
    "NemSpdOutputs_20261104_loaded/NEMSPDOutputs_2026110402800.loaded"
)


def _t(
    term_id: int,
    spd_type: str,
    spd_id: str,
    multiplier: float = 1.0,
    default: float = 0.0,
    operation: str | None = None,
    group_term: int | None = None,
) -> RHSTerm:
    return RHSTerm(
        term_id=term_id,
        spd_id=spd_id,
        spd_type=spd_type,
        multiplier=multiplier,
        default=default,
        operation=operation,
        group_term=group_term,
    )


def test_arithmetic_and_unary_operators():
    ctx = RpnContext()
    terms = (
        _t(1, "C", "a", 3.0),
        _t(2, "C", "b", 4.0, operation="PUSH"),
        _t(3, "U", "sq", 1.0, operation="POW2"),
        _t(4, "U", "swap", 1.0, operation="EXCH"),
        _t(5, "U", "sq2", 1.0, operation="POW2"),
        _t(6, "U", "sum", 1.0, operation="ADD"),
        _t(7, "U", "root", 1.0, operation="SQRT"),
        _t(8, "U", "neg", 1.0, operation="NEG"),
        _t(9, "U", "abs", 1.0, operation="ABS"),
    )
    assert evaluate_rhs_terms(terms, ctx) == pytest.approx(5.0)


def test_div_by_zero_pops_numerator_from_stack():
    """Stack DIV by zero must still pop the numerator so outer terms stay aligned.

    Regression test for 2-interval auto-ramp soft constraints (e.g.
    ``#R037511_001_RAMP_V`` in 20261104023-20261104031) where
    ``DI_TOTAL + DI_SOFT_ADJ = 2 + (-2) = 0`` triggers ``0 / 0`` before
    adding ``XE`` (350) back from the stack.
    """
    ctx = RpnContext()

    # Pattern from #R037511_001_RAMP_V: XE + max(0, (0 / 0)) == 350
    ramp_v_terms = (
        _t(1, "C", "xe", 350.0, operation="PUSH"),
        _t(2, "C", "num", 0.0, operation="PUSH"),
        _t(3, "C", "denom", 0.0, operation="PUSH"),
        _t(4, "U", "div", 1.0, operation="DIV"),
        _t(5, "C", "zero", 0.0, operation="PUSH"),
        _t(6, "U", "max", 1.0, operation="MAX"),
        _t(7, "U", "add", 1.0, operation="ADD"),
    )
    assert evaluate_rhs_terms(ramp_v_terms, ctx) == pytest.approx(350.0)

    # Non-zero numerator must also be popped cleanly on division by zero
    nonzero_num_terms = (
        _t(1, "C", "base", 100.0, operation="PUSH"),
        _t(2, "C", "num", 42.0, operation="PUSH"),
        _t(3, "C", "denom", 0.0, operation="PUSH"),
        _t(4, "U", "div", 1.0, operation="DIV"),
        _t(5, "U", "add", 1.0, operation="ADD"),
    )
    assert evaluate_rhs_terms(nonzero_num_terms, ctx) == pytest.approx(100.0)

    # Non-zero divisor divides popped numerator by acc
    normal_div_terms = (
        _t(1, "C", "base", 100.0, operation="PUSH"),
        _t(2, "C", "num", 10.0, operation="PUSH"),
        _t(3, "C", "denom", 2.0, operation="PUSH"),
        _t(4, "U", "div", 1.0, operation="DIV"),
        _t(5, "U", "add", 1.0, operation="ADD"),
    )
    assert evaluate_rhs_terms(normal_div_terms, ctx) == pytest.approx(105.0)


def test_min_max_first_term_and_result_multiplier():
    ctx = RpnContext(entered_values={"A": -100.0, "B": 150.0, "C": 80.0})
    terms = (
        _t(1, "E", "A", multiplier=-1.0, operation="MIN"),
        _t(2, "E", "B", multiplier=1.0, operation="MIN"),
    )
    assert evaluate_rhs_terms(terms, ctx) == pytest.approx(100.0)

    max_terms = (
        _t(1, "E", "C", multiplier=1.0),
        _t(2, "E", "B", multiplier=1.0, operation="MAX"),
        _t(3, "E", "C", multiplier=-1.0, operation="MAX"),
    )
    assert evaluate_rhs_terms(max_terms, ctx) == pytest.approx(-150.0)


def test_push_pop_exlez_selection_patterns():
    # Pattern 1: val_false, PUSH val_true, POP cond, EXLEZ
    p1_true = (
        _t(1, "C", "false", 1040.0),
        _t(2, "C", "true", 1134.0, operation="PUSH"),
        _t(3, "S", "flag", 1.0, operation="POP"),
        _t(4, "U", "sel", 1.0, operation="EXLEZ"),
    )
    ctx_on = RpnContext(scada={("S", "flag"): (ScadaEntry("flag", 1.0, 0.0, True, True, False),)})
    ctx_off = RpnContext(scada={("S", "flag"): (ScadaEntry("flag", 0.0, 0.0, True, True, False),)})
    assert evaluate_rhs_terms(p1_true, ctx_on) == pytest.approx(1134.0)
    assert evaluate_rhs_terms(p1_true, ctx_off) == pytest.approx(1040.0)

    # Pattern 2: base, PUSH swamp, PUSH cond, POP, EXLEZ, POP
    p2 = (
        _t(1, "C", "base", 400.0),
        _t(2, "C", "swamp", 10000.0, operation="PUSH"),
        _t(3, "S", "armed", 1.0, operation="PUSH"),
        _t(4, "U", "p1", 1.0, operation="POP"),
        _t(5, "U", "sel", 1.0, operation="EXLEZ"),
        _t(6, "U", "p2", 1.0, operation="POP"),
    )
    ctx_armed = RpnContext(
        scada={("S", "armed"): (ScadaEntry("armed", 1.0, 0.0, True, True, False),)}
    )
    ctx_disarmed = RpnContext(
        scada={("S", "armed"): (ScadaEntry("armed", 0.0, 0.0, True, True, False),)}
    )
    assert evaluate_rhs_terms(p2, ctx_armed) == pytest.approx(400.0)
    assert evaluate_rhs_terms(p2, ctx_disarmed) == pytest.approx(10000.0)


def test_step_rsd_rsu_and_dup_multiplier():
    ctx = RpnContext(entered_values={"X": 5.0})
    terms = (
        _t(1, "E", "X", multiplier=1.0, operation="STEP"),
        _t(2, "C", "ok", multiplier=1e-5, operation="PUSH"),
        _t(3, "C", "swamp", multiplier=10000.0, operation="PUSH"),
        _t(4, "U", "roll", multiplier=1.0, operation="RSD"),
        _t(5, "U", "p1", multiplier=1.0, operation="POP"),
        _t(6, "U", "sel", multiplier=1.0, operation="EXLEZ"),
        _t(7, "U", "p2", multiplier=1.0, operation="POP"),
    )
    assert evaluate_rhs_terms(terms, ctx) == pytest.approx(1e-5)

    # RSU rotates in the opposite direction
    rsu_terms = (
        _t(1, "C", "a", multiplier=1.0),
        _t(2, "C", "b", multiplier=2.0, operation="PUSH"),
        _t(3, "C", "c", multiplier=3.0, operation="PUSH"),
        _t(4, "U", "rsu", multiplier=1.0, operation="RSU"),
    )
    assert evaluate_rhs_terms(rsu_terms, RpnContext()) == pytest.approx(2.0)

    # DUP pushes current acc and applies multiplier to the active copy
    dup_terms = (
        _t(1, "C", "x", multiplier=10.0),
        _t(2, "U", "dup", multiplier=0.7, operation="DUP"),
        _t(3, "U", "sub", multiplier=1.0, operation="SUB"),
    )
    assert evaluate_rhs_terms(dup_terms, RpnContext()) == pytest.approx(3.0)


def test_group_terms_and_equation_memoization_and_cycle_detection():
    ctx = RpnContext(
        equations={
            "EQ1": (
                _t(1, "G", "g", multiplier=2.0),
                _t(2, "C", "a", multiplier=3.0, group_term=1),
                _t(3, "C", "b", multiplier=4.0, group_term=1),
            ),
            "LOOP_A": (_t(1, "X", "LOOP_B", multiplier=1.0),),
            "LOOP_B": (_t(1, "X", "LOOP_A", multiplier=1.0),),
        }
    )
    assert evaluate_rhs_terms((_t(1, "X", "EQ1", multiplier=1.0),), ctx) == pytest.approx(14.0)

    with pytest.raises(ValueError, match="Circular GenericEquation reference"):
        evaluate_rhs_terms((_t(1, "X", "LOOP_A", multiplier=1.0),), ctx)


def test_scada_quality_fallback_and_switch_run_override():
    entries = (
        ScadaEntry("S1", 10.0, 99.0, False, False, False),
        ScadaEntry("S1", 20.0, 99.0, False, True, False),
    )
    assert resolve_scada_value(entries, -1.0) == pytest.approx(20.0)

    est_only = (ScadaEntry("S2", 10.0, 42.0, False, False, True),)
    assert resolve_scada_value(est_only, -1.0) == pytest.approx(42.0)

    bad_only = (ScadaEntry("S3", 10.0, 42.0, False, False, False),)
    assert resolve_scada_value(bad_only, -1.0) == pytest.approx(-1.0)

    w_ctx = RpnContext(
        scada={("W", "SW"): (ScadaEntry("SW", 1.0, 0.0, True, True, False),)},
        switch_run_override=0.0,
    )
    assert evaluate_rhs_terms((_t(1, "W", "SW", multiplier=1.0),), w_ctx) == pytest.approx(0.0)


def test_absent_trader_term_evaluates_to_zero():
    # Traders absent from TraderCollection, non-scheduled generation, and SCADA
    # (e.g. retired/renamed DUIDs or pre-IESS split BESS units) resolve to 0.0
    # rather than term.default; bad-quality SCADA entries still fall back to default.
    ctx = RpnContext(
        trader_initial_mw={"ACTIVE": 12.0},
        scada={("T", "BAD_SCADA"): (ScadaEntry("BAD_SCADA", 5.0, 9.0, False, False, False),)},
    )
    terms = (
        _t(1, "T", "ABSENT", multiplier=-0.293, default=53.0),
        _t(2, "T", "ACTIVE", multiplier=1.0, default=50.0),
    )
    assert evaluate_rhs_terms(terms, ctx) == pytest.approx(12.0)

    bad_scada_terms = (_t(1, "T", "BAD_SCADA", multiplier=1.0, default=53.0),)
    assert evaluate_rhs_terms(bad_scada_terms, ctx) == pytest.approx(53.0)


@pytest.mark.parametrize(
    "fixture_path",
    [
        FIXTURE_2021,
        FIXTURE_2024,
        FIXTURE_2025,
        FIXTURE_2025_011,
        FIXTURE_2026_027,
        FIXTURE_2026_028,
    ],
)
def test_real_fixtures_match_published_rhs_exactly(fixture_path: Path):
    if not fixture_path.exists():
        pytest.skip(f"Fixture not present: {fixture_path}")
    casefile = normalize_casefile(fixture_path.read_text(encoding="utf-8-sig"))
    report = check_rpn_rhs(casefile, tol=1e-3)
    assert report["passed"], f"RHS mismatches in {fixture_path.name}: {report['mismatches'][:5]}"
    assert report["max_err"] < 1e-3


def test_construct_case_without_nem_spd_outputs_matches_with_outputs():
    if not FIXTURE_2025.exists():
        pytest.skip(f"Fixture not present: {FIXTURE_2025}")
    casefile = normalize_casefile(FIXTURE_2025.read_text(encoding="utf-8-sig"))
    case_with_out = construct_case(casefile)

    stripped = {
        "NEMSPDCaseFile": {
            k: v for k, v in casefile["NEMSPDCaseFile"].items() if k != "NemSpdOutputs"
        }
    }
    case_stripped = construct_case(stripped)

    assert case_stripped.P_GC_RHS.keys() == case_with_out.P_GC_RHS.keys()
    for cid, rhs in case_with_out.P_GC_RHS.items():
        assert math.isclose(case_stripped.P_GC_RHS[cid], rhs, abs_tol=1e-9)
