"""Casefile normalisation and XML-to-domain entity parsing."""

from itertools import groupby
from operator import itemgetter

import xmltodict

from nemde.fcas import apply_fcas_trapezium_scaling
from nemde.types import (
    FCAS_TRADE_TYPES,
    Bid,
    BidBand,
    CaseParameters,
    FCASTrapezium,
    GenericConstraint,
    Interconnector,
    InterconnectorBid,
    InterconnectorFactor,
    LHSFactorCollection,
    LossModelSegment,
    NEMDEConstraintSolution,
    NEMDEInterconnectorSolution,
    NEMDETraderSolution,
    Region,
    RegionFactor,
    RHSTerm,
    Trader,
    TraderFactor,
)

CasefileInput = str | bytes | dict

# Elements that must always parse to a list, even when only one is present.
FORCE_LIST = ("Trade", "TradeTypePriceStructure")


def normalize_casefile(data: CasefileInput) -> dict:
    """Accept a raw XML casefile (str/bytes) or an already-xmltodict-parsed dict
    and return the xmltodict-shaped dict that run_model() expects."""

    if isinstance(data, dict):
        return data
    if isinstance(data, (str, bytes)):
        return xmltodict.parse(data, force_list=FORCE_LIST)
    raise TypeError(f"Unsupported casefile input type: {type(data)!r}")


def convert_to_list(list_or_dict):
    """Wrap a single xmltodict element in a list, or pass a list through.

    xmltodict collapses a one-element collection to a bare dict, so anything not
    covered by casefile_io.FORCE_LIST has to be normalised at the point of use.
    """

    if isinstance(list_or_dict, dict):
        return [list_or_dict]
    if isinstance(list_or_dict, list):
        return list_or_dict
    raise TypeError(f"Input should be a list or dict. Received {type(list_or_dict)}")


def parse_float(value) -> float:
    """Parse a required numeric XML attribute as float, raising ValueError if invalid."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"Expected numeric value for float, got {value!r}")
    try:
        return float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid float value: {value!r}") from exc


def parse_optional_float(value) -> float | None:
    """Parse an optional numeric XML attribute as float, returning None when absent."""
    if value is None:
        return None
    return parse_float(value)


def parse_int(value) -> int:
    """Parse a required integer XML attribute as int, raising ValueError if invalid."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"Expected integer value, got {value!r}")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"Expected integer value, got non-integral float {value!r}")
        return int(value)
    try:
        return int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid int value: {value!r}") from exc


def parse_optional_int(value) -> int | None:
    """Parse an optional integer XML attribute as int, returning None when absent."""
    if value is None:
        return None
    return parse_int(value)


