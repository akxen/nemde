"""Table-driven FCAS coupling constraints (joint ramping, joint capacity, regulating, enablement).

Every Pyomo constraint component keeps its exact canonical `C_FCAS_*` attribute name so
`SolveOptions.disabled_constraints` and diagnostics work identically.
"""

from dataclasses import dataclass

import pyomo.environ as pyo


def get_upper_slope_coefficient(enablement_max, high_breakpoint, max_avail):
    """Upper slope coefficient of an FCAS trapezium."""
    if max_avail == 0:
        return 0
    return (enablement_max - high_breakpoint) / max_avail


def get_lower_slope_coefficient(enablement_min, low_breakpoint, max_avail):
    """Lower slope coefficient of an FCAS trapezium."""
    if max_avail == 0:
        return 0
    return (low_breakpoint - enablement_min) / max_avail


@dataclass(frozen=True)
class _JointRampingSpec:
    constraint_name: str
    index_set: str
    energy_offer: str
    reg_type: str
    is_upper_bound: bool
    ramp_param: str
    cv_var: str


@dataclass(frozen=True)
class _JointCapacitySpec:
    constraint_name: str
    index_set: str
    energy_offer: str
    reg_type: str | None
    is_upper_slope: bool


@dataclass(frozen=True)
class _EnablementSpec:
    constraint_name: str
    index_set: str
    energy_offer: str
    direction: str | None
    param_name: str
    is_upper_bound: bool
    use_total_offer: bool = False
    negate_bound: bool = False
    param_is_2d: bool = False


_JOINT_RAMPING_SPECS: tuple[_JointRampingSpec, ...] = (
    # Raise regulation
    _JointRampingSpec(
        "C_FCAS_JOINT_RAMPING_RAISE_GENERATOR",
        "S_TRADER_FCAS_JOINT_RAMPING_RAISE_GENERATOR_INDEX",
        "ENOF",
        "R5RE",
        True,
        "P_TRADER_SCADA_RAMP_UP_RATE",
        "V_CV_TRADER_FCAS_JOINT_RAMPING_UP",
    ),
    _JointRampingSpec(
        "C_FCAS_JOINT_RAMPING_RAISE_LOAD",
        "S_TRADER_FCAS_JOINT_RAMPING_RAISE_LOAD_INDEX",
        "LDOF",
        "R5RE",
        False,
        "P_TRADER_SCADA_RAMP_DOWN_RATE",
        "V_CV_TRADER_FCAS_JOINT_RAMPING_UP",
    ),
    _JointRampingSpec(
        "C_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL",
        "S_TRADER_FCAS_JOINT_RAMPING_RAISE_BIDIRECTIONAL_INDEX",
        "BDOF",
        "R5RE",
        True,
        "P_TRADER_SCADA_RAMP_UP_RATE",
        "V_CV_TRADER_FCAS_JOINT_RAMPING_UP",
    ),
    # Lower regulation
    _JointRampingSpec(
        "C_FCAS_JOINT_RAMPING_LOWER_GENERATOR",
        "S_TRADER_FCAS_JOINT_RAMPING_LOWER_GENERATOR_INDEX",
        "ENOF",
        "L5RE",
        False,
        "P_TRADER_SCADA_RAMP_DOWN_RATE",
        "V_CV_TRADER_FCAS_JOINT_RAMPING_DOWN",
    ),
    _JointRampingSpec(
        "C_FCAS_JOINT_RAMPING_LOWER_LOAD",
        "S_TRADER_FCAS_JOINT_RAMPING_LOWER_LOAD_INDEX",
        "LDOF",
        "L5RE",
        True,
        "P_TRADER_SCADA_RAMP_UP_RATE",
        "V_CV_TRADER_FCAS_JOINT_RAMPING_DOWN",
    ),
    _JointRampingSpec(
        "C_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL",
        "S_TRADER_FCAS_JOINT_RAMPING_LOWER_BIDIRECTIONAL_INDEX",
        "BDOF",
        "L5RE",
        False,
        "P_TRADER_SCADA_RAMP_DOWN_RATE",
        "V_CV_TRADER_FCAS_JOINT_RAMPING_DOWN",
    ),
)

