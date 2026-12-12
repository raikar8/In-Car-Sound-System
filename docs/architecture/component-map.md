# Component map

Three views of the same system: the **signal path** (DSP), the **hardware** it runs on, and the
**software** in this repository. Each box names the file that implements it (Phase 1 is a
simulation: the hardware boxes are stood in for by models, marked *sim*).

## 1. Signal path (DSP)

What happens to audio between the source and your ears. Everything left of the amplifiers runs in
the hub's DSP; in ICS Studio the right-hand side is the binaural simulation for headphones.

```mermaid
flowchart LR
    subgraph SRC[Sources]
        A1[Music / pink noise / sine<br/><i>engine/runtime.py</i>]
        A2[5.1 · 7.1 · 7.1.4 files, Dolby via FFmpeg<br/><i>media.py</i>]
        A3[Objects + bed, any layout<br/><i>objects.py</i>]
    end
    subgraph BED[Channel bed]
        B1[Upmix stereo → channel bed<br/>direct/ambience, centre extraction<br/><i>engine/upmix.py</i>]
        B2[Fold-down of missing channels<br/><i>channels.py</i>]
    end
    subgraph SMALL[Small speakers]
        V1[Virtual bass: H2–H4 of notes<br/>below the speakers' limit<br/><i>engine/bassext.py</i>]
    end
    subgraph TONE[Listener controls]
        C0[Loudness EQ, ISO 226<br/>follows the volume<br/><i>iso226.py · engine/cascade.py</i>]
        C1[Volume + speed volume · bass / treble shelves<br/><i>app.py · roadnoise.py</i>]
    end
    subgraph OUT[Per output, one per speaker module]
        D1[Routing matrix<br/>channel → outputs]
        D2[Bass management<br/>HP 80 Hz, bass → sub / doors]
        D3[Crossover LR4/LR8 + matching allpasses,<br/>or linear-phase FIR ≥ 1 kHz<br/><i>linphase.py</i>]
        D4[Cabin EQ, auto<br/>cut-biased PEQ]
        D5[Your EQ, manual<br/>PEQ · shelves]
        D6[Preset gain · delay · polarity<br/>per seat focus]
        D7[Protection check<br/>filter shape ≥ 12 dB down]
        D8[Thermal budget · dynamic bass EQ ·<br/>excursion + peak look-ahead limiter,<br/>per speaker <i>engine/dynamics.py</i>]
    end
    subgraph GS[Gain staging]
        G1[Input gain from the worst path<br/>+ level-match trim<br/><i>dynamics.headroom · loudness.py</i>]
    end
    subgraph SAFE[Safety mixer]
        S1[Chimes · warnings · prompts<br/>guaranteed speakers, priority, ducking<br/><i>engine/alerts.py</i>]
    end
    subgraph AMP[Amplifiers + modules]
        E1[Class-D amp channel]
        E2[Speaker module]
    end
    subgraph SIM[Headphone simulation]
        F1[Cabin transfer<br/>modes + image sources + diffuse tail<br/><i>cabin.py</i>]
        F2[Head: model or measured SOFA set<br/>ITD · ILD · pinna · DF EQ<br/><i>binaural.py · hrtf.py</i>]
        F3[Partitioned convolution<br/><i>engine/auralizer.py</i>]
        F5[+ Driving noise, diffuse<br/><i>roadnoise.py</i>]
        F6[Headphone correction<br/>+ soft limiter<br/><i>headphones.py</i>]
        F4((Headphones))
    end
    A1 --> C0 --> B1 --> V1 --> G1 --> B2 --> C1 --> D1 --> D2 --> D3 --> D4 --> D5 --> D6 --> S1 --> D8
    A2 & A3 --> C0
    D7 -. gates every graph swap .- D6
    D8 --> E1 --> E2
    D8 --> F1 --> F2 --> F3 --> F5 --> F6 --> F4
```

Graph changes (preset, tune, edit) are compiled, protection-checked, then **cross-faded** in
(`engine/runtime.py: Engine.swap`), so nothing clicks and an unsafe graph never plays.

Two protections work at different time scales:
- **Static, per graph:** the filter-shape check refuses a crossover that drives a speaker below its
  range. Gain staging then scales the input so the loudest path through the tune just reaches full
  scale.
