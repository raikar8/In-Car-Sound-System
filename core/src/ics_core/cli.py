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


def print_calibration(meas, result, out=None) -> None:
    w = (out or sys.stdout).write
    cab = meas.cabin
    if cab:
        w(f"Cabin: {cab.volume_m3} m^3, {cab.surface_m2} m^2, occupants {meas.notes.get('occupants')}\n")
        w("  band Hz      " + "".join(f"{b:>8.0f}" for b in cab.bands_hz) + "\n")
        w("  mean alpha   " + "".join(f"{a:>8.2f}" for a in cab.mean_alpha) + "\n")
        w("  T60 ms       " + "".join(f"{t * 1000:>8.0f}" for t in cab.t60_s) + "\n")
        w("  crit. dist m " + "".join(f"{r:>8.2f}" for r in cab.critical_distance_m) + "\n")
        w("  first modes  " + ", ".join(f"{fr:g} Hz {n}" for fr, n in cab.first_modes) + "\n")

    w("\nInstallation checks\n")
    w(f"  {'output':<22}{'status':<18}{'SNR dB':>8}{'timing err ms':>15}\n")
    for c in result.checks:
        err = "-" if c.arrival_error_ms is None else f"{c.arrival_error_ms:.3f}"
        w(f"  {c.slot:<22}{c.status:<18}{c.snr_db:>8.0f}{err:>15}\n")
    for issue in result.issues:
        w(f"  {issue}\n")
    if not result.ok:
        w("\nCalibration blocked: fix the errors above and measure again.\n")
        return

    tune = result.tune
    w("\nCabin EQ (filters per output)\n")
    for slot, filters in sorted(tune.eq.items()):
        desc = ", ".join(f"{p.kind[:4]} {p.fc_hz:.0f} Hz {p.gain_db:+.1f} dB" + (f" Q{p.q:.1f}" if p.kind == "peak" else "")
                         for p in filters) or "-"
        w(f"  {slot:<22}{desc}\n")
    for preset, per_slot in sorted(tune.preset_eq.items()):
        for slot, filters in sorted(per_slot.items()):
            desc = ", ".join(f"{p.kind[:4]} {p.fc_hz:.0f} Hz {p.gain_db:+.1f} dB" for p in filters) or "-"
            w(f"  {slot + ' [' + preset + ']':<22}{desc}\n")

    presets = sorted(tune.presets)
    w("\nDelays ms / gains dB per preset\n")
    w("  " + f"{'output':<22}" + "".join(f"{p:>18}" for p in presets) + "\n")
    for slot in sorted(next(iter(tune.presets.values()))):
        cells = "".join(f"{tune.presets[p][slot].delay_samples / tune.sample_rate * 1000:>9.2f} / {tune.presets[p][slot].gain_db:>5.1f}"
                        for p in presets)
        w(f"  {slot:<22}{cells}{'  polarity -' if tune.polarity.get(slot, 1) < 0 else ''}\n")

    w("\nVerification: FL+FR at each seat, deviation from target (rms dB, 40 Hz - 12 kHz)\n")
    w(f"  {'preset':<10}{'seat':<12}{'safe default':>14}{'calibrated':>12}\n")
    for (preset, seat), m in result.metrics.items():
        w(f"  {preset:<10}{seat:<12}{m['before']:>14.2f}{m['after']:>12.2f}\n")


def _load(args):
    inst = load_install(args.install)
    for slot in args.remove:
        inst.registry.detach(slot)
    return inst


def _write_graph(path: Path | None, graph: dict) -> None:
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dumps(graph) + "\n", encoding="utf-8")
        print(f"\nGraph written to {path}")


def _run_app(args) -> int:
    import webbrowser

    from .app import App, serve

    device = int(args.device) if args.device and args.device.isdigit() else args.device
    print(f"Preparing {args.install} (first run renders the binaural responses; later runs use the cache)...")
    app = App(args.install, audio=not args.no_audio, device=device, cache_dir=args.cache_dir,
              tunes_dir=args.tunes_dir, seed=args.seed)
    if app.audio_note:
        print(app.audio_note)
    server = serve(app, args.port)
    url = f"http://127.0.0.1:{args.port}"
    print(f"Control window: {url}/")
    print(f"Live monitor:   {url}/monitor")
    print("Put on headphones. Ctrl+C to stop.")
    if args.open:
        webbrowser.open(url + "/")
        webbrowser.open(url + "/monitor")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        app.close()
    return 0


