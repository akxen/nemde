"""Unit tests for intervention pricing ("0") and physical dispatch ("1") runs."""

from nemde.backtest import check_period_solution
from nemde.case_builder import (
    _effective_interconnectors,
    _effective_traders,
    _resolve_generic_constraint_rhs,
    construct_cases,
)
from nemde.io import get_trader_target, parse_generic_constraint, parse_trader
from nemde.losses import get_mnsp_region_loss_indicator
from nemde.rpn import RpnContext
from nemde.run import _merge_intervention_solutions
from nemde.types import (
    GenericConstraint,
    Interconnector,
    LHSFactorCollection,
    LossModelSegment,
    NEMDETraderSolution,
    RHSTerm,
)
from tests.factories import make_trader


def _trader_solution(intervention: str, energy_target: float) -> NEMDETraderSolution:
    return NEMDETraderSolution(
        intervention=intervention,
        energy_target=energy_target,
        r1_target=0.0,
        r6_target=0.0,
        r60_target=0.0,
        r5_target=0.0,
        r5_reg_target=0.0,
        l1_target=0.0,
        l6_target=0.0,
        l60_target=0.0,
        l5_target=0.0,
        l5_reg_target=0.0,
        ramp_up_rate=None,
        ramp_dn_rate=None,
        r1_flags=None,
        r6_flags=None,
        r60_flags=None,
        r5_flags=None,
        r5_reg_flags=None,
        l1_flags=None,
        l6_flags=None,
        l60_flags=None,
        l5_flags=None,
        l5_reg_flags=None,
    )


