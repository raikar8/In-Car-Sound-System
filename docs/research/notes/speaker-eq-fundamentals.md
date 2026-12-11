# Loudspeaker Frequency-Response "Flattening" / Equalization Fundamentals, Component-Level Measurement, and DSP Correction

Notes compiled 2026-12-11. Sources were gathered by web search and fetch on that date. Paywalled AES papers were seen only as abstracts or metadata, and this is flagged where it applies. Items marked "[background, not verified this session]" are standard textbook knowledge that I did not re-check against a fetched source. The report writer should treat them as lower-confidence or verify them.

---

## 1. Is "loudspeaker frequency flattening" a recognized term? Standard terminology; speaker-only vs speaker+room/cabin correction

### Takeaway
"Frequency flattening" is informal, not a standard term. The practice is real and is normally called **loudspeaker (or driver) equalization**, **response correction / linearization**, **inverse filtering** (when the filter is derived by inverting a measured response), **room (response) equalization / room correction**, and in cars **vehicle/in-cabin equalization** or **tuning**. The key distinction is between two goals. One is correcting the **loudspeaker itself**: its anechoic on-axis or listening-window response, measured in a chamber, near-field, or with an NFS. That correction holds for every listener and every room. The other is correcting the **speaker+room/cabin** response at one or a few seats. That correction is position-dependent, and above the room's transition frequency it largely cannot fix what the speaker's directivity causes.

