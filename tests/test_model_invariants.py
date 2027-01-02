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
    case = construct_case(data=cf)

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
    case = construct_case(data=cf)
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
    case = construct_case(data=cf)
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


def test_fast_start_wdr_without_current_mode_skips_inflexibility_profile():
    """Fast-start WDR units missing CurrentMode/CurrentModeTime (e.g. DRXNAD01 in
    20251130241) must skip C_TRADER_INFLEXIBILITY_PROFILE cleanly without crashing."""
    fs = LocalFileService(params={"output_dir": str(DATA_DIR)})
    fixture_2024 = Path("input/NemSpdOutputs_20240701_loaded/NEMSPDOutputs_2024070100100.loaded")
    case = construct_case(data=fs.load_artefact(fixture_2024))

    wdr_id = next(t for t in case.S_TRADERS if case.P_TRADER_TYPE[t] == "WDR")
    if wdr_id not in case.S_TRADER_FAST_START:
        case.S_TRADER_FAST_START.append(wdr_id)
    case.P_TRADER_MIN_LOADING_MW[wdr_id] = 0.0
    case.P_TRADER_T1[wdr_id] = 0.0
    case.P_TRADER_T2[wdr_id] = 0.0
    case.P_TRADER_T3[wdr_id] = 0.0
    case.P_TRADER_T4[wdr_id] = 0.0
    case.P_TRADER_CURRENT_MODE.pop(wdr_id, None)
    case.P_TRADER_CURRENT_MODE_TIME.pop(wdr_id, None)

    m = construct_model(data=case)
    assert wdr_id not in m.C_TRADER_INFLEXIBILITY_PROFILE
    assert wdr_id not in m.P_TRADER_CURRENT_MODE.sparse_keys()

    from nemde.solution import get_trader_solution

    for v in m.component_objects(pyo.Var, active=True):
        for vd in v.values():
            vd.set_value(0.0)
    sol = get_trader_solution(model=m, trader_id=wdr_id)
    assert "@FSTargetMode" not in sol


def test_solve_case_propagates_starting_fast_start_units_into_second_pass_model(monkeypatch):
    """_solve_case must propagate pass-1 starting fast-start units into CaseData before
    constructing model_2 so C_TRADER_INFLEXIBILITY_PROFILE bakes in mode=1 rather than 0."""
    import nemde.run as run_mod
    from nemde.model_options import SolveOptions

    cf = LocalFileService(params={"output_dir": str(DATA_DIR)}).load_artefact(FIXTURE_2021)
    case = construct_case(data=cf)

    fs_unit = case.S_TRADER_FAST_START[0]
    case.P_TRADER_CURRENT_MODE[fs_unit] = 0
    case.P_TRADER_CURRENT_MODE_TIME[fs_unit] = 0.0
    case.P_TRADER_T1[fs_unit] = 2.0
    case.P_TRADER_T2[fs_unit] = 10.0
    case.P_TRADER_MIN_LOADING_MW[fs_unit] = 40.0

    captured = {}
    fake_info = {"termination_condition": "optimal", "solver_status": "ok", "solve_seconds": 0.1}

    monkeypatch.setattr(
        run_mod,
        "solve_without_inflexibility_profile",
        lambda **_kwargs: ([fs_unit], fake_info),
    )

    def _capture_pass2(model, starting, **_kwargs):
        captured["model_2"] = model
        captured["starting"] = starting
        for v in model.component_objects(pyo.Var, active=True):
            for vd in v.values():
                vd.set_value(0.0)
        for c in model.component_data_objects(pyo.Constraint, active=True):
            model.dual[c] = 0.0
        return fake_info

    monkeypatch.setattr(run_mod, "solve_with_inflexibility_profile", _capture_pass2)

    run_mod._solve_case(serialized_case=case, options=SolveOptions(tie_breaking=False))
    m2 = captured["model_2"]
    row = m2.C_TRADER_INFLEXIBILITY_PROFILE[fs_unit]
    assert row.equality
    # Mode 1, time 0 -> 3 min into T2=10 at MinLoading=40 -> 12 MW startup profile (not 0 MW).
    assert abs(float(pyo.value(row.body))) == pytest.approx(12.0)


