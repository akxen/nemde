"""RPN expression evaluator for NEMDE generic constraint RHS values.

Evaluates ``RHSTermCollection`` expressions from ``NemSpdInputs`` (plus
``GenericEquationCollection`` and ``ConstraintScadaDataCollection``) without
reading ``NemSpdOutputs``.

Execution model
---------------
Each top-level term list and each ``@GroupTerm`` sub-group runs on a small
three-register machine matching NEMDE's observed dispatch semantics:

- ``acc``: current running value (initialized to ``0.0``).
- ``stack``: LIFO stack of saved ``acc`` values.
- ``reg``: condition register set by ``POP`` and tested by ``EXLEZ``.

Non-``U`` terms resolve their value via ``@SpdType`` (``C``, ``A``, ``S``,
``W``, ``E``, ``R``, ``T``, ``I``, ``M``, ``N``, ``G``, ``X``) and apply
``@Multiplier`` either to the term value or to the operation result depending
on the operator. ``U`` (stack) terms operate directly on ``acc`` and ``stack``.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

from nemde.io import (
    convert_to_list,
    get_case_parameters,
    get_interconnector_objects,
    get_region_objects,
    get_trader_objects,
    parse_bool,
    parse_float,
    parse_rhs_terms,
)
from nemde.losses import get_interconnector_loss_estimate
from nemde.types import (
    CaseParameters,
    GenericConstraint,
    Interconnector,
    Region,
    RHSTerm,
    Trader,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScadaEntry:
    """Single SCADA measurement entry from ``ConstraintScadaData``."""

    spd_id: str
    value: float
    est_value: float
    can_use_value: bool
    can_use_last_good: bool
    can_use_est_value: bool
    ems_id: str | None = None


@dataclass(frozen=True)
class RpnContext:
    """Immutable lookup tables required to evaluate NEMDE RHS expressions."""

    scada: dict[tuple[str, str], tuple[ScadaEntry, ...]] = field(default_factory=dict)
    entered_values: dict[str, float] = field(default_factory=dict)
    non_scheduled_mw: dict[str, float] = field(default_factory=dict)
    trader_initial_mw: dict[str, float] = field(default_factory=dict)
    interconnector_initial_mw: dict[str, float] = field(default_factory=dict)
    interconnector_upper_limit: dict[str, float] = field(default_factory=dict)
    interconnector_lower_limit: dict[str, float] = field(default_factory=dict)
    region_fixed_demand: dict[str, float] = field(default_factory=dict)
    equations: dict[str, tuple[RHSTerm, ...]] = field(default_factory=dict)
    switch_run_override: float | None = None


def compute_region_rhs_demand(
    regions: list[Region],
    interconnectors: list[Interconnector],
    case_parameters: CaseParameters,
    *,
    traders: list[Trader] | None = None,
    use_what_if: bool | None = None,
) -> dict[str, float]:
    """Compute regional demand for ``SpdType='R'`` RHS terms without Pyomo.

    Equals ``InitialDemand + ADE + DF + InitialWDR - InitialAllocatedLoss - InitialMnspLoss``,
    matching NEMDE's published ``SpdType='R'`` RHS across 2021, 2024 (with active
    WDR curtailment), and modern BDU casefiles. Scheduled loads are deliberately
    not subtracted here.
    """
    from nemde.types import TraderType

    is_what_if = (
        (case_parameters.intervention == "1") if use_what_if is None else use_what_if
    )

    wdr_by_region: dict[str, float] = {}
    if traders:
        for t in traders:
            if (
                t.trader_type == TraderType.Wdr
                and t.semi_dispatch == "0"
                and t.initial_mw is not None
            ):
                wdr_by_region[t.region_id] = wdr_by_region.get(t.region_id, 0.0) + t.initial_mw

    rhs_demand: dict[str, float] = {}
    for region in regions:
        r = region.region_id
        initial_allocated_loss = 0.0
        initial_mnsp_loss = 0.0
        for ic in interconnectors:
            if r not in (ic.from_region, ic.to_region):
                continue
            initial_mw = (
                ic.what_if_initial_mw
                if is_what_if and ic.what_if_initial_mw is not None
                else ic.initial_mw
            )
            loss = get_interconnector_loss_estimate(interconnector=ic, flow=initial_mw)
            if ic.mnsp_status == "1":
                if r == ic.from_region and initial_mw >= 0:
                    initial_allocated_loss += loss
                    initial_mnsp_loss += ((ic.from_region_lf_export or 1.0) - 1.0) * (
                        initial_mw + loss
                    )
                elif r == ic.from_region and initial_mw < 0:
                    initial_mnsp_loss += ((ic.from_region_lf_import or 1.0) - 1.0) * initial_mw
                elif r == ic.to_region and initial_mw >= 0:
                    initial_mnsp_loss += ((ic.to_region_lf_import or 1.0) - 1.0) * initial_mw * -1.0
                elif r == ic.to_region and initial_mw < 0:
                    initial_allocated_loss += loss
                    initial_mnsp_loss += (
                        ((ic.to_region_lf_export or 1.0) - 1.0) * (initial_mw - loss) * -1.0
                    )
            else:
                if r == ic.from_region:
                    initial_allocated_loss += loss * ic.loss_share
                else:
                    initial_allocated_loss += loss * (1.0 - ic.loss_share)

        rhs_demand[r] = (
            region.initial_demand
            + region.ade
            + region.df
            + wdr_by_region.get(r, 0.0)
            - initial_allocated_loss
            - initial_mnsp_loss
        )
    return rhs_demand


def resolve_scada_value(entries: tuple[ScadaEntry, ...], default: float) -> float:
    """Select the effective SCADA value following NEMDE's quality flags."""
    for entry in entries:
        if entry.can_use_value:
            return entry.value
        if entry.can_use_last_good:
            return entry.value
        if entry.can_use_est_value:
            return entry.est_value
    return default