_JOINT_CAPACITY_SPECS: tuple[_JointCapacitySpec, ...] = (
    # Upper slope
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITH_R5RE_INDEX",
        "ENOF",
        "R5RE",
        True,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_GENERATOR_WITHOUT_R5RE_INDEX",
        "ENOF",
        None,
        True,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITH_L5RE_INDEX",
        "LDOF",
        "L5RE",
        True,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_LOAD_WITHOUT_L5RE_INDEX",
        "LDOF",
        None,
        True,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITH_R5RE_INDEX",
        "BDOF",
        "R5RE",
        True,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_UPPER_SLOPE_BIDIRECTIONAL_WITHOUT_R5RE_INDEX",
        "BDOF",
        None,
        True,
    ),
    # Lower slope
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITH_L5RE_INDEX",
        "ENOF",
        "L5RE",
        False,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_GENERATOR_WITHOUT_L5RE_INDEX",
        "ENOF",
        None,
        False,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITH_R5RE_INDEX",
        "LDOF",
        "R5RE",
        False,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_LOAD_WITHOUT_R5RE_INDEX",
        "LDOF",
        None,
        False,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITH_L5RE_INDEX",
        "BDOF",
        "L5RE",
        False,
    ),
    _JointCapacitySpec(
        "C_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE",
        "S_TRADER_FCAS_JOINT_CAPACITY_LOWER_SLOPE_BIDIRECTIONAL_WITHOUT_L5RE_INDEX",
        "BDOF",
        None,
        False,
    ),
)

_ENABLEMENT_SPECS: tuple[_EnablementSpec, ...] = (
    # EnablementMin
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MIN_GENERATOR_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_REGULATION_INDEX",
        "ENOF",
        None,
        "P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN",
        is_upper_bound=False,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MIN_GENERATOR_CONTINGENCY",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_CONTINGENCY_INDEX",
        "ENOF",
        None,
        "P_TRADER_FCAS_ENABLEMENT_MIN",
        is_upper_bound=False,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MIN_LOAD_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_REGULATION_INDEX",
        "LDOF",
        None,
        "P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN",
        is_upper_bound=False,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MIN_LOAD_CONTINGENCY",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_CONTINGENCY_INDEX",
        "LDOF",
        None,
        "P_TRADER_FCAS_ENABLEMENT_MIN",
        is_upper_bound=False,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MIN_BIDIRECTIONAL_GEN_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_GEN_REGULATION_INDEX",
        "BDOF",
        "GEN",
        "P_TRADER_FCAS_BDU_GEN_REGULATION_LOWER_ENERGY_BOUND",
        is_upper_bound=False,
        param_is_2d=True,
    ),
    # A BDU contingency FCAS bid is a single undirected trapezium for the whole unit
    # (fcas-model-in-nemde.txt s2.4, Figure 5), so its enablement limits bound the
    # unit's *net* energy target (E_TRADER_TARGET[i, "BDOF"] = GEN - LOAD) with direction None.
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MIN_BIDIRECTIONAL_CONTINGENCY",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_CONTINGENCY_INDEX",
        "BDOF",
        None,
        "P_TRADER_FCAS_ENABLEMENT_MIN",
        is_upper_bound=False,
    ),
    # LOAD-side params use net energy axis convention (negative = consuming), so negate:
    # -EnablementMax_LOAD gives min consumption, -EnablementMin_LOAD gives max consumption.
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MIN_BIDIRECTIONAL_LOAD_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_LOAD_REGULATION_INDEX",
        "BDOF",
        "LOAD",
        "P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX",
        is_upper_bound=False,
        use_total_offer=True,
        negate_bound=True,
    ),
    # EnablementMax
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MAX_GENERATOR_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_REGULATION_INDEX",
        "ENOF",
        None,
        "P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX",
        is_upper_bound=True,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MAX_GENERATOR_CONTINGENCY",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_GENERATOR_CONTINGENCY_INDEX",
        "ENOF",
        None,
        "P_TRADER_FCAS_ENABLEMENT_MAX",
        is_upper_bound=True,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MAX_LOAD_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_REGULATION_INDEX",
        "LDOF",
        None,
        "P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX",
        is_upper_bound=True,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MAX_LOAD_CONTINGENCY",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_LOAD_CONTINGENCY_INDEX",
        "LDOF",
        None,
        "P_TRADER_FCAS_ENABLEMENT_MAX",
        is_upper_bound=True,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MAX_BIDIRECTIONAL_GEN_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_GEN_REGULATION_INDEX",
        "BDOF",
        "GEN",
        "P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX",
        is_upper_bound=True,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MAX_BIDIRECTIONAL_CONTINGENCY",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_CONTINGENCY_INDEX",
        "BDOF",
        None,
        "P_TRADER_FCAS_ENABLEMENT_MAX",
        is_upper_bound=True,
    ),
    _EnablementSpec(
        "C_FCAS_ENABLEMENT_MAX_BIDIRECTIONAL_LOAD_REGULATION",
        "S_TRADER_FCAS_ENABLEMENT_MIN_AND_MAX_BIDIRECTIONAL_LOAD_REGULATION_INDEX",
        "BDOF",
        "LOAD",
        "P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN",
        is_upper_bound=True,
        use_total_offer=True,
        negate_bound=True,
    ),
)


