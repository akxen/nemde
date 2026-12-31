"""Over-Constrained Dispatch (OCD) detection, RHS relaxation, and solution merging.

When a dispatch solve finishes with at least one violated relaxable generic
constraint (`@Category == "1"`) AND a regional energy price reaches MPC/MFP or
a regional FCAS price reaches MPC, NEMDE performs an OCD pricing rerun:

1. Relax each violated relaxable generic constraint RHS by its deficit plus a
   small offset (0.01 MW) so the relaxed pricing LP clears without that
   constraint's violation variable binding.
2. Re-solve once using the fast-start commitment determined in pass 1.
3. Preserve physical dispatch targets, violations, and original constraint
   deficits from the physical run, while replacing regional energy and FCAS
   prices with the uncapped duals from the relaxed OCD pricing run.

Note: settlement price capping at MPC/MFP happens downstream (e.g. in
DISPATCHPRICE); NEMDE's `_OCD.loaded` RegionSolution stores the raw uncapped
duals from the relaxed LP.
"""

from nemde.types import FCAS_SOLUTION_PRICE_FIELDS

OCD_RELAXATION_OFFSET = 0.01
RELAXABLE_CONSTRAINT_CATEGORY = "1"
DEFAULT_VIOLATION_TOL = 1e-6


def is_ocd_condition(
    solution: dict,
    mpc: float,
    mfp: float,
    relaxable_ids: set[str] | None = None,
    tol: float = DEFAULT_VIOLATION_TOL,
) -> bool:
    """Return True when the physical solution triggers an OCD pricing rerun.

    Requires both:
    - at least one relaxable generic constraint with ``abs(deficit) > tol``, and
    - at least one region with energy price ``>= mpc`` or ``<= mfp``, or any
      FCAS price ``>= mpc``.
    """

    has_relaxable_violation = any(
        abs(float(cs["@Deficit"])) > tol
        and (relaxable_ids is None or cs["@ConstraintID"] in relaxable_ids)
        for cs in solution.get("ConstraintSolution", [])
    )
    if not has_relaxable_violation:
        return False

    fcas_fields = tuple(FCAS_SOLUTION_PRICE_FIELDS.values())
    for rs in solution.get("RegionSolution", []):
        energy_price = float(rs["@EnergyPrice"])
        if energy_price >= mpc or energy_price <= mfp:
            return True
        for field in fcas_fields:
            if float(rs.get(field, 0.0)) >= mpc:
                return True

    return False


def compute_relaxed_rhs(
    model,
    original_rhs: dict[str, float],
    categories: dict[str, str],
    offset: float = OCD_RELAXATION_OFFSET,
    tol: float = DEFAULT_VIOLATION_TOL,
) -> dict[str, float]:
    """Compute relaxed RHS values for violated relaxable generic constraints.

    Only constraints with category ``"1"`` are eligible for relaxation.
    Returns a mapping ``{constraint_id: adjusted_rhs}`` containing only
    constraints whose violation exceeds ``tol``.
    """

    relaxed: dict[str, float] = {}
    for cid in model.S_GENERIC_CONSTRAINTS:
        if categories.get(cid, RELAXABLE_CONSTRAINT_CATEGORY) != RELAXABLE_CONSTRAINT_CATEGORY:
            continue

        ctype = model.P_GC_TYPE[cid]
        rhs = float(original_rhs[cid])

        if ctype == "LE":
            deficit = float(model.V_CV[cid].value)
            if deficit > tol:
                relaxed[cid] = rhs + deficit + offset
        elif ctype == "GE":
            deficit = float(model.V_CV[cid].value)
            if deficit > tol:
                relaxed[cid] = rhs - deficit - offset
        elif ctype == "EQ":
            lhs_deficit = float(model.V_CV_LHS[cid].value)
            rhs_deficit = float(model.V_CV_RHS[cid].value)
            if lhs_deficit > tol:
                relaxed[cid] = rhs + lhs_deficit + offset
            elif rhs_deficit > tol:
                relaxed[cid] = rhs - rhs_deficit - offset

    return relaxed


def merge_ocd_pricing_solution(
    original_solution: dict,
    ocd_solution: dict,
    relaxed_rhs: dict[str, float],
) -> dict:
    """Merge relaxed OCD pricing duals into the physical dispatch solution.

    Physical dispatch targets, PeriodSolution, InterconnectorSolution, and
    ConstraintSolution (with original violations) are preserved unchanged from
    ``original_solution``. Only ``@EnergyPrice`` and the 10 FCAS price fields
    in each ``RegionSolution`` entry are overwritten from ``ocd_solution``.
    """

    ocd_regions = {rs["@RegionID"]: rs for rs in ocd_solution["RegionSolution"]}
    fcas_fields = tuple(FCAS_SOLUTION_PRICE_FIELDS.values())

    merged_regions = []
    for rs in original_solution["RegionSolution"]:
        region_id = rs["@RegionID"]
        ocd_rs = ocd_regions[region_id]
        updated = {
            **rs,
            "@EnergyPrice": ocd_rs["@EnergyPrice"],
            **{field: ocd_rs[field] for field in fcas_fields},
        }
        merged_regions.append(updated)

    merged_case_solution = {
        **original_solution["CaseSolution"],
        "@CaseSubType": "OCD",
    }

    return {
        **original_solution,
        "CaseSolution": merged_case_solution,
        "RegionSolution": merged_regions,
        "OCDRelaxations": dict(sorted(relaxed_rhs.items())),
        "OCDConstraintSolution": ocd_solution["ConstraintSolution"],
    }
