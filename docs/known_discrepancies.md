# Known Discrepancies vs Real NEMDE

This document tracks backtest intervals where our model's dispatch or pricing
differs from AEMO's published `NemSpdOutputs`, **and** investigation has
established a clear root cause that is *not* an unresolved bug in our dispatch
formulation (or is an intentional/known approximation).

The goal is to avoid re-investigating already-understood intervals during batch
backtests, while keeping a structured record that can later be converted into a
machine-readable catalog or database.

## Discrepancy Categories

| Category | Meaning |
|---|---|
| `nemde-mip-gap` | Real NEMDE stopped early on a suboptimal SOS2 loss-model breakpoint within its CPLEX relative MIP gap tolerance. Our model proves a strictly lower-cost, fully SOS2-feasible optimum with no additional constraint violations. |
| `primal-degeneracy` | Multiple optimal primal solutions share the exact same objective value (e.g. circulating loop flow burning losses at `$0.00/MWh`, or untied FCAS bids). Both solutions are equally optimal. |
| `known-approximation` | Intentional or unresolved modeling simplification relative to true NEMDE. |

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

## Case Details

### `nemde-mip-gap` — Real NEMDE Early Termination on SOS2 Breakpoints

When negative regional prices create non-physical losses (NPL) in the LP
relaxation, both NEMDE and this model solve an SOS2 MILP over the piecewise-linear
interconnector loss curves. Because NEMDE's `@TotalObjective` is typically
`-$15M` to `-$21M` (dominated by `-$1000/MWh` bids), a relative MIP gap of
`1e-6`–`1e-4` corresponds to `$15`–`$2,000` of slack. In the cases below, real
NEMDE terminated on an upper SOS2 branch/segment within that tolerance and ran
its fixed-branch pricing LP there, while CBC (`ratio=0.0, allow=0.05`) proves a
strictly lower-cost SOS2-feasible optimum.

#### `20261104178`
- **Verified at:** `a9a0e24`
- **Symptom:** `region`, `trader` (`LKBONNY1` `+21.71 MW`), `interconnect` (`V-SA` `-12.65 MW`, `NSW1-SA1` `-8.37 MW`, `VIC1-NSW1` `-8.32 MW`); `SA1` price `-0.4965` vs `-1.1200 $/MWh`.
- **Objective:** Model `-19,521,961.8995` vs NEMDE `-19,521,948.3698` (`-$13.5297`, rel `-6.93e-7`). Root LP bound `-19,521,975.58` (NEMDE gap to LP bound `$27.21`, rel `1.39e-6`).
- **Constraint violations:** Identical (`TARRALEA` `0.1 MW` capacity violation in both).
- **Root cause & proof:**
  - LP relaxation exhibits NPL on `V-SA` while `VIC1-NSW1` sits in `[238, 285]` (`LP_flow = 241.40 MW`).
  - Real NEMDE stopped at exact breakpoint `VIC1-NSW1 = 238.0000` with `@InterRegionalLossFactor = 1.070855` (the upper segment `[238, 285]` slope), even though `VIC1` (`+$0.01`) and `NSW1` (`+$96.32`) both have positive prices (marginal loss cost `+$38.53/MW > 0`) and moving below `238 MW` strictly lowers cost (`-$1.07/MW`).
  - Adding the single constraint `VIC1-NSW1 >= 238.0` reproduces NEMDE verbatim: `max_ic_err = 0.000004 MW`, `max_price_err = 0.000003 $/MWh`, `0` trader diffs `> 0.005 MW`, `ΔObj = -$0.0037`.

