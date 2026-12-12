# System Architecture: Modular Plug-and-Play In-Car Speakers

Status: **Draft v0.1** · 2026-12-11

This document defines how speaker modules (center, tweeters, midranges, woofers, subwoofer, height, headrest) connect to a central audio hub, identify themselves, and get configured automatically. It builds on the findings in [`docs/research/car-audio-tuning-and-speaker-eq.md`](../research/car-audio-tuning-and-speaker-eq.md).

---

## 1. Core design rule

> **Separate what is portable from what is not.**

| Belongs to… | Examples | Where it lives | Changes when |
|---|---|---|---|
| **The module** (portable) | Driver flattening EQ, protection limits, usable band, sensitivity, latency | Stored and executed **on the module** | Never (factory) |
| **The topology** (which modules, where) | Crossover points, bass management, channel routing, fold-down rules | Computed by the **hub** | A module is added, removed, swapped or moved |
| **The cabin** (this car, these seats) | Multi-seat EQ, delays, levels, target curve | Measured or loaded by the **hub** | Topology change, new vehicle, re-calibration |
| **The listener** | Seat preset, tone tilt, volume, source | **Hub**, via the app | Anytime |

Everything else in this document follows from that split.

---

## 2. Requirements

### 2.1 Functional

| ID | Requirement |
|---|---|
| F1 | Modules connect to the hub and are discovered automatically at power-up and on hot-plug. |
| F2 | Each module reports what it is (descriptor) and where it is mounted (slot). |
| F3 | The hub derives crossovers, bass management and channel routing from the modules present, with no manual setup. |
| F4 | The system plays acceptable sound immediately after a topology change ("safe default tune"), before any calibration. |
| F5 | A guided calibration measures the cabin with a microphone and computes multi-seat EQ, delays and levels. |
| F6 | Tunes are stored per topology; swapping a failed module for an identical model keeps the tune valid. |
| F7 | Stereo sources are upmixed to whatever spatial speakers exist (center, surrounds, heights, headrests). |
| F8 | Listener presets: Driver, Front seats, All seats; tone tilt (bass/treble) on top of the target curve. |
| F9 | Safety-relevant audio (chimes, alerts) always has a playback path, regardless of topology. |
| F10 | Health monitoring: dead module, wrong polarity, overheating, rattles are detected and reported. |

### 2.2 Non-functional

| Attribute | Target | Why |
|---|---|---|
| Source-to-speaker latency | **< 15 ms** (main path) | Lip-sync with video, responsive chimes; rules out long linear-phase FIR. Was 10 ms; raised when the output limiter's look-ahead grew from 2 to 6 ms so cone excursion stays within Xmax at bass onsets (64-sample blocks 2.7 ms + limiter 6 ms + upmix 5.3 ms = 14 ms) |
| Sample rate / precision | 48 kHz, 32-bit float internally | Automotive standard rate; headroom for many cascaded biquads |
| Output channels | Up to **32** physical outputs (typical 12–24) | Flagship systems use 20–36 speakers |
| Topology change applied | < 500 ms, click-free (20–50 ms mute/crossfade ramps) | Hot-plug must not pop or blow drivers |
| Boot to first audio | < 2 s; safety path < 1 s | Chimes are needed almost immediately |
| Reproducibility | Same inputs → bit-identical DSP graph | Testability, field debugging |
| Safety of drivers | No configuration can send out-of-band energy past a module's protection | Modules must protect themselves |

### 2.3 Assumptions and constraints

- **Product shape:** an aftermarket/retrofit hub plus speaker modules, designed so the same architecture could later be integrated by an OEM.
- **Modules are "smart" by default** (amplifier and DSP inside, §4.1). Passive speakers are supported in a reduced mode (§4.4).
- **No sound-zone isolation claims.** Research shows ~8–15 dB isolation with headrests; enough for personal prompts, not separate music programs.
- **Small team, early stage.** The design must be buildable incrementally: software simulation → bench prototype → in-car.

---

## 3. High-level design

### 3.1 Physical topology