def _make_joint_ramping_rule(spec: _JointRampingSpec):
    def rule(m, i):
        energy = m.E_TRADER_TARGET[i, spec.energy_offer]
        reg = m.E_TRADER_TARGET[i, spec.reg_type]
        init_mw = m.P_TRADER_EFFECTIVE_INITIAL_MW[i]
        ramp = getattr(m, spec.ramp_param)[i] / 12
        cv = getattr(m, spec.cv_var)[i, spec.reg_type]
        if spec.is_upper_bound:
            return energy + reg <= init_mw + ramp + cv
        return energy - reg + cv >= init_mw - ramp

    return rule


def _make_joint_capacity_rule(spec: _JointCapacitySpec):
    def rule(m, i, j):
        energy = m.E_TRADER_TARGET[i, spec.energy_offer]
        contingency = m.E_TRADER_TARGET[i, j]
        reg = m.E_TRADER_TARGET[i, spec.reg_type] if spec.reg_type is not None else 0
        max_avail = m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, None]
        if spec.is_upper_slope:
            emax = m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX[i, j, None]
            hbp = m.P_TRADER_FCAS_EFFECTIVE_HIGH_BREAKPOINT[i, j, None]
            slope = get_upper_slope_coefficient(emax, hbp, max_avail)
            return (
                energy + slope * contingency + reg
                <= emax + m.V_CV_TRADER_FCAS_JOINT_CAPACITY_RHS[i, j, None]
            )
        emin = m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN[i, j, None]
        lbp = m.P_TRADER_FCAS_EFFECTIVE_LOW_BREAKPOINT[i, j, None]
        slope = get_lower_slope_coefficient(emin, lbp, max_avail)
        return (
            energy - slope * contingency - reg + m.V_CV_TRADER_FCAS_JOINT_CAPACITY_LHS[i, j, None]
            >= emin
        )

    return rule


def _make_enablement_rule(spec: _EnablementSpec):
    def rule(m, i, j):
        energy = (
            m.E_TRADER_TOTAL_OFFER[i, spec.energy_offer, spec.direction]
            if spec.use_total_offer
            else m.E_TRADER_TARGET[i, spec.energy_offer]
        )
        param = getattr(m, spec.param_name)
        bound = param[i, j] if spec.param_is_2d else param[i, j, spec.direction]
        if spec.negate_bound:
            bound = -bound
        if spec.is_upper_bound:
            return energy <= bound + m.V_CV_TRADER_FCAS_ENABLEMENT_MAX[i, j, spec.direction]
        return energy + m.V_CV_TRADER_FCAS_ENABLEMENT_MIN[i, j, spec.direction] >= bound

    return rule


