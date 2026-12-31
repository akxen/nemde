"""MNSP and SOS2 interconnector loss-model expressions and constraints."""

import pyomo.environ as pyo


def define_mnsp_expressions(m):
    """Expressions for MNSP loss model"""

    def mnsp_from_cp_flow_rule(m, i):
        """Net flow at FromRegion connection point for MNSP loss model"""

        from_region = m.P_INTERCONNECTOR_FROM_REGION[i]

        return m.V_GC_INTERCONNECTOR[i] + (
            m.V_LOSS[i] * m.P_MNSP_REGION_LOSS_INDICATOR[i, from_region]
        )

    # MNSP FromRegion connection point flow
    m.E_MNSP_FROM_CP_FLOW = pyo.Expression(m.S_MNSPS, rule=mnsp_from_cp_flow_rule)

    def mnsp_to_cp_flow_rule(m, i):
        """Net flow at ToRegion connection point for MNSP loss model"""

        to_region = m.P_INTERCONNECTOR_TO_REGION[i]

        return m.V_GC_INTERCONNECTOR[i] - (
            m.V_LOSS[i] * m.P_MNSP_REGION_LOSS_INDICATOR[i, to_region]
        )

    # MNSP ToRegion connection point flow
    m.E_MNSP_TO_CP_FLOW = pyo.Expression(m.S_MNSPS, rule=mnsp_to_cp_flow_rule)

    def mnsp_from_region_loss_rule(m, i):
        """MNSP loss allocated to given region"""

        return ((m.P_MNSP_FROM_REGION_LF_EXPORT[i] - 1) * m.V_MNSP_FROM_REGION_EXPORT[i]) + (
            m.P_MNSP_FROM_REGION_LF_IMPORT[i] - 1
        ) * m.V_MNSP_FROM_REGION_IMPORT[i]

    # MNSP from region loss
    m.E_MNSP_FROM_REGION_LOSS = pyo.Expression(m.S_MNSPS, rule=mnsp_from_region_loss_rule)

    def mnsp_to_region_loss_rule(m, i):
        """MNSP loss allocated to given region"""

        return ((m.P_MNSP_TO_REGION_LF_EXPORT[i] - 1) * m.V_MNSP_TO_REGION_EXPORT[i] * -1) + (
            m.P_MNSP_TO_REGION_LF_IMPORT[i] - 1
        ) * m.V_MNSP_TO_REGION_IMPORT[i] * -1

    # MNSP from region loss
    m.E_MNSP_TO_REGION_LOSS = pyo.Expression(m.S_MNSPS, rule=mnsp_to_region_loss_rule)

    return m