```mermaid
flowchart LR
    subgraph Sources
        HU[OEM head unit<br/>high-level / digital]
        BT[Bluetooth / USB / Wi-Fi]
        ALERT[Alert input<br/>chimes, AVAS]
    end

    subgraph HUB[Audio Hub]
        AP[Application processor<br/>control plane]
        DSP[Real-time DSP<br/>audio plane]
        A2BM[A2B main nodes<br/>1 per zone bus]
        AMP[Internal amps<br/>passive fallback]
    end

    subgraph FrontBus[Front zone bus]
        M1[Center]
        M2[Tweeter FL]
        M3[Woofer FL door]
        M4[...]
    end
    subgraph RoofBus[Roof / rear zone bus]
        M5[Height FL]
        M6[Headrest D-L]
        M7[Subwoofer]
    end

    PHONE[Phone app + mic] -. BLE / Wi-Fi .- AP
    HU --> DSP
    BT --> DSP
    ALERT --> DSP
    AP <--> DSP
    DSP --> A2BM
    DSP --> AMP
    A2BM == A2B twisted pair ==> M1 --> M2 --> M3 --> M4
    A2BM == A2B twisted pair ==> M5 --> M6 --> M7
    AMP -. speaker wire .-> P1[Passive speaker]
```

- **Audio Hub:** one box, normally behind the dash or under a seat. It holds all topology, cabin and listener logic.
- **Zone buses:** one A2B daisy chain per zone (e.g. front, rear/roof). Each A2B bus supports up to 16 nodes (AD2432W), so two or three buses cover a flagship layout.
- **Module power:** vehicle 12 V via the harness, not A2B phantom power (amplifiers need far more than the bus supplies). A2B carries audio, control (I²C) and discovery.

### 3.2 Control plane vs. audio plane

The hub is split into two planes with very different rules:

| | Control plane | Audio plane |
|---|---|---|
| Runs on | Application processor (Linux) | DSP core / real-time thread |
| Timing | Best effort, ms–s | Hard real time, every 32–64-sample block |
| Does | Discovery, topology solving, calibration math, storage, app API | Executes a fixed signal graph: filters, delays, gains, matrix |
| Language (proposed) | Python first, later C++/Rust where needed | C++ (or an existing platform such as Audio Weaver / SigmaStudio) |
| Talks via | Compiles a **DSP Graph Config** and pushes it atomically | Swaps parameters at a block boundary with ramps |

This split means all the clever, changeable logic is ordinary testable software, and the real-time engine stays small and dumb.

### 3.3 Hub software components

```mermaid
flowchart TB
    subgraph CP[Control plane]
        DM[Discovery Manager]
        REG[Module Registry]
        TOPO[Topology Engine]
        CAL[Calibration Service]
        STORE[(Tune Store)]
        SPAT[Spatial Config]
        GB[DSP Graph Builder]
        API[Control API]
        HM[Health Monitor]
    end
    subgraph AUD[Audio plane]
        ENG[Real-time Audio Engine]
        SAFE[Safety / Priority Mixer]
    end

    DM -->|module events| REG
    REG -->|verified descriptors + slots| TOPO
    TOPO -->|topology + hash| STORE
    TOPO --> SPAT
    STORE -->|cabin tune or none| GB
    TOPO --> GB
    SPAT --> GB
    CAL -->|measurements| STORE
    API --> CAL
    API -->|presets, tilt, volume| GB
    GB -->|graph config| ENG
    ENG --> SAFE
    HM <--> REG
    HM <--> ENG
```

