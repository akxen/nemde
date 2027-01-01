# Known Discrepancies vs Real NEMDE

This document tracks backtest intervals where this repo's model disagrees with
AEMO's published `NemSpdOutputs`, **and** investigation has established a root
cause that is *not* an unresolved bug in our dispatch formulation (or is a
documented approximation).

It serves two purposes:
1. **Avoid re-investigating known intervals** when scanning batch scorecards.
2. **Provide a diagnostic playbook** so future investigators can quickly tell
   whether a newly failing casefile is another instance of a known solver/degeneracy
   phenomenon or a genuine modeling bug.

---

## Discrepancy Categories

| Category | Meaning | Action |
|---|---|---|
| `nemde-mip-gap` | Real NEMDE terminated early on a suboptimal SOS2 loss-model breakpoint within its CPLEX relative MIP gap tolerance. Our model proves a strictly lower-cost, fully SOS2-feasible optimum with no additional constraint violations. | Do not "fix" (degrading our solver's optimality to match CPLEX's early stop would hurt accuracy). |
| `primal-degeneracy` | Multiple feasible primal solutions achieve the exact same objective value (e.g. circulating loop flow burning losses at `$0.00/MWh`, or untied FCAS bids). Both solutions are equally optimal. | No model change needed unless NEMDE introduces an explicit tie-breaker. |
| `known-approximation` | Intentional or unresolved modeling simplification relative to true NEMDE. | Candidate for future model refinement if accuracy impact warrants it. |

---

## Summary Index

| CaseID | Category | Failed checks | Max price err ($/MWh) | Max IC err (MW) | ΔObj (model − NEMDE) | Verified at | Status |
|---|---|---|---|---|---|---|---|
| `20261104178` | `nemde-mip-gap` | `region`, `trader`, `interconnect` | `0.6235` | `12.6513` | `-$13.5297` (`-6.93e-7`) | `a9a0e24` | Non-bug (model strictly better) |
| `20261104192` | `nemde-mip-gap` | `region`, `interconnect` | `0.7778` | `4.3589` | `-$0.4571` (`-2.21e-8`) | `a9a0e24` | Non-bug (model strictly better) |
| `20261105144` | `primal-degeneracy` | `region`, `trader`, `interconnect` | `0.0000` | `80.0000` | `-$0.0622` (`-1.28e-8`)\* | `a9a0e24` | Non-bug (alternate optimum) |
| `20261105145` | `primal-degeneracy` | `region`, `trader`, `interconnect` | `0.0000` | `6.1016` | `+$0.0021` (`+1.10e-10`) | `a9a0e24` | Non-bug (alternate optimum) |
| `20261106087` | `nemde-mip-gap` | `region`, `trader`, `interconnect` | `0.0099` | `16.9936` | `-$4.9471` (`-3.17e-7`) | `a9a0e24` | Non-bug (model strictly better) |

\* On `20261105144`, sweeping `N-Q-MNSP1` across `[-201, -121]` MW yields an identical model objective (`-4,877,494.180146`) to 6 decimal places; the `$0.06` difference vs published `@TotalObjective` comes solely from XML input rounding on the binding `$STAN-3` CV (`1.66175 MW`).

---

## Failure Mode 1: `nemde-mip-gap` (Real NEMDE Early Termination on SOS2 Breakpoints)

### Mechanics: How and Why This Happens

1. **Piecewise-linear loss model & non-physical losses (NPL):**
   Interconnector transmission losses are convex quadratic curves approximated by
   piecewise-linear SOS2 segments (`V_LOSS_LAMBDA` in `nemde/model/losses.py`).
   When all regional prices are positive, minimizing dispatch cost naturally
   minimizes losses, so the LP relaxation (without SOS2) already puts non-zero
   weight on at most two adjacent breakpoints.

   When a region clears at a **negative price** (for example `SA1 < $0/MWh` or
   `VIC1 < $0/MWh`), the LP relaxation can lower total cost by inventing
   **non-physical losses**: putting convex weight on the extreme endpoints of the
   loss curve (e.g. `-851 MW` and `+951 MW` on `V-SA`) to burn negatively priced
   surplus energy at the same net flow. Both NEMDE (`@UseSOS2LossModel="True"`)
   and this model enforce SOS2 constraints to eliminate NPL, turning the dispatch
   into a Mixed-Integer Linear Program (MILP).