def _minimal_casefile(case_intervention: str = "True") -> dict:
    """Minimal normalized casefile with one trader, one region, one IC, and 3 GCs."""
    band_zero = {f"@PriceBand{i}": "10" for i in range(1, 11)}
    qty_zero = {f"@BandAvail{i}": "10" for i in range(1, 11)}

    def _gc(cid: str, intervention: str, force_scada: str, rhs: str, terms=None):
        entry = {
            "@ConstraintID": cid,
            "@Version": "V1",
            "@Type": "LE",
            "@ViolationPrice": "100000",
            "@RHS": rhs,
            "@Force_SCADA": force_scada,
            "LHSFactorCollection": {
                "TraderFactor": {"@TraderID": "GEN1", "@TradeType": "ENOF", "@Factor": "1"}
            },
        }
        if terms is not None:
            entry["RHSTermCollection"] = {"RHSTerm": terms}
        period_entry = {
            "@ConstraintID": cid,
            "@Version": "V1",
            "@Intervention": intervention,
            "@Category": "1",
        }
        return entry, period_entry

    gc_dyn, gcp_dyn = _gc(
        "GC_DYN",
        "0",
        "False",
        "0",
        terms=[
            {
                "@TermID": "1",
                "@SpdID": "GEN1",
                "@SpdType": "T",
                "@Multiplier": "1",
                "@Default": "0",
            }
        ],
    )
    gc_scada, gcp_scada = _gc(
        "GC_SCADA",
        "0",
        "True",
        "0",
        terms=[
            {
                "@TermID": "1",
                "@SpdID": "GEN1",
                "@SpdType": "T",
                "@Multiplier": "1",
                "@Default": "0",
            }
        ],
    )
    gc_int, gcp_int = _gc("GC_INT_ONLY", "1", "False", "75")

    return {
        "NEMSPDCaseFile": {
            "NemSpdInputs": {
                "Case": {
                    "@CaseID": "TESTCASE1",
                    "@CaseType": "DS",
                    "@Intervention": case_intervention,
                    "@VoLL": "20000",
                    "@MPF": "-1000",
                    "@EnergyDeficitPrice": "1000000",
                    "@EnergySurplusPrice": "1000000",
                    "@RampRatePrice": "100000",
                    "@InterconnectorPrice": "100000",
                    "@CapacityPrice": "100000",
                    "@OfferPrice": "100000",
                    "@TieBreakPrice": "0.001",
                    "@GenericConstraintPrice": "100000",
                    "@NPLThreshold": "10",
                    "@MNSPLossesPrice": "100000",
                    "@MNSPOfferPrice": "100000",
                    "@MNSPRampRatePrice": "100000",
                    "@MNSPCapacityPrice": "100000",
                    "@FastStartPrice": "100000",
                    "@Satisfactory_Network_Price": "100000",
                    "@FastStartThreshold": "0.1",
                    "@SwitchRunInitialStatus": "0",
                    "@UIGFSurplusPrice": "100000",
                    "@UIGF_ATime": "2024-11-27T16:15:00+10:00",
                    "@UseSOS2LossModel": "True",
                    "@ASProfilePrice": "100000",
                    "@ASMaxAvailPrice": "100000",
                    "@ASEnablementMinPrice": "100000",
                    "@ASEnablementMaxPrice": "100000",
                },
                "RegionCollection": {
                    "Region": [
                        {
                            "@RegionID": "NSW1",
                            "RegionInitialConditionCollection": {
                                "RegionInitialCondition": [
                                    {"@InitialConditionID": "InitialDemand", "@Value": "500"},
                                    {"@InitialConditionID": "ADE", "@Value": "0"},
                                    {"@InitialConditionID": "DF", "@Value": "0"},
                                ]
                            },
                        }
                    ]
                },
                "TraderCollection": {
                    "Trader": [
                        {
                            "@TraderID": "GEN1",
                            "@TraderType": "GENERATOR",
                            "@RegionID": "NSW1",
                            "@SemiDispatch": "0",
                            "@FastStart": "1",
                            "@MinLoadingMW": "20",
                            "@CurrentMode": "3",
                            "@CurrentModeTime": "12.0",
                            "@WhatIfCurrentMode": "2",
                            "@WhatIfCurrentModeTime": "4.0",
                            "@T1": "5",
                            "@T2": "5",
                            "@T3": "5",
                            "@T4": "5",
                            "TraderInitialConditionCollection": {
                                "TraderInitialCondition": [
                                    {"@InitialConditionID": "InitialMW", "@Value": "100.0"},
                                    {"@InitialConditionID": "WhatIfInitialMW", "@Value": "40.0"},
                                    {"@InitialConditionID": "AGCStatus", "@Value": "1"},
                                    {"@InitialConditionID": "SCADARampUpRate", "@Value": "60.0"},
                                    {"@InitialConditionID": "SCADARampDnRate", "@Value": "60.0"},
                                ]
                            },
                            "TradePriceStructureCollection": {
                                "TradePriceStructure": {
                                    "TradeTypePriceStructureCollection": {
                                        "TradeTypePriceStructure": [
                                            {"@TradeType": "ENOF", **band_zero}
                                        ]
                                    }
                                }
                            },
                        }
                    ]
                },
                "InterconnectorCollection": {
                    "Interconnector": [
                        {
                            "@InterconnectorID": "IC1",
                            "@FromRegion": "NSW1",
                            "@ToRegion": "VIC1",
                            "@MNSP": "0",
                            "InterconnectorInitialConditionCollection": {
                                "InterconnectorInitialCondition": [
                                    {"@InitialConditionID": "InitialMW", "@Value": "50.0"},
                                    {"@InitialConditionID": "WhatIfInitialMW", "@Value": "10.0"},
                                ]
                            },
                            "LossModelCollection": {
                                "LossModel": {
                                    "@LossShare": "0.5",
                                    "@LossLowerLimit": "100",
                                    "SegmentCollection": {
                                        "Segment": [{"@Limit": "100", "@Factor": "0.05"}]
                                    },
                                }
                            },
                        }
                    ]
                },
                "GenericConstraintCollection": {
                    "GenericConstraint": [gc_dyn, gc_scada, gc_int]
                },
                "PeriodCollection": {
                    "Period": {
                        "RegionPeriodCollection": {
                            "RegionPeriod": [
                                {
                                    "@RegionID": "NSW1",
                                    "@ADE": "0",
                                    "@InitialDemand": "500",
                                    "@DF": "0",
                                }
                            ]
                        },
                        "TraderPeriodCollection": {
                            "TraderPeriod": [
                                {
                                    "@TraderID": "GEN1",
                                    "@RegionID": "NSW1",
                                    "TradeCollection": {
                                        "Trade": [
                                            {
                                                "@TradeType": "ENOF",
                                                "@MaxAvail": "100",
                                                "@RampUpRate": "60",
                                                "@RampDnRate": "60",
                                                **qty_zero,
                                            }
                                        ]
                                    },
                                }
                            ]
                        },
                        "InterconnectorPeriodCollection": {
                            "InterconnectorPeriod": [
                                {
                                    "@InterconnectorID": "IC1",
                                    "@LowerLimit": "100",
                                    "@UpperLimit": "100",
                                }
                            ]
                        },
                        "GenericConstraintPeriodCollection": {
                            "GenericConstraintPeriod": [gcp_dyn, gcp_scada, gcp_int]
                        },
                    }
                },
            },
            "NemSpdOutputs": {
                "TraderSolution": [
                    {
                        "@TraderID": "GEN1",
                        "@Intervention": "0",
                        "@EnergyTarget": "45.0",
                        "@R6Target": "0",
                        "@R60Target": "0",
                        "@R5Target": "0",
                        "@R5RegTarget": "0",
                        "@L6Target": "0",
                        "@L60Target": "0",
                        "@L5Target": "0",
                        "@L5RegTarget": "0",
                    },
                    {
                        "@TraderID": "GEN1",
                        "@Intervention": "1",
                        "@EnergyTarget": "95.0",
                        "@R6Target": "0",
                        "@R60Target": "0",
                        "@R5Target": "0",
                        "@R5RegTarget": "0",
                        "@L6Target": "0",
                        "@L60Target": "0",
                        "@L5Target": "0",
                        "@L5RegTarget": "0",
                    },
                ]
            },
        }
    }