def _run_verify(args) -> int:
    from . import evals

    ctx = evals.Context(cache_dir=args.cache_dir)
    results = []
    for c in evals.CHECKS:
        if (args.only and c.id not in args.only) or (args.quick and c.slow) or (args.no_perf and c.perf):
            continue
        print(f"  {c.area:<9} {c.title} ...", end="", flush=True)
        r = evals.run(ctx, only=[c.id])[0]
        results.append(r)
        value = r.value if isinstance(r.value, str) else f"{r.value:.3g}"
        if r.skipped:
            print(f" SKIP  {r.details}")
            continue
        print(f" {'PASS' if r.passed else 'FAIL'}  {value} {r.unit}  ({r.seconds:.1f} s)")
        if not r.passed:
            print(f"      {r.details}")
    md, js = evals.write_report(results, args.out)
    failed = sum(not r.passed for r in results)
    ran = sum(not r.skipped for r in results)
    skipped = f" ({len(results) - ran} skipped)" if ran < len(results) else ""
    print(f"{ran - failed}/{ran} pass{skipped}. Report: {md}  Data: {js}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ics-core", description="Modular in-car sound system control plane")
    sub = parser.add_subparsers(dest="cmd", required=True)

    solve = sub.add_parser("solve", help="solve a virtual installation (safe default tune)")
    cal = sub.add_parser("calibrate", help="simulate a microphone calibration and compute a measured tune")
    for p in (solve, cal):
        p.add_argument("install", type=Path, help="installation YAML")
        p.add_argument("--remove", action="append", default=[], metavar="SLOT", help="detach a module (repeatable)")
        p.add_argument("--graph", type=Path, help="write the DSP graph JSON here")
    solve.add_argument("--bass", type=float, default=0.0, help="tone control: bass shelf gain in dB")
    solve.add_argument("--treble", type=float, default=0.0, help="tone control: treble shelf gain in dB")
    cal.add_argument("--seed", type=int, default=0, help="simulation seed")
    cal.add_argument("--seat-material", choices=["cloth", "leather"], help="override the vehicle's seat upholstery")
    cal.add_argument("--occupants", help="comma-separated occupied seats during measurement (default: vehicle profile)")
    cal.add_argument("--reverse", action="append", default=[], metavar="SLOT", help="fault: module wired with reversed polarity")
    cal.add_argument("--swap", action="append", default=[], metavar="A=B", help="fault: module reported in slot A is mounted in slot B")
    cal.add_argument("--plot", type=Path, help="write a calibration report PNG (needs matplotlib)")
    app = sub.add_parser("app", help="headphone app: listen from any seat, live seat monitor, tuning bench")
    app.add_argument("install", type=Path, help="installation YAML")
    app.add_argument("--port", type=int, default=8765, help="local web UI port (binds to 127.0.0.1 only)")
    app.add_argument("--no-audio", action="store_true", help="no audio device: run the engine on a virtual clock")
    app.add_argument("--device", help="output device index or name (see: python -m sounddevice)")
    app.add_argument("--cache-dir", type=Path, default=Path("../out/cache"), help="measurement and IR cache")
    app.add_argument("--tunes-dir", type=Path, default=Path("../out/tunes"), help="where saved tunes go")
    app.add_argument("--seed", type=int, default=0, help="simulation seed")
    app.add_argument("--open", action="store_true", help="open the control and monitor windows in the browser")
    ver = sub.add_parser("verify", help="run the verification scorecard (DSP, acoustics, tuning, system)")
    ver.add_argument("--out", type=Path, default=Path("../out"), help="where verification.md/.json go")
    ver.add_argument("--cache-dir", type=Path, default=Path("../out/cache"), help="measurement and IR cache")
    ver.add_argument("--quick", action="store_true", help="skip the slow checks (about 1 minute instead of 5)")
    ver.add_argument("--no-perf", action="store_true", help="skip timing checks (machine dependent)")
    ver.add_argument("--only", action="append", metavar="ID", help="run one check (repeatable)")
    nat = sub.add_parser("native", help="build the C++ DSP core and report its precision and timing on a tune")
    nat.add_argument("install", nargs="?", type=Path, default=Path("../examples/installs/sedan-full.yaml"))
    nat.add_argument("--preset", default="driver")
    nat.add_argument("--cache-dir", type=Path, default=Path("../out/cache"))
    nat.add_argument("--linear-phase", action="store_true", help="with linear-phase crossovers")
    dem = sub.add_parser("demo", help="write the immersive demo: 7.1.4 / 7.1 / 5.1 WAV, object metadata, Dolby Digital Plus 5.1")
    dem.add_argument("--out", type=Path, default=Path("../out/demo"), help="output folder")
    mea = sub.add_parser("measure", help="measure real speakers with a real microphone (or a simulated sound card)")
    mea.add_argument("--simulate", action="store_true", help="no audio device: a simulated sound card, speakers and microphone")
    mea.add_argument("--list-devices", action="store_true", help="list audio devices and exit (plays nothing)")
    mea.add_argument("--device-in", help="input device index or name (default: the system default)")
    mea.add_argument("--device-out", help="output device index or name (default: the system default)")
    mea.add_argument("--input", type=int, default=1, help="microphone input channel, 1-based")
    mea.add_argument("--channels", default="0,1", help="output channels to measure, 0-based (default 0,1: left and right)")
    mea.add_argument("--names", help="names for the channels, comma-separated (e.g. left,right)")
    mea.add_argument("--level", type=float, default=-12.0, help="sweep level in dBFS (default -12)")
    mea.add_argument("--sweep", type=float, default=2.0, help="sweep length in seconds")
    mea.add_argument("--repeats", type=int, default=3)
    mea.add_argument("--timing", choices=["acoustic", "loopback", "none"], default="acoustic")
    mea.add_argument("--ref-channel", type=int, default=0, help="timing reference speaker (acoustic timing)")
    mea.add_argument("--loopback-out", type=int, help="output channel wired to an input (loopback timing)")
    mea.add_argument("--loopback-in", type=int, default=2, help="input channel of the loopback, 1-based")
    mea.add_argument("--mic-cal", type=Path, help="microphone calibration file (frequency, dB [, phase])")
    mea.add_argument("--out", type=Path, default=Path("../out/measure"), help="where the report goes")
    args = parser.parse_args(argv)

    if args.cmd == "native":
        return _native(args)
    if args.cmd == "measure":
        return _measure(args)
    if args.cmd == "demo":
        from .objects import write_demo
        for f in write_demo(args.out):
            print(f"  {f.resolve()}")
        return 0
    if args.cmd == "app":
        return _run_app(args)
    if args.cmd == "verify":
        return _run_verify(args)

    inst = _load(args)
    vehicle = inst.vehicle
    if args.cmd == "solve":
        topo = solve_topology(inst.registry, vehicle)
        tune = safe_default_tune(topo, vehicle)
        tune.tone = type(tune.tone)(bass_db=args.bass, treble_db=args.treble)
        graph = build_graph(topo, tune)
        print_report(topo, tune, graph, inst.issues)
        _write_graph(args.graph, graph)
        return 0

    from dataclasses import replace

    from .calibrate import calibrate
    from .measure import simulate_measurements

    if args.seat_material:
        vehicle = replace(vehicle, cabin={**vehicle.cabin, "seatMaterial": args.seat_material})
    occupants = [s for s in args.occupants.split(",") if s] if args.occupants is not None else None
    swaps = dict(s.split("=", 1) for s in args.swap)
    topo = solve_topology(inst.registry, vehicle)
    meas = simulate_measurements(vehicle, inst.registry.installed(), seed=args.seed, occupants=occupants,
                                 reverse_polarity=tuple(args.reverse), swaps=swaps)
    result = calibrate(topo, vehicle, meas)
    print_calibration(meas, result)
    if not result.ok:
        return 2
    _write_graph(args.graph, build_graph(topo, result.tune))
    if args.plot:
        from .report import plot_calibration

        print(f"Report written to {plot_calibration(result, args.plot, f'{args.install.stem} (seed {args.seed})')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _measure(args) -> int:
    from . import fieldmeasure as fm

    def dev(v):
        return int(v) if v is not None and str(v).isdigit() else v

    if args.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        print("default (in, out):", sd.default.device)
        return 0
    channels = [int(c) for c in args.channels.split(",")]
    names = dict(zip(channels, args.names.split(","))) if args.names else {}
    inputs = (args.input,) + ((args.loopback_in,) if args.timing == "loopback" else ())
    if args.simulate:
        io = fm.demo_io(len(channels) if args.timing != "loopback" else max(channels) + 1,
                        loopback=args.loopback_out if args.timing == "loopback" else None)
    else:
        io = fm.SoundDeviceIO(dev(args.device_in), dev(args.device_out), inputs=inputs)
    cal = fm.load_mic_cal(args.mic_cal) if args.mic_cal else None
    m = fm.FieldMeasurement(io, sweep_s=args.sweep, level_dbfs=args.level, timing=args.timing, ref_channel=args.ref_channel,
                            loopback_out=args.loopback_out, loopback_in=1 if args.timing == "loopback" else 1, mic_cal=cal)
    print(f"Measuring {', '.join(names.get(c, str(c)) for c in channels)} on {io.describe()}")
    res = m.run(channels, repeats=args.repeats, progress=lambda s: print("  " + s))
    for _n, ok, d in res.checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {d}")
    for f in fm.write_report(res, args.out, names):
        print(f"  {f.resolve()}")
    return 0 if res.passed else 1


def _native(args) -> int:
    from .engine import native
    from .hub import Hub
    from .linphase import linearize

    print(f"built {native.build(force=True)}")
    g = Hub(args.install, cache_dir=args.cache_dir, render_irs=False).state.graphs["calibrated"]
    if args.linear_phase:
        g = linearize(g)
    rep = native.precision_report(g, args.preset)
    print(f"\nError against float64, {rep['signal']} (worst speaker):")
    for m, rows in rep["modes"].items():
        k = max(rows, key=lambda o: rows[o]["errorDb"])
        idle = max(r["idlePeakDb"] for r in rows.values())
        print(f"  {m:9s} error {rows[k]['errorDb']:7.1f} dBFS  SNR {rows[k]['snrDb']:5.1f} dB  idle {idle:7.1f} dBFS  ({k[2:]})")
    t = native.timing(g, args.preset)
    print(f"\nTiming, {t['outputs']} outputs, {t['arithmetic']}:")
    for n, b in t["blocks"].items():
        print(f"  {n:>4}-sample blocks: {b['us']:7.1f} us = {b['loadPct']:5.2f}% of real time, {b['latencyMs']} ms buffering")
    return 0
