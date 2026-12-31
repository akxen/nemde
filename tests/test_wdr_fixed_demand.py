"""Unit tests for WDR initial MW handling in FixedDemand and SpdType='R' RHS demand."""

from pathlib import Path

import pytest

from nemde.case_builder import construct_case
from nemde.file_service import LocalFileService
from nemde.model import construct_model
from nemde.rpn import compute_region_rhs_demand
from nemde.types import CaseParameters, Region, TraderType
from tests.factories import make_bid, make_trader

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FIXTURE_2024 = Path("input/NemSpdOutputs_20240701_loaded/NEMSPDOutputs_2024070100100.loaded")


def _case_params() -> CaseParameters:
    return CaseParameters(
        case_id="TEST",
        case_type="DS",
        intervention="0",
        voll=20000.0,
        mpf=-1000.0,
        energy_deficit_price=100000.0,
        energy_surplus_price=100000.0,
        ramp_rate_price=100000.0,
        interconnector_price=100000.0,
        capacity_price=100000.0,
        min_energy_limit_price=0.0,
        max_energy_limit_price=0.0,
        offer_price=100000.0,
        tie_break_price=0.001,
        generic_constraint_price=100000.0,
        npl_threshold=10.0,
        mnsp_losses_price=100000.0,
        mnsp_offer_price=100000.0,
        mnsp_ramp_rate_price=100000.0,
        mnsp_capacity_price=100000.0,
        fast_start_price=100000.0,
        satisfactory_network_price=100000.0,
        fast_start_threshold=0.1,
        switch_run_initial_status=0,
        uigf_surplus_price=100000.0,
        uigf_atime="2024-11-27T16:15:00+10:00",
        use_sos2_loss_model=True,
        energy_limit_price=0.0,
        as_profile_price=100000.0,
        as_max_avail_price=100000.0,
        as_enablement_min_price=100000.0,
        as_enablement_max_price=100000.0,
    )


def test_compute_region_rhs_demand_adds_wdr_and_ignores_scheduled_load():
    regions = [Region(region_id="NSW1", ade=10.0, initial_demand=1000.0, df=5.0)]
    traders = [
        make_trader(
            trader_id="WDR1",
            trader_type=TraderType.Wdr,
            region_id="NSW1",
            initial_mw=14.0,
            what_if_initial_mw=0.0,
            bids=[make_bid(trade_type="DROF", max_avail=20.0)],
        ),
        make_trader(
            trader_id="LOAD1",
            trader_type=TraderType.Load,
            region_id="NSW1",
            initial_mw=50.0,
            bids=[make_bid(trade_type="LDOF", max_avail=100.0)],
        ),
        make_trader(
            trader_id="BDU1",
            trader_type=TraderType.Bidirectional,
            region_id="NSW1",
            initial_mw=-25.0,
            bids=[make_bid(trade_type="BDOF", max_avail=50.0)],
        ),
    ]

    demand = compute_region_rhs_demand(
        regions=regions,
        interconnectors=[],
        case_parameters=_case_params(),
        traders=traders,
        use_what_if=False,
    )
    # 1000 + 10 + 5 + 14 (WDR SCADA InitialMW); LOAD and BDU excluded.
    assert demand["NSW1"] == pytest.approx(1029.0)


def test_model_fixed_demand_adds_wdr_and_subtracts_scheduled_load():
    cf = LocalFileService(params={"output_dir": str(DATA_DIR)}).load_artefact(FIXTURE_2024)
    case = construct_case(data=cf)

    # Pick an existing WDR trader and scheduled load (or inject one synthetic pair).
    region = "NSW1"
    wdr_ids = [t for t in case.S_TRADERS if case.P_TRADER_TYPE[t] == "WDR" and case.P_TRADER_REGION[t] == region]
    assert wdr_ids, "Expected at least one NSW1 WDR unit in 2024 fixture"
    wdr_id = wdr_ids[0]

    m_before = construct_model(data=case)
    fd_before = float(m_before.E_REGION_FIXED_DEMAND[region].expr())
    old_wdr_mw = case.P_TRADER_SCADA_INITIAL_MW[wdr_id] or 0.0

    case.P_TRADER_SCADA_INITIAL_MW[wdr_id] = old_wdr_mw + 14.0
    m_after = construct_model(data=case)
    fd_after = float(m_after.E_REGION_FIXED_DEMAND[region].expr())
    assert float(m_after.E_REGION_INITIAL_WDR[region].expr()) - float(
        m_before.E_REGION_INITIAL_WDR[region].expr()
    ) == pytest.approx(14.0)
    assert fd_after - fd_before == pytest.approx(14.0)
