"""Control plane for the modular in-car sound system.

Pipeline: descriptors + vehicle profile -> ModuleRegistry -> solve_topology()
-> safe_default_tune() -> build_graph() -> DSP graph config for the audio plane.
"""

from .descriptor import ModuleDescriptor, load_descriptor
from .graph import build_graph
from .issues import Issue
from .registry import InstalledModule, ModuleRegistry
from .topology import Topology, solve_topology
from .tune import Tune, safe_default_tune
from .vehicle import VehicleProfile, load_vehicle

__all__ = [
    "Issue",
    "InstalledModule",
    "ModuleDescriptor",
    "ModuleRegistry",
    "Topology",
    "Tune",
    "VehicleProfile",
    "build_graph",
    "load_descriptor",
    "load_vehicle",
    "safe_default_tune",
    "solve_topology",
]