- **Dynamic, per speaker, while playing** (`engine/dynamics.py`):
  - **Thermal budget** (seconds to minutes): heat in the voice coil and magnet, from a first-order model.
  - **Look-ahead limiter** (6 ms: a 2 ms ramp, then a hold before the peak, because a cone lags its drive): keeps sample peaks under −1.5 dBFS and cone excursion under 90% of Xmax, also at the onset of a bass note.

**Programme** (`engine/upmix.py`, `objects.py`, `media.py`): stereo is upmixed, multichannel
files map straight to the bed, and object programmes are rendered to a chosen layout; see
[immersive-audio.md](../learn/immersive-audio.md). **Alerts** (`engine/alerts.py`) join after volume,
mute and solo and before the per-speaker protection, on speakers chosen from those fitted now.

**Calibration depth and the DSP chip:** several subwoofers are optimized together (`calibrate.py`),
crossovers at 1 kHz and above can be linear-phase FIRs (`linphase.py`), the tune is re-checked with
moved listeners and passengers (`robustness.py`), and the graph can run on the C++ core
(`core/native/ics_dsp.cpp`) in the arithmetic of a real car DSP, with an option to hear only its
rounding error.

**Listening conditions** (none of them changes a tune): the head (model or measured SOFA set,
`hrtf.py`), headphone correction (`headphones.py`), loudness compensation that follows the volume
(`iso226.py`) and driving noise with speed-dependent volume (`roadnoise.py`). Control changes use
`engine/cascade.py`: old and new filters run for one block and cross-fade, so nothing clicks.

**Fair listening** (`loudness.py`, `listening.py`): A/B/C are level-matched at the listener's ears
(K-weighted, BS.1770), and blind preference and ABX tests keep the tune names on the server.

## 2. Hardware

```mermaid
flowchart TB
    HU[Head unit / phone<br/>audio source] -->|USB / I²S / A2B| HUB
    subgraph HUB[Hub]
        DSP[DSP SoC<br/>runs the compiled graph]
        CPU[Application CPU<br/>control plane: registry, topology,<br/>calibration, UI server]
        MICS[Calibration mic array<br/>6 mics per seat, tuning only]
    end
    CPU -->|DSP graph JSON| DSP
    MICS --> CPU
    DSP -->|digital audio bus<br/>A2B daisy chain| N1
    subgraph N1[Speaker module node]
        ID[ID chip: signed descriptor<br/>kind, band, hpMin, sensitivity]
        AMP[Class-D channel<br/>load diagnostics]
        DRV[Driver(s)]
    end
    N1 --> N2[Next module ...]
    ID -->|discovery| CPU
    AMP -->|open / short / missing| CPU
```

In Phase 1 all of this is simulated: `install.py` stands in for discovery, `measure.py` for
the microphones, `cabin.py` for the car, `engine/` for the DSP. See
[system-architecture.md](system-architecture.md) for the hardware rationale ([ADI-A2B],
[TI-TAS6424]).

## 3. Software (this repository)