| Component | Responsibility |
|---|---|
| **Discovery Manager** | Enumerates A2B nodes at boot and on bus events; probes passive amp channels via load diagnostics; emits `ModuleAdded / Removed / Faulted`. |
| **Module Registry** | Reads each module's descriptor, verifies its signature, records slot, health and firmware version. |
| **Topology Engine** | Groups modules by position, plans crossovers, sets bass management, builds the virtual→physical channel map, applies fold-down rules. Pure function: `(descriptors, slots, vehicle profile) → Topology`. |
| **Tune Store** | Versioned storage of cabin tunes keyed by `(vehicle profile, topology hash)`; also stores user presets. |
| **Calibration Service** | Runs the guided measurement and solves for EQ, delays, levels (§6). |
| **Spatial Config** | Configures the upmixer for the spatial roles that exist (center? heights? headrests?). |
| **DSP Graph Builder** | Compiles topology + tune + presets into a flat, deterministic **DSP Graph Config**. |
| **Real-time Audio Engine** | Executes the graph; double-buffered parameters; click-free swaps. |
| **Safety / Priority Mixer** | Guarantees a playback path for alerts; ducks music; independent of topology solving (§7). |
| **Health Monitor** | Polls module telemetry (temperature, current, faults); runs installed-system checks. |
| **Control API** | Interface for the phone app / head unit: sources, volume, presets, calibration flow, diagnostics. |

---

## 4. The modules

### 4.1 Smart module anatomy

```
 harness connector: 12 V · GND · A2B in · A2B out · SLOT-ID
        │
 ┌──────┴────────────────────────────────────────────────────┐
 │ A2B transceiver (sub node) ── I²S/TDM ──► Module DSP       │
 │        │ I²C                                │              │
 │   MCU + secure EEPROM                       ▼              │
 │   (descriptor, signature,          Layer 1: driver EQ      │
 │    slot-ID reader, telemetry)      Layer 2: protection      │
 │                                      (HPF, limiter, thermal)│
 │                                             │              │
 │                                     Class-D amp (I/V sense)│
 │                                             │              │
 │                                         Driver(s)          │
 └────────────────────────────────────────────────────────────┘
```

**Why the driver correction and protection run inside the module:**
- They are properties of the driver, so they travel with it and are tuned once at the factory.
- Protection must sit after every hub-side filter, next to the amplifier's current/voltage sensing. That way no hub bug or bad config can damage the driver.
- The hub never needs to understand driver internals; it treats each module as an ideal, band-limited, flat source.

Cost of this choice: every module carries a small DSP and amp. Smart-amp chips with built-in speaker protection keep this affordable. See trade-off T1.

### 4.2 Module descriptor

Stored on the module's secure EEPROM (CBOR-encoded), signed by the manufacturer. Shown here as JSON:

```jsonc
{
  "schema": "ics.module/1",
  "id": "c1f0e6d2-8a7b-4c55-9b1e-0d3a7f2c9e41",
  "vendor": "ExampleAudio",
  "model": "TW-25-NEO",
  "hwRev": "B",
  "fwVersion": "1.2.0",
  "kind": "tweeter",                     // subwoofer|woofer|midrange|tweeter|fullrange|coax2way
  "drivers": 1,
  "band": { "fMinHz": 2200, "fMaxHz": 20000, "ref": "-6dB, after layer-1 correction" },
  "hpMinHz": 2000,                       // lowest safe high-pass at rated power
  "lpMaxHz": null,                       // highest usable low-pass (woofers/subs)
  "sensitivityDb": 91.0,                 // dB SPL @ 1 W/1 m equivalent, post-correction
  "maxSplDb": 112,
  "powerW": 40,
  "latencySamples": 24,                  // module-internal processing delay @ 48 kHz
  "acousticOffsetMm": 3,                 // acoustic-center offset from mounting face
  "directivity": "wide",                 // wide|medium|narrow (hint for aiming/role)
  "protection": { "thermalLimitC": 120, "xmaxMm": 0.3 },
  "signature": "ed25519:..."
}
```

The hub only needs this summary. The layer-1 correction filters themselves stay inside the module and are never sent to the hub.

### 4.3 Location: slot identity

A module cannot know where it's mounted, yet its position sets delays, crossover partners and spatial role. Three mechanisms, used together:

1. **Slot-coded harness (primary).** Each harness connector carries a `SLOT-ID` pin with a coding resistor. The module MCU reads it and reports e.g. `FL_PILLAR`. This is cheap, deterministic, and survives module swaps.
2. **Vehicle profile.** A per-vehicle file maps slot IDs to 3-D coordinates and seat reference points (§5.1).
3. **Acoustic verification (during calibration).** Measured arrival times from each output to the microphone are checked against the expected distances. A mismatch flags a mis-wired or mislabeled slot.