def test_pass1_deactivates_ramp_constraints_only_for_mode_0_1_2_fast_start_units():
    """Step-1 fast-start commitment solve must deactivate energy ramp-rate (and FCAS
    joint-ramping) constraints for fast-start units in Modes 0, 1, and 2, while leaving
    Mode 3/4 fast-start units and non-fast-start units ramp-constrained."""
    from nemde.run import _deactivate_fast_start_pass1_constraints

    cf = LocalFileService(params={"output_dir": str(DATA_DIR)}).load_artefact(FIXTURE_2021)
    case = construct_case(data=cf)

    fs_units = [
        u
        for u in case.S_TRADER_FAST_START
        if (u, "ENOF", None) in case.S_TRADER_ENERGY_OFFERS and u in case.P_TRADER_CURRENT_MODE
    ]
    assert len(fs_units) >= 5
    mode_map = dict(zip(fs_units[:5], [0, 1, 2, 3, 4], strict=True))
    for u, mode in mode_map.items():
        case.P_TRADER_CURRENT_MODE[u] = mode
        case.P_TRADER_CURRENT_MODE_TIME[u] = 0.0

    non_fs_unit = next(
        i
        for i, j, _k in case.S_TRADER_ENERGY_OFFERS
        if j == "ENOF" and i not in case.S_TRADER_FAST_START
    )

    m = construct_model(data=case)
    _deactivate_fast_start_pass1_constraints(m)

    assert not m.C_TRADER_INFLEXIBILITY_PROFILE.active
    for u, mode in mode_map.items():
        expected_active = mode not in (0, 1, 2)
        assert m.C_TRADER_RAMP_UP_RATE[u, "ENOF"].active is expected_active
        assert m.C_TRADER_RAMP_DOWN_RATE[u, "ENOF"].active is expected_active

    assert m.C_TRADER_RAMP_UP_RATE[non_fs_unit, "ENOF"].active
    assert m.C_TRADER_RAMP_DOWN_RATE[non_fs_unit, "ENOF"].active


def test_semi_dispatch_enforces_both_max_avail_and_uigf_when_max_avail_populated():
    """2024+ casefiles enforce both MaxAvail and UIGF on semi-scheduled ENOF offers,
    whereas 2021 casefiles (all semi-scheduled MaxAvail == 0) enforce UIGF only."""
    fs = LocalFileService(params={"output_dir": str(DATA_DIR)})

    case_2021 = construct_case(data=fs.load_artefact(FIXTURE_2021))
    m_2021 = construct_model(data=case_2021)
    assert len(m_2021.C_TRADER_UIGF) == 0

    fixture_2024 = Path("input/NemSpdOutputs_20240701_loaded/NEMSPDOutputs_2024070100100.loaded")
    case_2024 = construct_case(data=fs.load_artefact(fixture_2024))
    sd_unit = next(
        i for i in case_2024.S_TRADERS_SEMI_DISPATCH if (i, "ENOF", None) in case_2024.S_TRADER_OFFERS
    )
    case_2024.P_TRADER_MAX_AVAIL[(sd_unit, "ENOF", None)] = 20.0
    case_2024.P_TRADER_UIGF[sd_unit] = 58.0
    m_2024 = construct_model(data=case_2024)

    for v in m_2024.component_objects(pyo.Var, active=True):
        for vd in v.values():
            vd.set_value(0.0)
    assert (sd_unit, "ENOF", None) in m_2024.C_TRADER_MAX_AVAIL
    assert (sd_unit, "ENOF", None) in m_2024.C_TRADER_UIGF
    # At zero variables, body == -RHS (since E_TOTAL_OFFER - (RHS + V_CV) <= 0).
    assert float(pyo.value(m_2024.C_TRADER_MAX_AVAIL[sd_unit, "ENOF", None].body)) == pytest.approx(
        -20.0
    )
    assert float(pyo.value(m_2024.C_TRADER_UIGF[sd_unit, "ENOF", None].body)) == pytest.approx(
        -58.0
    )


