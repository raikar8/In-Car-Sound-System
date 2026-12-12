# Tuning a car audio system: a learner's handbook

This guide explains how a car sound system is tuned, why each step exists, what an engineer looks
at, where speakers should go, and how to judge whether a tune is good. Every idea comes with an
exercise in ICS Studio, so you can hear and see it yourself.

Start the app with `ics-core app ../examples/installs/sedan-full.yaml --open` (from `core/`), put on
headphones, and keep both windows side by side: **Control** (what you change) and **Monitor** (what
it does).

Citations in square brackets point to [docs/references.md](../references.md). Numbers marked
*rule of thumb* are the working thresholds this project uses, not formal standards.

---

## 1. Why a car needs tuning at all

A good home loudspeaker in a good room can sound right with little processing. A car breaks almost
every assumption that makes that work:

| Problem | What it does to the sound | What tuning does about it |
|---|---|---|
| **Nobody sits in the middle.** The driver is ~0.35 m left of centre. | The left speakers are closer and louder and arrive first, so the stereo image collapses into the left door. | Delays and level trims per speaker, per seat focus (presets). |
| **Speakers go where they fit**, not where they should: low in doors, under seats, in corners. | Sound comes from your knees; each driver has a different path, reflections and off-axis loss. | Crossovers that give each driver the band it is good at in that spot; EQ for placement. |
| **A tiny room with hard glass.** About 3 m³, windscreen and side glass right next to the speakers. | Strong early reflections colour the sound; comb filtering. | EQ (only for what is the same at every head), smart placement and aiming. |
| **Cabin gain and modes.** The cabin is smaller than bass wavelengths. | Below ~60 Hz the bass rises by itself (pressure zone, "cabin gain"); between ~50 and ~200 Hz standing waves make some seats boom and others thin [Morse1968], [Kuttruff2016]. | Bass EQ against the average of many seats, subwoofer placement, more than one sub [Welti2006]. |
| **Road and wind noise**, 60–75 dB(A) at speed. | Masks bass and quiet detail. | A target curve with a bass lift [Dennis2015], loudness compensation with volume. |
| **Many drivers playing the same band** around each crossover. | They add or cancel depending on the time difference at your head. | Phase alignment: delay, polarity, crossover type. |

The goal is not "flat". It is a **predictable, pleasant tonal balance and a believable stage in
front of you, at every seat that matters, at every volume**.

> **Exercise 1: hear the problem.** In Control, choose tune **A** (safe default, no calibration)
> and listen from **driver**. Use source *Pink · FL + FR correlated*, which is a phantom centre:
> the same signal in both front channels, so it should sound like one source in the middle of the
> dash. Now press **B**. With A the sound pulls left. With B it should sit more in the middle. The
> Monitor's arrival list shows why: with B the nearer left speakers are delayed.

---

## 2. What sound engineers look at

These are the plots used by measurement tools such as Smaart, REW, SoundCheck and Klippel, and
by OEM tuning tools. Each one is in the Monitor.

### 2.1 Frequency response at the seat (the main curve)
Level against frequency at the listening position, from a **microphone array around the head**
(six mics is common, [AES-TCAA]), **averaged in power**. Averaging matters: a single mic sees deep
dips that move a few centimetres away; EQ'ing those makes things worse everywhere else
[Elliott1989], [Toole2018]. It is plotted with **fractional-octave smoothing**: narrow
(1/12 octave) in the bass, where the problems are real and narrow, and wider (1/3 octave) higher
up, where hearing integrates [Hatziantoniou2000].

*In ICS Studio:* Monitor → **What this seat hears** (live analyzer, 1/3 octave) and **Frequency
response · every seat** (1/12 octave, A/B/C overlaid on the target).

### 2.2 The target curve
The line the response should follow. In cars, listeners prefer a **bass lift** (in one in-car study,
about +13 dB of bass on average, with large differences between people) and a gently **falling treble**
[Dennis2015]; preferred bass and treble vary with taste and training [Olive2013]. The
target is a taste choice; brands differ, and it is the first thing a "golden ears" listener
adjusts. *In ICS Studio:* Tuning bench → **Target curve**.

### 2.3 Summation at crossovers
Where two drivers overlap (sub with mid-bass at ~80 Hz, mid with tweeter at ~3 kHz), the total
should be the smooth sum. If their arrivals differ by half a period, they cancel. Engineers check
this with the **phase** trace or by measuring each driver alone and together. *In ICS Studio:*
Monitor → **Do the speakers add up or cancel?** It shows total minus the power sum, so 0 dB means
independent, positive means adding in phase, and negative means cancelling.