If a slot ID is missing (e.g. a generic harness), the app asks the user to pick the position, and acoustic verification confirms it.

### 4.4 Passive fallback

Plain speakers can connect to the hub's internal amplifier channels:
- **Discovery:** the amplifier's load diagnostics (open/short, AC impedance magnitude and phase) detect presence and roughly classify the speaker (a tweeter behind a capacitor looks very different from a woofer).
- **Description:** the user picks the speaker type in the app, or selects a known model from a library.
- **Protection:** the hub runs conservative, generic protection (steep high-pass, lower limiter thresholds), because there is no factory data.

Passive mode works, but it is the reduced experience.

---

## 5. Topology Engine

### 5.1 Inputs

- **Verified descriptors** for every present module, plus slot IDs.
- **Vehicle profile:**
  ```yaml
  vehicle: generic-sedan-v1
  seats:
    driver:      { ear: [0.40, -0.37, 0.75] }   # metres, cabin origin
    front_pass:  { ear: [0.40,  0.37, 0.75] }
    rear_left:   { ear: [-0.50, -0.37, 0.78] }
    rear_right:  { ear: [-0.50,  0.37, 0.78] }
  slots:
    FL_DOOR_LOW:  { pos: [0.85, -0.70, 0.25], group: FL,  aim: [0, 1, 0.3] }
    FL_PILLAR:    { pos: [0.95, -0.60, 0.95], group: FL }
    CENTER_DASH:  { pos: [1.10,  0.00, 0.90], group: C }
    ROOF_FL:      { pos: [0.60, -0.45, 1.20], group: TFL }
    HEADREST_D_L: { pos: [0.20, -0.45, 0.80], group: HR_D_L, seat: driver }
    SUB_TRUNK:    { pos: [-1.60, 0.00, 0.40], group: LFE }
  ```

### 5.2 Speaker groups

Modules in the same `group` form one logical speaker. For example, group `FL` = door woofer + pillar tweeter. Within a group, modules are sorted by band and split with crossovers. A group behaves like one full-range speaker for the spatial renderer.

### 5.3 Crossover planning (per group, adjacent pair Low/High)

```
usable overlap  = [ max(High.hpMinHz, High.band.fMinHz) , Low.band.fMaxHz ]

LR4 needs ~1 octave of clean response on each side of fc, so the preferred window is:
    window = [ 2 × max(High.hpMinHz, High.band.fMinHz) , Low.band.fMaxHz / 2 ]

if window is valid:   fc = geometric centre of window
elif overlap valid:   fc = geometric centre of overlap; slope = LR8; warn "narrow overlap"
else:                 fc = geometric centre of the gap; warn "band gap: response hole near fc"
```

- **Default filter:** Linkwitz-Riley 24 dB/oct (LR4): in-phase outputs, flat summed response on axis.
- **Acoustic offset and latency:** `acousticOffsetMm` and `latencySamples` from each descriptor are compensated in the delay stage, so the acoustic crossover lines up.
- **The plan is a starting point.** Calibration verifies the acoustic sum at the seats and may nudge the delay or flip polarity (§6).

### 5.4 Bass management

| Modules present | Rule |
|---|---|
| Subwoofer present | Each group's lowest module is high-passed at `max(80 Hz, its hpMinHz)`. Everything below goes to the sub(s) together with LFE. |
| No subwoofer | Each group's lowest module is high-passed at its own `hpMinHz` (protection). No bass redirection. |
| Multiple subwoofers | All subs receive the bass sum; calibration jointly optimizes their delays and gains across seats (§6). |
| Small speakers (low edge > 150 Hz, e.g. headrests) | Bass below their high-pass goes to the same-side front door group, not the sub (it would be localizable there). This also applies without a sub. |

The LFE channel itself is band-limited to `min(120 Hz, sub lpMaxHz)` on its input; redirected bass is already low-passed.