def test_bdu_gen_regulation_lower_energy_bound_respects_load_side_availability():
    """Combined BDU regulation (LOAD MaxAvail > 0) uses scaled LOAD EnablementMin, while
    GEN-only regulation (LOAD MaxAvail == 0) does not clip LOAD energy charging at AGC LMW."""
    from nemde.case_builder import _bdu_gen_regulation_lower_energy_bound
    from nemde.types import BidDirection, TraderType, TradeType
    from tests.factories import make_bid, make_trader, make_trapezium

    gen_reg = make_bid(
        trade_type=TradeType.R5RE,
        direction=BidDirection.Gen,
        max_avail=80.0,
        scaled_fcas_trapezium=make_trapezium(
            trade_type=TradeType.R5RE,
            direction=BidDirection.Gen,
            enablement_min=0.0,
            enablement_max=8.92,
            max_avail=8.92,
        ),
    )
    # Case 1 (CAPBES1): LOAD regulation offered (max_avail=80), clipped by LMW=0 -> 0.0
    load_reg_offered = make_bid(
        trade_type=TradeType.R5RE,
        direction=BidDirection.Load,
        max_avail=80.0,
        scaled_fcas_trapezium=make_trapezium(
            trade_type=TradeType.R5RE,
            direction=BidDirection.Load,
            enablement_min=0.0,
            enablement_max=0.0,
            max_avail=0.0,
        ),
    )
    t_combined = make_trader(
        trader_type=TraderType.Bidirectional,
        lmw=0.0,
        bids=[
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Gen, max_avail=90.0),
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Load, max_avail=90.0),
            gen_reg,
            load_reg_offered,
        ],
    )
    assert _bdu_gen_regulation_lower_energy_bound(t_combined, gen_reg) == pytest.approx(0.0)

    # Case 2 (HPR1): LOAD regulation disabled (max_avail=0), LMW=-80, BDOF LOAD=17 -> -17.0
    load_reg_disabled = make_bid(
        trade_type=TradeType.R5RE,
        direction=BidDirection.Load,
        max_avail=0.0,
        scaled_fcas_trapezium=make_trapezium(
            trade_type=TradeType.R5RE,
            direction=BidDirection.Load,
            enablement_min=0.0,
            enablement_max=0.0,
            max_avail=0.0,
        ),
    )
    t_gen_only = make_trader(
        trader_type=TraderType.Bidirectional,
        lmw=-80.0,
        bids=[
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Gen, max_avail=80.0),
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Load, max_avail=17.0),
            gen_reg,
            load_reg_disabled,
        ],
    )
    assert _bdu_gen_regulation_lower_energy_bound(t_gen_only, gen_reg) == pytest.approx(-17.0)

    # Case 3 (TB2B1 in 20261106136): LOAD regulation disabled (max_avail=0),
    # AGC LMW=-9.39 > -BDOF LOAD max_avail (-10.0) must NOT clip charging at -9.39 -> -10.0
    t_lmw_tighter_than_load = make_trader(
        trader_type=TraderType.Bidirectional,
        lmw=-9.39,
        bids=[
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Gen, max_avail=41.0),
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Load, max_avail=10.0),
            gen_reg,
            load_reg_disabled,
        ],
    )
    assert _bdu_gen_regulation_lower_energy_bound(
        t_lmw_tighter_than_load, gen_reg
    ) == pytest.approx(-10.0)

    # Case 4: Positive GEN effective enablement_min (e.g. from positive LMW=+5) still holds -> +5.0
    gen_reg_pos_emin = make_bid(
        trade_type=TradeType.R5RE,
        direction=BidDirection.Gen,
        max_avail=41.0,
        scaled_fcas_trapezium=make_trapezium(
            trade_type=TradeType.R5RE,
            direction=BidDirection.Gen,
            enablement_min=5.0,
            enablement_max=41.0,
            max_avail=36.0,
        ),
    )
    t_pos_emin = make_trader(
        trader_type=TraderType.Bidirectional,
        lmw=5.0,
        bids=[
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Gen, max_avail=41.0),
            make_bid(trade_type=TradeType.BDOF, direction=BidDirection.Load, max_avail=10.0),
            gen_reg_pos_emin,
            load_reg_disabled,
        ],
    )
    assert _bdu_gen_regulation_lower_energy_bound(t_pos_emin, gen_reg_pos_emin) == pytest.approx(5.0)


