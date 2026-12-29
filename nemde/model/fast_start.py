"""Fast-start unit inflexibility profile constraints."""

import pyomo.environ as pyo

from nemde.fast_start import get_target_mode, get_target_mode_time


def define_fast_start_unit_inflexibility_constraints(m):
    """Fast start unit inflexibility profile constraints"""

    def profile_constraint_rule(m, i):
        """Energy profile constraint"""

        # CurrentMode and CurrentModeTime may be missing - skip constraint
        if (m.P_TRADER_CURRENT_MODE[i].value is None) or (
            m.P_TRADER_CURRENT_MODE_TIME[i].value is None
        ):
            return pyo.Constraint.Skip

        if m.P_TRADER_TYPE[i] == "GENERATOR":
            energy_offer = "ENOF"
        elif m.P_TRADER_TYPE[i] in ["LOAD", "NORMALLY_ON_LOAD"]:
            energy_offer = "LDOF"
        else:
            raise Exception("Unexpected energy offer:", i)

        effective_mode = get_target_mode(
            current_mode=m.P_TRADER_CURRENT_MODE[i].value,
            current_mode_time=m.P_TRADER_CURRENT_MODE_TIME[i].value,
            t1=m.P_TRADER_T1[i],
            t2=m.P_TRADER_T2[i],
            t3=m.P_TRADER_T3[i],
            t4=m.P_TRADER_T4[i],
        )

        effective_time = get_target_mode_time(
            current_mode=m.P_TRADER_CURRENT_MODE[i].value,
            current_mode_time=m.P_TRADER_CURRENT_MODE_TIME[i].value,
            t1=m.P_TRADER_T1[i],
            t2=m.P_TRADER_T2[i],
            t3=m.P_TRADER_T3[i],
            t4=m.P_TRADER_T4[i],
        )

        # Unit is synchronising - output = 0
        if (effective_mode == 0) or (effective_mode == 1):
            return (
                m.E_TRADER_TARGET[i, energy_offer] + m.V_CV_TRADER_INFLEXIBILITY_PROFILE_LHS[i]
                == 0 + m.V_CV_TRADER_INFLEXIBILITY_PROFILE_RHS[i]
            )

        # Unit ramping to min loading - energy output fixed to profile
        elif effective_mode == 2:
            slope = m.P_TRADER_MIN_LOADING_MW[i] / m.P_TRADER_T2[i]
            startup_profile = slope * effective_time
            return (
                m.E_TRADER_TARGET[i, energy_offer] + m.V_CV_TRADER_INFLEXIBILITY_PROFILE_LHS[i]
                == startup_profile + m.V_CV_TRADER_INFLEXIBILITY_PROFILE_RHS[i]
            )

        # Output lower bounded by MinLoadingMW
        elif effective_mode == 3:
            return (
                m.E_TRADER_TARGET[i, energy_offer] + m.V_CV_TRADER_INFLEXIBILITY_PROFILE[i]
                >= m.P_TRADER_MIN_LOADING_MW[i]
            )

        # Output still lower bounded by inflexibility profile
        elif (effective_mode == 4) and (effective_time < m.P_TRADER_T4[i]):
            slope = -m.P_TRADER_MIN_LOADING_MW[i] / m.P_TRADER_T4[i]
            max_output = (slope * effective_time) + m.P_TRADER_MIN_LOADING_MW[i]

            return (
                m.E_TRADER_TARGET[i, energy_offer] + m.V_CV_TRADER_INFLEXIBILITY_PROFILE[i]
                >= max_output
            )

        # Unit operating normally - output not constrained by inflexibility profile.
        # A trivially-true row rather than Constraint.Skip, so that every fast-start
        # trader has a row in this block and run.py can deactivate the whole block
        # for its first solve pass without changing the model's shape.
        else:
            return (
                m.E_TRADER_TARGET[i, energy_offer] + m.V_CV_TRADER_INFLEXIBILITY_PROFILE[i] >= 0.0
            )

    # Profile constraint
    m.C_TRADER_INFLEXIBILITY_PROFILE = pyo.Constraint(
        m.S_TRADER_FAST_START, rule=profile_constraint_rule
    )

    return m