**Phase matching (added in Phase 0):** an LR crossover's LP + HP equals an allpass. So every path into a sum gets the same allpass chain. In a group with crossovers xo₀ < xo₁ < …, tier *i* gets HP at every crossover below it, LP at its own upper crossover, and allpasses for the crossovers above it. A group that redirects bass also applies its target group's full allpass chain to its own outputs. With this, every channel sums to within ~0.5 dB in simulation (residual from protection high-passes); without it the dips reached ~4.5 dB.

### 5.5 Virtual channels and fold-down

The spatial renderer always outputs a fixed **virtual channel bed**:

`FL FR C LFE SL SR BL BR TFL TFR TBL TBR` + headrest pairs `HR_<seat>_L/R`

The Topology Engine maps virtual channels to present groups. When a group is missing, its channel **folds down** into neighbors instead of disappearing:

| Missing | Fold-down |
|---|---|
| Center (C) | → FL and FR at −3 dB each (phantom center) |
| Heights (TFL/TFR/TBL/TBR) | → surrounds (SL/SR, then BL/BR) at −3 dB; ambience is never discarded |
| Rear surrounds (BL/BR) | → SL/SR, else → FL/FR at −6 dB |
| Headrest pair | Not rendered at all: headrest content is derived from the rest of the bed, so folding it back would duplicate it |
| Tweeter in a group | The group's mid/coax runs to its own `fMaxHz`; warn "reduced HF extension" |

The result is a sparse **routing matrix** `virtual[N] → group[M]` that the Graph Builder compiles directly.

### 5.6 Topology hash

`topologyHash = hash(sorted list of (slot, vendor, model, hwRev))`

- A failed module swapped for the **same model** in the **same slot** gives the same hash, so the stored cabin tune stays valid.
- A **different model** in a slot changes the hash. The tune store then marks only that group's EQ and delays stale, and suggests a quick partial re-calibration.

---

## 6. Calibration (cabin layer)

Based on the robustness habits of OEM tuning teams (see research §"The cabin adds bass gain…").

```mermaid
flowchart LR
    A[Choose seats<br/>to optimize] --> B[Measure each output<br/>at 4-6 mic positions/seat<br/>log sweeps]
    B --> C[Checks:<br/>presence, polarity,<br/>slot verification]
    C --> D[Delays + levels<br/>per preset]
    D --> E[Crossover acoustic<br/>alignment]
    E --> F[Bass <200 Hz:<br/>joint multi-sub,<br/>multi-seat optimization]
    F --> G[Above 200 Hz:<br/>multi-point min-phase<br/>PEQ fit, cut-biased]
    G --> H[Apply target curve<br/>+ user tilt]
    H --> I[Verification sweep<br/>+ report]
```

**Solver rules:**
- **Spatial averaging:** power-average 4–6 positions around each head. Never EQ to a single point.
- **Dips:** fix them with delay, polarity or crossover changes. Never boost into them. Boost is capped (+3 dB in Phase 0) and cuts are preferred.
- **Filters:** minimum-phase IIR biquads (latency budget, no pre-ringing). Smoothing is frequency-dependent: tighter in the modal region, 1/3–1/6 octave above.
- **Delays per preset:** Driver / Front / All-seats each get their own delay set. They are stored separately, not averaged together.
- **Target curve:** parametric (bass shelf gain and corner, treble tilt). Research found listeners prefer roughly +13 dB bass and −2 dB treble versus flat in-car, with wide individual spread. The default will be set by listening tests; the user adjusts the tilt on top.

**Microphone options:** (1) a calibrated USB measurement mic moved by the user to the positions the app shows; (2) later, a small multi-mic bar for faster, more repeatable captures. Phone-microphone calibration is an open question (accuracy unverified).

**Tune sources, in order of preference:**
1. Measured tune for this exact topology hash.
2. **Curated library tune** for this vehicle model + module set (tuned by ear once, shared).
3. **Safe default:** topology-only (crossovers, bass management, distance-based delays from the vehicle profile, conservative levels, gentle generic target, no cabin EQ).

### 6.1 As implemented in Phase 0 (`core/src/ics_core/calibrate.py`)

The solver runs against simulated measurements (§6.2). It will run unchanged against real ones.