def test_parse_generic_constraint_force_scada():
    base = {
        "@ConstraintID": "C1",
        "@Intervention": "0",
        "@Type": "LE",
        "@ViolationPrice": "1000",
        "@RHS": "50",
        "LHSFactorCollection": {},
    }
    assert parse_generic_constraint(base).force_scada is False
    assert parse_generic_constraint({**base, "@Force_SCADA": "True"}).force_scada is True
    assert parse_generic_constraint({**base, "@Force_SCADA": "False"}).force_scada is False


def test_parse_trader_keeps_both_interventions_and_what_if_mode():
    cf = _minimal_casefile("True")
    trader_dict = {
        **cf["NEMSPDCaseFile"]["NemSpdInputs"]["TraderCollection"]["Trader"][0],
        **cf["NEMSPDCaseFile"]["NemSpdInputs"]["PeriodCollection"]["Period"][
            "TraderPeriodCollection"
        ]["TraderPeriod"][0],
        "nemde_solution": cf["NEMSPDCaseFile"]["NemSpdOutputs"]["TraderSolution"],
    }
    trader = parse_trader(trader_dict)
    assert trader.current_mode == 3
    assert trader.current_mode_time == 12.0
    assert trader.what_if_current_mode == 2
    assert trader.what_if_current_mode_time == 4.0
    assert [s.intervention for s in trader.nemde_solution] == ["0", "1"]
    assert get_trader_target(trader, intervention="0")[("GEN1", "ENERGY_TARGET")] == 45.0
    assert get_trader_target(trader, intervention="1")[("GEN1", "ENERGY_TARGET")] == 95.0
    assert get_trader_target(trader, intervention="9") == {}


def test_mnsp_region_loss_indicator_use_what_if():
    ic = Interconnector(
        interconnector_id="MNSP1",
        from_region="NSW1",
        to_region="QLD1",
        initial_mw=20.0,
        what_if_initial_mw=-15.0,
        lower_limit=100.0,
        upper_limit=100.0,
        mnsp_status="1",
        loss_share=0.5,
        loss_lower_limit=100.0,
        loss_model_segments=[LossModelSegment(index=0, limit=100.0, factor=0.05)],
        bids=[],
        to_region_lf=1.0,
        to_region_lf_import=1.0,
        to_region_lf_export=1.0,
        from_region_lf=1.0,
        from_region_lf_import=1.0,
        from_region_lf_export=1.0,
        nemde_solution=None,
    )
    assert get_mnsp_region_loss_indicator(ic, "NSW1", use_what_if=False) == 1
    assert get_mnsp_region_loss_indicator(ic, "NSW1", use_what_if=True) == 0
    assert get_mnsp_region_loss_indicator(ic, "QLD1", use_what_if=True) == 1
    ic_no_whatif = ic._replace(what_if_initial_mw=None)
    assert get_mnsp_region_loss_indicator(ic_no_whatif, "NSW1", use_what_if=True) == 1


