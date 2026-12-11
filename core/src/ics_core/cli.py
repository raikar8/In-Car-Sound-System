"""Command line: solve a virtual installation and print / write the DSP graph.

    ics-core solve examples/installs/sedan-full.yaml
    ics-core solve examples/installs/sedan-full.yaml --remove CENTER_DASH --graph out/graph.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from .channels import BED
from .graph import build_graph, dumps
from .install import load_install
from .issues import Issue
from .sim import summed_response
from .topology import Topology, solve_topology
from .tune import Tune, safe_default_tune


def _display_key(group: str) -> tuple[int, str]:
    if group in BED:
        return (BED.index(group), group)
    return (len(BED), group)


def _fmt_filters(filters) -> str:
    """Band-shaping filters only; phase-matching allpasses are counted, not listed."""
    shown = [f"{f.type.upper()} {f.fc_hz:g} Hz LR{f.order}" for f in filters if f.type != "ap"]
    n_ap = sum(1 for f in filters if f.type == "ap")
    return (", ".join(shown) or "-") + (f"  (+{n_ap} allpass)" if n_ap else "")


def print_report(topo: Topology, tune: Tune, graph: dict, install_issues: list[Issue], out=None) -> None:
    w = (out or sys.stdout).write
    w(f"Vehicle {topo.vehicle_id}   topology {topo.hash}   tune: {tune.source}\n\n")

    w("Groups and outputs\n")
    for name in sorted(topo.groups, key=_display_key):
        g = topo.groups[name]
        tiers = " + ".join(f"{t.kind}x{len(t.modules)}" for t in g.tiers)
        w(f"  {name:<16} {tiers}\n")
        for xo in g.crossovers:
            w(f"      crossover {xo.lower}/{xo.upper} at {xo.fc_hz:g} Hz LR{xo.order} ({xo.status})\n")
        if g.redirect:
            dests = ", ".join(f"{t} {gain:+.0f} dB" for t, gain in g.redirect.targets)
            w(f"      bass < {g.redirect.fc_hz:g} Hz -> {dests}\n")
        for o in g.outputs:
            w(f"      {o.slot:<22} {o.module.descriptor.model:<9} {_fmt_filters(o.filters)}\n")

    w("\nRouting (virtual channel -> groups)\n")
    for ch in topo.virtual_channels:
        route = topo.routing.get(ch)
        dest = ", ".join(f"{g}" + (f" {gain:+.0f} dB" if gain else "") for g, gain in route) if route else "DROPPED"
        w(f"  {ch:<16} {dest}\n")

    presets = sorted(tune.presets)
    w("\nSafe default tune (delay ms / gain dB)\n")
    w("  " + f"{'output':<22}" + "".join(f"{p:>18}" for p in presets) + "\n")
    for o in topo.outputs:
        cells = "".join(
            f"{tune.presets[p][o.slot].delay_samples / tune.sample_rate * 1000:>9.2f} / {tune.presets[p][o.slot].gain_db:>5.1f}"
            for p in presets
        )
        w(f"  {o.slot:<22}{cells}\n")

    freqs = np.geomspace(20, 20000, 600)
    band = (freqs >= 100) & (freqs <= 16000)
    w("\nCoherence check: electrical sum of all outputs per channel (ideal drivers, no delays)\n")
    w(f"  {'channel':<16}{'ripple 100 Hz-16 kHz':>22}{'low -3 dB':>12}\n")
    for ch in topo.virtual_channels:
        if ch == "LFE" or topo.routing.get(ch) != ((ch, 0.0),):
            continue  # LFE is band-limited by design; folded channels play as phantom sources
        mag = 20 * np.log10(np.abs(summed_response(graph, ch, freqs)) + 1e-12)
        ripple = f"{mag[band].min():+.2f} / {mag[band].max():+.2f} dB"
        low = freqs[np.argmax(mag > -3.0)]
        w(f"  {ch:<16}{ripple:>22}{low:>9.0f} Hz\n")

    issues = install_issues + topo.issues
    if issues:
        w("\nIssues\n")
        for issue in issues:
            w(f"  {issue}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ics-core", description="Modular in-car sound system control plane")
    sub = parser.add_subparsers(dest="cmd", required=True)
    solve = sub.add_parser("solve", help="solve a virtual installation")
    solve.add_argument("install", type=Path, help="installation YAML")
    solve.add_argument("--remove", action="append", default=[], metavar="SLOT", help="detach a module (repeatable)")
    solve.add_argument("--graph", type=Path, help="write the DSP graph JSON here")
    solve.add_argument("--bass", type=float, default=0.0, help="tone control: bass shelf gain in dB")
    solve.add_argument("--treble", type=float, default=0.0, help="tone control: treble shelf gain in dB")
    args = parser.parse_args(argv)

    inst = load_install(args.install)
    for slot in args.remove:
        inst.registry.detach(slot)

    topo = solve_topology(inst.registry, inst.vehicle)
    tune = safe_default_tune(topo, inst.vehicle)
    tune.tone = type(tune.tone)(bass_db=args.bass, treble_db=args.treble)
    graph = build_graph(topo, tune)

    print_report(topo, tune, graph, inst.issues)
    if args.graph:
        args.graph.parent.mkdir(parents=True, exist_ok=True)
        args.graph.write_text(dumps(graph) + "\n", encoding="utf-8")
        print(f"\nGraph written to {args.graph}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