### 2.4 Impulse response and arrival times
When each speaker's sound arrives at your head. The first arrivals within about 1 ms decide where
you hear the sound (the **precedence effect**) [Litovsky1999]. Engineers use the impulse response,
or the energy-time curve, to set delays. *In ICS Studio:* Monitor → **Arrival order**; ◆ marks the
arrivals that place the image.

### 2.5 Who plays what
Each driver's contribution by band: whether crossovers are where you think, and whether a rear or
headrest speaker is pulling the image backwards. *In ICS Studio:* Monitor → **Who is playing**.

### 2.6 Spatial maps
Level over the whole cabin for one band. Below ~200 Hz it shows the **modes** (standing waves);
above, each speaker's footprint. Engineers see this in FEM/BEM simulations during the vehicle
design phase, or with an array of measurements across the cabin. *In ICS Studio:* Monitor →
**Spatial map**.

### 2.7 Gain staging and driver protection

Every boost in a tune costs headroom. A +6 dB EQ peak, the bass target and the bass of several
channels summed into one subwoofer all add gain. If the input is at full scale, something must
give. ICS Studio does what a product DSP does:

- **Gain staging.** It finds the loudest path from any input to any speaker over frequency
  (including FL + FR in phase into the sub). It then scales the input once, so that path just
  reaches full scale. A cut-only tune gets unused headroom back; a boosted one is turned down.
  Balance between speakers is unchanged. *Rule of thumb:* if the input is turned down more than
  about 6 dB, the tune's boosts are too big.
- **Peak limiter.** It looks 6 ms ahead and turns a speaker down smoothly before a peak would clip
  the amplifier, which is far less audible than clipping. Below the ceiling it is a plain delay.
- **Excursion limiter.** A cone can only travel ±Xmax before its motor and suspension go
  non-linear [Klippel]. Each woofer's travel is predicted from its box model (a 2nd-order
  low-pass at the box resonance [Small1973]), and the limiter keeps it under 90% of Xmax. This
  is the limit a car system hits first when someone turns up the bass.
- **Thermal budget.** The voice coil heats in seconds and the magnet in minutes. Power above
  the rating, sustained, burns the coil even if every peak is clean. The heat in each is tracked
  with its own time constant. The gain is the largest that keeps both within budget: a cold
  driver may take a burst, a hot one is turned down slowly, so there is no pumping.

On the Monitor, the **Gain staging & protection** card shows all of this per speaker. The
**Limit** and **Thermal** lights in the top bar show when either is working. A good tune at
normal volume leaves them idle.

### 2.8 Listening conditions: hearing the car fairly on headphones

Everything in ICS Studio reaches you through headphones, so four things that are not part of any
tune still change what you hear. The **Listening conditions** card in the Control window sets them.

- **Whose head.** A sound's direction is coded by what your head and outer ears do to it: the
  time and level differences between the ears, and the notches the pinna cuts above ~5 kHz. The
  default is a model (a sphere with pinna echoes). **Measured KEMAR** swaps in a measured set:
  8 802 directions recorded in the ears of a KEMAR manikin (SADIE II [Armstrong2018], read from
  its SOFA file [AES69]). It gives clearer front/back and height cues. Both are
  diffuse-field equalized, so neither adds an overall tone [Moller1992]. A measured head is
  still not *your* head; front/back confusions with non-individual heads are normal
  [Algazi2001].
- **Your headphones.** Headphones are far from flat. The Beyerdynamic DT 770 Pro has about
  10 dB more bass than the diffuse field and a treble peak near 6.4 kHz. Without correction, every tune
  sounds bass-heavy and a little sharp. *Diffuse field* (recommended) fits an EQ that makes your
  headphones diffuse-field flat, which is what the binaural renderer expects [Moller1995]. *Harman*
  is AutoEQ's published profile [AutoEQ]; its target adds its own bass lift [Olive2013], which
  would stack on top of the car's target curve, so use it for comparison only.
- **Loudness.** Turn music down 20 dB and the bass seems to drop by more: the ear's equal-loudness
  contours bunch together at low frequencies [Fletcher1933], [ISO226]. With **Loudness** on, the
  volume knob also applies the difference between the contour at the level the tune was voiced at
  (*Voiced at*, 80 phon by default) and the contour at the current level. At −30 dB that is about
  +12 dB at 50 Hz. The boost can never exceed the cut, so it costs no headroom.
- **Driving.** At 100 km/h a typical car has about 67 dB(A) of noise inside [SandbergEjsmont2002]:
  - road rumble below 200 Hz, carried through the suspension;
  - tyre noise around 1 kHz;
  - wind noise, which rises fastest with speed (about 18 dB per doubling [Curle1955]) and
    dominates on the motorway.

  **Hear noise** adds it at your ears as a diffuse field, with the left/right correlation a real
  diffuse field has [Cook1955], so it surrounds you instead of sitting inside your head. Turn it
  on with a tune playing: the bottom octave and the quiet details disappear first. That is the
  real reason car target curves lift the bass (2.2). **Speed volume** raises the volume with the
  noise (Low, Med, High: 0.3, 0.5, 0.7 dB per dB(A), capped at +12 dB), as production cars do.
  The transport shows the extra next to the volume. The levels are representative, not a
  measurement of one car.