1. **Installation checks.** Each check and its outcome:
   - **Signal present:** the median SNR is above 20 dB, otherwise the module is reported dead.
   - **Polarity:** the sign of the direct-sound cross-correlation. A reversed module is compensated in the DSP and reported as a warning.
   - **Slot verification:** measured arrival times are compared with the geometry of *every* slot, using the median over 24 mics so a single reflection cannot fool it. A module that matches another slot better blocks the tune, because its role, crossovers and delays would all be wrong.
   - The subwoofer is skipped here; step 4 aligns it.
2. **Cabin EQ per output.**
   - The response is power-averaged over the mics, with front seats weighted 1.0 and rear seats 0.5. Headrests use only their own seat's mics.
   - It is smoothed at 1/12 octave below 200 Hz, widening to 1/3 octave above 3 kHz, then compared with the target inside the output's own pass band.
   - The fitter first places one low shelf and one high shelf for broad trends, then greedy peaking filters.
   - Limits:
     - Cuts go to −12 dB, boosts to only +3 dB in total.
     - Q is at most 8 below 400 Hz and at most 3 above.
     - A dip is boosted only if it is at least 1/3 octave wide and consistent across mics (spread under 3 dB).
   - Subwoofer EQ is fitted **per preset**, because the bass balance at the front seats differs from that at all seats.
3. **Levels and delays per preset.** Levels are matched in band and only attenuate, down to the quietest output. Delays come from the measured median arrivals at that preset's seats.
4. **Subwoofer alignment.** A delay sweep from −10 to +15 ms in 0.05 ms steps, plus a polarity choice, maximizes the mean dB level of FL+FR+sub from 35 to 150 Hz across the preset's mics. This is the MSO / Welti multi-seat idea; see [references](../references.md).
5. **Crossover fine alignment.** For each crossover in a multi-way group, the upper tiers are shifted by up to ±0.25 ms if that raises the acoustic sum around the crossover by at least 0.2 dB.
6. **Verification.** FL+FR is predicted at each seat with the safe default and with the calibrated tune, and the result is the RMS deviation from the target, 40 Hz – 12 kHz.

Result on the simulated full sedan:

| Preset | Seat | Safe default (dB RMS) | Calibrated (dB RMS) |
|---|---|---|---|
| driver | driver | 5.1 | 2.3 |
| front | driver | 4.8 | 2.0 |
| front | passenger | 4.8 | 1.9 |
| all | driver | 4.0 | 2.6 |
| all | passenger | 4.1 | 2.5 |
| all | rear left | 3.8 | 2.5 |
| all | rear right | 3.7 | 2.5 |

What remains after calibration is the narrow seat-dependent modal dips that EQ cannot fix.

![Calibration report: simulated sedan, safe default vs. calibrated at each seat, and the cabin EQ per output](../images/calibration-sedan-full.png)

### 6.2 Cabin model and interior materials (`cabin.py`, `materials.py`, `measure.py`)

The calibration solver needs measurements, so Phase 0 simulates them.

- **Geometry.** The vehicle profile's `cabin` section gives an interior box. Each of its six walls (front, rear, left, right, floor, ceiling) is a mix of materials, for example `windshield: 0.45, dashboard-plastic: 0.55`.
- **Materials.** Each material has absorption coefficients for the 125 Hz – 4 kHz octave bands.
  - Glass is very reflective above 500 Hz. Thin panes absorb a little bass by flexing.
  - Carpet and headliner absorb most of the treble.
  - Seats are absorbing objects. Cloth absorbs more than leather, so a leather interior sounds brighter and livelier.
  - Occupants add absorption, so the cabin changes with the number of passengers.
  - Custom materials can be added in the profile.
  - The built-in values are representative, not measured; replace them with supplier data (ISO 354).
- **Acoustics.**
  - Below about 250 Hz: a modal sum for the box, including the sealed-cabin pressure gain at the bottom.
  - Above that: image sources up to 2nd order, with per-wall reflection factors that depend on frequency, plus a diffuse reverberant tail.
  - Reverberation time per band comes from the Eyring formula. The two models cross-fade over 120–250 Hz.
  - Example sedan: 4.9 m³, T60 is 250 ms at 125 Hz and 45 ms at 4 kHz, critical distance 0.26–0.76 m, first mode 60 Hz.