def _parse_scada_tables(inputs: dict) -> dict[tuple[str, str], tuple[ScadaEntry, ...]]:
    scada_lists: dict[tuple[str, str], list[ScadaEntry]] = {}

    scada_col = inputs.get("ConstraintScadaDataCollection") or {}
    raw_groups = scada_col.get("ConstraintScadaData")
    if not raw_groups:
        return {}

    for group in convert_to_list(raw_groups):
        spd_type = str(group["@SpdType"])
        values_col = group.get("ScadaValuesCollection") or {}
        raw_values = values_col.get("ScadaValues")
        if not raw_values:
            continue
        for v in convert_to_list(raw_values):
            spd_id = str(v["@SpdID"])
            ems_id = str(v["@EMS_ID"]) if v.get("@EMS_ID") is not None else None
            entry = ScadaEntry(
                spd_id=spd_id,
                value=parse_float(v["@Value"]),
                est_value=parse_float(v.get("@Est_Value", 0.0)),
                can_use_value=parse_bool(v.get("@Can_Use_Value", False)),
                can_use_last_good=parse_bool(v.get("@Can_Use_Last_Good", False)),
                can_use_est_value=parse_bool(v.get("@Can_Use_Est_Value", False)),
                ems_id=ems_id,
            )
            scada_lists.setdefault((spd_type, spd_id), []).append(entry)

    return {k: tuple(v) for k, v in scada_lists.items()}


