"""Unit tests for nemde.audit and the fixed FCAS/FixedDemand/BDU formulations."""

from pathlib import Path

from nemde.audit import audit_casefile
from nemde.case_builder import construct_case
from nemde.file_service import LocalFileService
from nemde.types import CONTINGENCY_FCAS_TRADE_TYPES

FIXTURES = [
    Path("input/NemSpdOutputs_20210101_loaded/NEMSPDOutputs_2021010100100.loaded"),
    Path("input/NemSpdOutputs_20240701_loaded/NEMSPDOutputs_2024070100100.loaded"),
]


def test_audit_passes_on_committed_fixtures():
    fs = LocalFileService(params={"output_dir": str(Path(__file__).resolve().parent.parent / "data")})
    for rel in FIXTURES:
        cf = fs.load_artefact(relative_path=rel)
        report = audit_casefile(cf, pin=False)
        assert report["passed"], f"audit failed on {rel}: {report}"
        assert report["fixed_demand"]["max_err"] < 0.01
        assert report["fcas_algebraic"]["count"] == 0


def test_joint_capacity_covers_all_contingency_services():
    fs = LocalFileService(params={"output_dir": str(Path(__file__).resolve().parent.parent / "data")})
    cf = fs.load_artefact(relative_path=FIXTURES[1])
    sc = construct_case(data=cf, mode="pricing")

    upper_types = {
        tt
        for _, tt in (
            sc.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE_INDEX
            + sc.S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE_INDEX
        )
    }
    lower_types = {
        tt
        for _, tt in (
            sc.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE_INDEX
            + sc.S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE_INDEX
        )
    }

    # Both upper and lower joint capacity slopes must include both raise and lower
    # contingency services (previously each slope only included half).
    assert any(tt.startswith("L") for tt in upper_types), (
        f"missing lower contingency in upper slope: {upper_types}"
    )
    assert any(tt.startswith("R") for tt in lower_types), (
        f"missing raise contingency in lower slope: {lower_types}"
    )
    assert upper_types.issubset(set(CONTINGENCY_FCAS_TRADE_TYPES))
    assert lower_types.issubset(set(CONTINGENCY_FCAS_TRADE_TYPES))