- **Measurement chain.**
  - Each output is measured at 6 mics around each seat's head position (24 mics).
  - Excitation is a 0.5 s exponential sine sweep, recovered with regularized deconvolution.
  - Each driver has a band-pass model taken from its descriptor, plus seeded mounting resonances.
  - Faults can be injected (`--reverse`, `--swap`) to exercise the checks.

All methods are cited in [docs/references.md](../references.md).

---

## 7. Signal chain (audio plane)

```
Sources ─► Input stage ─► Upmixer ─► Virtual bed ─► Routing matrix ─► per GROUP ─► per OUTPUT ─────────────► A2B ─► MODULE
           (SRC, select,   (direct/      (FL FR C LFE   (fold-down,      bass mgmt    crossover (LR4)            layer 1 driver EQ
            loudness,       ambience      SL SR BL BR    preset weights)   + sub sum    cabin EQ (biquads)         layer 2 protection
            volume)         split)        T* HR*)                                       delay (preset, offsets)     amp ─► driver
                                                                                        gain / trim
                                                         ▲
               Alerts ─► Safety / Priority Mixer ────────┘ (injected post-renderer into guaranteed outputs; ducks music)
```

**Safety / Priority Mixer**
- Alerts bypass the upmixer and fold-down logic. They go into a **guaranteed output set**: front groups if present, otherwise any healthy group.
- It is configured at boot from a minimal cached topology, before the full Topology Engine finishes. Alerts get the < 1 s path.
- If OEM chimes arrive embedded in the head-unit signal (no separate alert input), the input stage must not gate or heavily process that path. This is a known risk to validate per vehicle.

**Parameter updates:** the Graph Builder sends a complete new config. The engine double-buffers it and swaps at a block boundary. Outputs whose topology changed get a 20–50 ms mute ramp, all others a short crossfade.

---

## 8. Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Boot
    Boot --> SafetyPathUp: cached minimal topology
    SafetyPathUp --> Discover
    Discover --> Verify: descriptors read
    Verify --> SolveTopology
    SolveTopology --> LoadTune
    LoadTune --> PlayTuned: tune for topology hash found
    LoadTune --> PlaySafeDefault: no tune
    PlaySafeDefault --> Calibrating: user starts calibration
    Calibrating --> PlayTuned: tune saved
    PlayTuned --> SolveTopology: module added / removed / faulted
    PlaySafeDefault --> SolveTopology: module added / removed / faulted