def define_mnsp_constraints(m):
    """Define MNSP ramping constraints"""

    def mnsp_ramp_up_rule(m, i, j):
        """MNSP ramp-up constraint"""

        return (
            m.V_MNSP_TOTAL_OFFER[i, j]
            <= m.P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW[i]
            + (m.P_MNSP_RAMP_UP_RATE[i, j] / 12)
            + m.V_CV_MNSP_RAMP_UP[i, j]
        )

    # MNSP ramp up constraint
    m.C_MNSP_RAMP_UP = pyo.Constraint(m.S_MNSP_OFFERS, rule=mnsp_ramp_up_rule)

    def mnsp_ramp_down_rule(m, i, j):
        """MNSP ramp-down constraint"""

        return m.V_MNSP_TOTAL_OFFER[i, j] + m.V_CV_MNSP_RAMP_DOWN[
            i, j
        ] >= m.P_INTERCONNECTOR_EFFECTIVE_INITIAL_MW[i] - (m.P_MNSP_RAMP_DOWN_RATE[i, j] / 12)

    # MNSP ramp down constraint
    m.C_MNSP_RAMP_DOWN = pyo.Constraint(m.S_MNSP_OFFERS, rule=mnsp_ramp_down_rule)

    def mnsp_flow_direction_1_rule(m, i):
        """Indicator constraint 1 to define MNSP flow direction"""

        return m.V_GC_INTERCONNECTOR[i] >= -1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i])

    # Constraint used to get flow direction for MNSP
    m.C_MNSP_FLOW_DIRECTION_1 = pyo.Constraint(m.S_MNSPS, rule=mnsp_flow_direction_1_rule)

    def mnsp_flow_direction_2_rule(m, i):
        """Indicator constraint 2 to define MNSP flow direction"""

        return m.V_GC_INTERCONNECTOR[i] <= 1000 * m.V_MNSP_FLOW_DIRECTION[i]

    # Constraint used to get flow direction for MNSP
    m.C_MNSP_FLOW_DIRECTION_2 = pyo.Constraint(m.S_MNSPS, rule=mnsp_flow_direction_2_rule)

    def mnsp_from_export_flow_1_rule(m, i):
        """From region export flow rule 1"""

        return (
            m.E_MNSP_FROM_CP_FLOW[i] - (1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i]))
            <= m.V_MNSP_FROM_REGION_EXPORT[i]
        )

    # Constraint used to determine FromRegionExport flow
    m.C_MNSP_FROM_REGION_EXPORT_1 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_export_flow_1_rule)

    def mnsp_from_export_flow_2_rule(m, i):
        """From region export flow rule 2"""

        return m.V_MNSP_FROM_REGION_EXPORT[i] <= m.E_MNSP_FROM_CP_FLOW[i] + (
            1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i])
        )

    # Constraint used to determine FromRegionExport flow
    m.C_MNSP_FROM_REGION_EXPORT_2 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_export_flow_2_rule)

    def mnsp_from_export_flow_3_rule(m, i):
        """From region export flow rule 3"""

        return -1000 * m.V_MNSP_FLOW_DIRECTION[i] <= m.V_MNSP_FROM_REGION_EXPORT[i]

    # Constraint used to determine FromRegionExport flow
    m.C_MNSP_FROM_REGION_EXPORT_3 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_export_flow_3_rule)

    def mnsp_from_export_flow_4_rule(m, i):
        """From region export flow rule 4"""

        return m.V_MNSP_FROM_REGION_EXPORT[i] <= 1000 * m.V_MNSP_FLOW_DIRECTION[i]

    # Constraint used to determine FromRegionExport flow
    m.C_MNSP_FROM_REGION_EXPORT_4 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_export_flow_4_rule)

    def mnsp_from_import_flow_1_rule(m, i):
        """From region import flow 1"""

        return (
            m.E_MNSP_FROM_CP_FLOW[i] - (1000 * m.V_MNSP_FLOW_DIRECTION[i])
            <= m.V_MNSP_FROM_REGION_IMPORT[i]
        )

    # Constraint used to determine FromRegionImport flow
    m.C_MNSP_FROM_REGION_IMPORT_1 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_import_flow_1_rule)

    def mnsp_from_import_flow_2_rule(m, i):
        """From region import flow 2"""

        return m.V_MNSP_FROM_REGION_IMPORT[i] <= m.E_MNSP_FROM_CP_FLOW[i] + (
            1000 * m.V_MNSP_FLOW_DIRECTION[i]
        )

    # Constraint used to determine FromRegionImport flow
    m.C_MNSP_FROM_REGION_IMPORT_2 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_import_flow_2_rule)

    def mnsp_from_import_flow_3_rule(m, i):
        """From region import flow 3"""

        return -1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i]) <= m.V_MNSP_FROM_REGION_IMPORT[i]

    # Constraint used to determine FromRegionImport flow
    m.C_MNSP_FROM_REGION_IMPORT_3 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_import_flow_3_rule)

    def mnsp_from_import_flow_4_rule(m, i):
        """From region import flow 4"""

        return m.V_MNSP_FROM_REGION_IMPORT[i] <= 1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i])

    # Constraint used to determine FromRegionImport flow
    m.C_MNSP_FROM_REGION_IMPORT_4 = pyo.Constraint(m.S_MNSPS, rule=mnsp_from_import_flow_4_rule)

    def mnsp_to_export_flow_1_rule(m, i):
        """ToRegion Export flow 1"""

        return (
            m.E_MNSP_TO_CP_FLOW[i] - (1000 * m.V_MNSP_FLOW_DIRECTION[i])
            <= m.V_MNSP_TO_REGION_EXPORT[i]
        )

    # MNSP ToRegion export flow condition 1
    m.C_MNSP_TO_REGION_EXPORT_1 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_export_flow_1_rule)

    def mnsp_to_export_flow_2_rule(m, i):
        """ToRegion Export flow 2"""

        return m.V_MNSP_TO_REGION_EXPORT[i] <= m.E_MNSP_TO_CP_FLOW[i] + (
            1000 * m.V_MNSP_FLOW_DIRECTION[i]
        )

    # MNSP ToRegion export flow condition 2
    m.C_MNSP_TO_REGION_EXPORT_2 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_export_flow_2_rule)

    def mnsp_to_export_flow_3_rule(m, i):
        """ToRegion Export flow 3"""

        return -1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i]) <= m.V_MNSP_TO_REGION_EXPORT[i]

    # MNSP ToRegion export flow condition 3
    m.C_MNSP_TO_REGION_EXPORT_3 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_export_flow_3_rule)

    def mnsp_to_export_flow_4_rule(m, i):
        """ToRegion Export flow 4"""

        return m.V_MNSP_TO_REGION_EXPORT[i] <= 1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i])

    # MNSP ToRegion export flow condition 4
    m.C_MNSP_TO_REGION_EXPORT_4 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_export_flow_4_rule)

    def mnsp_to_import_flow_1_rule(m, i):
        """ToRegion import flow 1"""

        return (
            m.E_MNSP_TO_CP_FLOW[i] - (1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i]))
            <= m.V_MNSP_TO_REGION_IMPORT[i]
        )

    # MNSP ToRegion import flow condition 1
    m.C_MNSP_TO_REGION_IMPORT_1 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_import_flow_1_rule)

    def mnsp_to_import_flow_2_rule(m, i):
        """ToRegion import flow 2"""

        return m.V_MNSP_TO_REGION_IMPORT[i] <= m.E_MNSP_TO_CP_FLOW[i] + (
            1000 * (1 - m.V_MNSP_FLOW_DIRECTION[i])
        )

    # MNSP ToRegion import flow condition 2
    m.C_MNSP_TO_REGION_IMPORT_2 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_import_flow_2_rule)

    def mnsp_to_import_flow_3_rule(m, i):
        """ToRegion import flow 3"""

        return -1000 * m.V_MNSP_FLOW_DIRECTION[i] <= m.V_MNSP_TO_REGION_IMPORT[i]

    # MNSP ToRegion import flow condition 3
    m.C_MNSP_TO_REGION_IMPORT_3 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_import_flow_3_rule)

    def mnsp_to_import_flow_4_rule(m, i):
        """ToRegion import flow 4"""

        return m.V_MNSP_TO_REGION_IMPORT[i] <= 1000 * m.V_MNSP_FLOW_DIRECTION[i]

    # MNSP ToRegion import flow condition 4
    m.C_MNSP_TO_REGION_IMPORT_4 = pyo.Constraint(m.S_MNSPS, rule=mnsp_to_import_flow_4_rule)

    # The four MNSP region loss-allocation conditions (ensuring exactly one of the
    # From/To region losses is non-zero) were written and then commented out; they
    # are not part of the live model. See git history for the formulation.

    return m