**Setting up the measured head and headphone data.** They are downloaded once into `out/` and
are not part of the repository (licences: SADIE II is Apache-2.0; the AutoEQ data stays with its
authors):

```powershell
mkdir ..\out\hrtf, ..\out\headphones\dt770pro -Force
curl.exe -L -o ..\out\hrtf\sadie2_kemar_48k.sofa https://sofacoustics.org/data/database/sadie/D1_48K_24bit_256tap_FIR_SOFA.sofa
$raw = "https://raw.githubusercontent.com/jaakkopasanen/AutoEq/master"
$hp = "results/oratory1990/over-ear/Beyerdynamic%20DT%20770%20Pro"
curl.exe -L -o ..\out\headphones\dt770pro\ParametricEQ.txt "$raw/$hp/Beyerdynamic%20DT%20770%20Pro%20ParametricEQ.txt"
curl.exe -L -o ..\out\headphones\dt770pro\results.csv "$raw/$hp/Beyerdynamic%20DT%20770%20Pro.csv"
curl.exe -L -o ..\out\headphones\dt770pro\README.md "$raw/$hp/README.md"
curl.exe -L -o ..\out\headphones\dt770pro\df_target_gras_kemar.csv "$raw/targets/Diffuse%20field%20GRAS%20KEMAR.csv"
```

Any other headphone works the same way: make a folder under `out/headphones/` with its AutoEQ
files. Run these from `core/`.

### 2.9 Programme and alerts: what plays, and what always gets through

**Upmixing.** Most music is stereo, but the car has a centre, doors, roof and headrests. In a car
nobody sits in the middle, so a voice mixed "between" the speakers collapses towards the nearer
door. A good upmixer splits each frequency band into **direct sound** (the same in L and R, at some
level ratio) and **ambience** (uncorrelated), then moves the direct sound between the speakers to the
centre speaker and the ambience behind and above [AvendanoJot2004], [Faller2006].

*Exercise:* pick **Stereo scene** in the Programme card. Switch Upmix between Matrix and Spatial while
changing seats with keys 1–4. With Spatial the voice stays in the middle from every seat; with Matrix
it pulls towards your side. Then set Centre to 0%: the centre speaker goes quiet and the voice
becomes a phantom image again.

**Surround and immersive programmes.** 5.1, 7.1 and Dolby Atmos need no upmix: each channel has a
place in the car's channel bed, and objects are rendered to the speakers present. See
[immersive-audio.md](immersive-audio.md) for how that works in a car, and the **Immersive 7.1.4** demo.

**Alerts.** The seatbelt chime and a collision warning are not music: they must play with the music
muted, with any module removed, and before anything else [ISO15006]. They join the signal after
volume, mute and solo, and before the speaker protection.

*Exercise:* mute the music and press **Seatbelt chime**: it still plays, on the driver's headrest.
Press **Navigation prompt**, then quickly **Collision warning ◀**: the warning cuts in on the left
front speaker, the music drops 30 dB, and the prompt waits and is repeated from the start.
In the slot plan, remove the driver's headrest speakers and look at "Where they play".

### 2.10 Calibration depth and the DSP chip
The **DSP hardware and tune robustness** card covers four things a production tune must survive.

**Several subwoofers.** One subwoofer excites the cabin's standing waves in one pattern, so some
seats sit in a dip [Welti2006]. With two or more, the calibration gives each sub its own delay
(±6 ms), gain (0 to −6 dB) and polarity. It picks the combination with the smallest seat-to-seat
spread from 25–100 Hz, without giving up output. Then it fits one shared EQ for the sum. In
`examples/installs/sedan-multisub.yaml` (trunk plus two under-seat subs) the spread with every
seat in use falls from 4.0 to 1.7 dB. A one-sub install is tuned exactly as before.

**Linear-phase crossovers.** A Linkwitz-Riley crossover sums flat in level, but the phase turns
360° around the crossover, so the tweeter's and the midrange's share of a sound arrive at slightly
different times. Linear-phase FIR filters with the same magnitudes sum to a pure delay
[Lipshitz1983]. The cost is latency (2.6 ms here, on every speaker, so alignment is kept) and
pre-ringing. They are used only at 1 kHz and above, where the filter can be short.