```

**Failure handling:**

| Event | Response |
|---|---|
| Module stops responding | Mute its outputs, fold its group's content into neighbors (§5.5), notify the app. |
| Module over temperature | The module's own limiter acts first; the hub lowers that group's gain and logs it. |
| Unsigned / unknown descriptor | Accept in **generic mode**: conservative band and protection, warn the user. |
| Calibration finds reversed polarity or wrong slot | Block saving the tune; show a fix instruction. |
| Tune store corrupted | Fall back to the safe default; never refuse to play. |

---

## 9. Key trade-offs

| # | Decision | Chosen | Alternative | Why chosen / cost |
|---|---|---|---|---|
| T1 | Where amplification and driver correction live | **Smart active modules** | Passive modules, all amps in the hub | Portable factory tuning; protection can't be bypassed; scales channel count. Cost: higher module price, 12 V wiring to each module. |
| T2 | Module link | **A2B** (audio + control + discovery, one twisted pair) | Analog wire + separate ID bus; automotive Ethernet (10BASE-T1S / AVB) | Discovery and deterministic latency built in; proven in cars. Cost: single-vendor (Analog Devices) dependence. Ethernet becomes attractive at OEM scale (§10). |
| T3 | Location sensing | **Slot-coded harness + acoustic verify** | User entry only; pure acoustic localization | Deterministic and cheap; acoustic check catches wiring errors. Cost: custom harness connectors. |
| T4 | EQ filter type | **Min-phase IIR biquads** | Linear-phase / mixed-phase FIR | Fits the < 15 ms latency budget and alert paths; no pre-ringing. Cost: no phase correction beyond crossovers and delays. |
| T5 | Logic placement | **Control/audio plane split** | Everything in DSP firmware | Topology and calibration become normal, testable software. Cost: an extra processor and an interface to keep in sync. |
| T6 | Tuning strategy | **Measured → curated library → safe default** | Auto-EQ only | Research: automation gives the base, golden ears give the finish. Cost: someone has to build and curate the library. |
| T7 | Spatial model | **Fixed virtual bed + fold-down** | Render directly to whatever speakers exist | Decouples the renderer from topology; fold-down rules are simple and testable. Cost: some spatial precision lost vs. object rendering. |

---

## 10. What to revisit as the system grows

- **Object-based rendering (Dolby Atmos-style)** instead of a fixed bed, once there is native immersive content and enough height and headrest modules.
- **Automotive Ethernet** (zonal 100BASE-T1 to zone amps, A2B or 10BASE-T1S to modules) for OEM integration and higher channel counts.
- **FIR / mixed-phase correction** on non-latency-critical paths (e.g. music-only presets) if listening tests show audible benefit.
- **Personal sound zones** (acoustic contrast control on headrests) once the module set and DSP budget allow; marketed honestly as "prompt privacy".
- **Noise-dependent EQ** (like Bose AudioPilot) using a cabin mic and vehicle speed.
- **Crowd-sourced tune library** with signing and moderation.
- **Phone-mic calibration** if accuracy proves acceptable against a reference mic.

## 11. Open questions

1. **Product shape:** aftermarket retrofit first, or OEM-integration first? This changes harness, input integration and certification work.
2. **Descriptor signing:** who holds the keys, and how third-party module makers get certified.
3. **Freedom to operate:** patents on speakers that store ID and parameters (e.g. US 6,859,538, US 9,961,465, US 9,743,180) need review before shipping self-identifying modules.
4. **Alert integration:** how OEM chimes, AVAS and ADAS alerts reach the hub in each target vehicle.
5. **Default target curve:** set by in-car listening tests, not taken straight from the literature.

---

## 12. Build plan

| Phase | Goal | Hardware | What gets built |
|---|---|---|---|
| **0. Simulation** | Prove the control plane | PC only | Descriptor schema + validator; Topology Engine (groups, crossover planner, bass management, fold-down, hash); virtual modules; simulated cabin impulse responses; calibration solver tested on the simulated responses; unit tests |
| **1. Bench** | Prove the audio plane | PC + multichannel USB interface + amps + real drivers | Real-time engine running the compiled graph; hot-plug via simulated descriptors; first real measurements |
| **2. Bus** | Prove discovery | A2B evaluation kit + 2–3 smart module prototypes | Real discovery, slot-ID reading, module-side protection |
| **3. In-car** | Prove the cabin layer | One test car | Full calibration flow, presets, safe default vs. tuned listening comparisons |

**Proposed repo layout:**

```
docs/
  architecture/system-architecture.md   ← this document
  research/                             ← research report + notes
spec/
  module-descriptor.schema.json         ← module descriptor contract
  vehicle-profile.schema.json           ← vehicle profile contract
core/                                   ← control plane (Python): registry, topology, tune, graph builder, sim, tests
examples/                               ← virtual modules, vehicle profiles, virtual installations
engine/                                 ← audio plane (C++): real-time graph executor (Phase 1)
```

**Phase 0 progress:** done.
- Control plane: descriptor and vehicle schemas, registry, topology engine, phase matching, safe default tune, DSP graph builder, frequency-domain graph simulation.
- Cabin layer: a cabin acoustic model with interior materials and simulated multi-mic sweep measurements.
- Calibration solver: installation checks, cabin EQ, levels, delays, sub alignment and crossover fine alignment, with verification.
- CLI (`solve`, `calibrate`) and tests.

Next: Phase 1 bench, a real-time engine running the compiled graph.