def define_loss_model_constraints(m):
    """Interconnector loss model constraints"""

    def approximated_loss_rule(m, i):
        """Approximate interconnector loss"""

        return m.V_LOSS[i] == sum(
            m.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_Y[i, k] * m.V_LOSS_LAMBDA[i, k]
            for j, k in m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS
            if j == i
        )

    # Approximate loss over interconnector
    m.C_APPROXIMATED_LOSS = pyo.Constraint(m.S_INTERCONNECTORS, rule=approximated_loss_rule)

    def sos2_condition_1_rule(m, i):
        """SOS2 condition 1"""

        return m.V_GC_INTERCONNECTOR[i] == sum(
            m.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X[i, k] * m.V_LOSS_LAMBDA[i, k]
            for j, k in m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS
            if j == i
        )

    # SOS2 condition 1
    m.C_SOS2_CONDITION_1 = pyo.Constraint(m.S_INTERCONNECTORS, rule=sos2_condition_1_rule)

    def sos2_condition_2_rule(m, i):
        """SOS2 condition 2"""

        return (
            sum(
                m.V_LOSS_LAMBDA[i, k]
                for j, k in m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS
                if j == i
            )
            == 1
        )

    # SOS2 condition 2
    m.C_SOS2_CONDITION_2 = pyo.Constraint(m.S_INTERCONNECTORS, rule=sos2_condition_2_rule)

    def loss_lambda_sos2_rule(m, i):
        """Only two adjacent breakpoint weights may be nonzero.

        Declared as a native SOS2 constraint rather than the previous
        hand-rolled binary-indicator encoding (V_LOSS_Y + conditions
        3-6). That encoding had a real bug — the adjacency-linking
        constraints only covered interior breakpoints (2 <= k <= end-1)
        and left breakpoint 0 completely unconstrained — but fixing it
        (verified separately) left the LP relaxation bound unchanged: on
        hard instances the relaxation can still legitimately put weight on
        two non-adjacent breakpoints (e.g. the very first and very last),
        since a correct binary-adjacency encoding's LP relaxation doesn't
        by itself force positive-weight segments to be contiguous, only
        each lambda to be bounded by its own local neighbours. That's an
        inherent property of this encoding style, not a bug.

        What the native SOS2 declaration buys instead is branching
        strategy: CBC's dedicated SOS2 branching resolves that same
        relaxation gap in far fewer nodes than generic 0/1 branching on
        the (even correctly-adjacency-constrained) binary encoding —
        confirmed empirically on a hard 2025 interval (31s / 668 nodes for
        native SOS2 vs 106s / 2368 nodes for the fixed binary encoding,
        both proving the identical optimum). The trade-off: CBC disables
        its usual MIP heuristics (feasibility pump, rounding, RINS) when
        native SOS branching objects are present, so easy instances that
        the old encoding solved almost instantly via those heuristics (raw
        LP relaxation already near-integral) may see a small constant
        overhead here — worth watching if it shows up in practice.
        """

        breakpoints = sorted(k for j, k in m.S_INTERCONNECTOR_LOSS_MODEL_BREAKPOINTS if j == i)
        vars_ = [m.V_LOSS_LAMBDA[i, k] for k in breakpoints]
        min_x = min(float(m.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X[i, k]) for k in breakpoints)
        weights_ = [
            float(m.P_INTERCONNECTOR_LOSS_MODEL_BREAKPOINT_X[i, k]) - min_x + 1.0
            for k in breakpoints
        ]
        return vars_, weights_

    m.C_LOSS_LAMBDA_SOS2 = pyo.SOSConstraint(m.S_INTERCONNECTORS, rule=loss_lambda_sos2_rule, sos=2)

    return m