def build_rpn_context(
    casefile: dict,
    *,
    regions: list[Region] | None = None,
    traders: list[Trader] | None = None,
    interconnectors: list[Interconnector] | None = None,
    case_parameters: CaseParameters | None = None,
    region_rhs_demand: dict[str, float] | None = None,
    switch_run_override: float | None = None,
    use_what_if: bool | None = None,
) -> RpnContext:
    """Build an ``RpnContext`` strictly from ``NemSpdInputs``."""
    inputs = casefile["NEMSPDCaseFile"]["NemSpdInputs"]
    period = convert_to_list(inputs["PeriodCollection"]["Period"])[0]

    if case_parameters is None:
        case_parameters = get_case_parameters(casefile)
    if regions is None:
        regions = get_region_objects(casefile)
    if traders is None:
        traders = get_trader_objects(casefile)
    if interconnectors is None:
        interconnectors = get_interconnector_objects(casefile)

    is_what_if = (
        (case_parameters.intervention == "1") if use_what_if is None else use_what_if
    )

    if region_rhs_demand is None:
        # In intervention pricing runs, RegionSolution/@FixedDemand matches the
        # physical run (SCADA InitialMW), so default SpdType='R' to use_what_if=False.
        region_rhs_demand = compute_region_rhs_demand(
            regions=regions,
            interconnectors=interconnectors,
            case_parameters=case_parameters,
            traders=traders,
            use_what_if=False,
        )

    scada = _parse_scada_tables(inputs)

    entered_values: dict[str, float] = {}
    ev_col = period.get("EnteredValuePeriodCollection") or {}
    if ev_col.get("EnteredValuePeriod"):
        for item in convert_to_list(ev_col["EnteredValuePeriod"]):
            entered_values[str(item["@SpdID"])] = parse_float(item["@Value"])

    non_scheduled_mw: dict[str, float] = {}
    nsg_col = period.get("Non_Scheduled_Generator_Collection") or {}
    if nsg_col:
        raw_nsg = next(iter(nsg_col.values()), None)
        if raw_nsg:
            for item in convert_to_list(raw_nsg):
                non_scheduled_mw[str(item["@DUID"])] = parse_float(item["@MW"])

    trader_initial_mw = {
        t.trader_id: (
            t.what_if_initial_mw
            if is_what_if and t.what_if_initial_mw is not None
            else t.initial_mw
        )
        for t in traders
        if (
            t.what_if_initial_mw
            if is_what_if and t.what_if_initial_mw is not None
            else t.initial_mw
        )
        is not None
    }

    interconnector_initial_mw = {
        ic.interconnector_id: (
            ic.what_if_initial_mw
            if is_what_if and ic.what_if_initial_mw is not None
            else ic.initial_mw
        )
        for ic in interconnectors
    }
    interconnector_from_max_avail: dict[str, float] = {}
    interconnector_to_max_avail: dict[str, float] = {}
    for ic in interconnectors:
        bid_by_region = {b.region_id: b.max_avail for b in ic.bids}
        interconnector_from_max_avail[ic.interconnector_id] = bid_by_region.get(
            ic.from_region, ic.upper_limit
        )
        interconnector_to_max_avail[ic.interconnector_id] = bid_by_region.get(
            ic.to_region, ic.lower_limit
        )

    equations: dict[str, tuple[RHSTerm, ...]] = {}
    eq_col = inputs.get("GenericEquationCollection") or {}
    if eq_col.get("GenericEquation"):
        for eq in convert_to_list(eq_col["GenericEquation"]):
            equations[str(eq["@EquationID"])] = parse_rhs_terms(eq.get("RHSTermCollection"))

    return RpnContext(
        scada=scada,
        entered_values=entered_values,
        non_scheduled_mw=non_scheduled_mw,
        trader_initial_mw=trader_initial_mw,
        interconnector_initial_mw=interconnector_initial_mw,
        interconnector_upper_limit=interconnector_from_max_avail,
        interconnector_lower_limit=interconnector_to_max_avail,
        region_fixed_demand=region_rhs_demand,
        equations=equations,
        switch_run_override=switch_run_override,
    )