def _define_energy_and_regulating_constraints(m):
    """Attach the 8 energy + regulating FCAS trapezium slope constraints."""

    def _std_upper(energy_offer: str):
        def rule(m, i, j):
            emax = m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX[i, j, None]
            hbp = m.P_TRADER_FCAS_EFFECTIVE_HIGH_BREAKPOINT[i, j, None]
            max_avail = m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, None]
            slope = get_upper_slope_coefficient(emax, hbp, max_avail)
            return (
                m.E_TRADER_TARGET[i, energy_offer] + slope * m.E_TRADER_TARGET[i, j]
                <= emax + m.V_CV_TRADER_FCAS_ENERGY_REGULATING_RHS[i, j, None]
            )

        return rule

    def _std_lower(energy_offer: str):
        def rule(m, i, j):
            emin = m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN[i, j, None]
            lbp = m.P_TRADER_FCAS_EFFECTIVE_LOW_BREAKPOINT[i, j, None]
            max_avail = m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, None]
            slope = get_lower_slope_coefficient(emin, lbp, max_avail)
            return (
                m.E_TRADER_TARGET[i, energy_offer]
                - slope * m.E_TRADER_TARGET[i, j]
                + m.V_CV_TRADER_FCAS_ENERGY_REGULATING_LHS[i, j, None]
                >= emin
            )

        return rule

    m.C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_GENERATOR = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_GENERATOR_INDEX,
        rule=_std_upper("ENOF"),
    )
    m.C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_LOAD = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_LOAD_INDEX,
        rule=_std_upper("LDOF"),
    )
    m.C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_GENERATOR = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_GENERATOR_INDEX,
        rule=_std_lower("ENOF"),
    )
    m.C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_LOAD = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_LOAD_INDEX,
        rule=_std_lower("LDOF"),
    )

    # BDU GEN side — upper slope: E_GEN + USC_GEN * R_GEN <= E_max_GEN
    m.C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_BDU_GEN = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_GEN_INDEX,
        rule=lambda m, i, j: (
            m.E_TRADER_TOTAL_OFFER[i, "BDOF", "GEN"]
            + get_upper_slope_coefficient(
                enablement_max=m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX[i, j, "GEN"],
                high_breakpoint=m.P_TRADER_FCAS_EFFECTIVE_HIGH_BREAKPOINT[i, j, "GEN"],
                max_avail=m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, "GEN"],
            )
            * m.E_TRADER_TOTAL_OFFER[i, j, "GEN"]
            <= m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX[i, j, "GEN"]
            + m.V_CV_TRADER_FCAS_ENERGY_REGULATING_RHS[i, j, "GEN"]
        ),
    )

    # BDU LOAD side — "upper" capacity: E_LOAD + LSC_LOAD * R_LOAD <= -E_min_LOAD
    # (LOAD side uses positive E_LOAD, so slope coefficients swap vs GEN side.)
    m.C_FCAS_ENERGY_AND_REGULATING_UPPER_SLOPE_BDU_LOAD = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_LOAD_INDEX,
        rule=lambda m, i, j: (
            m.E_TRADER_TOTAL_OFFER[i, "BDOF", "LOAD"]
            + get_lower_slope_coefficient(
                enablement_min=m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN[i, j, "LOAD"],
                low_breakpoint=m.P_TRADER_FCAS_EFFECTIVE_LOW_BREAKPOINT[i, j, "LOAD"],
                max_avail=m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, "LOAD"],
            )
            * m.E_TRADER_TOTAL_OFFER[i, j, "LOAD"]
            <= -m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN[i, j, "LOAD"]
            + m.V_CV_TRADER_FCAS_ENERGY_REGULATING_RHS[i, j, "LOAD"]
        ),
    )

    # BDU GEN side — lower slope: E_GEN - LSC_GEN * R_GEN >= E_min_GEN (= 0 by contiguity)
    m.C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_BDU_GEN = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_GEN_INDEX,
        rule=lambda m, i, j: (
            m.E_TRADER_TOTAL_OFFER[i, "BDOF", "GEN"]
            - get_lower_slope_coefficient(
                enablement_min=m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN[i, j, "GEN"],
                low_breakpoint=m.P_TRADER_FCAS_EFFECTIVE_LOW_BREAKPOINT[i, j, "GEN"],
                max_avail=m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, "GEN"],
            )
            * m.E_TRADER_TOTAL_OFFER[i, j, "GEN"]
            + m.V_CV_TRADER_FCAS_ENERGY_REGULATING_LHS[i, j, "GEN"]
            >= m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MIN[i, j, "GEN"]
        ),
    )

    # BDU LOAD side — "lower" minimum: E_LOAD - USC_LOAD * R_LOAD >= -E_max_LOAD = 0
    # (LOAD side uses positive E_LOAD, so slope coefficients swap vs GEN side.)
    m.C_FCAS_ENERGY_AND_REGULATING_LOWER_SLOPE_BDU_LOAD = pyo.Constraint(
        m.S_TRADER_FCAS_ENERGY_AND_REGULATING_BDU_LOAD_INDEX,
        rule=lambda m, i, j: (
            m.E_TRADER_TOTAL_OFFER[i, "BDOF", "LOAD"]
            - get_upper_slope_coefficient(
                enablement_max=m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX[i, j, "LOAD"],
                high_breakpoint=m.P_TRADER_FCAS_EFFECTIVE_HIGH_BREAKPOINT[i, j, "LOAD"],
                max_avail=m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, "LOAD"],
            )
            * m.E_TRADER_TOTAL_OFFER[i, j, "LOAD"]
            + m.V_CV_TRADER_FCAS_ENERGY_REGULATING_LHS[i, j, "LOAD"]
            >= -m.P_TRADER_FCAS_EFFECTIVE_ENABLEMENT_MAX[i, j, "LOAD"]
        ),
    )