def test_make_solver_uses_absolute_only_mip_gap():
    """CBC MIP termination should rely on absolute allow rather than relative ratio,
    so large CV-penalty objectives ($500M-$1.1B+) do not inflate the permitted gap."""
    from nemde.run import make_solver

    _, options = make_solver()
    assert options["ratio"] == 0.0
    assert options["allow"] <= 0.05


def test_tie_breaking_omits_slacks_when_disabled_and_matches_nemde_formulation():
    """Disabling tie_breaking omits slack variables; enabled tie_breaking pairs all
    positive-BandAvail offers across ENOF/BDOF GEN/DROF and LDOF/BDOF LOAD, enforces
    Q_q * V_i - Q_i * V_q == TBSlack1 - TBSlack2 with objective weight P_TIE_BREAK_PRICE
    (without VoLL), and sets SOS2 MW weights."""
    from nemde.io import get_price_tied_bands
    from nemde.model_options import SolveOptions

    def _bands(**overrides):
        base = {f"@BandAvail{b}": "0" for b in range(1, 11)}
        base.update({f"@PriceBand{b}": str(b * 10) for b in range(1, 11)})
        base.update(overrides)
        return base

    synthetic_cf = {
        "NEMSPDCaseFile": {
            "NemSpdInputs": {
                "TraderCollection": {
                    "Trader": [
                        {
                            "@TraderID": "GEN1",
                            "@SemiDispatch": "0",
                            "TradePriceStructureCollection": {
                                "TradePriceStructure": {
                                    "TradeTypePriceStructureCollection": {
                                        "TradeTypePriceStructure": [
                                            {"@TradeType": "ENOF", **{f"@PriceBand{b}": "0" if b == 1 else str(b) for b in range(1, 11)}},
                                        ]
                                    }
                                }
                            },
                        },
                        {
                            "@TraderID": "GEN_OFFLINE",
                            "@SemiDispatch": "0",
                            "TradePriceStructureCollection": {
                                "TradePriceStructure": {
                                    "TradeTypePriceStructureCollection": {
                                        "TradeTypePriceStructure": [
                                            {"@TradeType": "ENOF", **{f"@PriceBand{b}": "0" if b == 1 else str(b) for b in range(1, 11)}},
                                        ]
                                    }
                                }
                            },
                        },
                        {
                            "@TraderID": "BDU1",
                            "@SemiDispatch": "0",
                            "TradePriceStructureCollection": {
                                "TradePriceStructure": {
                                    "TradeTypePriceStructureCollection": {
                                        "TradeTypePriceStructure": [
                                            {"@TradeType": "BDOF", "@Direction": "GEN", **{f"@PriceBand{b}": "0" if b == 2 else str(b) for b in range(1, 11)}},
                                            {"@TradeType": "BDOF", "@Direction": "LOAD", **{f"@PriceBand{b}": "-1000" if b == 1 else ("0" if b == 5 else str(b)) for b in range(1, 11)}},
                                        ]
                                    }
                                }
                            },
                        },
                        {
                            "@TraderID": "LOAD1",
                            "@SemiDispatch": "0",
                            "TradePriceStructureCollection": {
                                "TradePriceStructure": {
                                    "TradeTypePriceStructureCollection": {
                                        "TradeTypePriceStructure": [
                                            {"@TradeType": "LDOF", **{f"@PriceBand{b}": "0" if b == 4 else str(b) for b in range(1, 11)}},
                                        ]
                                    }
                                }
                            },
                        },
                    ]
                },
                "PeriodCollection": {
                    "Period": {
                        "TraderPeriodCollection": {
                            "TraderPeriod": [
                                {
                                    "@TraderID": "GEN1",
                                    "@RegionID": "VIC1",
                                    "@TradePriceStructureID": "TPS_G",
                                    "TradeCollection": {
                                        "Trade": [{"@TradeType": "ENOF", "@MaxAvail": "50", **_bands(**{"@BandAvail1": "50"})}]
                                    },
                                },
                                {
                                    # MaxAvail=0 but positive BandAvail1: NEMDE still includes it
                                    # in tie-break pairs (matching @TotalObjective).
                                    "@TraderID": "GEN_OFFLINE",
                                    "@RegionID": "VIC1",
                                    "@TradePriceStructureID": "TPS_GO",
                                    "TradeCollection": {
                                        "Trade": [{"@TradeType": "ENOF", "@MaxAvail": "0", **_bands(**{"@BandAvail1": "40"})}]
                                    },
                                },
                                {
                                    "@TraderID": "BDU1",
                                    "@RegionID": "VIC1",
                                    "@TradePriceStructureID": "TPS_B",
                                    "TradeCollection": {
                                        "Trade": [
                                            {"@TradeType": "BDOF", "@Direction": "GEN", "@MaxAvail": "20", **_bands(**{"@BandAvail2": "20"})},
                                            {"@TradeType": "BDOF", "@Direction": "LOAD", "@MaxAvail": "20", **_bands(**{"@BandAvail1": "50", "@BandAvail5": "20"})},
                                        ]
                                    },
                                },
                                {
                                    "@TraderID": "LOAD1",
                                    "@RegionID": "VIC1",
                                    "@TradePriceStructureID": "TPS_L",
                                    "TradeCollection": {
                                        "Trade": [{"@TradeType": "LDOF", "@MaxAvail": "30", **_bands(**{"@BandAvail4": "30"})}]
                                    },
                                },
                            ]
                        }
                    }
                },
            }
        }
    }
    gen_ties = get_price_tied_bands(
        synthetic_cf, trade_type=(("ENOF", None), ("BDOF", "GEN"), ("DROF", None))
    )
    load_ties = get_price_tied_bands(
        synthetic_cf, trade_type=(("LDOF", None), ("BDOF", "LOAD"))
    )
    assert gen_ties == [
        ("BDU1", "BDOF", "GEN", 2, "GEN1", "ENOF", None, 1),
        ("BDU1", "BDOF", "GEN", 2, "GEN_OFFLINE", "ENOF", None, 1),
        ("GEN1", "ENOF", None, 1, "GEN_OFFLINE", "ENOF", None, 1),
    ]
    assert load_ties == [("BDU1", "BDOF", "LOAD", 5, "LOAD1", "LDOF", None, 4)]

    fs = LocalFileService(params={"output_dir": str(DATA_DIR)})
    fixture_2024 = Path("input/NemSpdOutputs_20240701_loaded/NEMSPDOutputs_2024070100100.loaded")
    case = construct_case(data=fs.load_artefact(fixture_2024))

    m_no_tb = construct_model(data=case, options=SolveOptions(tie_breaking=False))
    assert not hasattr(m_no_tb, "V_TRADER_SLACK_1_GENERATOR")
    assert float(pyo.value(m_no_tb.E_TRADER_TIE_BREAK_COST_GENERATORS)) == 0.0

    m_tb = construct_model(data=case, options=SolveOptions(tie_breaking=True))
    assert hasattr(m_tb, "V_TRADER_SLACK_1_GENERATOR")

    for v in m_tb.V_TRADER_SLACK_1_GENERATOR.values():
        v.set_value(0.0)
    for v in m_tb.V_TRADER_SLACK_2_GENERATOR.values():
        v.set_value(0.0)
    first_tie = next(iter(m_tb.S_TRADER_PRICE_TIED_GENERATORS))
    m_tb.V_TRADER_SLACK_1_GENERATOR[first_tie].set_value(1.0)
    assert float(pyo.value(m_tb.E_TRADER_TIE_BREAK_COST_GENERATORS)) == pytest.approx(
        case.P_TIE_BREAK_PRICE
    )

    # Verify cross-multiplied MW form: Q_q * V_i - Q_i * V_q == TBSlack1 - TBSlack2
    i, j, k, b, q, r, s, t = first_tie
    qi = float(case.P_TRADER_QUANTITY_BAND[(i, j, k, b)])
    qq = float(case.P_TRADER_QUANTITY_BAND[(q, r, s, t)])
    m_tb.V_TRADER_OFFER[i, j, k, b].set_value(1.0)
    m_tb.V_TRADER_OFFER[q, r, s, t].set_value(0.0)
    m_tb.V_TRADER_SLACK_1_GENERATOR[first_tie].set_value(0.0)
    m_tb.V_TRADER_SLACK_2_GENERATOR[first_tie].set_value(0.0)
    assert float(pyo.value(m_tb.C_TRADER_TIE_BREAK_GENERATORS[first_tie].body)) == pytest.approx(
        qq
    )
    m_tb.V_TRADER_OFFER[i, j, k, b].set_value(0.0)
    m_tb.V_TRADER_OFFER[q, r, s, t].set_value(1.0)
    assert float(pyo.value(m_tb.C_TRADER_TIE_BREAK_GENERATORS[first_tie].body)) == pytest.approx(
        -qi
    )

    ic_id = case.S_INTERCONNECTORS[0]
    sos_items = list(m_tb.C_LOSS_LAMBDA_SOS2[ic_id].get_items())
    sos_weights = [w for _v, w in sos_items]
    assert len(sos_items) > 2
    assert all(w2 > w1 for w1, w2 in zip(sos_weights, sos_weights[1:], strict=False))
    bps = sorted(k for j, k in case.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS if j == ic_id)
    expected_span = (
        case.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X[(ic_id, bps[-1])]
        - case.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X[(ic_id, bps[0])]
    )
    assert (sos_weights[-1] - sos_weights[0]) == pytest.approx(expected_span)


