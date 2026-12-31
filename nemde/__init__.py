"""Public package API for the NEMDE dispatch engine approximation."""

from importlib.metadata import PackageNotFoundError, version

from nemde.case_builder import construct_case, construct_cases
from nemde.io import CasefileInput, normalize_casefile
from nemde.model import construct_model
from nemde.model_options import SolveOptions
from nemde.run import SolveFailure, run_model, solve
from nemde.types import CaseData

try:
    __version__ = version("nemde")
except PackageNotFoundError:  # pragma: no cover - uninstalled source tree
    __version__ = "0.1.0"

__all__ = [
    "CaseData",
    "CasefileInput",
    "SolveFailure",
    "SolveOptions",
    "__version__",
    "construct_case",
    "construct_cases",
    "construct_model",
    "normalize_casefile",
    "run_model",
    "solve",
]