def test_effective_helpers_fallback_to_scada():
    t = make_trader(
        initial_mw=100.0,
        what_if_initial_mw=None,
        current_mode=3,
        current_mode_time=10.0,
        what_if_current_mode=None,
        what_if_current_mode_time=None,
    )
    eff = _effective_traders([t], use_what_if=True)[0]
    assert eff.initial_mw == 100.0
    assert eff.current_mode == 3
    assert eff.current_mode_time == 10.0

    ic = Interconnector(
        interconnector_id="IC1",
        from_region="NSW1",
        to_region="VIC1",
        initial_mw=50.0,
        what_if_initial_mw=None,
        lower_limit=100.0,
        upper_limit=100.0,
        mnsp_status="0",
        loss_share=0.5,
        loss_lower_limit=100.0,
        loss_model_segments=[],
        bids=[],
        to_region_lf=None,
        to_region_lf_import=None,
        to_region_lf_export=None,
        from_region_lf=None,
        from_region_lf_import=None,
        from_region_lf_export=None,
        nemde_solution=None,
    )
    assert _effective_interconnectors([ic], use_what_if=True)[0].initial_mw == 50.0


def test_resolve_generic_constraint_rhs_respects_force_scada():
    term = (
        RHSTerm(term_id=1, spd_id="GEN1", spd_type="T", multiplier=1.0, default=0.0),
    )
    empty_lhs = LHSFactorCollection([], [], [])
    gc_dyn = GenericConstraint("DYN", "0", "LE", 1000.0, empty_lhs, 0.0, None, term, force_scada=False)
    gc_fs = GenericConstraint("FS", "0", "LE", 1000.0, empty_lhs, 0.0, None, term, force_scada=True)
    ctx_scada = RpnContext(trader_initial_mw={"GEN1": 100.0})
    ctx_whatif = RpnContext(trader_initial_mw={"GEN1": 40.0})

    rhs = _resolve_generic_constraint_rhs([gc_dyn, gc_fs], ctx_scada, rpn_context_whatif=ctx_whatif)
    assert rhs == {"DYN": 40.0, "FS": 100.0}


def test_construct_cases_returns_all_runs_without_mode():
    cf = _minimal_casefile(case_intervention="True")
    cases = construct_cases(cf)
    assert len(cases) == 2

    pricing, physical = cases
    assert pricing.P_INTERVENTION_STATUS == "0"
    assert pricing.P_TRADER_EFFECTIVE_INITIAL_MW["GEN1"] == 40.0
    assert pricing.P_TRADER_SCADA_INITIAL_MW["GEN1"] == 100.0
    assert pricing.P_TRADER_CURRENT_MODE["GEN1"] == 2
    assert pricing.P_TRADER_CURRENT_MODE_TIME["GEN1"] == 4.0
    assert pricing.P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW["IC1"] == 10.0
    assert pricing.P_INTERCONNECTOR_SCADA_INITIAL_MW["IC1"] == 50.0
    assert set(pricing.S_GENERIC_CONSTRAINTS) == {"GC_DYN", "GC_SCADA"}
    assert pricing.P_GC_RHS["GC_DYN"] == 40.0
    assert pricing.P_GC_RHS["GC_SCADA"] == 100.0
    assert pricing.P_TRADER_TARGET[("GEN1", "ENERGY_TARGET")] == 45.0

    assert physical.P_INTERVENTION_STATUS == "1"
    assert physical.P_TRADER_EFFECTIVE_INITIAL_MW["GEN1"] == 100.0
    assert physical.P_TRADER_CURRENT_MODE["GEN1"] == 3
    assert physical.P_TRADER_CURRENT_MODE_TIME["GEN1"] == 12.0
    assert physical.P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW["IC1"] == 50.0
    assert set(physical.S_GENERIC_CONSTRAINTS) == {"GC_DYN", "GC_SCADA", "GC_INT_ONLY"}
    assert physical.P_GC_RHS["GC_DYN"] == 100.0
    assert physical.P_GC_RHS["GC_SCADA"] == 100.0
    assert physical.P_GC_RHS["GC_INT_ONLY"] == 75.0
    assert physical.P_TRADER_TARGET[("GEN1", "ENERGY_TARGET")] == 95.0

    # A casefile with Case/@Intervention="False" but an @Intervention="1" generic
    # constraint should still produce both runs.
    cf_gc_only = _minimal_casefile(case_intervention="False")
    assert len(construct_cases(cf_gc_only)) == 2

    # A truly non-intervention casefile returns a single @Intervention="0" run.
    cf_normal = _minimal_casefile(case_intervention="False")
    inputs = cf_normal["NEMSPDCaseFile"]["NemSpdInputs"]
    gc_list = inputs["GenericConstraintCollection"]["GenericConstraint"]
    inputs["GenericConstraintCollection"]["GenericConstraint"] = [
        g for g in gc_list if g["@ConstraintID"] != "GC_INT_ONLY"
    ]
    gcp_col = inputs["PeriodCollection"]["Period"]["GenericConstraintPeriodCollection"]
    gcp_col["GenericConstraintPeriod"] = [
        g for g in gcp_col["GenericConstraintPeriod"] if g["@Intervention"] == "0"
    ]
    normal_cases = construct_cases(cf_normal)
    assert len(normal_cases) == 1
    assert normal_cases[0].P_INTERVENTION_STATUS == "0"
    assert normal_cases[0].P_TRADER_EFFECTIVE_INITIAL_MW["GEN1"] == 100.0
    assert set(normal_cases[0].S_GENERIC_CONSTRAINTS) == {"GC_DYN", "GC_SCADA"}