def evaluate_rhs_terms(
    terms: tuple[RHSTerm, ...] | list[RHSTerm],
    context: RpnContext,
    *,
    _equation_cache: dict[str, float] | None = None,
    _visiting: set[str] | None = None,
) -> float:
    """Evaluate a sequence of ``RHSTerm`` entries into a scalar RHS value."""
    if not terms:
        return 0.0

    eq_cache = _equation_cache if _equation_cache is not None else {}
    visiting = _visiting if _visiting is not None else set()

    children: dict[int | None, list[RHSTerm]] = {}
    for term in sorted(terms, key=lambda t: t.term_id):
        children.setdefault(term.group_term, []).append(term)

    def resolve_raw(term: RHSTerm) -> float:
        st = term.spd_type
        sid = term.spd_id
        default = term.default

        if st == "G":
            return eval_group(term.term_id)
        if st == "C":
            return 1.0
        if st == "X":
            if sid in context.equations:
                if sid in eq_cache:
                    return eq_cache[sid]
                if sid in visiting:
                    raise ValueError(f"Circular GenericEquation reference: {sid!r}")
                visiting.add(sid)
                try:
                    val = evaluate_rhs_terms(
                        context.equations[sid],
                        context,
                        _equation_cache=eq_cache,
                        _visiting=visiting,
                    )
                finally:
                    visiting.discard(sid)
                eq_cache[sid] = val
                return val
            return default
        if st == "E":
            if sid in context.entered_values:
                return context.entered_values[sid]
            entries = context.scada.get(("E", sid))
            return resolve_scada_value(entries, default) if entries else default
        if st == "W":
            if context.switch_run_override is not None:
                return context.switch_run_override
            entries = context.scada.get(("W", sid))
            return resolve_scada_value(entries, default) if entries else default
        if st in ("A", "S"):
            entries = context.scada.get((st, sid))
            return resolve_scada_value(entries, default) if entries else default
        if st == "T":
            if sid in context.trader_initial_mw:
                return context.trader_initial_mw[sid]
            if sid in context.non_scheduled_mw:
                return context.non_scheduled_mw[sid]
            entries = context.scada.get(("T", sid))
            if entries:
                return resolve_scada_value(entries, default)
            # Traders absent from TraderCollection, non-scheduled generation,
            # and SCADA tables (e.g. retired/renamed DUIDs or pre-IESS split
            # BESS units) contribute 0.0 rather than term.default.
            return 0.0
        if st == "I":
            if sid in context.interconnector_initial_mw:
                return context.interconnector_initial_mw[sid]
            entries = context.scada.get(("I", sid))
            return resolve_scada_value(entries, default) if entries else default
        if st == "M":
            return context.interconnector_upper_limit.get(sid, default)
        if st == "N":
            return context.interconnector_lower_limit.get(sid, default)
        if st == "R":
            return context.region_fixed_demand.get(sid, default)
        logger.warning("Unknown RHS SpdType %r for %r; using default %s", st, sid, default)
        return default

    def eval_group(group_key: int | None) -> float:
        acc = 0.0
        has_val = False
        stack: list[float] = []
        reg = 0.0

        def pop_stack() -> float:
            return stack.pop() if stack else 0.0

        for term in children.get(group_key, ()):
            op = term.operation
            m = term.multiplier
            is_u = term.spd_type == "U"

            if op is None:
                acc = acc * m if is_u else acc + resolve_raw(term) * m
            elif op == "PUSH":
                stack.append(acc)
                acc = acc * m if is_u else resolve_raw(term) * m
            elif op == "POP":
                if is_u:
                    reg = acc
                    acc = pop_stack()
                else:
                    reg = resolve_raw(term) * m
            elif op == "EXLEZ":
                if reg <= 0.0 and stack:
                    acc, stack[-1] = stack[-1], acc
            elif op == "ADD":
                acc = (pop_stack() + acc) * m if is_u else (acc + resolve_raw(term)) * m
            elif op == "SUB":
                acc = (pop_stack() - acc) * m if is_u else (acc - resolve_raw(term)) * m
            elif op == "MUL":
                acc = (pop_stack() * acc) * m if is_u else acc * (resolve_raw(term) * m)
            elif op == "DIV":
                if is_u:
                    numerator = pop_stack()
                    acc = ((numerator / acc) if acc != 0.0 else 0.0) * m
                else:
                    denom = resolve_raw(term) * m
                    acc = (acc / denom) if denom != 0.0 else 0.0
            elif op == "MAX":
                if is_u:
                    acc = max(pop_stack(), acc) * m
                else:
                    val = resolve_raw(term)
                    acc = (val if not has_val else max(acc, val)) * m
            elif op == "MIN":
                if is_u:
                    acc = min(pop_stack(), acc) * m
                else:
                    val = resolve_raw(term)
                    acc = (val if not has_val else min(acc, val)) * m
            elif op == "ABS":
                acc = abs(acc) * m if is_u else acc + abs(resolve_raw(term)) * m
            elif op == "POW2":
                acc = (acc * acc) * m if is_u else acc + (resolve_raw(term) ** 2) * m
            elif op == "SQRT":
                if is_u:
                    acc = (math.sqrt(acc) if acc >= 0.0 else 0.0) * m
                else:
                    val = resolve_raw(term)
                    acc += (math.sqrt(val) if val >= 0.0 else 0.0) * m
            elif op == "NEG":
                acc = -acc * m if is_u else acc - resolve_raw(term) * m
            elif op == "DUP":
                stack.append(acc)
                acc *= m
            elif op == "EXCH":
                if stack:
                    acc, stack[-1] = stack[-1], acc
            elif op == "STEP":
                if is_u:
                    acc = (1.0 if acc > 0.0 else 0.0) * m
                else:
                    acc += (1.0 if resolve_raw(term) > 0.0 else 0.0) * m
            elif op == "RSD":
                if stack:
                    stack.append(acc)
                    acc = stack.pop(0)
            elif op == "RSU":
                if stack:
                    stack.insert(0, acc)
                    acc = stack.pop()
            else:
                raise ValueError(f"Unsupported RPN operation: {op!r}")

            has_val = True

        return acc

    return eval_group(None)


def evaluate_generic_constraint_rhs(
    constraint: GenericConstraint,
    context: RpnContext,
    *,
    equation_cache: dict[str, float] | None = None,
) -> float:
    """Evaluate a generic constraint's RHS from its ``rhs_terms`` or fallback ``rhs``."""
    if not constraint.rhs_terms:
        return constraint.rhs
    return evaluate_rhs_terms(
        constraint.rhs_terms,
        context,
        _equation_cache=equation_cache,
    )