**The arithmetic of a real chip.** The tune normally runs in 64-bit floating point. A car's DSP
runs in 32-bit float or in 24/28-bit fixed point (SigmaDSP 8.24 or 5.23 [ADI-ADAU1452]), in blocks
of 32–64 samples. Pick one under **Arithmetic** to hear the tune exactly as that chip computes it
(the C++ core in `core/native/`). Low filters are the hard case: a 22 Hz high-pass has its poles
right next to z = 1, so the rounding inside it is amplified many times [Jackson1970]. In plain 8.24
fixed point the subwoofer's error is only 14 dB below a quiet signal, and it keeps rumbling at
−55 dBFS when the music stops. **Error feedback** feeds each rounding error back so that it is
shaped away from the poles [Dattorro1988]. The error drops to −114 dBFS, as good as 32-bit float.

*Exercise:* choose `fixed 8.24 ... 64-bit accumulator`, play **Pink noise · LFE** and press
**Listen to the error**. You hear only what the chip gets wrong, 60 dB louder. Switch to the
`error feedback` version of the same format and listen again. Then press **Measure precision and
timing** for the numbers.

**Does the tune hold up?** Calibration uses microphones at nominal head positions with one person
in the car. **Check moved seats and passengers** re-computes every seat with listeners 10 cm
forward or back, 6 cm taller, leaning 8 cm, and with two or four occupants. It compares the tune
with the safe default there. A good tune stays better everywhere; this one changes by 0.7 dB at
most. A tune that chased narrow dips at the microphones would fail this test [Elliott1989].

### 2.11 Stereo imaging: where is the singer?
A stereo recording puts the singer in the middle by sending the same signal to both speakers. In a
car nobody sits in the middle: the driver is about 0.3 m nearer the left door speaker than the
right one. The left sound arrives about 1 ms earlier and is louder, and the ear trusts the first
arrival (the *precedence effect* [Litovsky1999]), so the singer moves towards the left door. This is
the best-known problem in car audio, and the reason sound-quality competitions score "centre image".

**How ICS Studio predicts it.** The ear works out direction from two cues: the time difference
between the ears (below about 1.4 kHz) and the level difference (above about 1.6 kHz)
[WightmanKistler1992]. For each seat, the app computes both cues from the first 1.5 ms of sound at
the listener's ears and converts them to an angle using the same head's free-field data. When the
two speakers arrive at different times, the result follows the published time–intensity trading
curve: 1.5 ms or 18 dB moves the image fully to one speaker [WittekTheile2002]. Before trusting it on
a car, the scorecard checks it against that published curve (`image-model`).

On the example sedan in stereo, the singer sits about 25° to the driver's left, and 25° to the
passenger's right. Three fixes are used in practice:
- **Per-seat delay and level (single-seat presets).** Delay the near speakers and lift the far side
  until the image is straight ahead. **Centre the image** finds the smallest, stable correction: in
  the driver preset +0.125 ms on the left and +1 dB on the right moves the image from 6° left to 2°
  left. It refuses corrections that would jump the image if you moved your head slightly.
- **A centre speaker plus upmix (every seat at once).** Delay can only favour one seat. The centre
  speaker plays the singer from the dash for everyone (Logic7, QuantumLogic and Centerpoint do
  this). With the spatial upmix, the driver's image moves from 25° left to 17° right, onto the
  centre speaker.
- **Choosing where speakers go** (section 3): the larger the angle between the left and right
  speakers as seen from a seat, the less a small arrival difference matters.

*Exercise:* open **Stereo imaging per seat**, press **Predict the image** and read the dials. Then
start **Where is the voice?**: a centred voice plays in random order with different tunes and
upmix modes, and you click where you hear it. The result compares your ears with the prediction.

### 2.12 Bass from small speakers
A 100 mm door speaker plays nothing useful below about 95 Hz, and pushing bass into it only
brings its cone to the excursion limit sooner. Two standard techniques help; both are in the
**Bass from small speakers** part of the DSP card.

**Dynamic bass EQ.** In section 2.7 the excursion limiter turns the whole speaker down when a bass
note would push the cone too far, so the voice dips in time with the kick drum ("pumping"). A
dynamic bass EQ instead cuts only the bass, with a low shelf at 1.5 times the box resonance, by as
much as the cone needs, and recovers over about 0.3 s. Amplifiers with excursion control work this
way [Klippel], [LarsenAarts2004]. On the entry install (`examples/installs/sedan-entry.yaml`: four
100 mm coaxials, no subwoofer), a loud 100 Hz note with a steady 1 kHz voice gives:

| | Cone travel | The voice level swings by |
|---|---|---|
| Limiter alone | 2.37 of 2.5 mm | 5.7 dB |
| Dynamic bass EQ + limiter | 2.40 of 2.5 mm | 0.8 dB |

With the dynamic bass EQ off, the limiter keeps a wider margin (75% of xmax instead of 90%),
because its own fast gain changes make the cone ring past the target near resonance. The Monitor's
protection table shows the current **Bass cut** per speaker.