def parse_bool(value) -> bool:
    """Parse a boolean XML attribute ('True'/'False', '1'/'0', or bool)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1"):
            return True
        if lowered in ("false", "0"):
            return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def zero_if_null(x):
    """Return 0 if value is None, otherwise return the value unchanged.

    Args:
        x: Value to check for None

    Returns:
        0 if x is None, otherwise x
    """
    return 0 if x is None else x


# =============================================================================
# TRADER PARSING
# =============================================================================


def _create_bid_bands(band_data: dict) -> list[BidBand]:
    """Extract bid bands from raw band data.

    Args:
        band_data: Dictionary containing price and quantity band data

    Returns:
        List of 10 BidBand objects with price and quantity information
    """
    return [
        BidBand(
            index=j,
            price=parse_optional_float(band_data.get(f"@PriceBand{j}")),
            quantity=parse_optional_float(band_data.get(f"@BandAvail{j}")),
        )
        for j in range(1, 11)
    ]


def _create_fcas_trapezium(band_data: dict) -> FCASTrapezium:
    """Create FCASTrapezium from raw band data.

    Args:
        band_data: Dictionary containing FCAS trapezium parameters

    Returns:
        FCASTrapezium with enablement limits, breakpoints, and max availability
    """
    return FCASTrapezium(
        trade_type=band_data["@TradeType"],
        direction=band_data.get("@Direction"),
        enablement_min=parse_optional_float(band_data.get("@EnablementMin")),
        enablement_max=parse_optional_float(band_data.get("@EnablementMax")),
        low_breakpoint=parse_optional_float(band_data.get("@LowBreakpoint")),
        high_breakpoint=parse_optional_float(band_data.get("@HighBreakpoint")),
        max_avail=parse_float(band_data["@MaxAvail"]),
    )


def _scale_fcas_trapezium_if_applicable(
    band_data: dict,
    trader_data: dict,
    initial_conditions: dict,
) -> FCASTrapezium | None:
    """Create and scale FCAS trapezium if trade type is FCAS.

    Args:
        band_data: Dictionary containing bid band data
        trader_data: Dictionary containing trader information
        initial_conditions: Dictionary containing trader initial conditions

    Returns:
        Scaled FCASTrapezium if trade type is FCAS, None otherwise
    """
    if band_data["@TradeType"] not in FCAS_TRADE_TYPES:
        return None

    trapezium = _create_fcas_trapezium(band_data)

    return apply_fcas_trapezium_scaling(
        trapezium=trapezium,
        trader_type=trader_data["@TraderType"],
        trade_type=band_data["@TradeType"],
        agc_enablement_min=parse_optional_float(initial_conditions.get("LMW")),
        agc_enablement_max=parse_optional_float(initial_conditions.get("HMW")),
        scada_ramp_dn_rate=parse_optional_float(initial_conditions.get("SCADARampDnRate")),
        scada_ramp_up_rate=parse_optional_float(initial_conditions.get("SCADARampUpRate")),
        uigf=parse_optional_float(trader_data.get("@UIGF")),
    )


def parse_trader(trader_data: dict) -> Trader:
    """Consolidate trader data into a Trader object.

    Parses raw trader data from casefile format and constructs a Trader object
    with all bids, initial conditions, and scaled FCAS trapeziums.

    Args:
        trader_data: Dictionary containing trader information, bids, and initial conditions

    Returns:
        Trader object with parsed bids and trader attributes
    """

    initial_conditions = {
        i["@InitialConditionID"]: parse_float(i["@Value"])
        for i in trader_data["TraderInitialConditionCollection"]["TraderInitialCondition"]
    }

    price_bands = {
        (
            i["@TradeType"] + "_" + i["@Direction"] if i.get("@Direction") else i["@TradeType"]
        ): i
        for i in trader_data["TradePriceStructureCollection"]["TradePriceStructure"][
            "TradeTypePriceStructureCollection"
        ]["TradeTypePriceStructure"]
    }

    quantity_bands = {
        (
            i["@TradeType"] + "_" + i["@Direction"] if i.get("@Direction") else i["@TradeType"]
        ): i
        for i in trader_data["TradeCollection"]["Trade"]
    }

    bands = {k: {**v, **price_bands[k]} for k, v in quantity_bands.items()}

    bids = [
        Bid(
            trade_type=i["@TradeType"],
            direction=i.get("@Direction"),
            ramp_up_rate=parse_optional_float(i.get("@RampUpRate")),
            ramp_dn_rate=parse_optional_float(i.get("@RampDnRate")),
            max_avail=parse_float(i["@MaxAvail"]),
            enablement_min=parse_optional_float(i.get("@EnablementMin")),
            enablement_max=parse_optional_float(i.get("@EnablementMax")),
            low_breakpoint=parse_optional_float(i.get("@LowBreakpoint")),
            high_breakpoint=parse_optional_float(i.get("@HighBreakpoint")),
            bid_bands=_create_bid_bands(band_data=i),
            scaled_fcas_trapezium=_scale_fcas_trapezium_if_applicable(
                band_data=i,
                trader_data=trader_data,
                initial_conditions=initial_conditions,
            ),
        )
        for i in bands.values()
    ]

    # NemSpdOutputs is optional (only present in published casefiles, not pure input cases).
    raw_solutions = trader_data.get("nemde_solution")
    parsed_nemde_solution = (
        [
            NEMDETraderSolution(
                intervention=str(nemde_solution["@Intervention"]),
                energy_target=parse_float(nemde_solution["@EnergyTarget"]),
                r1_target=parse_float(nemde_solution.get("@R1Target", 0)),
                r6_target=parse_float(nemde_solution["@R6Target"]),
                r60_target=parse_float(nemde_solution["@R60Target"]),
                r5_target=parse_float(nemde_solution["@R5Target"]),
                r5_reg_target=parse_float(nemde_solution["@R5RegTarget"]),
                l1_target=parse_float(nemde_solution.get("@L1Target", 0)),
                l6_target=parse_float(nemde_solution["@L6Target"]),
                l60_target=parse_float(nemde_solution["@L60Target"]),
                l5_target=parse_float(nemde_solution["@L5Target"]),
                l5_reg_target=parse_float(nemde_solution["@L5RegTarget"]),
                ramp_up_rate=parse_optional_float(nemde_solution.get("@RampUpRate")),
                ramp_dn_rate=parse_optional_float(nemde_solution.get("@RampDnRate")),
                r1_flags=parse_optional_float(nemde_solution.get("@R1Flags")),
                r6_flags=parse_optional_float(nemde_solution.get("@R6Flags")),
                r60_flags=parse_optional_float(nemde_solution.get("@R60Flags")),
                r5_flags=parse_optional_float(nemde_solution.get("@R5Flags")),
                r5_reg_flags=parse_optional_float(nemde_solution.get("@R5RegFlags")),
                l1_flags=parse_optional_float(nemde_solution.get("@L1Flags")),
                l6_flags=parse_optional_float(nemde_solution.get("@L6Flags")),
                l60_flags=parse_optional_float(nemde_solution.get("@L60Flags")),
                l5_flags=parse_optional_float(nemde_solution.get("@L5Flags")),
                l5_reg_flags=parse_optional_float(nemde_solution.get("@L5RegFlags")),
            )
            for nemde_solution in raw_solutions
        ]
        if raw_solutions
        else None
    )

    trader = Trader(
        trader_id=trader_data["@TraderID"],
        trader_type=trader_data["@TraderType"],
        region_id=trader_data["@RegionID"],
        semi_dispatch=str(trader_data["@SemiDispatch"]),
        agc_status=str(parse_optional_int(initial_conditions.get("AGCStatus"))),
        hmw=parse_optional_float(initial_conditions.get("HMW")),
        initial_energy_storage=parse_optional_float(
            initial_conditions.get("InitialEnergyStorage")
        ),
        initial_mw=parse_optional_float(initial_conditions.get("InitialMW")),
        lmw=parse_optional_float(initial_conditions.get("LMW")),
        uigf=parse_optional_float(trader_data.get("@UIGF")),
        scada_ramp_dn_rate=parse_optional_float(initial_conditions.get("SCADARampDnRate")),
        scada_ramp_up_rate=parse_optional_float(initial_conditions.get("SCADARampUpRate")),
        what_if_initial_energy_storage=parse_optional_float(
            initial_conditions.get("WhatIfInitialEnergyStorage")
        ),
        what_if_initial_mw=parse_optional_float(initial_conditions.get("WhatIfInitialMW")),
        # Bidirectional units
        import_efficiency_factor=parse_optional_float(trader_data.get("@ImportEfficiencyFactor")),
        export_efficiency_factor=parse_optional_float(trader_data.get("@ExportEfficiencyFactor")),
        min_energy_limit=parse_optional_float(trader_data.get("@MinEnergyLimit")),
        max_energy_limit=parse_optional_float(trader_data.get("@MaxEnergyLimit")),
        max_storage_capacity=parse_optional_float(trader_data.get("@MaxStorageCapacity")),
        bids=bids,
        # Fast start parameters
        fast_start=parse_optional_float(trader_data.get("@FastStart")),
        min_loading_mw=parse_optional_float(trader_data.get("@MinLoadingMW")),
        current_mode=parse_optional_int(trader_data.get("@CurrentMode")),
        current_mode_time=parse_optional_float(trader_data.get("@CurrentModeTime")),
        what_if_current_mode=parse_optional_int(trader_data.get("@WhatIfCurrentMode")),
        what_if_current_mode_time=parse_optional_float(trader_data.get("@WhatIfCurrentModeTime")),
        t1=parse_optional_float(trader_data.get("@T1")),
        t2=parse_optional_float(trader_data.get("@T2")),
        t3=parse_optional_float(trader_data.get("@T3")),
        t4=parse_optional_float(trader_data.get("@T4")),
        nemde_solution=parsed_nemde_solution,
    )

    return trader


def get_trader_objects(casefile: dict) -> list[Trader]:
    """Construct trader objects from casefile data.

    Extracts trader information from NEMDE casefile and creates Trader objects
    by combining trader collection data with trader period data.

    Args:
        casefile: Dictionary containing NEMDE casefile with trader and period information

    Returns:
        List of Trader objects with parsed bids and attributes
    """

    trader_collection = {
        i["@TraderID"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["TraderCollection"]["Trader"]
    }

    trader_period_collection = {
        i["@TraderID"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["PeriodCollection"]["Period"][
            "TraderPeriodCollection"
        ]["TraderPeriod"]
    }

    outputs = casefile["NEMSPDCaseFile"].get("NemSpdOutputs") or {}
    trader_solution = outputs.get("TraderSolution")
    trader_solution_grouped = (
        {
            k: {"nemde_solution": list(v)}
            for k, v in groupby(
                sorted(trader_solution, key=itemgetter("@TraderID")),
                key=itemgetter("@TraderID"),
            )
        }
        if trader_solution
        else {}
    )

    # Combine trader and period data and transform into Trader objects
    traders = [
        parse_trader(
            trader_data={
                **v,
                **trader_period_collection[k],
                **trader_solution_grouped.get(k, {}),
            }
        )
        for k, v in trader_collection.items()
    ]

    return traders


def parse_region(region_data: dict) -> Region:
    """Consolidate region data into a Region object.

    Parses raw region data from casefile format and constructs a Region object
    with ADE and initial demand.

    Args:
        region_data: Dictionary containing region information

    Returns:
        Region object with parsed attributes
    """

    initial_conditions = {
        i["@InitialConditionID"]: parse_float(i["@Value"])
        for i in region_data["RegionInitialConditionCollection"]["RegionInitialCondition"]
    }

    region = Region(
        region_id=region_data["@RegionID"],
        ade=initial_conditions["ADE"],
        initial_demand=initial_conditions["InitialDemand"],
        df=parse_float(region_data["@DF"]),
    )

    return region


def get_region_objects(casefile: dict) -> list[Region]:
    """Construct region objects from casefile data.

    Extracts region information from NEMDE casefile and creates Region objects
    by combining region collection data with region period data.

    Args:
        casefile: Dictionary containing NEMDE casefile with region and period information

    Returns:
        List of Region objects with parsed attributes
    """

    region_collection = {
        i["@RegionID"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["RegionCollection"]["Region"]
    }

    region_period_collection = {
        i["@RegionID"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["PeriodCollection"]["Period"][
            "RegionPeriodCollection"
        ]["RegionPeriod"]
    }

    # Combine trader and period data and transform into Trader objects
    regions = [
        parse_region(region_data={**v, **region_period_collection[k]})
        for k, v in region_collection.items()
    ]
    return regions


def parse_interconnector(interconnector_data: dict) -> Interconnector:
    """Consolidate interconnector data into an Interconnector object.

    Parses raw interconnector data from casefile format and constructs an Interconnector object
    with all attributes.

    Args:
        interconnector_data: Dictionary containing interconnector information

    Returns:
        Interconnector object with parsed attributes
    """

    initial_conditions = {
        i["@InitialConditionID"]: parse_float(i["@Value"])
        for i in interconnector_data["InterconnectorInitialConditionCollection"][
            "InterconnectorInitialCondition"
        ]
    }

    loss_model_segments = [
        LossModelSegment(
            index=index,
            limit=parse_float(segment["@Limit"]),
            factor=parse_float(segment["@Factor"]),
        )
        for index, segment in enumerate(
            interconnector_data["LossModelCollection"]["LossModel"]["SegmentCollection"]["Segment"]
        )
    ]

    bids = []
    if interconnector_data["@MNSP"] == "1":
        price_bands = {
            i["@RegionID"]: i
            for i in interconnector_data["MNSPPriceStructureCollection"]["MNSPPriceStructure"][
                "MNSPRegionPriceStructureCollection"
            ]["MNSPRegionPriceStructure"]
        }

        quantity_bands = {
            i["@RegionID"]: i for i in interconnector_data["MNSPOfferCollection"]["MNSPOffer"]
        }

        bands = {k: {**v, **price_bands[k]} for k, v in quantity_bands.items()}

        bids = [
            InterconnectorBid(
                region_id=i["@RegionID"],
                max_avail=parse_float(i["@MaxAvail"]),
                ramp_up_rate=parse_float(i["@RampUpRate"]),
                ramp_dn_rate=parse_float(i["@RampDnRate"]),
                bid_bands=_create_bid_bands(band_data=i),
            )
            for i in bands.values()
        ]

    raw_solutions = interconnector_data.get("nemde_solution")
    nemde_solution = (
        [
            NEMDEInterconnectorSolution(
                intervention=str(i["@Intervention"]),
                flow=parse_float(i["@Flow"]),
                losses=parse_float(i["@Losses"]),
                deficit=parse_float(i["@Deficit"]),
                price=parse_float(i["@Price"]),
                ideal_losses=parse_float(i["@IdealLosses"]),
            )
            for i in raw_solutions
        ]
        if raw_solutions
        else None
    )

    interconnector = Interconnector(
        interconnector_id=interconnector_data["@InterconnectorID"],
        from_region=interconnector_data["@FromRegion"],
        to_region=interconnector_data["@ToRegion"],
        initial_mw=parse_float(initial_conditions["InitialMW"]),
        what_if_initial_mw=parse_optional_float(initial_conditions.get("WhatIfInitialMW")),
        lower_limit=parse_float(interconnector_data["@LowerLimit"]),
        upper_limit=parse_float(interconnector_data["@UpperLimit"]),
        mnsp_status=str(interconnector_data["@MNSP"]),
        loss_share=parse_float(interconnector_data["LossModelCollection"]["LossModel"]["@LossShare"]),
        loss_lower_limit=parse_float(
            interconnector_data["LossModelCollection"]["LossModel"]["@LossLowerLimit"]
        ),
        loss_model_segments=loss_model_segments,
        bids=bids,
        # Only applicable for MNSP interconnectors
        to_region_lf=parse_optional_float(interconnector_data.get("@ToRegionLF")),
        to_region_lf_import=parse_optional_float(interconnector_data.get("@ToRegionLFImport")),
        to_region_lf_export=parse_optional_float(interconnector_data.get("@ToRegionLFExport")),
        from_region_lf=parse_optional_float(interconnector_data.get("@FromRegionLF")),
        from_region_lf_import=parse_optional_float(interconnector_data.get("@FromRegionLFImport")),
        from_region_lf_export=parse_optional_float(interconnector_data.get("@FromRegionLFExport")),
        nemde_solution=nemde_solution,
    )

    return interconnector


def get_interconnector_objects(casefile: dict) -> list[Interconnector]:
    """Construct interconnector objects from casefile data.

    Extracts interconnector information from NEMDE casefile and creates Interconnector objects.

    Args:
        casefile: Dictionary containing NEMDE casefile with interconnector information

    Returns:
        List of Interconnector objects with parsed attributes
    """

    interconnector_collection = {
        i["@InterconnectorID"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["InterconnectorCollection"][
            "Interconnector"
        ]
    }

    interconnector_period_collection = {
        i["@InterconnectorID"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["PeriodCollection"]["Period"][
            "InterconnectorPeriodCollection"
        ]["InterconnectorPeriod"]
    }

    outputs = casefile["NEMSPDCaseFile"].get("NemSpdOutputs") or {}
    interconnector_solution = outputs.get("InterconnectorSolution")
    interconnector_solution_grouped = (
        {
            k: {"nemde_solution": list(v)}
            for k, v in groupby(
                sorted(interconnector_solution, key=itemgetter("@InterconnectorID")),
                key=itemgetter("@InterconnectorID"),
            )
        }
        if interconnector_solution
        else {}
    )

    # Combine interconnector and period data and transform into Interconnector objects
    interconnectors = [
        parse_interconnector(
            interconnector_data={
                **v,
                **interconnector_period_collection[k],
                **interconnector_solution_grouped.get(k, {}),
            }
        )
        for k, v in interconnector_collection.items()
    ]
    return interconnectors


def to_list(x):
    """Convert input to list if it is not already a list.

    Args:
        x: Input value to convert
    Returns:
        List containing the input value(s)
    """
    return x if isinstance(x, list) else [x]


def get_trader_price_bands(data) -> dict:
    """Trader price bands"""

    traders = data.get("NEMSPDCaseFile").get("NemSpdInputs").get("TraderCollection").get("Trader")

    # Container for all price bands
    price_bands = {}
    for i in traders:
        # All trade types for a given trader
        trade_types = (
            i.get("TradePriceStructureCollection")
            .get("TradePriceStructure")
            .get("TradeTypePriceStructureCollection")
            .get("TradeTypePriceStructure")
        )

        for j in convert_to_list(trade_types):
            # Price bands
            for k in range(1, 11):
                key = (i["@TraderID"], j["@TradeType"], j.get("@Direction"), k)
                price_bands[key] = float(j.get(f"@PriceBand{k}"))

    return price_bands


def get_trader_quantity_bands(data) -> dict:
    """Get trader quantity bands"""

    traders = (
        data.get("NEMSPDCaseFile")
        .get("NemSpdInputs")
        .get("PeriodCollection")
        .get("Period")
        .get("TraderPeriodCollection")
        .get("TraderPeriod")
    )

    # Container for quantity bands
    quantity_bands = {}
    for i in traders:
        for j in convert_to_list(i.get("TradeCollection").get("Trade")):
            # Quantity bands
            for k in range(1, 11):
                key = (i["@TraderID"], j["@TradeType"], j.get("@Direction"), k)
                quantity_bands[key] = float(j[f"@BandAvail{k}"])

    return quantity_bands


def get_trader_period_attribute(data, attribute, func) -> dict:
    """Get trader period attribute"""

    return {
        i["@TraderID"]: func(i[attribute])
        for i in (
            data.get("NEMSPDCaseFile")
            .get("NemSpdInputs")
            .get("PeriodCollection")
            .get("Period")
            .get("TraderPeriodCollection")
            .get("TraderPeriod")
        )
        if i.get(attribute) is not None
    }


def reorder_tuple(input_tuple) -> tuple:
    """Sort tuples alphabetically"""

    if input_tuple[0][0] > input_tuple[1][0]:
        return tuple((input_tuple[1], input_tuple[0]))
    else:
        return tuple((input_tuple[0], input_tuple[1]))


def _normalize_offer_filter(
    trade_type: str | tuple[tuple[str, str | None], ...],
) -> set[tuple[str, str | None]] | str:
    if isinstance(trade_type, str):
        return trade_type
    return set(trade_type)


def _matches_offer_filter(
    tt: str,
    direction: str | None,
    offer_filter: set[tuple[str, str | None]] | str,
) -> bool:
    if isinstance(offer_filter, str):
        return tt == offer_filter
    return (tt, direction) in offer_filter


def _get_active_offer_bands(
    data,
    trade_type: str | tuple[tuple[str, str | None], ...],
) -> set[tuple[str, str, str | None, int]]:
    """Return offer bands with positive quantity below the trader's effective max availability.

    Bands sitting entirely at or above ``min(MaxAvail, UIGF)`` (for semi-scheduled
    ``ENOF``) or ``MaxAvail`` (for all other offers) have zero reachable dispatch
    capacity unless a capacity/UIGF violation penalty is paid, so including them in
    price-tie cliques both bloats the LP with dead constraints (e.g. solar farms
    at ``UIGF=0`` overnight or unoffered capacity parked in Band 10) and skews the
    tie-group ratio distribution. Load bids (``LDOF`` and ``BDOF LOAD``) dispatch
    from Band 10 (highest willingness-to-pay) down to Band 1, so reachable capacity
    accumulates in descending band order for loads and ascending order otherwise.
    """
    offer_filter = _normalize_offer_filter(trade_type)
    traders_meta = (
        data.get("NEMSPDCaseFile")
        .get("NemSpdInputs")
        .get("TraderCollection")
        .get("Trader")
    )
    semi_dispatch = {
        t["@TraderID"]
        for t in convert_to_list(traders_meta)
        if str(t.get("@SemiDispatch", "0")) == "1"
    }

    trader_periods = convert_to_list(
        data.get("NEMSPDCaseFile")
        .get("NemSpdInputs")
        .get("PeriodCollection")
        .get("Period")
        .get("TraderPeriodCollection")
        .get("TraderPeriod")
    )

    # Pre-IESS casefiles (e.g. 2021) populate @MaxAvail=0 across every semi-scheduled
    # ENOF offer and cap semi-scheduled output solely by @UIGF. Once semi-scheduled
    # @MaxAvail enforcement is active (2024/2025+), semi-scheduled offers populate
    # @MaxAvail > 0 and NEMDE enforces min(@MaxAvail, @UIGF).
    enforce_sd_max_avail = any(
        float(trade["@MaxAvail"]) > 0.0
        for tp in trader_periods
        if tp["@TraderID"] in semi_dispatch
        for trade in convert_to_list(tp.get("TradeCollection").get("Trade"))
        if trade["@TradeType"] == "ENOF"
    )

    active: set[tuple[str, str, str | None, int]] = set()
    for tp in trader_periods:
        tid = tp["@TraderID"]
        uigf = float(tp["@UIGF"]) if tp.get("@UIGF") is not None else None
        for trade in convert_to_list(tp.get("TradeCollection").get("Trade")):
            tt = trade["@TradeType"]
            direction = trade.get("@Direction")
            if not _matches_offer_filter(tt, direction, offer_filter):
                continue
            max_avail = float(trade["@MaxAvail"])
            if tt == "ENOF" and tid in semi_dispatch and uigf is not None:
                eff_cap = min(max_avail, uigf) if enforce_sd_max_avail else uigf
            else:
                eff_cap = max_avail
            is_load = (tt == "LDOF") or (tt == "BDOF" and direction == "LOAD")
            band_order = range(10, 0, -1) if is_load else range(1, 11)
            cum = 0.0
            for b in band_order:
                qb = float(trade[f"@BandAvail{b}"])
                if qb > 0.0 and cum < eff_cap - 1e-6:
                    active.add((tid, tt, direction, b))
                cum += qb
    return active


def get_price_tied_bands(
    data,
    trade_type: str | tuple[tuple[str, str | None], ...],
):
    """Return regionally price-tied active offer band pairs matching ``trade_type``.

    ``trade_type`` may be either a single trade-type string (e.g. ``"ENOF"``,
    ``"LDOF"``, ``"R6SE"``) or a tuple of ``(trade_type, direction)`` pairs so
    supply-side energy offers (``ENOF``, ``BDOF GEN``, ``DROF``) and demand-side
    energy bids (``LDOF``, ``BDOF LOAD``) tie across trader types within a region.
    When ``trade_type == "BDOF"``, ``GEN`` and ``LOAD`` directions are not cross-tied.
    """
    from collections import defaultdict

    offer_filter = _normalize_offer_filter(trade_type)
    price_bands = get_trader_price_bands(data)
    active_bands = _get_active_offer_bands(data, trade_type)
    trader_region = get_trader_period_attribute(data, "@RegionID", str)

    by_region: dict[str, list[tuple[float, tuple[str, str, str | None, int]]]] = defaultdict(list)
    for key, price in price_bands.items():
        if (
            _matches_offer_filter(key[1], key[2], offer_filter)
            and key in active_bands
            and key[0] in trader_region
        ):
            by_region[trader_region[key[0]]].append((price, key))

    price_tied_unique: set[tuple] = set()
    for entries in by_region.values():
        entries.sort(key=lambda x: (x[0], x[1][0], x[1][1], str(x[1][2]), x[1][3]))
        n = len(entries)
        for idx in range(n):
            p_i, key_i = entries[idx]
            jdx = idx + 1
            while jdx < n and entries[jdx][0] - p_i < 1e-6:
                key_m = entries[jdx][1]
                if key_i[0] != key_m[0] and (
                    not (offer_filter == "BDOF" and key_i[2] != key_m[2])
                ):
                    price_tied_unique.add(reorder_tuple((key_i, key_m)))
                jdx += 1

    sorted_pairs = sorted(
        price_tied_unique,
        key=lambda pair: (
            pair[0][0],
            pair[0][1],
            str(pair[0][2]),
            pair[0][3],
            pair[1][0],
            pair[1][1],
            str(pair[1][2]),
            pair[1][3],
        ),
    )
    return [
        (a[0], a[1], a[2], a[3], b[0], b[1], b[2], b[3])
        for a, b in sorted_pairs
    ]


def parse_rhs_terms(rhs_term_collection: dict | None) -> tuple[RHSTerm, ...]:
    """Parse an xmltodict ``RHSTermCollection`` node into sorted ``RHSTerm`` tuples."""
    if not rhs_term_collection:
        return ()
    raw_terms = rhs_term_collection.get("RHSTerm")
    if not raw_terms:
        return ()
    parsed = [
        RHSTerm(
            term_id=parse_int(term["@TermID"]),
            spd_id=str(term["@SpdID"]),
            spd_type=str(term["@SpdType"]),
            multiplier=parse_float(term["@Multiplier"]),
            default=parse_float(term["@Default"]),
            operation=str(term["@Operation"]) if term.get("@Operation") else None,
            group_term=parse_optional_int(term.get("@GroupTerm")),
        )
        for term in convert_to_list(raw_terms)
    ]
    parsed.sort(key=lambda t: t.term_id)
    return tuple(parsed)


def parse_generic_constraint(generic_constraint_data: dict) -> GenericConstraint:
    """Consolidate generic constraint data into a GenericConstraint object.

    Parses raw generic constraint data from casefile format and constructs a
    GenericConstraint object with all attributes.

    Args:
        generic_constraint_data: Dictionary containing generic constraint information

    Returns:
        GenericConstraint object with parsed attributes
    """

    nemde_solution = (
        NEMDEConstraintSolution(
            marginal_value=parse_float(generic_constraint_data["@MarginalValue"]),
            deficit=parse_float(generic_constraint_data["@Deficit"]),
            rhs_solution=parse_float(generic_constraint_data["@RHSSolution"]),
        )
        if "@RHSSolution" in generic_constraint_data
        else None
    )

    return GenericConstraint(
        constraint_id=generic_constraint_data["@ConstraintID"],
        intervention=str(generic_constraint_data["@Intervention"]),
        constraint_type=generic_constraint_data["@Type"],
        violation_price=parse_float(generic_constraint_data["@ViolationPrice"]),
        lhs_factor_collection=LHSFactorCollection(
            trader_factors=[
                TraderFactor(
                    trader_id=i["@TraderID"],
                    trade_type=i["@TradeType"],
                    factor=parse_float(i["@Factor"]),
                )
                for i in to_list(
                    generic_constraint_data["LHSFactorCollection"].get("TraderFactor", [])
                )
            ],
            interconnector_factors=[
                InterconnectorFactor(
                    interconnector_id=i["@InterconnectorID"],
                    factor=parse_float(i["@Factor"]),
                )
                for i in to_list(
                    generic_constraint_data["LHSFactorCollection"].get("InterconnectorFactor", [])
                )
            ],
            region_factors=[
                RegionFactor(
                    region_id=i["@RegionID"],
                    trade_type=i["@TradeType"],
                    factor=parse_float(i["@Factor"]),
                )
                for i in to_list(
                    generic_constraint_data["LHSFactorCollection"].get("RegionFactor", [])
                )
            ],
        ),
        rhs=parse_float(generic_constraint_data["@RHS"]),
        nemde_solution=nemde_solution,
        rhs_terms=parse_rhs_terms(generic_constraint_data.get("RHSTermCollection")),
        category=str(generic_constraint_data.get("@Category", "1")),
        force_scada=parse_bool(generic_constraint_data.get("@Force_SCADA", False)),
    )


def get_generic_constraint_objects(casefile: dict) -> list[GenericConstraint]:
    """Construct generic constraint objects from casefile data.

    Extracts generic constraint information from a NEMDE casefile and creates
    GenericConstraint objects.

    Args:
        casefile: Dictionary containing NEMDE casefile with generic constraint information

    Returns:
        List of GenericConstraint objects with parsed attributes
    """
    generic_constraint_period_collection = {
        i["@ConstraintID"] + "__" + i["@Version"] + "__" + i["@Intervention"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["PeriodCollection"]["Period"][
            "GenericConstraintPeriodCollection"
        ]["GenericConstraintPeriod"]
    }

    # Defines constraints applying for current period. Includes intervention status.
    generic_constraint_collection = {
        i["@ConstraintID"] + "__" + i["@Version"]: i
        for i in casefile["NEMSPDCaseFile"]["NemSpdInputs"]["GenericConstraintCollection"][
            "GenericConstraint"
        ]
    }

    outputs = casefile["NEMSPDCaseFile"].get("NemSpdOutputs") or {}
    constraint_solutions = outputs.get("ConstraintSolution")
    generic_constraint_solution = (
        {
            i["@ConstraintID"] + "__" + i["@Version"] + "__" + i["@Intervention"]: {
                "@MarginalValue": i["@MarginalValue"],
                "@Deficit": i["@Deficit"],
                "@RHSSolution": i["@RHS"],
            }
            for i in constraint_solutions
        }
        if constraint_solutions
        else {}
    )

    generic_constraints = [
        parse_generic_constraint(
            generic_constraint_data={
                **v,
                **generic_constraint_collection["__".join(k.split("__")[:-1])],
                **generic_constraint_solution.get(k, {}),
            }
        )
        for k, v in generic_constraint_period_collection.items()
    ]

    return generic_constraints



def get_case_parameters(casefile: dict) -> CaseParameters:
    """Extract case parameters from casefile data.

    Args:
        casefile: NEMDE casefile dictionary
    Returns:
        Dictionary of case parameters
    """
    parameters = casefile["NEMSPDCaseFile"]["NemSpdInputs"]["Case"]

    return CaseParameters(
        case_id=parameters["@CaseID"],
        case_type=parameters["@CaseType"],
        intervention="0" if parameters["@Intervention"] == "False" else "1",
        voll=parse_float(parameters["@VoLL"]),
        mpf=parse_float(parameters["@MPF"]),
        energy_deficit_price=parse_float(parameters["@EnergyDeficitPrice"]),
        energy_surplus_price=parse_float(parameters["@EnergySurplusPrice"]),
        ramp_rate_price=parse_float(parameters["@RampRatePrice"]),
        interconnector_price=parse_float(parameters["@InterconnectorPrice"]),
        capacity_price=parse_float(parameters["@CapacityPrice"]),
        min_energy_limit_price=parse_float(parameters.get("@MinEnergyLimitPrice", 0)),
        max_energy_limit_price=parse_float(parameters.get("@MaxEnergyLimitPrice", 0)),
        offer_price=parse_float(parameters["@OfferPrice"]),
        tie_break_price=parse_float(parameters["@TieBreakPrice"]),
        generic_constraint_price=parse_float(parameters["@GenericConstraintPrice"]),
        npl_threshold=parse_float(parameters["@NPLThreshold"]),
        mnsp_losses_price=parse_float(parameters["@MNSPLossesPrice"]),
        mnsp_offer_price=parse_float(parameters["@MNSPOfferPrice"]),
        mnsp_ramp_rate_price=parse_float(parameters["@MNSPRampRatePrice"]),
        mnsp_capacity_price=parse_float(parameters["@MNSPCapacityPrice"]),
        fast_start_price=parse_float(parameters["@FastStartPrice"]),
        satisfactory_network_price=parse_float(parameters["@Satisfactory_Network_Price"]),
        fast_start_threshold=parse_float(parameters["@FastStartThreshold"]),
        switch_run_initial_status=parse_int(parameters["@SwitchRunInitialStatus"]),
        uigf_surplus_price=parse_float(parameters["@UIGFSurplusPrice"]),
        uigf_atime=str(parameters["@UIGF_ATime"]),
        use_sos2_loss_model=parse_bool(parameters["@UseSOS2LossModel"]),
        energy_limit_price=parse_float(parameters.get("@EnergyLimitPrice", 0)),
        as_profile_price=parse_float(parameters["@ASProfilePrice"]),
        as_max_avail_price=parse_float(parameters["@ASMaxAvailPrice"]),
        as_enablement_min_price=parse_float(parameters["@ASEnablementMinPrice"]),
        as_enablement_max_price=parse_float(parameters["@ASEnablementMaxPrice"]),
    )



def get_trader_target(trader: Trader, intervention: str = "0") -> dict:
    if not trader.nemde_solution:
        return {}
    matches = [i for i in trader.nemde_solution if i.intervention == intervention]
    if not matches:
        return {}
    solution = matches[0]
    return {
        (trader.trader_id, "ENERGY_TARGET"): solution.energy_target,
        (trader.trader_id, "R1SE"): solution.r1_target,
        (trader.trader_id, "R6SE"): solution.r6_target,
        (trader.trader_id, "R60S"): solution.r60_target,
        (trader.trader_id, "R5MI"): solution.r5_target,
        (trader.trader_id, "R5RE"): solution.r5_reg_target,
        (trader.trader_id, "L1SE"): solution.l1_target,
        (trader.trader_id, "L6SE"): solution.l6_target,
        (trader.trader_id, "L60S"): solution.l60_target,
        (trader.trader_id, "L5MI"): solution.l5_target,
        (trader.trader_id, "L5RE"): solution.l5_reg_target,
    }