```mermaid
flowchart TB
    subgraph SPEC[Data]
        S1[spec/*.schema.json]
        S2[examples/modules · vehicles · installs]
    end
    subgraph CP[Control plane: core/src/ics_core]
        R[registry.py · install.py<br/>who is plugged in where]
        L[locate.py<br/>free-slot multilateration]
        T[topology.py · crossover.py · channels.py<br/>groups, crossovers, bass mgmt, routing]
        TU[tune.py<br/>safe default tune]
        G[graph.py · dsp.py<br/>compile to biquads, delays, gains]
        M[measure.py · cabin.py · materials.py<br/>simulated measurement]
        C[calibrate.py · eqfit.py<br/>checks, EQ, levels, delays, sub alignment,<br/>several subs optimized together]
        RB[robustness.py<br/>tune under moved heads, passengers]
        IM[imaging.py<br/>image direction per seat, centring]
        FD[fieldmeasure.py<br/>real sweeps: timing ref, SNR, THD,<br/>linearity, mic calibration]
        ZN[zones.py<br/>personal sound zones:<br/>pressure-matching FIR filters]
        AC[anc.py<br/>road-noise cancellation:<br/>accelerometers, FxLMS, limits]
        MT[manual.py<br/>tuning bench edits]
        H[hub.py<br/>orchestrates, caches, re-solves on change]
    end
    subgraph RT[Real-time: engine/]
        P[processor.py · fastfilt.py<br/>graph DSP + protection check]
        NC[native.py + native/ics_dsp.cpp<br/>C++ core: float32, fixed 8.24 / 5.23,<br/>error feedback, 32–64-sample blocks]
        DY[dynamics.py<br/>gain staging, dynamic bass EQ,<br/>limiter, excursion, thermal]
        BX[bassext.py<br/>virtual bass]
        RU[runtime.py<br/>sources, cross-fade, meters, taps]
        AU[auralizer.py · binaural.py · hrtf.py<br/>headphone rendering]
        LC[iso226.py · headphones.py · roadnoise.py<br/>cascade.py: listening conditions]
        IO[audio.py<br/>device or virtual clock]
    end
    subgraph AN[Analysis]
        AY[analysis.py<br/>1/3- and 1/12-octave seat analysis]
        FM[fieldmap.py<br/>spatial pressure maps]
        EV[evals/<br/>verification scorecard]
    end
    subgraph UI[App: app.py + ui/]
        SV[HTTP + SSE server<br/>127.0.0.1 only]
        CW[Control window<br/>transport, cabin, modules, tuning bench]
        MW[Monitor window<br/>RTA, responses, EQ, map, meters,<br/>gain staging and protection]
        LT[Listening test<br/>level match · blind preference · ABX<br/><i>loudness.py · listening.py</i>]
    end
    S1 & S2 --> R
    R --> L --> T --> TU --> G
    M --> C --> G
    H --> R & M & C
    G --> MT --> P
    MT --> NC --> DY
    C --> RB
    C --> IM --> MT
    FD -. MeasurementSet .-> C
    BX --> RU
    C --> ZN --> P
    AC -. reduction at the ears .-> LC
    P --> DY --> RU --> AU --> IO
    LC --> RU & AU
    LT --> RU
    RU --> AY
    G --> AY & FM
    H & RU & AY & FM --> SV --> CW & MW
    EV -. checks .-> P & C & M & L & AY & FM & IM & FD & ZN & AC
```

| Layer | Tested by |
|---|---|
| Schemas, registry, topology, graph | `tests/test_schemas.py`, `test_topology.py`, `test_tune_graph.py`, `test_dsp_crossover.py` |
| Cabin, measurement, calibration | `tests/test_simulation.py`; scorecard: reverb-time, calibration-gain, eq-limits, fault-detection |
| Engine and protection | `tests/test_manual_tuning.py`, `test_dynamics_listening.py`; scorecard: engine-vs-model, protection, click-free-switch, limiter, realtime, gain-staging, peak-limiter, excursion, thermal |
| Fair listening | `tests/test_dynamics_listening.py`, `test_app_api.py`; scorecard: level-match, abx-stats |
| Listening conditions | `tests/test_listening_conditions.py`, `test_app_api.py`; scorecard: sofa-reader, measured-hrtf, headphone-eq, loudness-comp, road-noise, speed-volume |
| Programme and alerts | `tests/test_programme_alerts.py`, `test_app_api.py`; scorecard: upmix, object-renderer, dolby-decode, alert-path, alert-priority, alert-safe |
| Calibration depth, DSP chip | `tests/test_depth_native.py`, `test_app_api.py`; scorecard: multi-sub, robustness, linear-phase, native-equals-reference, dsp-precision, native-realtime |
| Analysis, map, localization | scorecard: live-vs-predicted, spatial-map, localization, stereo-alignment |
| Stereo imaging | `tests/test_imaging.py`, `test_app_api.py`; scorecard: image-model, image-centre |
| Small-speaker bass | `tests/test_bassext.py`, `test_dynamics_listening.py`; scorecard: dynamic-bass, virtual-bass |
| Real measurement | `tests/test_fieldmeasure.py`; scorecard: field-measure |
| Personal sound zones | `tests/test_zones.py`, `test_app_api.py`; scorecard: sound-zones |
| Road-noise cancellation | `tests/test_anc.py`, `test_app_api.py`; scorecard: road-anc |
| App API | `tests/test_app_api.py` |
