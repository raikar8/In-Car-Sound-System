# Speaker types and their frequency ranges in a car

Each speaker type covers the part of the 20 Hz – 20 kHz audible range that its size handles best. The DSP uses crossovers (filters) to send each driver only its own band.

## Speakers and ranges

| Speaker | Typical size | Frequency range* | What you hear | Typical location |
|---|---|---|---|---|
| **Subwoofer** | 8"–12" | 20–80 Hz | Deep bass you feel: kick drum body, bass synths, rumble | Trunk, under a seat, spare-wheel well |
| **Woofer / mid-bass** | 6.5"–8" | 60–80 Hz → 300–500 Hz | Punch, bass guitar, lower male vocals | Lower front doors |
| **Midrange** | 3"–4" | 300–500 Hz → 3–5 kHz | Vocals and most instruments; where the ear is most sensitive | Upper door, dash corners, A-pillars |
| **Tweeter** | 0.75"–1" | 3–5 kHz → 20 kHz | Detail, cymbals, "air" | A-pillars, sail panels, dash corners |
| **Center (dashboard)** | 3"–4" full-range, or mid + tweeter | ~150–200 Hz → 15–20 kHz | Anchors vocals and the main image to the middle for both front seats | Middle of the dashboard |
| **Height / overhead** | 2"–4" full-range or coaxial | ~200–300 Hz → 20 kHz | Sound from above: ambience, reverb, Dolby Atmos objects | Headliner, roof pillars, top of A-pillars |
| **Headrest** | 1.5"–2.5" | ~200–250 Hz → 15–20 kHz | Near-field personal audio: navigation/phone prompts, private zones, surround detail | Inside each seat's headrest |
| **Rear fill / surround** | 4"–6.5" coaxial | ~100–150 Hz → 20 kHz | Spaciousness, played quietly so the image stays in front | Rear doors, rear deck |

\* Typical starting points. Real crossover points depend on each driver's specs and on which other speakers are present.

```
Hz:   20    50   100   200   500   1k    2k    5k    10k   20k
Sub   |█████████|
Woofer      |████████████████|
Mid                     |██████████████████|
Tweeter                                  |██████████████|
Center                |███████████████████████████████████|
Height                    |███████████████████████████████|
Headrest                 |██████████████████████████████|
```

## Why the bands are split this way in a car

1. **Bass below ~80–100 Hz has no direction.** The subwoofer can sit in the trunk and still sound like it's in front.
2. **Cabin gain.** A small sealed cabin boosts low bass by roughly 12 dB/octave in theory below ~60–80 Hz, so the DSP often cuts the deepest bass rather than boosting it.
3. **Cabin modes (~80–300 Hz).** Cabin dimensions of ~1.2–2 m create resonances that cause boomy peaks and dips; this band needs the most EQ.
4. **Highs are directional.** Tweeters and mids go high (A-pillars, dash) and aim at listeners, which raises the stage to windshield height.
5. **Off-center seats.** The DSP delays nearer speakers so sound arrives at once (time alignment); the center speaker anchors the image for both seats.
6. **Height cues are mostly treble.** Elevation is judged mainly from content above ~4–5 kHz, so overhead speakers need good treble but not bass.
7. **Small drivers can't move much air.** Headrest and height speakers need a high-pass filter (~150–250 Hz) to avoid distortion.

## Implication for the modular design

Each module describes itself to the central DSP, e.g.:

```json
{ "role": "tweeter", "position": "A-pillar-left", "fMin": 2500, "fMax": 20000,
  "sensitivity_dB": 90, "power_W": 50, "impedance_ohm": 4 }
```

The DSP then derives crossover points from whatever is connected:
- No midrange → woofer extends to ~2–3 kHz and hands off directly to the tweeter.
- No subwoofer → woofer high-pass drops to ~40–50 Hz; subwoofer channel muted.
- Height or headrest modules added → upmixer begins feeding them ambience and overhead content.

Adjacent bands are joined with crossover filters (typically Linkwitz-Riley, 24 dB/octave), and each driver gets its own delay and gain.