2. **Why CPLEX can stop early while CBC finds a better optimum:**
   A typical NEMDE interval has `@TotalObjective` around **`-$15M` to `-$21M`**
   (dominated by large volumes of `-$1000/MWh` bids from wind, solar, and
   inflexible plant, or even `+$500M`–`$1.1B` when constraint violation penalties
   are active).

   A MIP solver terminates when the gap between the best feasible incumbent and
   the dual lower bound satisfies its relative gap tolerance (`EPGAP` in IBM CPLEX,
   which defaults to `1e-4` = `0.01%`, or `1e-5`–`1e-6` if tightened):
   ```
   |incumbent - best_bound| / |incumbent| <= EPGAP
   ```
   On a `$20M` objective:
   - `EPGAP = 1e-4` allows up to **`$2,000`** of suboptimality.
   - `EPGAP = 1e-5` allows up to **`$200`** of suboptimality.
   - `EPGAP = 1e-6` still allows **`$20`** of suboptimality.

   During branch-and-bound (or root MIP heuristics / binary segment rounding), if
   CPLEX explores an SOS2 branch such as `flow >= breakpoint[r]` (forcing
   `lambda[0..r-1] = 0`) and immediately obtains an SOS2-feasible incumbent whose
   gap to the root LP relaxation bound is `< EPGAP`, CPLEX declares the solve
   optimal and stops — **even if the objective is strictly decreasing across
   `breakpoint[r]`** (so the point is not even a local minimum of the full SOS2
   problem).

   By contrast, our CBC solver (`nemde/run.py:make_solver`) uses an
   **absolute-only MIP gap** (`ratio=0.0, allow=0.05`), so it continues branching
   past `breakpoint[r]` and proves the global optimum within `$0.05` regardless
   of objective magnitude.

3. **Why regional prices also diverge (the fixed-branch pricing LP):**
   After the MIP finishes, NEMDE (and CBC) extracts dual prices from a final LP
   with the integer / SOS2 branch decisions fixed to the winning branch. When
   real NEMDE stops on the upper branch `flow >= breakpoint[r]` and the flow
   pushes hard against that artificial branch floor `flow == breakpoint[r]`:
   - NEMDE publishes `@InterRegionalLossFactor` equal to the **upper** adjacent
     segment slope (`[breakpoint[r], breakpoint[r+1]]`), even though the flow
     wants to move into the lower segment.
   - The artificial floor `flow >= breakpoint[r]` carries a non-zero shadow
     price in the pricing LP, shifting the regional energy price (e.g. `SA1` by
     `0.62`–`0.78 $/MWh` in `178` and `192`).

   Crucially, this can even happen on a **convex** interconnector whose own
   regional prices are strictly positive (see `20261104178` on `VIC1-NSW1` below):
   every interconnector has SOS2/segment variables in the MIP, so a root
   heuristic or branch decision can pin a non-NPL interconnector onto its root-LP
   segment while resolving NPL elsewhere, and the resulting incumbent still sits
   within `~1.4e-6` of the root LP bound.

### Tell-Tale Signatures in a Backtest Scorecard