def test_merge_intervention_solutions_and_ocd_propagation():
    pricing = {
        "CaseSolution": {"@InterventionStatus": "0", "@CaseSubType": "OCD"},
        "PeriodSolution": {"@Intervention": "0", "@TotalObjective": 100.0},
        "RegionSolution": [{"@RegionID": "NSW1", "@Intervention": "0", "@EnergyPrice": 55.0}],
        "TraderSolution": [{"@TraderID": "GEN1", "@Intervention": "0", "@EnergyTarget": 45.0}],
        "InterconnectorSolution": [{"@InterconnectorID": "IC1", "@Intervention": "0"}],
        "ConstraintSolution": [{"@ConstraintID": "GC_DYN", "@Intervention": "0"}],
        "ObjectiveBreakdown": [{"term": "pricing"}],
        "ConstraintViolations": [{"name": "v0"}],
        "OCDRelaxations": {"GC_DYN": 41.0},
        "OCDConstraintSolution": [{"@ConstraintID": "GC_DYN", "@Deficit": 0.0}],
        "SolverInfo": {"solve_seconds": 1.2, "termination_condition": "optimal"},
    }
    physical = {
        "CaseSolution": {"@InterventionStatus": "1"},
        "PeriodSolution": {"@Intervention": "1", "@TotalObjective": 200.0},
        "RegionSolution": [{"@RegionID": "NSW1", "@Intervention": "1", "@EnergyPrice": 80.0}],
        "TraderSolution": [{"@TraderID": "GEN1", "@Intervention": "1", "@EnergyTarget": 95.0}],
        "InterconnectorSolution": [{"@InterconnectorID": "IC1", "@Intervention": "1"}],
        "ConstraintSolution": [
            {"@ConstraintID": "GC_DYN", "@Intervention": "1"},
            {"@ConstraintID": "GC_INT_ONLY", "@Intervention": "1"},
        ],
        "ObjectiveBreakdown": [{"term": "physical"}],
        "ConstraintViolations": [{"name": "v1"}],
        "SolverInfo": {"solve_seconds": 1.8, "termination_condition": "optimal"},
    }

    merged = _merge_intervention_solutions(pricing, physical)
    assert merged["CaseSolution"]["@InterventionStatus"] == "1"
    assert merged["CaseSolution"]["@CaseSubType"] == "OCD"
    assert merged["OCDRelaxations"] == {"GC_DYN": 41.0}
    assert len(merged["PeriodSolution"]) == 2
    assert len(merged["RegionSolution"]) == 2
    assert len(merged["TraderSolution"]) == 2
    assert len(merged["ConstraintSolution"]) == 3
    assert merged["SolverInfo"]["intervention"] is True
    assert merged["SolverInfo"]["solve_seconds"] == 3.0


def test_backtest_check_period_solution_handles_list():
    cf = {
        "NEMSPDCaseFile": {
            "NemSpdInputs": {"Case": {"@CaseID": "TEST1"}},
            "NemSpdOutputs": {
                "PeriodSolution": [
                    {"@Intervention": "0", "@TotalObjective": "100.0"},
                    {"@Intervention": "1", "@TotalObjective": "200.0"},
                ]
            },
        }
    }
    sol = {
        "PeriodSolution": [
            {"@Intervention": "0", "@TotalObjective": "100.5"},
            {"@Intervention": "1", "@TotalObjective": "199.0"},
        ]
    }
    df = check_period_solution(cf, sol, run_id="20261231T000000Z", git_sha="abc1234")
    by_iv = dict(zip(df["intervention"], df["actual_minus_estimated"], strict=True))
    assert by_iv == {"0": -0.5, "1": 1.0}
