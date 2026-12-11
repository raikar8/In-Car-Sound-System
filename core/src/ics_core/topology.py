"""Topology Engine: from installed modules to groups, crossovers, bass management and routing.

solve_topology() is a pure function of (installed modules, vehicle profile). The same
inputs always give the same Topology and the same topology hash.

Bass management (redirecting low frequencies of small speakers to the subwoofer or to
larger drivers) follows standard home-theater and automotive practice [Toole2018],
[ITU-R-BS775]. See docs/references.md.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from .channels import Route, resolve_routing, virtual_channels
from .crossover import Crossover, Tier, plan_crossover
from .issues import Issue
from .registry import InstalledModule, ModuleRegistry
from .vehicle import VehicleProfile

SUB_GROUP = "LFE"
FRONT_MAINS = ("FL", "FR")
BASS_XO_HZ = 80.0              # bass-management crossover when a subwoofer is present
SUB_REDIRECT_MAX_HZ = 150.0    # above this, redirected bass would be localizable at the sub
BASS_ORDER = 4


LFE_BAND_HZ = 120.0            # band limit of the LFE channel itself


@dataclass(frozen=True)
class FilterSpec:
    type: Literal["hp", "lp", "ap"]
    fc_hz: float
    order: int
    role: str  # "bass" | "xo" | "protect" | "phase" | "band"


@dataclass(frozen=True)
class BassRedirect:
    """Low-passed copy of a group's bus that is sent to other groups (complement of its bass high-pass)."""

    fc_hz: float
    order: int
    targets: tuple[tuple[str, float], ...]
    phase: tuple[FilterSpec, ...] = ()  # allpasses matching the group's own crossovers

    @property
    def filters(self) -> tuple[FilterSpec, ...]:
        return (FilterSpec("lp", self.fc_hz, self.order, "bass"),) + self.phase


@dataclass(frozen=True)
class OutputPlan:
    slot: str
    group: str
    module: InstalledModule
    filters: tuple[FilterSpec, ...]


@dataclass
class GroupPlan:
    name: str
    tiers: list[Tier]
    crossovers: list[Crossover]
    bass_hp: FilterSpec | None = None
    redirect: BassRedirect | None = None
    outputs: list[OutputPlan] = field(default_factory=list)


@dataclass
class Topology:
    vehicle_id: str
    hash: str
    groups: dict[str, GroupPlan]
    routing: dict[str, Route]
    virtual_channels: list[str]
    dropped: list[str]
    spatial: dict[str, object]
    issues: list[Issue]
    input_filters: dict[str, tuple[FilterSpec, ...]] = field(default_factory=dict)

    @property
    def outputs(self) -> list[OutputPlan]:
        return [o for g in self.group_order() for o in self.groups[g].outputs]

    def group_order(self) -> list[str]:
        """Groups ordered so that every bass-redirect source comes before its targets."""
        indegree = {g: 0 for g in self.groups}
        for plan in self.groups.values():
            if plan.redirect:
                for target, _ in plan.redirect.targets:
                    indegree[target] += 1
        ready = sorted(g for g, d in indegree.items() if d == 0)
        order: list[str] = []
        while ready:
            g = ready.pop(0)
            order.append(g)
            plan = self.groups[g]
            if plan.redirect:
                for target, _ in plan.redirect.targets:
                    indegree[target] -= 1
                    if indegree[target] == 0:
                        ready.append(target)
                        ready.sort()
        if len(order) != len(self.groups):
            raise RuntimeError("bass redirects form a cycle")
        return order


def topology_hash(vehicle: VehicleProfile, modules: list[InstalledModule]) -> str:
    """Same models in the same slots give the same hash, whatever the unit serial numbers.

    For free slots the located group and position (to 5 cm) are part of the hash: moving a
    free module somewhere else needs a new tune.
    """
    def key(m: InstalledModule) -> str:
        slot = vehicle.slots[m.slot]
        k = f"{m.slot}|{m.descriptor.model_key}"
        if slot.free and slot.placed:
            k += f"|{slot.group}|" + ",".join(f"{round(v / 0.05) * 0.05:.2f}" for v in slot.pos)
        return k

    lines = [vehicle.id] + sorted(key(m) for m in modules)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def _group_side(group: str) -> str:
    if group in ("C", SUB_GROUP):
        return "center"
    return "left" if group.endswith("L") else "right"