Suspect `nemde-mip-gap` when **all** of the following hold:
- `obj_rel` is tiny (`~0.0` to `1e-5`), **and** `model_obj < actual_obj`
  (our model is **strictly cheaper** than real NEMDE, typically by `$0.10`–`$50`).
  - *Watch out for the opposite sign:* if `model_obj > actual_obj`, our model is
    worse — that usually indicates either a bug in our formulation (e.g. an
    overly tight constraint) or our own solver stopping early (as fixed for
    `20261107038`/`20261107153` in PR #38).
- At least one region has a **negative energy price**, so the LP relaxation
  (with `C_LOSS_LAMBDA_SOS2` deactivated) exhibits **non-physical losses**.
- In NEMDE's `InterconnectorSolution`, at least one interconnector sits on an
  **exact `LossModel` breakpoint** (`@Flow` equals a segment `@Limit` to 5 d.p.)
  while our model flows past that breakpoint into the adjacent segment.
- Our model has **zero additional constraint violations** compared to NEMDE.

### Diagnostic Checklist to Confirm `nemde-mip-gap` (vs a Real Model Bug)

Before classifying a new failing interval as `nemde-mip-gap`, verify **all five**
steps:

1. **Rule out input/formulation mismatches first:**
   - Check that every generic constraint's `P_GC_RHS` matches NEMDE's published
     `@RHS` (`max diff < 1e-4`), with no missing or extra constraints.
   - Check that `get_interconnector_loss_estimate(ic, actual_flow)` matches
     NEMDE's `@Losses` / `@IdealLosses`, and segment slopes match `@Factor`.
   - Check that all traders whose dispatch changed between NEMDE and our model
     are strictly within their XML `MaxAvail`, `UIGF`, band quantities, ramp
     limits, and FCAS trapeziums — and that our solution has no extra CVs.
2. **Verify LP relaxation NPL:**
   - Deactivate `m.C_LOSS_LAMBDA_SOS2` and solve the LP. Confirm at least one
     interconnector puts non-zero `V_LOSS_LAMBDA` weight on non-adjacent
     breakpoints, and note the root LP bound (`lp_obj`).
3. **Identify the breakpoint & check `@InterRegionalLossFactor`:**
   - Find the interconnector `ic` where NEMDE's `@Flow` equals an exact loss
     breakpoint `bp` while our model crosses `bp`.
   - Verify that NEMDE's published `@InterRegionalLossFactor` equals
     `(1 + LossShare * f) / (1 - (1 - LossShare) * f)` for the **adjacent
     segment on NEMDE's side** of `bp` (confirming NEMDE's active branch).
4. **Run the single-branch reproduction test (the smoking gun):**
   - Add **only** the single inequality `m.V_GC_INTERCONNECTOR[ic] >= bp` (or
     `<= bp` if NEMDE stopped on a lower branch) to our unmodified model and
     re-solve.
   - If the entire solution snaps to NEMDE verbatim — all interconnector flows
     within `~1e-5 MW`, all regional prices within `~1e-5 $/MWh`, zero trader
     diffs, and `@TotalObjective` within `~$0.005` — you have proven our model
     formulation is exact and that single SOS2 branch boundary is the *only*
     difference.
5. **Confirm strict cost improvement across the breakpoint:**
   - Check both `model_obj < actual_obj` and the relative gap from NEMDE's
     incumbent to the root LP bound:
     `(actual_obj - lp_obj) / |actual_obj|`. In all confirmed cases so far,
     this gap is well within typical CPLEX tolerances (`7e-7` to `5e-4`).

---

### Confirmed `nemde-mip-gap` Cases

#### `20261104178`
- **Verified at:** `a9a0e24`
- **Backtest symptom:** `failed=['region', 'trader', 'interconnect']`,
  `price_err=0.6235 $/MWh`, `trader_err=21.7094 MW`, `interconnect_err=12.6513 MW`,
  `obj_rel=6.93e-7`.
- **Market context:** Negative `SA1` price (`-$1.12/MWh`), near-zero `VIC1`
  (`+$0.0103/MWh`), high `NSW1` (`+$96.32/MWh`), with binding Project
  EnergyConnect loop-flow equality `L_PEC_NIL` (`1.0*NSW1-SA1 - 0.753*V-SA +
  0.139*VIC1-NSW1 == -145.993`) and binding NSW transfer limit `N::N_CNCW_2`.
