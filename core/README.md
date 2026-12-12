# ics-core: control plane, engine and headphone app (Phases 0–1)

Python implementation of the hub's control plane from [`docs/architecture/system-architecture.md`](../docs/architecture/system-architecture.md). No hardware needed: virtual installations stand in for modules discovered on the bus.

```
descriptors + vehicle profile ─► ModuleRegistry ─► solve_topology() ─► safe_default_tune() ─► build_graph() ─► DSP graph JSON

vehicle cabin + materials ─► CabinModel ─► simulate_measurements() ─► calibrate() ─► measured Tune ─► build_graph()
```

Every method is cited in [`docs/references.md`](../docs/references.md); docstrings refer to it by key, such as `[Farina2000]`.

| Module | Role |
|---|---|
| `descriptor.py`, `vehicle.py`, `schemas.py` | Load and validate module descriptors and vehicle profiles against [`spec/`](../spec) |
| `registry.py` | Which module is in which slot; generic (unsigned) mode |
| `crossover.py` | Tiers and crossover planning (LR4, LR8 for narrow overlaps, gap detection) |
| `channels.py` | Virtual channel bed and fold-down rules |
| `topology.py` | Topology Engine: groups, crossovers, bass management, phase matching, routing, topology hash |
| `tune.py` | Safe default tune: per-preset delays and levels from cabin geometry |
| `graph.py` | DSP Graph Builder: compiles everything into biquads, routing edges, delays and gains |
| `dsp.py` | Biquad design (RBJ), Linkwitz-Riley, matching allpasses, frequency response |
| `sim.py` | Evaluates a compiled graph in the frequency domain; `predict_at_mics()` combines it with measured transfer functions |
| `materials.py` | Interior materials: octave-band absorption of glass, trims, carpet, headliner, seats and occupants |
| `cabin.py` | Cabin acoustic model: modal sum below ~250 Hz; image sources and a diffuse tail above |
| `measure.py` | Simulated measurement: 6 mics per seat, exponential sweeps, regularized deconvolution, arrival and polarity, SNR, fault injection |
| `eqfit.py` | Variable fractional-octave smoothing, cut-biased parametric EQ fit (shelves + peaking) |
| `calibrate.py` | Calibration solver: installation checks, cabin EQ, levels and delays per preset, several subwoofers optimized together, sub alignment, crossover alignment, verification |
| `linphase.py` | Linear-phase (FIR) crossovers at 1 kHz and above, with latency matching on every output |
| `robustness.py` | The tune re-checked with moved listeners and added passengers |
| `imaging.py` | Stereo imaging: image direction per seat from interaural time and level cues, time–intensity trading, per-seat centring |
| `fieldmeasure.py` | Real measurements through a sound card: acoustic or loopback timing reference, noise/SNR, harmonic distortion, linearity, repeatability, mic calibration files; a simulated sound card for checking |
| `report.py` | Calibration report figure (optional `plot` extra: matplotlib) |
| `locate.py` | Finds a module mounted in a free slot from its arrival times (multilateration) and assigns its channel group |
| `hub.py` | Orchestrates registry, measurement, calibration and binaural responses; re-solves on attach/detach; disk cache |
| `manual.py` | Tuning bench layer: your PEQ, trims, delays, polarity and crossover moves on top of a base tune |
| `engine/` | Real-time engine: graph processor and protection check, sources, cross-fades, meters, headphone auralizer, audio device or virtual clock |
| `engine/dynamics.py` | Gain staging (worst-path headroom), dynamic bass EQ, per-speaker look-ahead peak and excursion limiter, thermal budget |
| `zones.py` | Personal sound zones: pressure-matching filter design, contrast at moved heads, zone graphs with FIR edges, a second programme |
| `anc.py` | Road-noise cancellation: accelerometer references, cabin primary and secondary paths, multichannel FxLMS at 2 kHz, coherence / Wiener / causal limits, stability |
| `engine/bassext.py` | Virtual bass: 2nd–4th harmonics of notes below the speakers' limit, only on channels nothing plays low |
| `engine/native.py`, `../native/ics_dsp.cpp` | C++ graph core (C ABI, ctypes): float64 reference, float32, fixed 8.24 / 5.23 with and without error feedback; precision and timing reports |
| `engine/fastfilt.py` | Low-overhead biquad filtering for the audio thread (SciPy's kernel, self-checked against `sosfilt`) |
| `loudness.py` | K-weighted (BS.1770) loudness at a seat's ears, for level-matched comparisons |
| `listening.py` | Blind preference and ABX tests with exact binomial statistics |
| `binaural.py` | Head model (ITD, ILD, pinna, diffuse-field EQ) and binaural cabin responses |
| `hrtf.py` | Measured heads: SOFA (AES69) reader, nearest-direction lookup, diffuse-field EQ |
| `headphones.py` | Headphone correction: AutoEQ parametric profiles and a diffuse-field fit |
| `iso226.py` | ISO 226 equal-loudness contours and the volume-dependent loudness EQ |
| `roadnoise.py` | Road, tyre and wind noise at the ears; speed-dependent volume |
| `engine/upmix.py` | Stereo upmix: direct/ambience decomposition and centre extraction (STFT, 5.3 ms) |
| `objects.py` | Object-based audio: allocentric renderer for 2.0/5.1/7.1/7.1.4, the "Night drive" immersive demo |
| `media.py` | Multichannel files: WAV channel masks, Dolby Digital / Digital Plus / TrueHD through FFmpeg |
| `engine/alerts.py` | Safety and priority mixer: alert sounds, guaranteed output set, priorities, ducking |
| `engine/cascade.py` | Filters whose coefficients change while playing, cross-faded so nothing clicks |
| `analysis.py` | Seat analysis: live 1/3-octave analyzer, 1/12-octave predicted responses, contributions, arrivals |
| `fieldmap.py` | Spatial pressure map of the cabin per band |
| `evals/` | Verification scorecard behind `ics-core verify` |
| `app.py`, `ui/` | ICS Studio: local HTTP/SSE server, Control and Monitor windows |
| `cli.py` | `ics-core solve`, `calibrate`, `app`, `verify`, `demo`, `native`, `measure` |

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```powershell
cd core
uv sync --all-extras    # keeps the audio library (sounddevice) and plotting; plain `uv sync` removes them
```

## Run

```powershell
uv run ics-core solve ../examples/installs/sedan-full.yaml
```

```powershell
uv run ics-core solve ../examples/installs/sedan-full.yaml --remove CENTER_DASH --remove SUB_TRUNK --graph ../out/graph.json
```

The report lists:
- groups, crossovers and bass redirects
- per-output filters, channel routing and fold-downs
- the safe default tune per preset
- a coherence check: each channel's outputs, summed with ideal drivers, should stay close to 0 dB

### Calibrate

```powershell
uv run ics-core calibrate ../examples/installs/sedan-full.yaml --plot ../out/calibration.png --graph ../out/graph-measured.json
```

This simulates the cabin and measures every output at 24 microphones, 6 per seat. It then prints:
- the cabin acoustics summary
- the installation checks
- the cabin EQ
- delays and gains per preset
- a before/after verification at each seat

Options:
- `--seat-material leather` changes the upholstery.
- `--occupants driver,passenger` sets who is in the car during measurement.
- `--seed N` gives a different simulated car.
- Fault injection: `--reverse FR_PILLAR` for a tweeter wired backwards (compensated, with a warning), and `--swap FL_PILLAR=FR_PILLAR --swap FR_PILLAR=FL_PILLAR` for crossed connectors (blocks the tune, exit code 2).

### Headphone app (ICS Studio)

```powershell
uv run ics-core app ../examples/installs/sedan-full.yaml --open
```

Put on headphones. Two browser windows open:
- **Control:**
  - Pick the seat you listen from (keys 1–4), and mute with Space.
  - Compare tunes A (safe default), B (calibrated) and C (yours) with A/B/C, level-matched at your seat (**= LEVEL**, on by default).
  - Run a blind preference or ABX **Listening test**.
  - Plug, unplug and place modules, and solo or mute speakers (S/M).
  - Edit your tune in the tuning bench: drag EQ bands, and change trims, delays, polarity and crossovers.
- **Monitor:**
  - what the seat hears (live analyzer)
  - responses at every seat
  - the filters per speaker
  - a spatial map of the cabin per band
  - arrival order and output meters
  - gain staging and per-speaker protection: limiter, cone excursion against Xmax, thermal load

The first start renders the binaural responses (a minute or two); later starts use `../out/cache`. `--no-audio` runs without a sound device. Saved tunes go to `../out/tunes`. New to tuning? Read [docs/learn/tuning-guide.md](../docs/learn/tuning-guide.md).

### The C++ DSP core

```powershell
uv run ics-core native            # build it, then report precision and timing per arithmetic on the sedan's tune
```

It is built automatically on first use: with MSVC Build Tools on Windows (found through `vswhere`), or `c++` (g++ or clang) elsewhere. Without a compiler the app runs on the Python reference, and the native checks are skipped.

### Measure real speakers

```powershell
uv run ics-core measure --list-devices                # plays nothing
uv run ics-core measure --names left,right            # sweeps on the default output, default microphone
uv run ics-core measure --mic-cal umik.txt --level -6 # with a measurement microphone's calibration file
uv run ics-core measure --simulate                    # a simulated sound card, speakers and microphone
```

Writes `../out/measure/measurement.md`, `.json` and `.png`: the checks (level, SNR, repeatability, polarity, linearity), arrival times against the timing reference, response, noise floor and distortion. Turn off Windows' microphone enhancements (or use a USB measurement microphone) or the linearity and repeatability checks fail, correctly.

### Verify

```powershell
uv run ics-core verify            # all 50 checks, about 11 minutes (3 skip without the downloaded data)
uv run ics-core verify --quick    # skip the slow ones
```

Writes `../out/verification.md` and `.json`: each check's measured value, pass threshold and why it matters.

## Test

```powershell
uv run pytest            # fast tests
uv run pytest -m ""      # everything, including slow scorecard and app tests
uv run ruff check src tests
```

## Key behaviours

- **Crossover planning:** adjacent tiers in a group cross at the geometric centre of `[upper low edge × √2, lower high edge ÷ √2]` with LR4; a narrow overlap uses LR8; no overlap is flagged as a band gap. A crossover is never placed below the upper module's `hpMinHz`.
- **Bass management:** with a subwoofer, every group is high-passed at `max(80 Hz, its own low edge)`. Bass up to 150 Hz goes to the sub; higher (small speakers such as headrests) goes to the same-side front door. Without a sub, groups are only protection high-passed, and small speakers still hand bass to the front doors.
- **Phase matching:** every path into a sum carries the same allpass chain (LR LP + HP = allpass), so multi-way groups and bass redirects sum flat.
- **Fold-down:** missing channels play on neighbours (e.g. no center → FL/FR at −3 dB). Headrest channels are only rendered when headrests are present.
- **Topology hash:** depends on slots and module models, not unit serial numbers, so swapping a failed module for the same model keeps its tune.
