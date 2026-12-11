"""Audio plane: executes compiled DSP graphs in real time (Phase 1 reference engine)."""

from .processor import GraphError, GraphProcessor, check_protection

__all__ = ["GraphError", "GraphProcessor", "check_protection"]
