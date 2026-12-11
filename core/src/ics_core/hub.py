"""Hub: the control plane's orchestrator, reacting to modules being added, removed or moved.

On every change it does what the real hub does after a bus event, in order:
  1. locate modules in free slots (acoustically) and assign their roles
  2. re-solve the topology
  3. measure what is new (simulated here: the virtual car's microphones)
  4. re-calibrate
  5. compile the DSP graphs (safe default and calibrated, for A/B listening)
  6. render binaural responses for every seat (for the headphone app)
Steps 3 and 6 are cached per (module model, position), so a change only costs the new parts.
A disk cache makes app restarts fast; delete out/cache to clear it.
"""

from __future__ import annotations

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .binaural import HeadModel, seat_irs
from .cabin import CabinModel
from .calibrate import CalibrationConfig, CalibrationResult, calibrate
from .descriptor import ModuleDescriptor, load_descriptor
from .graph import build_graph
from .hrtf import SofaHead
from .install import load_install
from .issues import Issue
from .locate import Location, locate_module
from .measure import FS, MeasurementSet, merge_measurements, simulate_measurements
from .registry import InstalledModule, ModuleRegistry
from .topology import Topology, solve_topology
from .tune import safe_default_tune
from .vehicle import Vec3, VehicleProfile

CACHE_VERSION = "2"   # bump when the cabin or measurement model changes


@dataclass
class HubState:
    vehicle: VehicleProfile                      # with free slots placed
    topology: Topology
    measurements: MeasurementSet | None
    calibration: CalibrationResult | None
    graphs: dict[str, dict[str, Any]]            # "default" / "calibrated"
    irs: dict[str, dict[str, np.ndarray]]        # seat -> slot -> (2, taps)
    locations: dict[str, Location]
    issues: list[Issue] = field(default_factory=list)
    positions: dict[str, Vec3] = field(default_factory=dict)   # where each module physically is