**Virtual bass.** The ear hears the pitch of a harmonic series even when its lowest note is
missing: 100, 150 and 200 Hz together sound like a 50 Hz note (the *missing fundamental*). Virtual
bass takes the band the speakers cannot play, makes its 2nd, 3rd and 4th harmonics, and adds them
above the speakers' limit [LarsenAarts2002]. It only acts on channels where no speaker reaches
60 Hz, so a car with a subwoofer is untouched (the scorecard checks this is bit-exact). It
suggests bass rather than producing it: you hear the pitch, but you won't feel it.

*Exercise:* run the app on `sedan-entry.yaml`, play **Music**, and switch **Virtual bass** on and
off. Then try **Harmonics** at +3 dB: it sounds fuller, then buzzy. Production systems stay
well below the level where the harmonics are heard as distortion.

### 2.13 Measuring real speakers
Everything above was measured in a simulated cabin. The same sweep method works on a real sound
card, but a real recording can be wrong in ways a simulation never is, so measurement engineers
check each recording before trusting it [Muller2001], [ISO18233]. `ics-core measure` does these
checks:
- **Timing reference.** A sound card adds a latency that changes every time it starts, so one
  recording can't give an arrival time. After each sweep, a short chirp plays from a reference
  speaker in the same recording; arrival is measured against it, so the latency cancels (REW's
  "acoustic timing reference" [REW]). With an interface that has a spare input, a loopback cable
  gives absolute times instead (`--timing loopback`).
- **Noise and SNR.** A silent recording goes through the same processing, so the noise floor is
  drawn on the same scale as the response.
- **Distortion.** With an exponential sweep each harmonic's response arrives at a known time
  *before* the linear one, so it can be cut out and shown separately [Farina2000]. Harmonics that
  don't rise 6 dB above the noise are left out.
- **Level, linearity and repeatability.** No clipping; a take 10 dB quieter must give the same
  response; three takes must agree.
- **Microphone calibration file.** A measurement microphone comes with a file of its own
  deviation (frequency, dB); `--mic-cal` subtracts it.

The chain is first checked against a simulated sound card with known answers (`field-measure`):
response within 0.17 dB, arrival differences within one sample while the latency changes on every
take, harmonics within 0.1 dB of theory, and gain control and clipping are caught.

On a real laptop, using its own speakers and microphone, the timing repeated within 3 µs and the
right speaker arrived 0.13 ms after the left. Two checks failed, and both were telling the truth:
the takes disagreed by up to 2.7 dB and a quieter take came out 1.3 dB different. Laptop
microphones run voice processing (noise suppression, gain control) that changes the sound while
it records. A real measurement needs that turned off, or a USB measurement microphone, which also
comes with a calibration file.

```powershell
uv run ics-core measure --list-devices                 # plays nothing
uv run ics-core measure --names left,right             # plays sweeps on the default output
uv run ics-core measure --simulate                     # no sound card
```

### 2.14 Personal sound zones
A zone plays the music to one seat and as little of it as possible to the others. No speaker can
do that alone below a few kilohertz: a woofer radiates in every direction. But several speakers
together can: each gets its own filter, so that their sound adds up at the "bright" seat and
cancels at the "dark" seats. The filters come from **regularized pressure matching** [Cheer2013],
[Elliott2012]: at each frequency, choose the speaker gains and phases q that minimise

    |G_b q − p_t|²  +  κ |G_d q|²  +  β |q|²