#### `20261104192`
- **Verified at:** `a9a0e24`
- **Symptom:** `region` (`NSW1`/`VIC1` net export `±4.7 MW`), `interconnect` (`VIC1-NSW1` `-4.36 MW`, `V-SA` `-0.35 MW`, `NSW1-SA1` `+0.34 MW`); `SA1` price `-0.2974` vs `-1.0752 $/MWh`.
- **Objective:** Model `-20,675,297.0030` vs NEMDE `-20,675,296.5459` (`-$0.4571`, rel `-2.21e-8`). Root LP bound `-20,675,311.95` (NEMDE gap to LP bound `$15.41`, rel `7.45e-7`).
- **Constraint violations:** None (`[]`) in both.
- **Root cause & proof:**
  - LP relaxation exhibits NPL on `V-SA` and `V-S-MNSP1` under binding `L_PEC_NIL` and `N::N_CNCW_2`.
  - Real NEMDE stopped at exact breakpoint `V-SA = -28.0000` (breakpoint #55) with `@InterRegionalLossFactor = 1.000791` (the upper segment `[-28, -14]` slope). Moving left to `V-SA = -28.3500` frees `N::N_CNCW_2` headroom for `$0.00/MWh` Snowy hydro (`UPPTUMUT`, `TUMUT3`), strictly reducing cost (`-$1.30/MW`).
  - Adding the single constraint `V-SA >= -28.0` reproduces NEMDE verbatim: `max_ic_err = 0.000003 MW`, `max_price_err = 0.000005 $/MWh`, `0` trader diffs `> 0.005 MW`, `ΔObj = -$0.0001`.

#### `20261106087`
- **Verified at:** `a9a0e24`
- **Symptom:** `region`, `trader`, `interconnect` (`T-V-MNSP1` `-438.9936` vs `-422.0000 MW`, diff `-16.9936 MW`); `VIC1` price `-8.0000` vs `-8.0099 $/MWh`.
- **Objective:** Model `-15,616,602.3188` vs NEMDE `-15,616,597.3717` (`-$4.9471`, rel `-3.17e-7`). Root LP bound `-15,624,517.28`.
- **Constraint violations:** Identical (`TARRALEA` `0.1 MW` capacity violation in both).
- **Root cause & proof:**
  - Real NEMDE stopped at exact breakpoint `T-V-MNSP1 = -422.0000` (breakpoint #9) with `@InterRegionalLossFactor = 0.941505` (upper adjacent segment `[-422, -405]` slope).
  - Adding the single constraint `T-V-MNSP1 >= -422.0` reproduces NEMDE verbatim: `max_ic_err = 0.000005 MW`, `max_price_err = 0.000001 $/MWh`, `ΔObj = +$0.0027`.

---

### `primal-degeneracy` — Alternate Optima with Identical Objective

#### `20261105144`
- **Verified at:** `a9a0e24`
- **Symptom:** `region` (`QLD1` net export `31.23` vs `87.17 MW`), `trader` (QLD/NSW `$0.00/MWh` VRE), `interconnect` (`N-Q-MNSP1` `-121.00` vs `-201.00 MW`, `NSW1-QLD1` `+107.45` vs `+159.70 MW`); all regional prices exact (`max_price_err = 0.00000 $/MWh`).
- **Objective:** Model `-4,877,494.1801` vs NEMDE `-4,877,494.1179` (identical to 6 decimal places across loop-flow shifts).
- **Root cause & proof:**
  - Both `NSW1` and `QLD1` clear at `$0.00000/MWh`.
  - Parallel paths `N-Q-MNSP1` (Terranora) and `NSW1-QLD1` (QNI) can circulate loop flow and burn transmission losses supplied by `$0.00/MWh` marginal solar/wind with zero change in energy cost, tie-break cost, or constraint violations.
  - Fixing `N-Q-MNSP1` to `-201`, `-161`, or `-121 MW` produces the exact same model objective (`-4,877,494.180146`) to 6 decimal places.

#### `20261105145`
- **Verified at:** `a9a0e24`
- **Symptom:** `region` (`QLD1` net export `89.07` vs `85.73 MW`), `trader`, `interconnect` (`N-Q-MNSP1` `-129.00` vs `-122.90 MW`, `NSW1-QLD1` `+58.07` vs `+53.62 MW`); all regional prices exact (`max_price_err = 0.00000 $/MWh`).
- **Objective:** Model `-18,862,552.5193` vs NEMDE `-18,862,552.5214` (`+$0.0021`, rel `+1.10e-10`).
- **Root cause & proof:**
  - Same `$0.00/MWh` `NSW1`/`QLD1` parallel-interconnector loop-flow degeneracy as `20261105144`. Fixing `N-Q-MNSP1` to `-122.90` vs `-129.00 MW` leaves the model objective identical to 6 decimal places (`-18,862,552.519283`).

---

## Adding New Entries

When adding a newly investigated interval:
1. Confirm the discrepancy still reproduces on current `main` and record the short git SHA.
2. Verify that all generic constraint RHS values, loss-model slopes, and trader bounds match NEMDE's inputs (ruling out a formulation or parsing bug).
3. Include a minimal reproduction proof (e.g. single SOS2 branch constraint reproducing NEMDE, or parametric sweep showing zero objective change) so future readers can distinguish real regressions from known non-bug behaviour.