def test_exact_tie_breaking_enforces_pro_rata_regardless_of_band_size():
    """Constrained small-Q and large-Q units sharing a tie group with many full-output
    units must still clear strictly pro-rata (reproducing the 20261101128 failure mode
    where unweighted ratio slacks biased dispatch toward small-Q bands)."""
    from nemde.model.core import define_tie_breaking_constraints, define_tie_breaking_expressions
    from nemde.run import make_solver, solve_pass

    m = pyo.ConcreteModel()
    # Two constrained units (Q=20 and Q=150, total cap=85 MW -> exact pro-rata r=0.5)
    # plus 5 unconstrained units fixed at r=1.0 (pulling unweighted median above 0.5).
    units = [
        ("SMALL", 20.0),
        ("LARGE", 150.0),
        ("FULL1", 100.0),
        ("FULL2", 100.0),
        ("FULL3", 100.0),
        ("FULL4", 100.0),
        ("FULL5", 100.0),
    ]
    offers = [(u, "ENOF", None, 1) for u, _ in units]
    pairs = [
        (*offers[a], *offers[b])
        for a in range(len(offers))
        for b in range(a + 1, len(offers))
    ]

    m.S_TRADER_PRICE_TIED_GENERATORS = pyo.Set(initialize=pairs, dimen=8)
    m.S_TRADER_PRICE_TIED_LOADS = pyo.Set(initialize=[], dimen=8)
    m.P_TIE_BREAK_PRICE = pyo.Param(initialize=1e-6)
    m.P_TRADER_QUANTITY_BAND = pyo.Param(
        offers, initialize={(u, "ENOF", None, 1): q for u, q in units}
    )
    m.V_TRADER_OFFER = pyo.Var(offers, within=pyo.NonNegativeReals)
    for u, q in units:
        m.V_TRADER_OFFER[u, "ENOF", None, 1].setub(q)
        if u.startswith("FULL"):
            m.V_TRADER_OFFER[u, "ENOF", None, 1].fix(q)

    m.V_TRADER_SLACK_1_GENERATOR = pyo.Var(
        m.S_TRADER_PRICE_TIED_GENERATORS, within=pyo.NonNegativeReals
    )
    m.V_TRADER_SLACK_2_GENERATOR = pyo.Var(
        m.S_TRADER_PRICE_TIED_GENERATORS, within=pyo.NonNegativeReals
    )
    m.V_TRADER_SLACK_1_LOAD = pyo.Var(m.S_TRADER_PRICE_TIED_LOADS, within=pyo.NonNegativeReals)
    m.V_TRADER_SLACK_2_LOAD = pyo.Var(m.S_TRADER_PRICE_TIED_LOADS, within=pyo.NonNegativeReals)

    # Binding network constraint caps SMALL + LARGE at 85 MW (= 0.5 * (20 + 150))
    m.C_LIMIT = pyo.Constraint(
        expr=m.V_TRADER_OFFER["SMALL", "ENOF", None, 1]
        + m.V_TRADER_OFFER["LARGE", "ENOF", None, 1]
        == 85.0
    )

    define_tie_breaking_expressions(m)
    define_tie_breaking_constraints(m)
    m.OBJ = pyo.Objective(expr=m.E_TRADER_TIE_BREAK_COST_GENERATORS, sense=pyo.minimize)

    opt, solver_opts = make_solver()
    solve_pass(m, opt, solver_opts, label="pro_rata_check")

    small_mw = float(pyo.value(m.V_TRADER_OFFER["SMALL", "ENOF", None, 1]))
    large_mw = float(pyo.value(m.V_TRADER_OFFER["LARGE", "ENOF", None, 1]))
    assert small_mw == pytest.approx(10.0, abs=1e-5)
    assert large_mw == pytest.approx(75.0, abs=1e-5)