class Hub:
    def __init__(self, install_path: str | Path, *, seed: int = 0, head: HeadModel | SofaHead | None = None,
                 n_taps: int = 8192, cache_dir: str | Path | None = None, render_irs: bool = True,
                 library_dir: str | Path | None = None, workers: int = 4) -> None:
        inst = load_install(install_path)
        self.base_vehicle = inst.vehicle
        self.seed = seed
        self.head = head or HeadModel()
        self.cal_config: CalibrationConfig | None = None     # None: defaults (target curve etc.)
        self.n_taps = n_taps
        self.render_irs = render_irs
        self.workers = workers
        self.modules: dict[str, ModuleDescriptor] = {m.slot: m.descriptor for m in inst.registry.installed()}
        self.physical: dict[str, Vec3] = dict(inst.physical)
        lib = Path(library_dir) if library_dir else Path(install_path).resolve().parent.parent / "modules"
        self.library: dict[str, ModuleDescriptor] = (
            {p.stem: load_descriptor(p) for p in sorted(lib.glob("*.json"))} if lib.is_dir() else {})
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._lock = threading.RLock()
        self._meas_cache: dict[str, MeasurementSet] = {}
        self._ir_cache: dict[str, np.ndarray] = {}
        self._locations: dict[str, Location] = {}
        self._cabin: CabinModel | None = None
        self.state = self.rebuild()

    # ---- changes ------------------------------------------------------------------------------

    def attach(self, slot: str, module: str | ModuleDescriptor, at: Vec3 | None = None) -> HubState:
        """Plug a module into a slot. Free slots need `at` (where it is mounted; simulation truth)."""
        desc = self.library[module] if isinstance(module, str) else module
        if slot not in self.base_vehicle.slots:
            raise KeyError(f"unknown slot {slot!r}")
        is_free = self.base_vehicle.slots[slot].free
        if is_free and at is None:
            raise ValueError(f"{slot} is a free slot: give the mounting position")
        with self._lock:
            self.modules[slot] = desc
            if is_free:
                self.physical[slot] = tuple(float(v) for v in at)
                self._locations.pop(slot, None)
            return self._commit()

    def detach(self, slot: str) -> HubState:
        with self._lock:
            if slot not in self.modules:
                raise KeyError(f"no module in {slot!r}")
            del self.modules[slot]
            self.physical.pop(slot, None)
            self._locations.pop(slot, None)
            return self._commit()

    def _commit(self) -> HubState:
        self.state = self.rebuild()
        return self.state

    # ---- pipeline -------------------------------------------------------------------------------

    def _key(self, *parts: Any) -> str:
        cab = json.dumps(self.base_vehicle.cabin, sort_keys=True)
        raw = json.dumps([CACHE_VERSION, self.base_vehicle.id, cab, self.seed, *parts], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:24]

    def _physical_pos(self, vehicle: VehicleProfile, slot: str) -> Vec3:
        return self.physical.get(slot) or vehicle.slots[slot].pos

    def _measure(self, vehicle: VehicleProfile, slot: str, desc: ModuleDescriptor) -> MeasurementSet:
        pos = self._physical_pos(vehicle, slot)
        key = self._key("meas", slot, desc.model_key, pos)
        if key in self._meas_cache:
            return self._meas_cache[key]
        disk = self.cache_dir / f"meas-{key}.npz" if self.cache_dir else None
        if disk and disk.exists():
            ms = _load_meas(disk, vehicle)
        else:
            ms = simulate_measurements(vehicle, [InstalledModule(slot, desc)], seed=self.seed, positions={slot: pos})
            if disk:
                _save_meas(disk, ms)
        self._meas_cache[key] = ms
        return ms

    def _irs(self, vehicle: VehicleProfile, cabin: CabinModel, slot: str, desc: ModuleDescriptor, seat: str) -> np.ndarray:
        pos = self._physical_pos(vehicle, slot)
        h = self.head
        extra = [h.key] if hasattr(h, "key") else []          # measured HRTF sets add their identity
        key = self._key("ir", slot, desc.model_key, pos, seat, h.radius_m, h.yaw_deg, h.pinna, self.n_taps, *extra)
        if key in self._ir_cache:
            return self._ir_cache[key]
        disk = self.cache_dir / f"ir-{key}.npy" if self.cache_dir else None
        if disk and disk.exists():
            ir = np.load(disk)
        else:
            ir = seat_irs(vehicle, [InstalledModule(slot, desc)], seat, cabin=cabin, head=h, n_taps=self.n_taps,
                          seed=self.seed, positions={slot: pos})[slot]
            if disk:
                disk.parent.mkdir(parents=True, exist_ok=True)
                np.save(disk, ir)
        self._ir_cache[key] = ir
        return ir

    def rebuild(self) -> HubState:
        with self._lock:
            issues: list[Issue] = []
            vehicle = self.base_vehicle

            # 1. Locate modules in free slots.
            for slot, desc in sorted(self.modules.items()):
                if vehicle.slots[slot].free and slot not in self._locations:
                    ms = self._measure(vehicle, slot, desc)
                    mic_pos = np.array([m.pos for m in ms.mics])
                    loc = locate_module(slot, desc, ms.arrival_s[slot], mic_pos, vehicle, ms.fs)
                    self._locations[slot] = loc
            placements = {s: (loc.pos, loc.group) for s, loc in self._locations.items() if s in self.modules}
            for s, loc in sorted(self._locations.items()):
                if s in self.modules:
                    level = "info" if loc.confident else "warning"
                    issues.append(Issue(level, "located",
                                        f"at ({loc.pos[0]:.2f}, {loc.pos[1]:.2f}, {loc.pos[2]:.2f}) m "
                                        f"+-{loc.uncertainty_m * 100:.0f} cm -> {loc.group} ({loc.reason})"
                                        + ("" if loc.confident else "; position uncertain (bass module)"), s))
            placed = vehicle.with_placements(placements)

            # 2. Topology.
            registry = ModuleRegistry(placed)
            for slot, desc in sorted(self.modules.items()):
                issues.extend(registry.attach(slot, desc))
            topo = solve_topology(registry, placed)
            issues.extend(topo.issues)
            modules = [m for m in registry.installed() if placed.slots[m.slot].placed]

            # 3-4. Measure (cached) and calibrate.
            meas = result = None
            graphs = {"default": build_graph(topo, safe_default_tune(topo, placed, FS))}
            if modules and placed.cabin:
                meas = merge_measurements([self._measure(placed, m.slot, m.descriptor) for m in modules])
                result = calibrate(topo, placed, meas, self.cal_config)
                issues.extend(result.issues)
                if result.ok:
                    graphs["calibrated"] = build_graph(topo, result.tune)

            # 6. Binaural responses for every seat.
            irs: dict[str, dict[str, np.ndarray]] = {s: {} for s in placed.seats}
            if self.render_irs and modules and placed.cabin:
                cabin = CabinModel(placed, fs=FS, seed=self.seed)
                jobs = [(m, seat) for m in modules for seat in placed.seats]
                with ThreadPoolExecutor(self.workers) as pool:
                    done = pool.map(lambda job: self._irs(placed, cabin, job[0].slot, job[0].descriptor, job[1]), jobs)
                    for (m, seat), ir in zip(jobs, done):
                        irs[seat][m.slot] = ir

            positions = {m.slot: self._physical_pos(placed, m.slot) for m in modules}
            return HubState(placed, topo, meas, result, graphs, irs, dict(self._locations), issues, positions)


def _save_meas(path: Path, ms: MeasurementSet) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    slot = next(iter(ms.H))
    np.savez(path, H=ms.H[slot], arrival=ms.arrival_s[slot], polarity=ms.polarity[slot], snr=ms.snr_db[slot],
             slot=np.array(slot))


def _load_meas(path: Path, vehicle: VehicleProfile) -> MeasurementSet:
    from .cabin import CabinModel as _Cabin
    from .measure import log_grid, mic_positions

    d = np.load(path)
    slot = str(d["slot"])
    return MeasurementSet(fs=FS, freqs=log_grid(), mics=mic_positions(vehicle), H={slot: d["H"]},
                          arrival_s={slot: d["arrival"]}, polarity={slot: d["polarity"]}, snr_db={slot: d["snr"]},
                          cabin=_Cabin(vehicle, fs=FS).summary(), notes={"cached": True})