- G_b, G_d: transfer functions from every speaker to microphones around the bright and dark heads.
- p_t: the target at the bright seat, the calibrated tune as it sounds there (so the zone keeps the
  tune's level and balance), delayed 8 ms so the filters can be causal.
- κ = 100: dark-seat energy counts 100 times as much as a bright-seat error.
- β: array effort. Without it the solution drives speakers hard against each other and falls apart
  when a head moves a few centimetres. β is the smallest value that keeps the drive within 6 dB.

Physics sets the useful band. Below about 80 Hz the cabin is smaller than half a wavelength: it
moves as one pressure chamber, every seat hears the same bass, and the subwoofer is switched off in
zone mode. Above about 1.6 kHz the sound field changes within centimetres, so filters fit at the
microphones stop working a little way off; there the filters fade to the seat's own nearby speakers
(headrests), whose closeness gives a natural contrast [Druyvesteyn1997].

Driver bright, sedan-full, 100–1250 Hz (**Personal sound zones** card, **Measure the contrast**):

| | At the design microphones | Heads moved (forward, back, lean, taller) |
|---|---|---|
| No zone (the tune) | 2.9 dB | – |
| Seat's own speakers only | 7.5 dB | 6.9 dB |
| Zone filters | 21.4 dB | 15.8 dB (worst 13.7) |

The heads-moved figure is the honest one: an unregularized design scores higher at the microphones
and much lower there. The card also offers **Two programmes** (music for the driver, a voice for the
passenger) and **Seat volumes** (one programme, a level per front seat).

*Exercise:* turn on **One seat** for the driver, then switch the listening seat (keys 1–4). The
passenger seat is much quieter in the mid range, but the bass is nearly the same: that is the
pressure chamber.

### 2.15 Road-noise cancellation
Below about 300 Hz, road noise comes through the structure: the tyre shakes the suspension, the
body panels radiate. Production cars cancel part of it: accelerometers on the suspension feel the
vibration a few milliseconds before its sound reaches the heads, adaptive filters turn it into
anti-noise from the woofers and subwoofer, and microphones in the headliner tell the filters how
well it works (filtered-x LMS) [Elliott2001], [Sutton1994]. `anc.py` simulates that for the car:
a triaxial accelerometer per wheel (12 channels), 7 low-reaching speakers, 4 headliner microphones,
a 2 kHz controller with 64 ms filters.

What limits it, from the top down, at the driver's microphone (40–200 Hz):

| | Reduction | What sets it |
|---|---|---|
| Coherence bound / non-causal ideal | 13.3 dB | how much of the noise the accelerometers see at all [Bendat2010] |
| Best causal filter of this length | 6.3 dB | the time budget: 9.0 ms of warning against 7.2 ms for the anti-noise to arrive |
| The adaptive filters after 30 s | 3.5 dB (ears: 3.4 / 3.5) | convergence and gradient noise |

The ears are 40 cm below the microphones. Below 200 Hz that hardly matters; above about 250 Hz the
ears can get *louder*, because the quiet zone around a microphone shrinks with the wavelength. The
filters must also know the secondary path (speaker to microphone) to within 90° of phase
[Morgan1980]: the check shows convergence with a 60° error and growth with 120°.

In the app, **Road-noise cancellation** applies the converged reduction at the listening seat's
ears to the structure-borne part of the driving noise only. Wind and airborne tyre noise stay. At
100 km/h the unweighted level drops by about 1.4 dB but the A-weighted level by only 0.1 dB:
A-weighting discounts exactly the rumble that cancellation removes.

### 2.16 Also used (not yet in ICS Studio)
- **Waterfall / decay plots:** how long each frequency rings (modal decay).
- **Directivity / polar maps** of each driver: how it beams at high frequencies, which decides
  aiming.
- **Spatial impulse-response analysis** (for example SDM [Tervo2013]): the direction each
  reflection comes from.

---

## 3. Where and what kind of loudspeakers to place

Physics behind all of it: **low frequencies are not directional and are dominated by the cabin**;
**high frequencies are directional and dominated by the speaker's position and aim**. So bass
drivers go where there is space and volume, and treble drivers go where they create the image.

| Driver | Band (typical) | Best places | Why |
|---|---|---|---|
| **Tweeter** | ~2.5–20 kHz | A-pillars or dash corners, high, often aimed across to the opposite seat | Raises the **stage height** to the dashboard, gives clear line-of-sight to the ears (high frequencies are blocked by seats and bodies), and cross-firing evens out the left/right level difference. Keep it away from the corner of the windscreen to limit strong glass reflections. |
| **Midrange** | ~250 Hz–3 kHz | Dash top, upper door or A-pillar, **close to the tweeter** | Voices live here. If the mid and tweeter sit far apart compared with the wavelength at their crossover (~11 cm at 3 kHz), they won't fuse into one source. |
| **Mid-bass / woofer** | ~60–400 Hz | Lower front doors (large cavity), kick panels | Needs cone area and volume. It is low enough that position matters less, but door resonances and rattles matter a lot. |
| **Centre** | ~250 Hz–20 kHz | Middle of the dash | A real centre anchors voices for **every** seat. A phantom centre only works at the exact middle. |
| **Subwoofer** | ~20–80 Hz | Trunk, under seats, front footwell; **two or more** where possible | Position decides which cabin modes it excites. Corners excite all modes (more output, more unevenness); several subs at different positions cancel each other's modal peaks and **reduce seat-to-seat variation** [Welti2006]. |
| **Surround / rear** | ~100 Hz–20 kHz | Rear doors, rear deck, C-pillars, roughly beside and behind the listeners (±90–150°) [ITU-R-BS775] | Spaciousness and envelopment. They must not dominate the front image for front passengers. |
| **Height** | ~150 Hz–20 kHz | Headliner, top of the A- or B-pillars [ITU-R-BS2051], [DolbyAtmosAuto] | Immersive formats; also used to raise the stage. |
| **Headrest** | ~150 Hz–20 kHz | In each headrest, close to the ears | Very high direct-to-reverberant ratio. Used for personal sound zones, phone calls, nav prompts and per-seat immersion. |

> **Exercise 2: placement changes everything.** In Control → Modules, plug a *height-100* module
> into **AUX_1** ("Place on plan…" at 1.1 m, near the windscreen). The system locates it
> acoustically and assigns a channel group. Then try the same module low in the rear. Watch the
> Monitor's spatial map at 4 kHz and the response at each seat.

---

## 4. The tuning workflow, step by step

The order matters: each step assumes the previous ones are done. This is the order the Tuning
bench lists.

1. **Check.** Solo each speaker: it plays, it has the right polarity, nothing buzzes or rattles,
   and levels are roughly sane. (ICS Studio does the wiring checks automatically during
   calibration and reports swapped or reversed modules.)
2. **Crossovers.** Give each driver the band it is good at: above its safe lower limit with margin
   (distortion and excursion rise steeply below it [Klippel]), and below where it starts to beam or
   break up. Linkwitz–Riley slopes sum flat when the drivers are aligned [Linkwitz1976].
3. **Time alignment.** Delay the nearer speakers so all arrive together at the reference head
   (343 m/s, so 1 ms ≈ 34 cm). This is exact for one head only, which is why there are per-seat
   presets.
4. **Phase at the crossovers.** Fine-tune a delay (steps of 0.02–0.1 ms) or flip polarity until
   the summation chart shows no dip at the crossover. The **subwoofer to mid-bass** junction
   decides whether bass feels like it comes from the front or from the trunk.
5. **Levels.** Balance each speaker so a correlated (centre) signal sits in the middle, and the
   bass-to-mid balance matches the target.
6. **EQ.**
   - **Cut peaks; don't fill dips.** A narrow dip that moves when you change seat is a
     cancellation (non-minimum-phase). Boosting it wastes power and makes other seats worse
     [REW-MinPhase], [Toole2018].
   - **High Q only below ~300 Hz** (cabin modes). Above that, use broad, gentle moves, because a
     narrow correction at one head is wrong 10 cm away.
   - **Check every seat**, not just the one you are tuning.
7. **Target and taste.** Choose the tonal balance, then compare A/B/C **level-matched**: a louder
   tune always sounds "better" for the first few seconds.
8. **Listen, iterate, sign off.** OEM programmes spend hundreds of hours here with reference
   tracks and trained listeners (see [the research report](../research/car-audio-tuning-and-speaker-eq.md)).

> **Exercise 3: break and fix a crossover.** Select **FL_PILLAR** (tweeter) in the Tuning bench
> and tick *Invert polarity*. In the Monitor's summation chart, a dip appears at ~3.8 kHz where the
> tweeter meets the midrange. You can hear it with pink noise: the treble goes hollow. Untick it
> and the dip goes. Then try *Delay trim* 0.13 ms (half a period at 3.8 kHz) instead: same dip,
> because a time offset is a phase offset at one frequency.

> **Exercise 4: EQ a peak the right way.** Pick a speaker, find a peak in the seat response, and
> double-click on the EQ editor to add a band. Drag it onto the peak and cut by about the peak's
> height. Scroll on the band to narrow it (higher Q). Then look at **Frequency response · every
> seat**: did the cut help at the other seats, or only at yours?

> **Exercise 5: the bass compromise.** Monitor → Spatial map, band 50 Hz, preset *driver*. The rear
> seats sit ~12 dB lower than the front: the trunk subwoofer is delayed to align with the front
> woofers at the driver's head, so at the rear seats they arrive out of step and cancel. Switch the
> preset to *all* and look again. Then choose *SUB_TRUNK only*: the sub alone is much more even.
> That is why preset choice and sub placement beat EQ for bass.

> **Exercise 6: the safety net.** Try lowering the tweeter's crossover to 600 Hz in the Tuning
> bench. The system refuses, keeps the previous sound, and tells you why: below half its rated
> frequency the tweeter must get at least 12 dB less than in its passband. Settings between
> "safe" and "refused" are allowed, with a warning in Notes that names the cost.

---

## 5. What is "optimal", and what is a good tuning?

There is **no single optimum**. A tune is a compromise between goals that pull against each
other:

- **one seat versus all seats:** a tune can be perfect at the driver's head or good everywhere;
- **flat versus pleasant:** the target is a preference, not physics;
- **loud versus clean:** EQ boosts and bass eat headroom;
- **image versus envelopment:** more rear and height energy is more immersive but blurs the front
  stage.

Engineers therefore define what they want, measure it, and listen. In practice "optimal" means the
best weighted score across seats, with hard limits that may never be broken (protection, no
clipping). ICS Studio's auto-tuner works this way: front seats weigh 1.0, rear seats 0.5, boosts
are capped at +3 dB, and every graph passes the protection check.

### 5.1 Objective criteria (rules of thumb used in this project)

| Criterion | How it is measured | Good | Where in ICS Studio |
|---|---|---|---|
| Match to target | RMS deviation of the 6-mic average from the target, 40 Hz–12.5 kHz, level-aligned | ≤ 1.5 dB good, ≤ 3 dB fair | Monitor tiles, Calibration table |
| Seat-to-seat consistency | Spread of the seat curves above 200 Hz | ≤ 3 dB | Frequency response · every seat; heatmap |
| Bass consistency | Spread 40–120 Hz across seats | ≤ 6 dB (modes make this hard) | Spatial map, heatmap |
| Crossover summation | Total minus power sum at each crossover | No dip below −3 dB | Summation chart |
| Imaging | First arrivals within ~1 ms come from the front pair | Front speakers mark the image | Arrival order |
| Headroom | Worst-case path gain through the tune, and peaks per output at the highest volume used | Input turned down ≤ 6 dB; limiter idle in normal listening | Monitor · Gain staging & protection; Limit LED |
| Excursion | Predicted cone travel against Xmax on loud bass | Under 70% at the loudest normal volume | Monitor · Excursion bars |
| Thermal load | Power into coil (seconds) and magnet (minutes) against the rating | Under 70% on sustained programme | Monitor · Thermal bars; Thermal LED |
| Driver safety | High-pass margin below the module's rated minimum | ≥ 12 dB down at half the rating | Enforced; warnings in Notes |

### 5.2 Listening criteria (what golden ears judge)

- **Tonal balance:** natural voices, bass with punch but no boom, treble clear but not harsh
  (2–5 kHz is where harshness lives).
- **Centre image:** a mono vocal sits in the middle of the dash, small and stable, for the seat
  the preset is for.
- **Stage height and width:** the stage sits on the dashboard (not in your knees), and wider than
  the windscreen pillars.
- **Bass location:** bass seems to come from the front, not the trunk.
- **Clarity and detail** at low volume, **no fatigue** after an hour.
- **Consistency** between seats and across volume.

### 5.3 How to evaluate fairly

1. **Measure first:** the multi-mic average at each seat and the numbers in 5.1.
2. **Listen level-matched** (within about 0.5 dB, measured with pink noise), because a louder
   version is preferred out of bias, not quality [Toole2018]. In ICS Studio the **= LEVEL**
   button (on by default) does this at your seat:
   - it measures each tune's K-weighted loudness at both ears [ITU-R-BS1770]
   - it turns the louder tunes down to the quietest
   - the readout next to it shows the trim on the tune you are hearing
3. **Blind where possible.** The **Listening test** card in the Control window runs two kinds of test:
   - *Blind preference:* the tunes come back as X, Y, Z in a new random order every trial, and
     you pick the one you like.
   - *ABX* [Clark1982]: X is secretly A or B, and you say which. Ten or more trials separate
     hearing from guessing.

   During a test the tune names never reach the browser, and the Monitor is hidden. The result
   gives the exact chance of scoring as well by guessing (p). Below 0.05 is the usual bar.
4. **Fix the listening conditions** (2.8): headphone correction on, the same head, loudness and
   driving noise the same for every tune. Judge once in silence and once at motorway speed.
5. **Use reference tracks you know well** and a fixed vocabulary (tonal balance, image, width,
   height, bass, clarity), and write down scores.
6. **Repeat** across seats and on another day. Formal methods exist for small differences
   (ITU-R BS.1116 [ITU-R-BS1116]) and for comparing several systems against a reference (MUSHRA,
   ITU-R BS.1534 [ITU-R-BS1534]).

---

## 6. Glossary

- **Biquad:** a second-order digital filter, the building block of EQ and crossovers [RBJ].
- **Cabin gain:** the bass rise below the cabin's first mode, where the whole cabin is pressurised
  in phase.
- **Crossover (Linkwitz–Riley):** a filter pair splitting the band between drivers; LR4 sums flat
  in level when the drivers are aligned [Linkwitz1976].
- **Mode / standing wave:** a resonance of the cabin at a frequency where reflections reinforce;
  it has fixed loud zones (antinodes) and quiet zones (nodes).
- **Phantom centre:** a sound image between two speakers created by playing the same signal in
  both; it only works where the arrivals are equal.
- **Pink noise:** noise with equal energy per octave; the standard tuning signal, because it is
  flat on a fractional-octave analyzer.
- **Precedence effect:** the first arrival (within ~1 ms, if not much quieter) decides the
  perceived direction [Litovsky1999].
- **Q:** how narrow a peaking filter is (higher Q means narrower).
- **Spatial average:** the mean power over several microphone positions, so EQ fixes what is
  common to the listening area rather than one point.
- **Target curve:** the response the tune aims for at the seats.