### Cited Findings
- Toole's position (2003 Institute of Acoustics paper, summarized in search results): at low frequencies, intelligent use of equalization can improve things, but only a better loudspeaker fixes middle- and high-frequency problems. Above about 400 Hz, EQ cannot fix, for example, a loudspeaker with non-uniform directivity. — [Toole, "Art and Science in the Control Room", IoA 2003 (PDF, link returned 404 at fetch time; content per search snippet)](https://www.ioa.org.uk/system/files/proceedings/fe_toole_art_and_science_in_the_control_room.pdf)
- The transition region is around 300 Hz in typical domestic rooms, analogous to the Schroeder frequency in large rooms. Above it, the loudspeaker "is in control" of the perceived response. — [Sound & Vision, "Rethinking Room Correction"](https://www.soundandvision.com/content/rethinking-room-correction); [AES e-library (Toole)](https://aes2.org/publications/elibrary-page/?id=13686)
- Practical guides use a correction upper limit of about 400 Hz, and Audyssey's app lets users restrict EQ to below a chosen frequency. Sources disagree on the exact transition: about 200 Hz for residential rooms versus 300 to 400 Hz. — [Sound & Vision, "How to Use EQ & Measurements to Tame the Effects of Your Room"](https://www.soundandvision.com/content/room-measurements-and-equalization)
- The term "inverse filter" appears in the academic literature on room response equalization. Magnitude equalization of a mixed-phase response is done with a minimum-phase inverse filter. — [Kennedy/ANU paper (2000)](https://users.cecs.anu.edu.au/~rod/papers/2000/00876311.pdf); [EURASIP J. Adv. Signal Process. (2007)](https://asp-eurasipjournals.springeropen.com/counter/pdf/10.1155/2007/60949.pdf)
- In automotive work, the AES literature describes "equalization... starting from measurements taken inside the car cockpit". This covers IIR, FIR, dual-rate/hybrid, warped FIR (WFIR) and partitioned-convolution schemes for low-cost DSPs. — [Farina, Bellini, Romagnoli, AES 112th Conv. 2002, paper 5541 (PDF)](https://angelofarina.it/Public/papers/167-AES112DIGItools.PDF)
- An automotive patent describes a "DSP-based vehicle equalization design system", a PC GUI that programs parametric IIR EQ into an automotive DSP from pink-noise measurements. — [US5617480A](https://patents.google.com/patent/US5617480)
- Recent AES work (AES 158th Conv., 2025, paper 10209, "Automated soundstage tuning in cars") automates optimization of time delays, channel levels and cascaded second-order IIR (biquad) EQ filters. Only the abstract was seen. — [AES e-library 22845](https://aes.org/publications/elibrary-page/?id=22845)
- CEA-2034 (ANSI/CEA-2034, 2013) includes "methods for using anechoic and non-anechoic measurement data to predict loudspeaker performance". Section 9 is "Estimating In-Room Response from Anechoic Data". This is the bridge between speaker-only data and predicted in-room response. — [ANSI/CEA-2034 preview](https://webstore.ansi.org/preview-pages/CEA/preview_ANSI+CEA+2034+Final+2013.pdf)

### Inferences
- A car cabin is a very small "room", roughly 3 m³. Its modal and transition frequencies are therefore much higher than a living room's, and the listener sits close to and off-axis from most drivers. Speaker-only EQ (driver linearization from anechoic or NFS data) and cabin EQ (seat-position EQ) are separate stages. A well-structured automotive tuning chain typically applies driver or component correction first, then crossover, delay and level, then cabin EQ.
- In a car, "flattening" usually means flattening toward a **target curve**, not toward literal flat. See Section 2 for the Harman in-vehicle preference data.

### Gaps
- I did not find a single authoritative glossary that rules on terminology. The mapping above is synthesized from how the sources use the terms.
- I did not find a published Schroeder or transition frequency figure specific to car cabins.

---

## 2. Why flat is the goal (or not), and the limits of flattening: nulls, minimum vs non-minimum phase, excess phase, single-point correction, smoothing

### Takeaway
A flat **anechoic on-axis / listening-window** response with smooth, consistent off-axis behavior is the design goal for the loudspeaker itself. A flat **in-room or in-car** response at the seat is *not* the preferred target. Listeners prefer a downward-tilted in-room curve, and in cars they preferred about +13 dB of bass and -2 dB of treble relative to flat. EQ can only correct the **minimum-phase** parts of a response, such as peaks, resonances, and broad tonal tilts. Deep, narrow dips caused by acoustic cancellation (reflections, modal interference, driver interference at crossover) are **non-minimum-phase**. They cannot be filled by boosting: the boost raises direct and reflected sound equally, so the cancellation remains and headroom is wasted. Corrections made at one point make other points worse.

### Cited Findings
**Minimum phase, excess phase, and why nulls can't be EQ'd (REW documentation):**
- A minimum-phase system has the lowest possible delay for its magnitude response and is invertible. An EQ filter can therefore flatten its magnitude and correct its phase at the same time. — [REW help: Minimum Phase](https://www.roomeqwizard.com/help/help/html/minimumphase.html)
- A pure delay adds phase linear in frequency: 1 ms gives 36° at 100 Hz and 3,600° at 10 kHz. A constant delay does not affect EQ, but removing it does not make a system minimum phase. — [REW help](https://www.roomeqwizard.com/help/help/html/minimumphase.html)
- Method: compute the minimum-phase response from the measured magnitude. Excess phase = measured phase - minimum phase. **Excess group delay** is the slope of the excess phase. Where excess group delay is flat, that region is minimum phase and can be equalized. — [REW help](https://www.roomeqwizard.com/help/help/html/minimumphase.html)
- Peaks usually lie in minimum-phase regions and are correctable. Sharp dips are usually non-minimum-phase, and EQ there "gives poor results". Narrow EQ should not be used outside the modal range, and higher frequencies need broader adjustments. EQ is valid only at the measurement position. — [REW help](https://www.roomeqwizard.com/help/help/html/minimumphase.html)
- A reflection equal in amplitude to the direct sound cancels it at regularly spaced frequencies, giving zero output. EQ scales direct and reflected signal equally, so the zero remains. A reflection larger than the direct sound would require ever-increasing correction and exhaust headroom. — [REW help](https://www.roomeqwizard.com/help/help/html/minimumphase.html)
- Cascading minimum-phase systems stays minimum phase. **Summing** them, as with multiple reflections or multiple drivers, often does not, even at low frequencies. In a simulated room of 7.00 x 6.86 x 3.43 m, each axis alone was minimum phase, but the combined response was non-minimum-phase between 70 and 120 Hz, with an excess-group-delay peak at a sharp dip near 110 Hz. The REW example also found a subwoofer about 25 ms late relative to the main speaker via excess group delay. — [REW help](https://www.roomeqwizard.com/help/help/html/minimumphase.html)
- Responses containing zeros (nulls) cannot be inverted. Room responses are mixed-phase. Dips from non-minimum-phase zeros cannot be cancelled by equaliser poles, because those poles would be unstable. — [Gearspace thread (forum, practical context only)](https://gearspace.com/threads/minimum-phase-room-response.504980/)
- Minimum-phase inversion corrects only magnitude, and non-minimum-phase characteristics remain. — [EURASIP JASP 2007](https://asp-eurasipjournals.springeropen.com/counter/pdf/10.1155/2007/60949.pdf). Residual phase distortion after minimum-phase magnitude EQ can degrade perceived quality. — [ANU paper, 2000](https://users.cecs.anu.edu.au/~rod/papers/2000/00876311.pdf)
- Practical room responses are non-minimum phase, so the exact inverse is acausal. Real inverse filters must use a finite "modelling delay". — [Craven & Gerzon, "Time versus frequency domain correction of room responses", IoA (c.1990)](https://www.ioa.org.uk/system/files/publications/PG%20CRAVEN%20TIME%20VERSUS%20FREQUENCY%20DOMAIN%20CORRECTION%20OF%20ROOM%20RESPONSES.pdf)

**Single-point correction:**
- A BYU thesis on single-point equalization found that a pressure equalizer boosts frequencies corresponding to spatial nulls at the mic point, which makes those frequencies "undesirably boosted elsewhere in the sound field". — [BYU physics thesis 870](https://physics.byu.edu/docs/thesis/870)
- Non-minimum-phase regions vary more with position and room changes than minimum-phase regions. Broadband acoustic treatment works regardless of phase. — [REW help](https://www.roomeqwizard.com/help/help/html/minimumphase.html)

**Why flat (speaker) vs not-flat (in-room/in-car target):**
- Flat on-axis response with consistent off-axis behavior tends to score well in listening tests and transfers more consistently across rooms. This is the rationale behind CEA-2034 "spinorama" curves. — [Audioholics, "Measure Loudspeaker Performance"](https://www.audioholics.com/editorials/loudspeaker-design/measure-loudspeaker-performance)
- Harman research (Olive, Welti, McMullin, 2013): listeners adjusted bass and treble on a loudspeaker system equalized to a flat in-room target. On average they preferred an in-room loudspeaker target with 2 dB more bass and treble than the preferred headphone target. — [AES e-library 17042](https://aes.org/publications/elibrary-page/?id=17042)
- In-vehicle preference study (AES e-library 17950; authors and year not confirmed because the page returned 403): "listeners preferred **+13 dB bass and -2 dB treble** compared to a flat response". Preferred fade was +3.5 dB rearward for rear-deck speakers and +2.6 dB rearward for rear-door speakers, with balance at 0 dB. Significant individual variation was reported. The baseline was tuned similar to the preferred in-room loudspeaker response, and the music matched Olive et al. — [AES e-library 17950](https://www.aes.org/e-lib/browse.cfm?elib=17950); [Scribd copy (unofficial)](https://www.scribd.com/document/610178006/17950)

**Smoothing / frequency-dependent windowing (FDW):**
- FDW uses different window lengths for different frequency ranges, giving a continuous form of frequency-dependent gating. Forum users debate whether it amounts to another form of smoothing. — [diyAudio post (forum)](https://www.diyaudio.com/community/goto/post?id=7319811); [math-audio-dsp fdw.rs source](https://docs.rs/math-dsp/0.5.18/src/math_audio_dsp/fdw.rs.html)
- With a gate or window of length T, frequency resolution is about 1/T. A 5 ms window gives about 200 Hz resolution, so the low-frequency curve below that is unreliable. — [Sound & Vision, "Speaker Measurements 101" p.3](https://www.soundandvision.com/node/111468)

### Inferences
- In a car, the most common cause of deep, narrow dips is **interference between left/right or front/rear drivers, and between drivers at their crossover, at path-length differences typical of a cabin**. These are non-minimum-phase. They should be fixed with delay, polarity, crossover-point choice, or driver location, not boost EQ. Peaks, the driver's own resonances, and broad tilt are the legitimate EQ targets.
- Practical smoothing convention [background, not verified this session]: fractional-octave smoothing of 1/3 octave for broad tonal decisions, 1/6 to 1/12 octave for detail, and FDW of a few cycles (for example 6 to 15 cycles) so that low frequencies keep a long window and high frequencies only see the direct sound.
- Single-point car EQ should use **spatial averaging** across several mic positions around each head (or both seats) to avoid "chasing" position-specific nulls. This follows from the BYU and REW findings.

### Gaps
- I found no single quantitative threshold, in dB depth or Q, for when a dip becomes "uncorrectable". Sources say "sharp/deep" dips qualitatively.
- I could not confirm authors or year for the in-vehicle preference paper (AES 17950) because the page was paywalled or returned 403.
- I found no peer-reviewed source for specific FDW cycle counts or standard smoothing conventions.

---

## 3. Component-level measurement: anechoic, quasi-anechoic, near-field, Klippel NFS, Thiele-Small, Klippel large-signal (Bl(x), Kms(x), Le(x)), CEA-2034, IEC 60268-5, AES standards

### Takeaway
Driver and speaker "truth" data comes from free-field measurements. These are made in an anechoic chamber, or quasi-anechoically by gating the impulse response before the first reflection. Gating limits low-frequency resolution to about 1/T, so gated data is usually spliced to near-field (Keele) data at about 150 to 300 Hz. The Klippel Near-Field Scanner replaces the chamber. It uses spherical-wave expansion and field separation of a near-field scan to produce free-field data, directivity, sound power, and CEA-2034 curves in an ordinary room. Small-signal Thiele-Small parameters describe linear low-frequency behavior. Klippel large-signal identification measures displacement-dependent Bl(x), Kms(x)/Cms(x) and Le(x), which define the usable excursion (xBl, xC, xL, xD) and feed protection and nonlinear-control algorithms.

### Cited Findings
**Quasi-anechoic and near-field:**
- Gate length T gives resolution of about 1/T. For example, 5 ms gives about 200 Hz. Resolution improves by a factor of two per octave going up, which explains low-frequency "squiggles" below about 1 kHz in gated data. — [Sound & Vision, Speaker Measurements 101](https://www.soundandvision.com/node/111468)
- Near-field technique: Don Keele, "Low-Frequency Loudspeaker Assessment by Near-Field Sound Pressure Measurement", JAES vol. 22, pp. 154 to 162 (1974). Near-field bass is typically spliced to quasi-anechoic data at about 150 to 300 Hz, with scaling often aligned by eye. — [Stereophile, "Time Dilation" p.2](https://stereophile.com/content/time-dilation-part-1-page-2); [Sound & Vision](https://www.soundandvision.com/node/111468)
- Fincham (1985) and Backman (2008) proposed methods that extend quasi-anechoic measurement lower by shortening the impulse response. Vanderkooy & Lipshitz (AES preprint 7525, 2008), "Can One Perform Quasi-Anechoic Measurements in Normal Rooms?", examined this. Only abstract-level information was seen. — [AES e-library 14677](https://www.aes.org/e-lib/browse.cfm?elib=14677)

**Klippel Near-Field Scanner (NFS):**
- A moving microphone scans the near field of a stationary DUT. The DUT can weigh up to 500 kg. The field is expanded into spherical harmonics and Hankel functions (multipole expansion). Holography and **field separation** remove room reflections, so no anechoic room is needed. Scanning on two hemispheres in front of the speaker also removes room reflections and baffle diffraction to give half-space data. Results are extrapolated to any far-field distance. — [Klippel NFS product page](https://www.klippel.de/products/rd-system/modules/nfs-near-field-scanner.html)
- Klippel states that angular resolution is below 1° and independent of the number of points, whereas conventional far-field measurement needs 64,800 points for 1° resolution. A typical 2-way speaker takes under 20 minutes for sound power. A 2 °C temperature change over 5 m produces a 180° phase error at 10 kHz in far-field measurements. Klippel claims higher accuracy than a chamber, with no correction curve needed below 100 Hz. These are vendor claims. — [Klippel NFS](https://www.klippel.de/products/rd-system/modules/nfs-near-field-scanner.html)
- Outputs include directivity balloons and polars, sound power, SPL at any point, and exports to EASE/CLF/VACS/MATLAB. Multi-source superposition of separately measured transducers is supported. Standards referenced are **ANSI/CEA-2034, IEC 60268-5, IEC 60268-7, IEC 60268-21, IEC 62777, IEC WD 63034, AES56**. — [Klippel NFS](https://www.klippel.de/products/rd-system/modules/nfs-near-field-scanner.html)
- Related Klippel application notes (contents not read): AN 39 (merging near-field and far-field SPL), AN 72, AN 85 (NFS data to EASE), AN 24, AN 26. — [Klippel near-field measurement know-how](https://www.klippel.de/know-how/measurements/sound-radiation-and-propagation/near-field-measurement.html)

**CEA-2034 ("spinorama"):**
- The **listening window** is the spatial average of 9 responses within ±10° vertical and ±30° horizontal. **Early reflections** estimate first-bounce reflections from measured paths in 15 domestic rooms. **Sound power** and the **directivity index** are redefined as listening window minus sound power. A **predicted in-room response** is computed from anechoic data (Sec. 9 of the standard). — [Audioholics](https://www.audioholics.com/editorials/loudspeaker-design/measure-loudspeaker-performance); [ANSI/CEA-2034-2013 preview](https://webstore.ansi.org/preview-pages/CEA/preview_ANSI+CEA+2034+Final+2013.pdf)
- A community database of spinorama data, including "_eq" versions with derived EQ, exists at spinorama.org. — [spinorama.org example](https://www.spinorama.org/speakers/Philharmonic%20BMR/ErinsAudioCorner/eac-v1-20211121_eq/)

**Thiele-Small (small-signal) parameters:**
- **Fs** is the free-air resonance, where impedance peaks. **Vas** is the air volume with compliance equal to the suspension's. **Qts** is total Q at Fs, combining **Qes** (electrical) and **Qms** (mechanical). **Re** is voice-coil DC resistance. **Bl** is the force factor in T·m. **Mms** is moving mass including air load. — [Wikipedia: Thiele/Small parameters](https://www.wikipedia.org/wiki/Thiele/Small); [Focal: T/S parameters](https://www.focal.com/technical-parameters-of-thiele-and-small-loudspeakers)
- Rule of thumb: Qts of about 0.4 or below suits vented enclosures, and 0.4 to 0.7 suits sealed. These are heuristics with exceptions. — [the12volt.com](https://www.the12volt.com/caraudio/thiele.asp)
- Thiele's 2009 retrospective notes that Re properly includes the resistive part of voice-coil "inductance". — [N. Thiele, "The loudspeaker parameters and their evolution", IoA](https://www.ioa.org.uk/system/files/proceedings/n_thiele_the_loudspeaker_parameters_and_their_evolution.pdf)

**Klippel large-signal identification (LSI3 / FLSI):**
- The main nonlinearities are displacement-dependent force factor Bl(x), stiffness Kms(x) (= 1/Cms(x)), and inductance Le(x). Bl(x) falls as the coil leaves the gap. Rising stiffness at large excursion raises fs(x). Le(x) of drivers without shorting rings is strongly asymmetric and rises as the coil moves toward the back plate. Asymmetries in Bl(x) and Kms(x) generate a **DC displacement offset**. — [Klippel LSI3 manual](https://docs.klippel.de/db-lab/transducer-parameter-identification/lsi3/lsi3.html)
- Displacement limits:
  - **xBl**: largest x where min |Bl(x)|/|Bl(0)| stays above threshold.
  - **xC**: same, using Cms ratio.
  - **xL**: impedance variation at f2 = 8.5·fs stays below threshold.
  - **xD** (Doppler) = 90.5·d/fs mm, with d = 10%.
  - Defaults are said to follow IEC 60268. The manual does not state the numeric Bl/C thresholds.
  - Bl_min below 50% marks the end of the usable range. Spider-suspended drivers tolerate C_min down to about 20%.
  — [Klippel LSI3 manual](https://docs.klippel.de/db-lab/transducer-parameter-identification/lsi3/lsi3.html)
- Thermal model: voice-coil temperature rise ΔTv is estimated from Re increase relative to cold Re. Magnet temperature ΔTm, the power-splitting factor, and eddy-current losses are also modelled. Default protection limits are ΔT_lim = 90 K, Bl_lim = 50%, C_lim = 50%. Klippel advises setting Bl_lim about 20% below Bl_min and C_lim about 20% below C_min. — [Klippel LSI3 manual](https://docs.klippel.de/db-lab/transducer-parameter-identification/lsi3/lsi3.html)
- FLSI (Fast LSI) is the successor to LPM and LSI3 and can generate initial data for **Klippel Controlled Sound**. The product page was marked pre-release when found. — [Klippel FLSI](https://www.klippel.de/go/flsi); [FLSI manual](https://klippel.de/manuals/transducer-parameter-identification/fastlsi/fastlsi.html)

### Inferences
- For automotive drivers, which are often tested on an IEC baffle or in a door or test box, the component-level dataset that DSP correction needs is: T/S (small-signal), large-signal Bl/Kms/Le with xmax limits (to set limiters and HPF), on/off-axis free-field responses (from chamber, gated, or NFS), and impedance. Off-axis data matters especially because car listeners sit well off-axis from door and dash drivers.

### Gaps
- I did not read the IEC 60268-5 text. Its exact measurement conditions (standard baffle dimensions, rated-noise definitions) and the IEC default thresholds for xBl and xC are not captured here. Commonly cited values are Bl_min 82%, C_min 75%, and 10% for impedance and distortion [background, not verified this session].
- The AES standards list is incomplete. AES56 (sound-source modelling) was seen only as a reference on Klippel's page, and AES2 (driver specification) was not checked.
- The exact CEA-2034 predicted-in-room weighting is not in the preview. A commonly cited version is 12% listening window, 44% early reflections, 44% sound power [background, not verified this session].

---

## 4. EQ filter types: biquad IIR (peaking, shelving), FIR, minimum/linear/mixed-phase EQ, latency and pre-ringing, filter counts and tap lengths in automotive DSPs

### Takeaway
Most automotive and consumer DSP EQ is built from cascaded **second-order IIR sections (biquads)**: peaking (parametric) with center frequency, gain and Q; low and high shelves; plus HPF/LPF. Each costs about 5 multiplies per sample, is minimum phase, and adds no latency. **FIR** filters can realize arbitrary magnitude and, independently, phase: linear-phase, minimum-phase, or mixed-phase. The costs are taps (low-frequency resolution scales with length), latency (linear-phase delay is half the filter length), and possible **pre-ringing** at high frequencies when phase is corrected aggressively. Aftermarket car DSPs advertise roughly 10 to 31+ parametric bands per output channel and time alignment in 0.01 to 0.02 ms steps.

### Cited Findings
- A parametric filter exposes center frequency, bandwidth (Q) and gain per band. — [Crutchfield, "Optimize your sound with a DSP"](https://www.crutchfield.com/learn/optimize-your-sound-with-a-dsp.html) / [sparkedbuilds DSP tuning fundamentals](https://sparkedbuilds.com/knowledge/dsp-tuning-fundamentals)
- Aftermarket band counts per channel: the Dayton DSP-408 has 10-band PEQ, the NVX XDSP28 has 15-band PEQ, and one guide cites 31-band PEQ per channel. JL Audio VXi auto-setup uses 40-band EQ and processes at 24-bit/96 kHz. These are vendor or retailer claims. — [Lowe's listing: Dayton DSP-408](https://www.lowes.com/pd/Dayton-Audio-DSP-408-4x8-DSP-Digital-Signal-Processor-for-Home-and-Car-Audio/5018103219); [Sonic Electronix](https://www.sonicelectronix.com/viewitem.php?id=201197); [audiointensity guide (vendor)](https://audiointensity.com/blogs/dsp/car-dsp)
- Time alignment resolution: NVX advertises 0.02 ms increments and JL Audio VXi 0.01 ms (retailer listings). — [Sonic Electronix](https://www.sonicelectronix.com/viewitem.php?id=201197); [audiointensity](https://audiointensity.com/blogs/dsp/what-is-dsp-a-comprehensive-guide)
- Audiotec Fischer (Helix) has a knowledge-base page on its DSP PC-Tool equalizer, an example of an OEM-grade aftermarket implementation. Its content was not read. — [Audiotec Fischer: The Equalizer](https://www.audiotec-fischer.de/en/knowledge-base/dsp-pc-tool/equalizer/)
- The automotive IIR vs FIR trade-off on low-cost DSPs was studied by Farina et al. (AES 2002). The paper compares IIR, FIR, dual-rate, hybrid IIR+FIR, warped FIR, and frequency-domain partitioned convolution (BruteFIR), with coefficients computed from in-cabin measurements. — [Farina et al. 2002 (PDF)](https://angelofarina.it/Public/papers/167-AES112DIGItools.PDF)
- Linear-phase FIR gives "best timing precision, can create audible pre-ringing at high frequencies". Minimum-phase gives "no pre-ringing; magnitude correction only". Mixed-phase and asymmetric options exist to reduce pre-ringing. "Higher taps → better low-frequency resolution but more latency." — [CamillaFIR Official Manual v3.5.5 (open-source tool documentation)](https://vilhovalittu.github.io/CamillaFIR/Official_Manual.html)
- Minimum-phase regularization reduces pre-response in inverse filters. — [U. Ottawa thesis](https://ruor.uottawa.ca/bitstreams/0f27366b-a79b-4aad-b2d3-dadb36704df9/download)
- Whether linear-phase FIR EQ sounds better than minimum-phase EQ with the same magnitude is contested on forums, with no measurements offered. — [diyAudio (forum)](https://www.diyaudio.com/community/goto/post?id=3501427)

Background formulas [background, not verified this session; standard reference is the RBJ "Audio EQ Cookbook", published as a W3C note: https://www.w3.org/TR/audio-eq-cookbook/]:
- Biquad: H(z) = (b0 + b1 z^-1 + b2 z^-2)/(a0 + a1 z^-1 + a2 z^-2), with ω0 = 2π f0/Fs and α = sin(ω0)/(2Q). For a peaking EQ, A = 10^(gain_dB/40), giving b0 = 1+αA, b1 = -2cos ω0, b2 = 1-αA, a0 = 1+α/A, a1 = -2cos ω0, a2 = 1-α/A.
- FIR frequency resolution is about Fs/N. At 48 kHz, 4,096 taps gives about 11.7 Hz bins, and 1,024 taps gives about 47 Hz. Linear-phase latency is (N-1)/2 samples: 4,096 taps at 48 kHz is about 42.7 ms. This latency matters for car infotainment (lip sync, chimes, ANC/ICC paths), and it is one reason most automotive EQ stays IIR or uses short or hybrid FIR.

### Inferences
- In practice, a car tune uses minimum-phase biquad PEQ for driver resonances, breakup, and cabin peaks, plus shelving for target tilt. FIR is reserved for linear-phase crossovers or phase correction where latency and DSP budget allow. That is more common in high-end aftermarket processors and premium OEM systems.

### Gaps
- I found no authoritative public figures for **biquad counts or FIR tap lengths in OEM automotive DSP platforms** (Analog Devices SHARC/Audio Weaver, TI Jacinto/C7x, NXP, DSP Concepts). The relevant vendor pages timed out or were not reached. This is a gap worth a dedicated follow-up search.
- The Analog Devices article "Analog vs. Digital Audio Crossover Design" timed out and was not read.

---

## 5. Crossover design: Linkwitz-Riley, Butterworth, Bessel, slopes, acoustic vs electrical targets, FIR linear-phase crossovers, effect of driver response

### Takeaway
The crossover target that matters is the **acoustic** response: electrical filter multiplied by the driver's own response. An electrical LR4 only produces an acoustic LR4 if the drivers are flat and extend well past the crossover, which "is seldom the case". Linkwitz-Riley crossovers (LR4 at 24 dB/oct is the workhorse) give outputs -6 dB at the crossover frequency that sum to flat magnitude with in-phase outputs (LR4) or need polarity inversion (LR2). Higher orders bring larger group-delay peaks. Linear-phase FIR crossovers remove the crossover's phase rotation but add throughput delay.

### Cited Findings
- **LR2** (12 dB/oct) uses stage Q = 0.5. Its outputs are 180° out of phase at all frequencies, so one driver must be polarity-inverted. Each output is -6 dB at the crossover frequency. Linkwitz calls LR2 "marginally useful". — [Linkwitz Lab, Filters](https://www.linkwitzlab.com/filters.htm)
- **LR4** (24 dB/oct) is two cascaded 2nd-order Butterworth stages, each with Q = 0.71. The outputs are **in phase at all frequencies** and -6 dB at the crossover frequency. — [Linkwitz Lab, Filters](https://www.linkwitzlab.com/filters.htm)
- Higher-order LR stage Qs: LR6 is 0.5, 1.0, 1.0. LR8 is 0.54, 1.34, 0.54, 1.34. LR10 is 0.5, 0.62, 1.62, 0.62, 1.62. Slopes run 12, 24, 36, 48, 60 dB/oct. Orders above LR4 are "probably not useful" because group-delay peaks grow around f0. Linkwitz later concluded that LR4 low-frequency group delay is not audibly harmful. — [Linkwitz Lab, Filters](https://www.linkwitzlab.com/filters.htm)
- **Electrical vs acoustic**: the electrical filter gives the targeted acoustic response only if drivers are flat with wide overlap, which is "seldom the case". The Linkwitz transform circuit can be used on a tweeter to turn its natural low-frequency rolloff into an exact acoustic LR4 high-pass. — [Linkwitz Lab, Filters](https://www.linkwitzlab.com/filters.htm)
- Phase errors from driver offset are corrected with all-pass networks. A first-order all-pass shifts phase from 0 to -180°. Cascaded sections can delay a tweeter to compensate for an acoustically forward-mounted driver. In DSP this becomes a pure delay. — [Linkwitz Lab, Filters](https://www.linkwitzlab.com/filters.htm)
- Linear-phase crossover networks have larger throughput delay than minimum-phase designs (Cecchi et al., "Crossover Networks: A Review", JAES 2023). The PDF returned 403, so this is from the search summary. — [Cecchi et al. 2023 (PDF)](https://iris.univpm.it/bitstream/11566/322173/3/Crossover_networks_a_review.pdf)
- Automotive: placing digital crossover filters **after the limiter** reduces transducer-failure risk when the amplifier DSP lacks dedicated loudspeaker protection (Kalinowski & Nucci, AES Int. Conf. on Automotive Audio, 2019, paper 14; abstract only). — [AES e-library 20539](https://www.aes.org/e-lib/browse.cfm?elib=20539)

Background [background, not verified this session]: A Butterworth crossover has each output -3 dB at fc. For 2nd order with inverted polarity, the summed on-axis response shows about a +3 dB bump at fc. Odd-order Butterworth (1st, 3rd) sums flat in magnitude with outputs in quadrature (90° apart), which makes the off-axis lobe tilt. Bessel crossovers have maximally flat group delay but a softer knee and do not sum flat.

### Inferences
- Small car drivers interact strongly with crossover choice. A 1-inch tweeter with fs near 1 to 1.5 kHz should not be crossed too low with a shallow slope, because excursion and distortion rise near fs. Door woofers with cone breakup peaks in the 2 to 5 kHz range need steep low-passes or notch EQ. Kick-panel and door placement often forces asymmetric crossover points left versus right. The design method is to measure each driver in situ, add the electrical filter, check the acoustic slope and phase overlap, then adjust delay or polarity.

### Gaps
- Bessel and Butterworth summation figures were not confirmed from a fetched source this session.
- FIR crossover tap-length and latency figures specific to commercial car processors were not found.

---

## 6. Time alignment, phase alignment, polarity, and level matching between drivers

### Takeaway
After crossover filtering, the drivers' acoustic outputs must arrive time-coincident and phase-matched through the crossover region at the listening position, and be level-matched. Otherwise their sum has dips or cancellations, which are non-minimum-phase and not fixable with EQ, and the image shifts. In cars, path-length differences between the left and right sides, plus driver offsets, are corrected with per-channel digital delay, typically in 0.01 to 0.02 ms steps. Polarity and fine phase are then checked at the crossover.

### Cited Findings
- Excess group delay reveals time offsets between sources. In one example a subwoofer lagged the main speaker by about 25 ms. — [REW help](https://www.roomeqwizard.com/help/help/html/minimumphase.html)
- LR2 needs one driver polarity-inverted to sum correctly, while LR4 sums with both drivers in normal polarity. — [Linkwitz Lab](https://www.linkwitzlab.com/filters.htm)
- Driver acoustic-center offsets are compensated by all-pass or delay. — [Linkwitz Lab](https://www.linkwitzlab.com/filters.htm)
- Automated car tuning (AES 2025) jointly optimizes time delays, channel levels and biquad EQ for soundstage. — [AES e-library 22845](https://aes.org/publications/elibrary-page/?id=22845)
- Car DSPs offer delay resolution of 0.01 to 0.02 ms (retailer listings). — [Sonic Electronix](https://www.sonicelectronix.com/viewitem.php?id=201197)
- In-vehicle preference data shows preferred fade +2.6 to +3.5 dB rearward depending on rear speaker location, which is a level-matching target (AES 17950, unverified authorship). — [AES e-library 17950](https://www.aes.org/e-lib/browse.cfm?elib=17950)

Background [background, not verified this session]: Speed of sound c is about 343 m/s at 20 °C, so 1 ms of delay is about 34.3 cm and 0.02 ms is about 6.9 mm. A path-length difference Δd gives Δt = Δd/c. At the crossover frequency fc, a time error Δt produces a phase error of 360°·fc·Δt. For example, a 0.1 ms error at 3 kHz is 108°.

### Inferences
- Because 0.02 ms (about 7 mm) is a small fraction of a wavelength even at 5 kHz (about 69 mm), delay granularity is not the limiting factor. Measurement-position accuracy and listener head movement dominate. Delay settings optimized for the driver's seat degrade the passenger's seat, which is the fundamental single-point limitation applied to time alignment.

### Gaps
- I found no authoritative source on the subjective tolerance to inter-driver timing errors in cars.

---

## 7. Nonlinear and active correction: excursion limiting, thermal protection, nonlinear compensation (Klippel), bass extension (Linkwitz transform) for small car speakers

### Takeaway
Linear EQ cannot add output capability. Boosting bass below a small driver's resonance increases excursion roughly fourfold per octave lower for constant SPL. It is therefore paired with protection: excursion limiting (high-pass filters and displacement-predictive limiters) and thermal limiting (a voice-coil temperature model from Re rise). The Linkwitz transform reshapes a sealed box's (f0, Q0) into a lower (fp, Qp) via pole-zero cancellation. Analog Devices recommends keeping the boost under 20 dB. Nonlinear compensation, Klippel's line of work since the 1990s (patent US5438625; "Active Compensation of Transducer Nonlinearities", AES 23rd Int. Conf., 2003), uses models of Bl(x), Kms(x) and Le(x) to predistort the signal, reducing distortion and allowing safe use of more excursion.

### Cited Findings
**Linkwitz transform:**
- Method: place zeros on the existing box/driver pole pair (f0, Q0) and new poles at the target (fp, Qp). Example: Qp = 1.21, Fp = 55 Hz equalized to Fp = 19 Hz, Q = 0.5, which is -6 dB at 19 Hz. Extension requires adequate displacement and power handling. Fs and Qt shift with level, so the EQ is "imprecise but effective in practice". — [Linkwitz Lab, Filters](https://www.linkwitzlab.com/filters.htm)
- Analog Devices / Maxim design note (APP 4525), "Linkwitz Circuit Equalizes a Closed Box": the inputs are box f0 and Q0 and target fp and Qp. A worked example converts an 80 Hz, Q 1.2 closed box to a 30 Hz, Q 0.707 Butterworth alignment. Low-frequency boost is set by the ratio f0/fp, and the note recommends keeping boost **under 20 dB** because power and excursion rise sharply. The circuit is intended for systems with Q > 0.5. The page timed out on fetch, so these facts come from the search summary. — [Analog Devices design note](https://www.analog.com/en/resources/design-notes/linkwitz-circuit-equalizes-a-closed-box.html)
- Forum practical context: the transform does not reduce excursion or distortion, component tolerances mean the zeros never exactly cancel the poles, and lowering Qtc or using a larger or damped box helps. — [diyAudio post (forum)](https://www.diyaudio.com/community/goto/post?id=5218245); [diyAudio (forum)](https://www.diyaudio.com/community/goto/post?id=7038838)

**Protection (excursion and thermal):**
- Klippel's large-signal model provides displacement limits (xBl, xC, xL, xD) and a thermal model: voice-coil ΔTv from Re rise, magnet ΔTm, and eddy-current losses. Protection defaults are ΔT_lim = 90 K, Bl_lim = 50%, C_lim = 50%. Klippel advises setting Bl_lim and C_lim about 20% below the measured Bl_min and C_min. Asymmetric Bl(x) and Kms(x) produce a DC offset of the coil that can push a driver toward bottoming. — [Klippel LSI3 manual](https://docs.klippel.de/db-lab/transducer-parameter-identification/lsi3/lsi3.html)
- Automotive: crossover HPFs after the limiter mitigate transducer-failure risk when no dedicated protection algorithm exists (AES automotive conference, 2019). — [AES e-library 20539](https://www.aes.org/e-lib/browse.cfm?elib=20539)

**Nonlinear compensation:**
- W. Klippel, "Active Compensation of Transducer Nonlinearities", AES 23rd International Conference (Signal Processing in Audio Recording and Reproduction), May 2003. The paper summarizes 15 years of work. Nonlinearities "cause signal distortion and limit the maximum output amplitude". Only the abstract was seen. — [AES e-library 12335](https://www.aes.org/e-lib/browse.cfm?elib=12335); [AES 23rd conf. program](https://www.aes.org/events/23/program/61.html)
- Patents: US5438625 (Klippel), "Arrangement to correct the linear and nonlinear transfer behavior of electro-acoustical transducers". US5694476, an adaptive filter correcting the transducer transfer characteristic. US5815585, an adaptive correction without an additional sensor. US10667040, nonlinear compensation based on magnetic flux. — [US5438625](https://patents.google.com/patent/US5438625); [US5694476](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/5694476); [US5815585](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/5815585); [US10667040](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10667040)
- Schurer et al. (ICASSP 1997) built a nonlinear controller from identified Bl(x), k(x) and Le(x) static nonlinear operators to cancel transducer nonlinearities. — [Schurer et al., ICASSP 1997 (PDF)](https://www2.spsc.tugraz.at/people/franklyn/ICASSP97/pdf/author/ic972381.pdf)
- Klippel's FLSI module creates initial data for **Klippel Controlled Sound**, Klippel's active-control product line. — [Klippel FLSI](https://www.klippel.de/go/flsi)

### Inferences
- For small car speakers (for example 6.5-inch door woofers in leaky, unsealed door volumes, and dash midranges or tweeters), bass-extension EQ is limited mainly by Xmax and thermal limits. The sensible DSP chain is: driver EQ and crossover, then optional Linkwitz-style shelf boost, then a high-pass at or above the safe excursion corner, then a displacement- or thermal-aware limiter. Doors are not sealed boxes, so the f0/Q0 inputs of a textbook Linkwitz transform should come from in-situ measurement, not free-air T/S parameters.
- Background [not verified this session]: for constant SPL below the system resonance, required excursion rises about 12 dB per octave, meaning four times the excursion for each octave lower. This is the physics behind the 20 dB boost cap.

### Gaps
- I did not obtain the full text of Klippel's nonlinear-compensation papers or Controlled Sound documentation, so performance numbers (distortion reduction in dB, excursion gain) are not captured.
- I found no public, authoritative data on how OEM automotive amplifiers implement speaker protection, such as Analog Devices, TI "Smart Amp", or NXP/Cirrus speaker-protection algorithms in cars. Smart-amp speaker protection is well established in phones, but I did not verify this in a fetched source.
- The Analog Devices Linkwitz note's exact component equations were not retrieved because of the fetch timeout.
