"""Pyomo model construction package for NEMDE."""

import logging
import time

import pyomo.environ as pyo

from nemde.model.core import (
    define_constraints,
    define_expressions,
    define_objective,
    define_parameters,
    define_sets,
    define_variables,
)
from nemde.model.fcas import get_lower_slope_coefficient, get_upper_slope_coefficient
from nemde.model_options import SolveOptions, apply_constraint_overrides
from nemde.types import CaseData

logger = logging.getLogger(__name__)

__all__ = [
    "SolveOptions",
    "construct_model",
    "get_lower_slope_coefficient",
    "get_upper_slope_coefficient",
]


def construct_model(data: CaseData, options: SolveOptions | None = None):
    """Create Pyomo model from typed CaseData produced by case_builder.construct_case()."""
    options = options or SolveOptions()

    t0 = time.time()
    m = pyo.ConcreteModel()

    m = define_sets(m, data)
    m = define_parameters(m, data)
    m = define_variables(m, options)
    m = define_expressions(m, data, options)
    m = define_constraints(m, options)
    m = define_objective(m)

    apply_constraint_overrides(m, options)

    # Add component allowing dual variables to be imported
    m.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)
    logger.info("Constructed model in: %.2fs", time.time() - t0)

    return m
