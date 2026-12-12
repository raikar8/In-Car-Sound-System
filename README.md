# In-Car Sound System

A modular, plug-and-play in-car sound system. Speaker modules (dashboard center, tweeters, midranges, woofers, subwoofer, height/overhead, headrest) can be connected, identified, and auto-configured by a central DSP: crossovers, delays, levels and EQ are derived from whichever modules are present.

## Repository layout

| Path | Contents |
|---|---|
| `docs/architecture/system-architecture.md` | System architecture: modules, discovery, topology engine, calibration, signal chain, build plan |
| `docs/architecture/component-map.md` | Component charts: DSP signal path, hardware, software modules and what tests each |
| `docs/learn/tuning-guide.md` | Learner's handbook: why and how cars are tuned, what engineers look at, speaker placement, judging a tune, with exercises in the app |
| `docs/speaker-frequency-ranges.md` | Which speaker type covers which frequency band in a car cabin, and why |
| `docs/research/car-audio-tuning-and-speaker-eq.md` | Research report: loudspeaker equalization ("flattening") and how OEMs and premium brands tune car audio |
| `docs/research/notes/` | Source notes behind the report, with citations |
| `docs/references.md` | Bibliography: every paper, book, standard, tool and datasheet the design and code draw on |
| `spec/` | JSON Schemas: module descriptor, vehicle profile |
| `core/` | Python: control plane, cabin simulation and calibration (Phase 0), real-time engine, headphone app and verification scorecard (Phase 1). See [core/README.md](core/README.md) |
| `examples/` | Virtual modules, a generic sedan profile, and virtual installations |

## Status

**Phase 0 (simulation)** is complete.
- Virtual installations are solved into a DSP graph: crossovers, bass management, routing and a safe default tune.
- A simulated car cabin, with interior materials, seats and occupants, is "measured" with microphones at every seat.
- The calibration solver turns those measurements into a measured tune.

On the example sedan, the calibrated tune halves the deviation from the target curve at the driver's seat (5.1 → 2.3 dB RMS).

**Phase 1 (real-time engine and headphone app)** is complete.
- A real-time DSP engine runs the compiled graph, with click-free cross-fades and a protection check on every change.
- **ICS Studio**, a headphone app, lets you listen from any seat through a binaural simulation of the cabin. It has two windows: Control (seats, A/B/C tunes, modules, tuning bench with a draggable EQ) and Monitor (live analyzer, per-seat responses, filter curves, spatial maps, meters).
- Modules can be plugged into any slot, including free mounting points that are located acoustically.
- `ics-core verify` runs a 50-check scorecard (engine, acoustics, tuning, system) and writes `out/verification.md`.

**Phase 1.5 (product DSP basics)** is complete.
- **Gain staging:** the input is scaled so the loudest path through any tune just reaches full scale.
- **Driver protection, per speaker:** a 6 ms look-ahead peak limiter, an excursion limiter that keeps woofer cone travel under Xmax (closed-box model), and a thermal budget for voice coil and magnet.
- **Fair listening:** A/B/C are level-matched at the listener's ears (K-weighted, ITU-R BS.1770), and the app runs blind preference and ABX tests with exact statistics.

**Listening conditions** are complete:
- **Measured head:** switch the binaural model for a measured KEMAR (SADIE II, SOFA file).
- **Headphone correction:** your headphones made diffuse-field flat (AutoEQ data; DT 770 Pro set up).
- **Loudness:** volume-dependent EQ from the ISO 226 equal-loudness contours.
- **Driving:** road, tyre and wind noise at your ears as a function of speed, and speed-dependent volume.

**Programme and alerts** are complete:
- **Spatial upmix:** stereo is split into direct sound and ambience per frequency band; voices between the speakers go to the centre speaker, ambience to the doors, roof and headrests.
- **Multichannel and Dolby:** 5.1, 7.1 and 7.1.4 WAV/FLAC play on their own channels; Dolby Digital, Dolby Digital Plus and TrueHD are decoded with FFmpeg.
- **Object rendering:** an Atmos-style renderer (bed + moving objects, ITU-R BS.2127 allocentric panning) plays a synthesized 7.1.4 demo on any layout. [How 5.1, 7.1 and Atmos work in a car](docs/learn/immersive-audio.md).
- **Safety mixer:** chimes, warnings and navigation prompts always reach a speaker that can play them, whatever is fitted or muted; safety warnings pre-empt prompts and duck the music (ISO 15006).

**Calibration depth and the DSP chip** are complete:
- **Several subwoofers** are tuned together (delay, gain, polarity per sub, one shared EQ) for even bass at every seat: 4.0 → 1.7 dB seat-to-seat spread with three subs.
- **Linear-phase crossovers** (FIR, 1 kHz and above) as an option: the crossover sums to a pure delay, at 2.6 ms of latency.
- **Robustness:** the tune is re-checked with listeners moved and passengers added; it stays better than the default everywhere.
- **C++ DSP core** (`core/native/`): runs the tune in 32-bit float or SigmaDSP-style 8.24 / 5.23 fixed point, in 32–64-sample blocks, with error feedback for low-frequency filters. You can listen to just its rounding error.

**Version 2 (branch `v2`; `v1.0` is the tag for everything above)** adds five things before any hardware:
- **Stereo imaging per seat:** predicts where the singer appears from each seat (time and level cues at the ears, checked against published localization data), centres it per seat with delay and level, and runs a "where is the voice?" listening test that compares your ears with the prediction.
- **Bass from small speakers:** a dynamic bass EQ that cuts only the bass when a cone nears its limit (voice pumping 5.7 → 0.8 dB), and virtual bass (harmonics of notes the speakers can't play) on installs with no subwoofer.
- **Real measurements:** `ics-core measure` runs the sweep chain through a real sound card and microphone, with a timing reference, noise floor, distortion, linearity and repeatability checks, and microphone calibration files. Tested on a laptop's own speakers and microphone.
- **Personal sound zones:** every speaker driven as an array, so one seat hears the music and the others much less (15.8 dB contrast with heads moved, against 6.9 dB from the seat's own speakers alone). Also two programmes at once and a volume per front seat.
- **Road-noise cancellation:** accelerometers on the suspension, adaptive filters, anti-noise from the woofers; simulated for the car (3.5 dB quieter at the front seats in 40–200 Hz, with the limits it runs into) and applied to the driving noise you hear.

**Next:** Phase 2, the self-identifying module bus. It needs an A2B evaluation kit and prototype modules, so it waits for hardware.

## Quick start

```powershell
cd core
uv sync --all-extras          # --all-extras keeps the audio library (sounddevice) and plotting
uv run ics-core solve ../examples/installs/sedan-full.yaml
uv run ics-core calibrate ../examples/installs/sedan-full.yaml --plot ../out/calibration.png
uv run ics-core app ../examples/installs/sedan-full.yaml --open     # headphones on
uv run ics-core verify
uv run pytest
```

## Licence

Code: MIT ([`LICENSE`](LICENSE)). Documentation and the course: CC BY 4.0 ([`docs/LICENSE.md`](docs/LICENSE.md)). Third-party components, data and trademarks: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