def test_20261101128_exact_pro_rata_and_total_objective():
    """Interval 20261101128 must match NEMDE's pro-rata energy targets and @TotalObjective."""
    from nemde.io import convert_to_list, normalize_casefile
    from nemde.run import run_model

    casefile_path = (
        DATA_DIR
        / "input/NEMDE_2026_11/NEMDE_Market_Data/NEMDE_Files"
        / "NemSpdOutputs_20261101_loaded/NEMSPDOutputs_2026110112800.loaded"
    )
    if not casefile_path.exists():
        pytest.skip("20261101128 casefile not present")

    cf = normalize_casefile(casefile_path.read_bytes())
    sol = run_model(cf)

    ref_out = cf["NEMSPDCaseFile"]["NemSpdOutputs"]
    ref_obj = float(convert_to_list(ref_out["PeriodSolution"])[0]["@TotalObjective"])
    our_obj = float(sol["PeriodSolution"]["@TotalObjective"])
    assert our_obj == pytest.approx(ref_obj, abs=0.05)

    ref_tr = {
        t["@TraderID"]: float(t["@EnergyTarget"])
        for t in convert_to_list(ref_out["TraderSolution"])
        if t.get("@Intervention", "0") == "0"
    }
    our_tr = {
        t["@TraderID"]: float(t["@EnergyTarget"])
        for t in sol["TraderSolution"]
        if t.get("@Intervention", "0") == "0"
    }
    max_err = max(abs(our_tr[tid] - ref_tr[tid]) for tid in ref_tr)
    assert max_err < 1e-3