def _build_tiers(modules: list[InstalledModule]) -> list[Tier]:
    by_kind: dict[str, list[InstalledModule]] = defaultdict(list)
    for m in modules:
        by_kind[m.kind].append(m)
    tiers = [Tier(kind, tuple(sorted(ms, key=lambda m: m.slot))) for kind, ms in by_kind.items()]
    return sorted(tiers, key=lambda t: (t.center_hz, t.kind))


def _bass_targets(
    group: str, fc: float, has_sub: bool, bass_fc: dict[str, float], issues: list[Issue]
) -> tuple[tuple[str, float], ...]:
    if has_sub and (group in FRONT_MAINS or fc <= SUB_REDIRECT_MAX_HZ):
        if fc > SUB_REDIRECT_MAX_HZ:
            issues.append(Issue("warning", "localizable-bass",
                                f"bass below {fc:.0f} Hz goes to the subwoofer and may be localizable", group))
        return ((SUB_GROUP, 0.0),)
    if group in FRONT_MAINS:
        return ()

    def usable(target: str) -> bool:
        return target in bass_fc and bass_fc[target] < fc

    side = _group_side(group)
    if side == "left" and usable("FL"):
        return (("FL", 0.0),)
    if side == "right" and usable("FR"):
        return (("FR", 0.0),)
    if side == "center":
        if usable("FL") and usable("FR"):
            return (("FL", -3.0), ("FR", -3.0))
        if usable("FL"):
            return (("FL", 0.0),)
        if usable("FR"):
            return (("FR", 0.0),)
    return ()


