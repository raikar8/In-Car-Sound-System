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
    end
    subgraph BED[Channel bed]
        B1[Upmix stereo → channel bed<br/>matrix decoder]
        B2[Fold-down of missing channels<br/><i>channels.py</i>]
    end
    subgraph TONE[Listener controls]
        C1[Volume · bass / treble shelves<br/><i>app.py</i>]
    end
    subgraph OUT[Per output, one per speaker module]
        D1[Routing matrix<br/>channel → outputs]
        D2[Bass management<br/>HP 80 Hz, bass → sub / doors]
        D3[Crossover LR4/LR8<br/>+ matching allpasses]
        D4[Cabin EQ, auto<br/>cut-biased PEQ]
        D5[Your EQ, manual<br/>PEQ · shelves]
        D6[Preset gain · delay · polarity<br/>per seat focus]
        D7[Protection check<br/>filter shape ≥ 12 dB down]
    end
    subgraph AMP[Amplifiers + modules]
        E1[Class-D amp channel]
        E2[Speaker module]
    end
    subgraph SIM[Headphone simulation]
        F1[Cabin transfer<br/>modes + image sources + diffuse tail<br/><i>cabin.py</i>]
        F2[Head model<br/>ITD · ILD · pinna · DF EQ<br/><i>binaural.py</i>]
        F3[Partitioned convolution<br/>+ soft limiter<br/><i>engine/auralizer.py</i>]
        F4((Headphones))
    end
    A1 --> B1 --> B2 --> C1 --> D1 --> D2 --> D3 --> D4 --> D5 --> D6
    D7 -. gates every graph swap .- D6
    D6 --> E1 --> E2
    D6 --> F1 --> F2 --> F3 --> F4
```

Graph changes (preset, tune, edit) are compiled, protection-checked, then **cross-faded** in
(`engine/runtime.py: Engine.swap`), so nothing clicks and an unsafe graph never plays.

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
        C[calibrate.py · eqfit.py<br/>checks, EQ, levels, delays, sub alignment]
        MT[manual.py<br/>tuning bench edits]
        H[hub.py<br/>orchestrates, caches, re-solves on change]
    end
    subgraph RT[Real-time: engine/]
        P[processor.py<br/>graph DSP + protection]
        RU[runtime.py<br/>sources, cross-fade, meters, taps]
        AU[auralizer.py · binaural.py<br/>headphone rendering]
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
        MW[Monitor window<br/>RTA, responses, EQ, map, meters]
    end
    S1 & S2 --> R
    R --> L --> T --> TU --> G
    M --> C --> G
    H --> R & M & C
    G --> MT --> P
    P --> RU --> AU --> IO
    RU --> AY
    G --> AY & FM
    H & RU & AY & FM --> SV --> CW & MW
    EV -. checks .-> P & C & M & L & AY & FM
```

| Layer | Tested by |
|---|---|
| Schemas, registry, topology, graph | `tests/test_schemas.py`, `test_topology.py`, `test_tune_graph.py`, `test_dsp_crossover.py` |
| Cabin, measurement, calibration | `tests/test_simulation.py`; scorecard: reverb-time, calibration-gain, eq-limits, fault-detection |
| Engine and protection | `tests/test_manual_tuning.py`; scorecard: engine-vs-model, protection, click-free-switch, limiter, realtime |
| Analysis, map, localization | scorecard: live-vs-predicted, spatial-map, localization, stereo-alignment |
| App API | `tests/test_app_api.py` |