def define_fcas_constraints(m):
    """Attach all FCAS coupling constraints to `m`."""
    for spec in _JOINT_RAMPING_SPECS:
        setattr(
            m,
            spec.constraint_name,
            pyo.Constraint(getattr(m, spec.index_set), rule=_make_joint_ramping_rule(spec)),
        )

    for spec in _JOINT_CAPACITY_SPECS:
        setattr(
            m,
            spec.constraint_name,
            pyo.Constraint(getattr(m, spec.index_set), rule=_make_joint_capacity_rule(spec)),
        )

    _define_energy_and_regulating_constraints(m)

    # Bidirectional FCAS SCADA ramping constraints
    m.C_FCAS_BIDIRECTIONAL_SCADA_RAMPING_UP = pyo.Constraint(
        m.S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_UP_INDEX,
        rule=lambda m, i: (
            m.E_TRADER_TARGET[i, "R5RE"]
            <= (m.P_TRADER_SCADA_RAMP_UP_RATE[i] / 12) + m.V_CV_TRADER_FCAS_BDU_SCADA_RAMPING_UP[i]
        ),
    )
    m.C_FCAS_BIDIRECTIONAL_SCADA_RAMPING_DOWN = pyo.Constraint(
        m.S_TRADER_FCAS_BIDIRECTIONAL_SCADA_RAMPING_DOWN_INDEX,
        rule=lambda m, i: (
            m.E_TRADER_TARGET[i, "L5RE"]
            <= (m.P_TRADER_SCADA_RAMP_DOWN_RATE[i] / 12)
            + m.V_CV_TRADER_FCAS_BDU_SCADA_RAMPING_DOWN[i]
        ),
    )

    # FCAS MaxAvail constraints
    m.C_FCAS_MAX_AVAIL = pyo.Constraint(
        m.S_TRADER_FCAS_OFFERS,
        rule=lambda m, i, j, k: (
            m.E_TRADER_TOTAL_OFFER[i, j, k]
            <= m.P_TRADER_FCAS_EFFECTIVE_MAX_AVAIL[i, j, k]
            + m.V_CV_TRADER_FCAS_MAX_AVAILABLE[i, j, k]
            if m.P_TRADER_FCAS_AVAILABILITY_STATUS[i, j, k]
            else m.E_TRADER_TOTAL_OFFER[i, j, k] == m.V_CV_TRADER_FCAS_MAX_AVAILABLE[i, j, k]
        ),
    )

    for spec in _ENABLEMENT_SPECS:
        setattr(
            m,
            spec.constraint_name,
            pyo.Constraint(getattr(m, spec.index_set), rule=_make_enablement_rule(spec)),
        )

    return m