def solve_topology(source: ModuleRegistry | list[InstalledModule], vehicle: VehicleProfile) -> Topology:
    modules = source.installed() if isinstance(source, ModuleRegistry) else sorted(source, key=lambda m: m.slot)
    issues: list[Issue] = []

    by_group: dict[str, list[InstalledModule]] = defaultdict(list)
    placed = []
    for m in modules:
        slot = vehicle.slots[m.slot]
        if not slot.placed:
            # A module in a free slot plays nothing until calibration has located it.
            issues.append(Issue("info", "awaiting-location",
                                f"{m.kind} in free slot: muted until calibration locates it", m.slot))
            continue
        by_group[slot.group].append(m)
        placed.append(m)
    modules = placed

    groups: dict[str, GroupPlan] = {}
    for name in sorted(by_group):
        tiers = _build_tiers(by_group[name])
        xos = [plan_crossover(lo, hi) for lo, hi in zip(tiers, tiers[1:])]
        for xo in xos:
            if xo.status == "narrow":
                issues.append(Issue("warning", "narrow-overlap",
                                    f"{xo.lower}/{xo.upper} overlap is narrow; LR8 at {xo.fc_hz:.0f} Hz", name))
            elif xo.status == "gap":
                issues.append(Issue("warning", "band-gap",
                                    f"{xo.lower}/{xo.upper} bands do not overlap; response hole near {xo.fc_hz:.0f} Hz",
                                    name))
        missing_tweeter = name not in (SUB_GROUP,) and tiers[-1].kind in ("woofer", "midrange")
        if missing_tweeter:
            issues.append(Issue("info", "reduced-hf",
                                f"no tweeter; top tier {tiers[-1].kind} runs to {tiers[-1].f_max_hz:.0f} Hz", name))
        groups[name] = GroupPlan(name=name, tiers=tiers, crossovers=xos)

    has_sub = SUB_GROUP in groups

    # Bass management: high-pass each group's lowest tier, and redirect what it removes.
    bass_fc: dict[str, float] = {}
    for name, plan in groups.items():
        if name == SUB_GROUP:
            continue
        fc = plan.tiers[0].low_edge_hz
        if has_sub:
            fc = max(fc, BASS_XO_HZ)
        bass_fc[name] = round(fc, 1)

    for name, plan in groups.items():
        if name == SUB_GROUP:
            plan.bass_hp = FilterSpec("hp", round(plan.tiers[0].hp_min_hz, 1), BASS_ORDER, "protect")
            continue
        fc = bass_fc[name]
        targets = _bass_targets(name, fc, has_sub, bass_fc, issues)
        if targets:
            plan.bass_hp = FilterSpec("hp", fc, BASS_ORDER, "bass")
            phase = tuple(FilterSpec("ap", xo.fc_hz, xo.order, "phase") for xo in plan.crossovers)
            plan.redirect = BassRedirect(fc, BASS_ORDER, targets, phase)
            if targets[0][0] == SUB_GROUP:
                sub_top = groups[SUB_GROUP].tiers[-1].high_edge_hz
                if fc > sub_top:
                    issues.append(Issue("warning", "sub-gap",
                                        f"redirected bass up to {fc:.0f} Hz exceeds subwoofer limit {sub_top:.0f} Hz",
                                        name))
        else:
            plan.bass_hp = FilterSpec("hp", fc, BASS_ORDER, "protect")

    # Phase of everything downstream of a group's bass redirect. A group's own outputs get
    # the same allpass chain, so the redirected bass and the direct path stay in phase.
    chains: dict[str, tuple[FilterSpec, ...]] = {SUB_GROUP: ()}

    def downstream_chain(group: str) -> tuple[FilterSpec, ...]:
        if group not in chains:
            plan = groups[group]
            chain = tuple(FilterSpec("ap", xo.fc_hz, xo.order, "phase") for xo in plan.crossovers)
            if plan.redirect:
                chain = (FilterSpec("ap", plan.redirect.fc_hz, plan.redirect.order, "phase"),) + chain
                chain += downstream_chain(plan.redirect.targets[0][0])
            chains[group] = chain
        return chains[group]

    # Per-output filters. With crossovers xo_0 < xo_1 < ... tier i gets HP for every crossover
    # below it, LP at its own upper crossover, and allpasses for the crossovers above it. Then
    # LP+HP pairs collapse into allpasses and every multi-way sum is exactly allpass (flat).
    for name, plan in groups.items():
        last = len(plan.tiers) - 1
        compensation = downstream_chain(plan.redirect.targets[0][0]) if plan.redirect else ()
        for i, tier in enumerate(plan.tiers):
            filters: list[FilterSpec] = []
            if i == 0 or plan.redirect:
                filters.append(plan.bass_hp)
            filters += [FilterSpec("hp", xo.fc_hz, xo.order, "xo") for xo in plan.crossovers[:i]]
            if i < last:
                xo = plan.crossovers[i]
                filters.append(FilterSpec("lp", xo.fc_hz, xo.order, "xo"))
            filters += [FilterSpec("ap", xo.fc_hz, xo.order, "phase") for xo in plan.crossovers[i + 1:]]
            filters += compensation
            for m in tier.modules:
                plan.outputs.append(OutputPlan(m.slot, name, m, tuple(filters)))
        plan.outputs.sort(key=lambda o: o.slot)

    input_filters: dict[str, tuple[FilterSpec, ...]] = {}
    if has_sub:
        sub_top = groups[SUB_GROUP].tiers[-1].high_edge_hz
        input_filters[SUB_GROUP] = (FilterSpec("lp", round(min(LFE_BAND_HZ, sub_top), 1), BASS_ORDER, "band"),)

    present = set(groups)
    routing, dropped, route_issues = resolve_routing(present)
    issues.extend(route_issues)

    spatial = {
        "center": "C" in present,
        "subwoofer": has_sub,
        "surrounds": sorted(present & {"SL", "SR", "BL", "BR"}),
        "heights": sorted(present & {"TFL", "TFR", "TBL", "TBR"}),
        "headrests": sorted(g for g in present if g.startswith("HR_")),
    }

    return Topology(
        vehicle_id=vehicle.id,
        hash=topology_hash(vehicle, modules),
        groups=groups,
        routing=routing,
        virtual_channels=virtual_channels(present),
        dropped=dropped,
        spatial=spatial,
        issues=issues,
        input_filters=input_filters,
    )
