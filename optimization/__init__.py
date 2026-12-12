"""Stage 3 optimization: hotspot analyst, best-of-N optimizer, performance critic."""

from optimization.models import SCHEMA_VERSION
from optimization.stage_config import OptimizationStageConfig
from optimization.stage_runner import run_optimization_stage

__all__ = ["SCHEMA_VERSION", "OptimizationStageConfig", "run_optimization_stage"]