- **Objective comparison:**
  - Root LP relaxation (no SOS2): `-19,521,975.5810` (NPL on `V-SA`: flow
    `-143.34 MW`, loss `59.67 MW` via breakpoints `-851`, `-264`, `+951`;
    `VIC1-NSW1` has no NPL and sits at `+241.40 MW` in segment `[238, 285]`).
  - **Our global SOS2 optimum:** `-19,521,961.8995` (`-$13.5297` lower than
    NEMDE, rel `-6.93e-7`).
  - **Real NEMDE published:** `-19,521,948.3698` (gap to LP bound `$27.21`,
    rel `1.39e-6`).
- **Dispatch & price differences:**
  | Quantity | Real NEMDE | Our model | Diff |
  |---|---|---|---|
  | `VIC1-NSW1` flow | `+238.0000 MW` (bp #54) | `+229.6811 MW` | `-8.3189 MW` |
  | `V-SA` flow | `-148.5099 MW` | `-161.1613 MW` | `-12.6513 MW` |
  | `NSW1-SA1` flow | `-290.9030 MW` | `-299.2731 MW` | `-8.3701 MW` |
  | `SA1` energy price | `-1.12000 $/MWh` | `-0.49647 $/MWh` | `+0.62353 $/MWh` |
  | `LKBONNY1` (SA1 wind, `-$1.12`) | `56.5606 MW` | `78.2700 MW` (UIGF) | `+21.7094 MW` |
  | `GPWFEST1/2` (VIC1 wind, `$0.01`) | `448.8748 MW` | `427.8063 MW` | `-21.0685 MW` |
- **Constraint violations:** Identical in both (`TARRALEA` `0.1 MW` capacity
  deficit). All GC RHS values match (`0` diffs `> 1e-4`), all loss slopes match
  to `4.1e-15`.
- **Why this is mathematically ironclad:**
  - Both ends of `VIC1-NSW1` have positive prices (`VIC1 = +$0.01`, `NSW1 =
    +$96.32`, marginal loss cost `+$38.53/MW > 0`), so `VIC1-NSW1` is strictly
    convex and can never exhibit NPL. Yet NEMDE is pinned to exact breakpoint
    `VIC1-NSW1 = 238.0000` with `@InterRegionalLossFactor = 1.070855` (matching
    upper segment `[238, 285]`, `Factor = 0.068902`, `(1 + 0.6*0.068902) / (1 -
    0.4*0.068902) = 1.070855`).
  - Sweeping `V-SA` shows the objective decreases monotonically from `V-SA =
    -148.51` (`VIC1-NSW1 = 238.0`, `obj = -19,521,948.37`) down to `V-SA =
    -161.16` (`VIC1-NSW1 = 229.68`, `obj = -19,521,961.90`), where `LKBONNY1`
    reaches its `78.27 MW` UIGF cap and replaces `$0.01/MWh` VIC wind with
    `-$1.12/MWh` SA wind.
  - **Single-branch reproduction:** Adding only `VIC1-NSW1 >= 238.0` reproduces
    NEMDE verbatim (`max_ic_err = 0.000004 MW`, `max_price_err = 0.000003
    $/MWh`, `0` trader diffs `> 0.005 MW`, `ΔObj = -$0.0037`).
  - *(Note: neighboring LP-NPL intervals the same day — `20261104174`,
    `20261104176`, and `20261104182` — all matched NEMDE to `0.0000 MW` and
    `0.0000 $/MWh`, confirming NEMDE does not lock interconnectors to their
    root-LP segments in general.)*

#### `20261104192`
- **Verified at:** `a9a0e24`
- **Backtest symptom:** `failed=['region', 'interconnect']`,
  `price_err=0.7778 $/MWh`, `trader_err=0.0078 MW` (after `trim_tied_outliers`),
  `interconnect_err=4.3589 MW`, `obj_rel=2.21e-8`.
- **Market context:** Negative `SA1` price (`-$1.075/MWh`), `VIC1 = +$0.01/MWh`,
  `NSW1 = +$78.61/MWh`, binding `L_PEC_NIL` (`RHS = -187.091`) and `N::N_CNCW_2`.
- **Objective comparison:**
  - Root LP relaxation (no SOS2): `-20,675,311.9541` (NPL on both `V-SA` at
    `+24.79 MW` / `104.47 MW` loss and `V-S-MNSP1` at `+6.00 MW` / `68.42 MW`
    loss).
  - **Our global SOS2 optimum:** `-20,675,297.0030` (`-$0.4571` lower than
    NEMDE, rel `-2.21e-8`).
  - **Real NEMDE published:** `-20,675,296.5459` (gap to LP bound `$15.41`,
    rel `7.45e-7`).
- **Dispatch & price differences:**
  | Quantity | Real NEMDE | Our model | Diff |
  |---|---|---|---|
  | `V-SA` flow | `-28.0000 MW` (bp #55) | `-28.3500 MW` | `-0.3500 MW` |
  | `VIC1-NSW1` flow | `-56.4498 MW` | `-60.8087 MW` | `-4.3589 MW` |
  | `NSW1-SA1` flow | `-200.3290 MW` | `-199.9866 MW` | `+0.3424 MW` |
  | `SA1` energy price | `-1.07515 $/MWh` | `-0.29737 $/MWh` | `+0.77778 $/MWh` |
  | `UPPTUMUT` + `TUMUT3` (NSW1, `$0.00`) | `525.3152 MW` | `530.0000 MW` | `+4.6848 MW` |
  | `GPWFWST2`/`EST1`/`EST2` (VIC1, `$0.01`) | `244.9760 MW` | `240.2451 MW` | `-4.7309 MW` |
  | `ERB01` (NSW1 BDU, `$82.94`) | `85.7941 MW` | `85.7862 MW` | `-0.0079 MW` |
- **Constraint violations:** None (`[]`) in both. All GC RHS values match (`0`
  diffs `> 1e-4`), all loss slopes match to `2.3e-15`.
- **Root cause & proof:**
  - Real NEMDE stopped at exact breakpoint `V-SA = -28.0000` (breakpoint #55,
    where `V-SA`'s loss slope crosses zero from `-0.002807` to `+0.000791`),
    publishing `@InterRegionalLossFactor = 1.000791` (upper segment `[-28, -14]`).
  - Sweeping `V-SA` across `-28.0` shows a strictly positive slope of
    `+$1.305/MW` on **both** sides of `-28.0` until `V-SA = -28.3500`, where
    `UPPTUMUT` (`280 MW`) and `TUMUT3` (`250 MW`) exhaust their `$0.00/MWh`
    Band 2 via freed `N::N_CNCW_2` headroom (`-4.36 MW` on `VIC1-NSW1`), saving
    `$0.4571` in net dispatch cost (`ERB01` `-0.0079 MW` at `$82.94` plus VIC
    wind `-4.73 MW` at `$0.01`).
  - **Single-branch reproduction:** Adding only `V-SA >= -28.0` reproduces NEMDE
    verbatim (`max_ic_err = 0.000003 MW`, `max_price_err = 0.000005 $/MWh`,
    `0` trader diffs `> 0.005 MW`, `ΔObj = -$0.0001`).

#### `20261106087`
- **Verified at:** `a9a0e24`
- **Backtest symptom:** `failed=['region', 'trader', 'interconnect']`,
  `price_err=0.0099 $/MWh`, `trader_err=16.9936 MW`,
  `interconnect_err=16.9936 MW`, `obj_rel=3.17e-7`.
- **Objective comparison:**
  - Root LP relaxation (no SOS2): `-15,624,517.2793` (NPL under negative `VIC1`
    price `-$8.00/MWh`).
  - **Our global SOS2 optimum:** `-15,616,602.3188` (`-$4.9471` lower than
    NEMDE, rel `-3.17e-7`).
  - **Real NEMDE published:** `-15,616,597.3717` (gap to LP bound `$7,919.91`,
    rel `5.07e-4`).
- **Dispatch & price differences:**
  - `T-V-MNSP1` (Basslink): NEMDE `-422.0000 MW` (exact breakpoint #9,
    `@InterRegionalLossFactor = 0.941505` = upper adjacent segment `[-422, -405]`)
    vs our model `-438.9936 MW` (`-16.9936 MW`).
  - `VIC1` energy price: NEMDE `-8.00987 $/MWh` vs our model `-8.00000 $/MWh`
    (`+0.00987 $/MWh`); `VIC1` net export `735.09` vs `753.19 MW`.
- **Constraint violations:** Identical in both (`TARRALEA` `0.1 MW` capacity
  deficit).
- **Single-branch reproduction:** Adding only `T-V-MNSP1 >= -422.0` reproduces
  NEMDE verbatim (`max_ic_err = 0.000005 MW`, `max_price_err = 0.000001 $/MWh`,
  `ΔObj = +$0.0027`).

---

## Failure Mode 2: `primal-degeneracy` (Zero-Price Parallel Interconnector Loop Flow)

### Mechanics: How and Why This Happens

`NSW1` and `QLD1` are connected by two parallel regulated interconnectors:
`NSW1-QLD1` (QNI) and `N-Q-MNSP1` (Terranora). When **both** `NSW1` and `QLD1`
clear at **`$0.00/MWh`** (typical during high daytime solar/wind output with
unconstrained `$0.00/MWh` marginal VRE bands in QLD/NSW):
- Sending `Δ MW` south on `N-Q-MNSP1` and north on `NSW1-QLD1` leaves net
  inter-regional transfer unchanged while increasing transmission losses on both
  lines.
- Because the marginal energy supplying those losses in both regions is priced
  at **`$0.00/MWh`**, the extra losses have **zero objective cost**.
- As long as neither line hits a thermal/generic limit and tie-breaking slack is
  unaffected (or balanced within the same `$0.00/MWh` tied group), a continuous
  range of `(N-Q-MNSP1, NSW1-QLD1)` flow pairs achieves the **exact same
  objective value to machine precision**. Two different LP/MIP solvers (CPLEX vs
  CBC) legitimately return different vertices of that optimal face.

### Tell-Tale Signatures & Diagnostic Checklist

Suspect `$0.00/MWh` loop-flow `primal-degeneracy` when:
- `max_price_err` is **`0.0000 $/MWh`** across all 5 regions, and the two
  connected regions (e.g. `NSW1` and `QLD1`) both clear at **`$0.00000/MWh`**.
- `obj_rel` is `~0.0` (matching to `< 1e-7`, with zero difference in energy cost,
  tie-break cost, and CVs across the alternate flows).
- Flow discrepancies appear with **opposite signs** on parallel interconnectors
  (`N-Q-MNSP1` and `NSW1-QLD1`), accompanied by matching MW shifts in
  `$0.00/MWh` generators in those regions.
- **Confirmation test:** Fix one of the parallel interconnectors (e.g.
  `N-Q-MNSP1`) at 3 points spanning NEMDE's flow and our model's flow and solve.
  If the model objective, tie-break cost, and CV penalties remain **identical to
  6 decimal places** across the sweep, the discrepancy is exact primal
  degeneracy.

---

### Confirmed `primal-degeneracy` Cases

#### `20261105144`
- **Verified at:** `a9a0e24`
- **Backtest symptom:** `failed=['region', 'trader', 'interconnect']`,
  `price_err=0.0000 $/MWh`, `trader_err=33.0781 MW`,
  `interconnect_err=80.0000 MW`, `obj_rel=1.28e-8`.
- **Prices:** `NSW1 = $0.00000`, `QLD1 = $0.00000`, `SA1 = -$20.01000`,
  `TAS1 = $105.10000`, `VIC1 = -$3.07830` (all 5 regions exact to `0.00000`).
- **Flow & net-export differences:**
  - `N-Q-MNSP1`: NEMDE `-201.0000 MW` vs model `-121.0000 MW` (`+80.0000 MW`).
  - `NSW1-QLD1`: NEMDE `+159.6961 MW` vs model `+107.4499 MW` (`-52.2463 MW`).
  - `QLD1` net export: NEMDE `87.17 MW` vs model `31.23 MW` (the `55.94 MW`
    difference is pure transmission loss burned by circulating loop flow,
    supplied by `$0.00/MWh` QLD/NSW solar/wind such as `COOPGWF1`, `WANDSF2`,
    `WARWSF1/2`).
- **Proof of exact degeneracy:** Sweeping `N-Q-MNSP1` across `-201`, `-161`, and
  `-121 MW` produces the **exact same objective to 6 decimal places**
  (`-4,877,494.180146`), with identical energy cost, tie-break cost, and CVs
  (`$STAN-3` `1.66175 MW`, `TARRALEA` `0.1 MW`). The `$0.0622` difference vs
  published `@TotalObjective = -4,877,494.1179` comes solely from XML input
  rounding on the `$STAN-3` CV.

#### `20261105145`
- **Verified at:** `a9a0e24`
- **Backtest symptom:** `failed=['region', 'trader', 'interconnect']`,
  `price_err=0.0000 $/MWh`, `trader_err=1.9761 MW`,
  `interconnect_err=6.1016 MW`, `obj_rel=1.10e-10`.
- **Prices:** `NSW1 = $0.00000`, `QLD1 = $0.00000`, `SA1 = -$20.01000`,
  `TAS1 = $105.10000`, `VIC1 = -$3.18541` (all 5 regions exact to `0.00000`).
- **Flow & net-export differences:**
  - `N-Q-MNSP1`: NEMDE `-122.8984 MW` vs model `-129.0000 MW` (`-6.1016 MW`).
  - `NSW1-QLD1`: NEMDE `+53.6210 MW` vs model `+58.0670 MW` (`+4.4460 MW`).
  - `QLD1` net export: NEMDE `85.73 MW` vs model `89.07 MW`.
- **Proof of exact degeneracy:** Same `$0.00/MWh` `NSW1`/`QLD1` loop-flow
  degeneracy as `20261105144`. Fixing `N-Q-MNSP1` at `-122.90 MW` vs `-129.00 MW`
  yields the identical objective (`-18,862,552.519283`, vs NEMDE
  `-18,862,552.521350`, diff `+$0.0021`) and identical CVs (`NRM_TAS1_VIC1`
  `9.7012 MW`, `TARRALEA` `0.1 MW`).

---

## Adding New Entries

When adding a newly investigated interval to this catalog:
1. Confirm the discrepancy still reproduces on current `main` and record the
   short git SHA.
2. Rule out model/parsing bugs first: verify generic constraint RHS values,
   loss-model segment slopes, trader bounds/ramp rates, and constraint
   violations match NEMDE's inputs and outputs.
3. Include a concrete, reproducible proof (e.g. single SOS2 branch constraint
   reproducing NEMDE verbatim, or parametric sweep showing objective invariance)
   so future readers can distinguish real regressions from known non-bug
   behaviour.
4. Add a row to the **Summary Index** using one of the controlled categories
   above (`nemde-mip-gap`, `primal-degeneracy`, `known-approximation`) so the
   table remains trivially convertible to JSON/YAML/SQLite later.
