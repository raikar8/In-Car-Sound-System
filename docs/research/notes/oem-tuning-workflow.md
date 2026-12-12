# OEM / Premium-Brand In-Car Audio Tuning Workflow (vehicle design to sign-off)

*Research notes compiled 2026-12-11. Each source is dated where the date is known. "Verified" here means stated in a primary or trade source I fetched. "Marketing claim" means a brand's own promotional statement that has not been independently checked. Items marked "(search-snippet only)" come from search-engine summaries of pages I could not fetch in full. Treat them as lower confidence.*

*Ownership note, verified: Harman (owned by Samsung) completed its purchase of Sound United from Masimo on 2025-09-23. Sound United's brands include Bowers & Wilkins, Denon, Marantz, Polk, Definitive Technology, Classé and Boston Acoustics, so Bowers & Wilkins is now a Harman brand. Before that, The Drive (2018) listed B&O, B&W, JBL, Lexicon, Infinity, Mark Levinson and Revel as Harman audio brands. For B&O and B&W in 2018 this was an automotive brand license, not ownership of the parent companies. That last point comes from my background knowledge and was not re-verified this session. — [BusinessWire/Harman, 2025-09-23](https://www.businesswire.com/news/home/20250923135384/en); [The Drive, 2018-08-31](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)*

---

## 1. Workflow stages (design phase, simulation, prototype, objective and subjective tuning, validation, variants)

### Takeaway
Public sources agree on the overall sequence:
1. The audio supplier joins early, sometimes before cabin requirements are fixed.
2. Speaker placement and cabin behaviour are simulated, with models checked against measurements.
3. Prototype or production-representative cars are measured.
4. Objective DSP tuning is done.
5. Long subjective tuning follows, both parked and on the road.
6. An expert panel signs off.
7. Each body or roof configuration is tuned separately.

Hard numbers are scarce. The only concrete ones found are about 400 hours of tuning (B&O, Aston Martin DB11, 2016), 30–40 people and up to 4 years per new Lexus series (Harman/Mark Levinson, 2016), and about 8 engineers per system (Meridian, search-snippet only).

### Cited Findings
**Early involvement and simulation**
- Harman says its engineers "may become involved very early in the car development process", sometimes before cabin requirements are defined, and must sometimes present concepts within "a few days". Physical experiments are combined with numerical analysis to "tune" systems virtually before a prototype exists. Once the car is ready for test driving, an acoustics engineer fine-tunes the audio in the vehicle. — [IEEE Spectrum sponsored article (COMSOL/Harman), 2017-04-30](https://spectrum.ieee.org/virtually-tuning-topnotch-automotive-audio-systems)
- Details of Harman's simulation:
  - Built in COMSOL Multiphysics. The speaker is modelled as a rigid piston with a lumped-parameter model below 1 kHz.
  - Cabin geometry came from a 3D scan converted to a mesh using MATLAB.
  - Frequency-dependent absorption coefficients (windshield, floor, seats, headrests, roof, doors, instrument panel) were optimised until simulated SPL matched measured SPL.
  - Validation used a Mercedes-Benz ML with a speaker in a rigid enclosure near the driver's seat, measured with four sets of microphone arrays in the cabin.
  - A playback system lets an engineer "put headphones on" and compare simulated systems. Harman says listening tests showed this "can successfully replace in-situ listening". No accuracy figures are given. — [IEEE Spectrum/COMSOL, 2017](https://spectrum.ieee.org/virtually-tuning-topnotch-automotive-audio-systems)
- Mvoid, a sound-design and simulation firm near Stuttgart, sells cabin-acoustics simulation software to Mercedes, Bentley, BMW, Audi, Jaguar, Volvo and Harman. It models material acoustics, pressure distribution, reflections and speaker vibration. Bentley reported that its simulated results matched the real car with 70–75% accuracy. — [The Drive, 2018-08-31](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- Bowers & Wilkins says "work begins early in the vehicle life cycle". Its speakers are developed acoustically first, with industrial design applied afterwards. — [Bowers & Wilkins blog, 2022-01-06](https://www.bowerswilkins.com/blog/sound-lab/true-sound-in-motion)
- Meridian and JLR say the system is "designed into the vehicle from the earliest stage", with engineers from both companies working together from the outset. — [Sharp Magazine, 2026-08-12](https://sharpmagazine.com/2026/08/12/meridian-audio-inside-a-range-rover/)

**Timeline and team size**
- Harman/Lexus (Mark Levinson): 30–40 people (designers, engineers and specialists) develop each new system, and work can take as long as four years per new Lexus series. The work is done at Harman's Novi, Michigan facility. Source: Chris Ludwig, Harman chief engineer of acoustic systems, quoted in BEYOND magazine. — [Lexus Enthusiast, 2016-06-16](https://lexusenthusiast.com/2016/06/16/behind-the-scenes-developing-mark-levinson-audio-for-lexus-vehicles/)
- In a later Harman/Lexus release, acoustics engineer Savion Thompson describes the process as "months of vehicle study, lots of hand-made prototypes, simulations, measurements and presentations" (search-snippet only, via autoevolution). — [autoevolution](https://www.autoevolution.com/news/this-mark-levinson-surround-system-will-definitely-not-scratch-your-ears-191868.html); [Harman release](https://news.harman.com/releases/lexus-and-mark-levinson-celebrate-their-partnership-in-audio-excellence-on-world-music-day)
- Meridian says around eight engineers, including two designers and a supporting technician, work on any given audio system. During development they have fleet vehicles and "test rigs that simulate speaker positioning within the cabin" for tuning spatial algorithms (Jaguar F-Pace article; search-snippet only, fetch was blocked). — [The Absolute Sound](https://www.theabsolutesound.com/articles/meridian-audio-in-the-jaguar-f-pace-suv/)
- Bentley's audio team (Naim systems): three engineers plus one dedicated tuner. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- B&O (Aston Martin DB11, 13 speakers, 13-channel BeoCore amplifier): Greg Sikora, B&O automotive manager of acoustic systems engineering, said "It took around 400 hours to tune this system". The stages were static and dynamic assessments (subjective and objective), then analysis by an expert listening panel, then sign-off. — [Just Auto Q&A, 2016-06-20](https://www.just-auto.com/interview/bang-olufsen-on-developing-smart-audio-solutions-qa/)
- B&O's current automotive page repeats a "400+ hours" tuning figure (marketing claim; search-snippet only). — [Bang & Olufsen automotive](https://www.bang-olufsen.com/en/int/partners/corporate/automotive)
- Nissan says its audio sound-quality engineers work in-house and join early in vehicle development so the system fits each interior. No hours are given (search-snippet only). — [BusinessWire, 2025-04-30](https://www.businesswire.com/news/home/20250430662246/en)

**Production variants**
- Bose (2020 Corvette Stingray, Bose Performance Series: 14 speakers, 16-channel amplifier, 126 dB claimed): "Each vehicle configuration" was tuned separately, including hardtop on or off and convertible top up or down. Bose engineers tuned alongside GM test drivers at GM's proving grounds and on instrumented public-road drives. Mark Armitage (Bose Systems Engineering Manager): "Many hours were spent tuning on the road to make sure the system could properly adapt to any condition." — [Bose Automotive (undated page)](https://automotive.bose.com/winning-combination-bose-performance-series-new-corvette-stingray)
- Bentley Continental GT convertible: 20 speakers and eight "open-air" modes that raise bass by 2–3 dB. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- Bowers & Wilkins tunes each car model individually, not just each manufacturer. For example, a Volvo S90 is tuned differently from an XC90. — [B&W blog, 2022](https://www.bowerswilkins.com/blog/sound-lab/true-sound-in-motion)
- Burmester (Mercedes-Maybach Pullman): the tuning accounts for whether the glass partition is up or down, plus road, wind and engine noise at different speeds. — [Cool Hunting interview with Dieter Burmester, 2015-04-07](https://coolhunting.com/design/dieter-burmester-mercedes-maybach-pullman/)
- Bose says it tunes its engine-harmonic/active sound management algorithms per vehicle variant (cabin interior, powertrain, exhaust) (search-snippet only). — [Bose automotive technologies](https://www.bose.hk/en_hk/automotive/technologies.html)

### Inferences
- A plausible combined workflow:
  1. Concept and packaging study, including speaker locations and volumes.
  2. Simulation (FEM/BEM or ray tracing) with absorption tuned to match measurements.
  3. Virtual or auralized pre-tuning.
  4. Measurement of a mule or prototype car.
  5. Objective DSP tune with arrays at each seat.
  6. Weeks of subjective tuning, parked and on road or proving ground.
  7. Expert-panel or OEM sign-off.
  8. Re-tuning of each acoustically distinct variant.
- No single source documents this end to end. It is pieced together from Harman/COMSOL, B&O, Bose and Meridian material.
- 400 hours (B&O) is roughly 10 working weeks for one tuner, or a few weeks for a small team. That fits "weeks, not days" for the tuning phase, while the full program spans years (Harman/Lexus).
- Seat material, sunroof and trim-level variants are almost certainly handled the same way as roof and body variants (separate tune files). However, only roof and convertible configurations, and the Maybach partition, are explicitly documented.

### Gaps
- No public source gives the number of separate tune files per vehicle line, or explains how seat material (leather vs cloth) or a panoramic roof is handled. Expected, but undocumented.
- No published SAE or AES paper was found that describes a full OEM tuning gate process (milestones and sign-off criteria).
- The Harman/Bentley simulation accuracy claims (70–75%) are undefined: no metric is given.

---

## 2. In-cabin measurement methods (arrays, binaural/HATS, averaging, signals)

### Takeaway
The industry standard is a multi-microphone array at each seat's head position, typically 6 microphones spanning the "ear ellipse" of different occupant sizes. The arrays are power-averaged, and HATS or binaural heads are added for perceptual and spatial work. The AES automotive audio technical committee (TC-AA) has a white paper on in-car measurements. A GRAS engineer still wrote in 2026 that there is "still no universally accepted methodology for in-cabin acoustic testing."

### Cited Findings
**Arrays and HATS**
- GRAS hardware:
  - PR0004 AutoArray is "a six-microphone automotive microphone array".
  - PR0003 AutoArray is adjustable in height, angle and seat distance.
  - Array geometry follows the "ear ellipse" concept of Blind & Geddes (1984), covering differences in listener height and head position.
  - The 45BD AutoKEMAR is an automotive HATS that mounts to the seat (ISOFIX or strap) and can be used on dynamometers, test tracks and roads.
  - Binaural test headsets worn by people are also used, but have worse repeatability.
  - Quote: "there is still no universally accepted methodology for in-cabin acoustic testing." — [audioXpress, Santiago Rayes (GRAS), June 2026, web 2026-07-22](https://audioxpress.com/article/from-microphones-to-hats-understanding-in-car-acoustic-measurement-methodologies)
- The m-acoustics m|multimic uses six acoustically independent microphones. The vendor says spatial averaging matters most above about 500 Hz. Its array volume approximates the range of ear positions for people of different sizes (search-snippet only). — [m-acoustics](https://m-acoustics.de/microphone-array/)

**AES TC-AA white paper (Scribd copy, search-snippet only)**
- It prefers averaging pressure-squared (power averaging) across microphones.
- The overall C-weighted maximum level is based on the averaged response of all six microphones.
- As an alternative it mentions an 18-point map at the 5th, 50th and 95th percentile head locations.
- Verify against the original AES document. — [TC-AA white paper "in-car acoustic measurements v1.0" (Scribd copy)](https://www.scribd.com/document/843642380/TC-AA-white-paper-in-car-acoustic-measurements-v1-0-2)

**Other measurement findings**
- A 2026 AES Automotive conference paper by Listen Inc. on distortion audibility in vehicles reports that a six-microphone average can smear distortion features. Measurements were made at 90 dBA (search-snippet only; PDF text not extractable). — [Listen Inc., AES Automotive 2026](https://www.listeninc.com/wp/media/2026/07/Paper_AES_Automotive_2026_Distortion_Audibility_in_Vehicles.pdf)
- Harman's 2017 simulation validation used four sets of microphone arrays in the cabin to average SPL at each location. — [IEEE Spectrum/COMSOL, 2017](https://spectrum.ieee.org/virtually-tuning-topnotch-automotive-audio-systems)
- Patent literature describes dummy heads at several listening positions, at upper, centre and lower heights (search-snippet only; patent "Audio system phase equalization" US 9,049,533). — [USPTO](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/9049533)
- HEAD acoustics presented an AES 2026 paper titled "Shaping the In-Car Listening Experience: Perceptual Insights and Dynamic Evaluation Methods for Modern Automotive Audio". I could not extract the PDF text, so only the title is confirmed. — [HEAD acoustics abstract PDF](https://cdn.head-acoustics.com/fileadmin/data/global/Abstracts/Abstract-AES-2026-Shaping-the-In-Car-Listening-Experience-Perceptual-Insights-and-Dynamic-Evaluation-Methods-for-Modern-Automotive-Audio.pdf)
- An Institute of Acoustics paper discusses challenges in the subjective evaluation of spatial audio in cars (not fetched). — [IOA paper PDF](https://www.ioa.org.uk/system/files/publications/BI%20BACILA%20M%20ORITA%20FM%20FAZI%20CHALLENGES%20IN%20THE%20SUBJECTIVE%20EVALUATION%20OF%20SPATIAL%20AUDIO%20IN%20AUTOMOTIVE%20ENVIRONMENTS.pdf)

### Inferences
- Six microphones per seat, power-averaged, is the de facto default. A full 4–5 seat measurement therefore uses about 24–30 microphone positions, whether measured simultaneously or one seat at a time. Up to 18 points per seat is an option for mapping.
- Because the arrays are designed around the ear ellipse, tuning targets a head volume rather than a single point. This is a deliberate trade-off against the sharp nulls that a single microphone would pick up in the modal region.

### Gaps
- **Measurement signals:** no OEM or brand source states which excitation signal it uses (log sweep vs MLS vs pink noise), or whether tuning works from impulse responses or an RTA. Log-sine sweeps are standard in the measurement-software world (e.g. Listen SoundCheck, Klippel), but I found no OEM-specific citation.
- Exact TC-AA white paper contents (frequency range, levels, smoothing) could not be verified from the original.

---

## 3. Target curves (in-car "house curves", Harman/Olive/Welti research, bass and treble levels)

### Takeaway
The best published data on preferred in-car response is **Patrick Dennis (Nissan North America), "In-Vehicle Audio System Sound Quality Preference Study," AES Convention 139, Oct 2015, Paper 9393**. Listeners preferred on average **about +13 dB bass and about −2 dB treble relative to a flat response**, with large individual variation. Despite wide belief, **I found no published Olive/Welti (Harman) paper that defines an "in-car target curve".** Harman's published target-preference research covers in-room loudspeakers and headphones.

### Cited Findings
**Dennis, AES 139 (2015), Paper 9393**
- The in-vehicle system was first tuned similar to the response preferred for in-room loudspeakers, citing Olive et al.
- Across three music programs, listeners on average preferred about **+13 dB bass** and about **−2 dB treble** compared with a flat response.
- Preferred fader settings leaned rearward: about +3.5 dB for rear-deck and +2.6 dB for rear-door speakers. Balance stayed at 0 dB.
- Individual preferences varied significantly.
- These details come from search summaries of the AES record and a Scribd copy. Full text is paywalled. — [AES E-Library elib 17950](https://www.aes.org/e-lib/browse.cfm?elib=17950); [Scribd copy](https://www.scribd.com/document/610178006/17950)

**Related Harman research (not in-car)**
- Olive & Welti, "Factors That Influence Listeners' Preferred Bass and Treble Levels in Headphones," AES 139 (2015). Trained listeners and women preferred less bass and treble than untrained listeners and men. — [AES E-Library 17940](https://aes2.org/publications/elibrary-page/?id=17940)
- Olive, Welti & McMullin (AES 135, 2013): listeners preferred an in-room loudspeaker target with about 2 dB more bass and treble than the preferred headphone target. This is from a search summary; I did not confirm which AES e-lib page it maps to.
- A Harman loudspeaker bass-preference study reported preferred mean bass boosts of +11.2 dB for untrained listeners, +4.9 dB for trained listeners and +6.6 dB for all listeners. Individual preferences ranged over 17 dB (−3 to +14.1 dB). — [SoundStage! Access](https://soundstageaccess.com/index.php/feature-articles/1046-bass-how-much-is-enough)
- Harman says its benchmarking team uses double-blind testing to measure listener opinion objectively. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)

**Brand targets (all marketing claims)**
- Meridian: preserve recording detail, clarity at all frequencies and a convincing sense of space. — [Sharp Magazine, 2026](https://sharpmagazine.com/2026/08/12/meridian-audio-inside-a-range-rover/)
- Bowers & Wilkins: "True Sound", meaning "as the artist intended". — [B&W blog, 2022](https://www.bowerswilkins.com/blog/sound-lab/true-sound-in-motion)
- Bentley/Naim engineers favour accurate, natural bass over loud, one-note bass. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)

### Inferences
- In-car preferred bass (about +13 dB in Dennis 2015) appears larger than in-room loudspeaker preferences, which vary with taste and training [Olive2013]; the "+5 to +11 dB" range once quoted here could not be confirmed from the abstract. Road noise masking, the static/parked test context and cabin expectations may all contribute. This is an inference; the paper's discussion was not read in full.
- The "Harman in-car target" often quoted on forums is probably an extrapolation of Harman's in-room or headphone targets, or of Dennis's Nissan study, not a published Harman automotive curve. Treat claims otherwise as unverified.

### Gaps
- No brand (Harman, Bose, B&O, Burmester, Meridian, Sony, etc.) publishes its in-car target curve, shelf frequencies or tilt values.
- I could not confirm the shelf corner frequencies or exact shape used in Dennis (2015).
- No source found compares targets quantitatively across brands.

---

## 4. Cabin acoustics (cabin gain, modes, reflections, seat asymmetry) and how they are corrected

### Takeaway
Car cabins are small, reflective and asymmetric, and no seat is centred between the speakers. Below the first longitudinal mode the sealed cabin pressurises: in theory a +12 dB/octave rise, in practice often about 8–9 dB/octave in measurements. The corner is roughly where the longest cabin dimension equals half a wavelength (often quoted as around 60–80 Hz). Correction relies on DSP (EQ, delay, steering) and seat-specific tuning. Engineering sources on cabin gain are mostly hobbyist or physics write-ups rather than OEM documents.

### Cited Findings
- John Murphy (True Audio) explains the cavity effect: a closed-box woofer pressurises a well-sealed cabin. The ideal 12 dB/octave rise from cabin gain compensates the box's 12 dB/octave roll-off. The corner frequency is set by the cabin's major dimension. — [True Audio (J. Murphy), updated 2024-01-27](https://www.trueaudio.com/post_001.htm)
- Forum measurements put real-world cabin gain at about 8–9 dB/octave rather than 12, with the corner near half a wavelength of the longest dimension ("around 80 Hz" in small cars). These are hobbyist claims. — [diyAudio thread](https://www.diyaudio.com/community/threads/cabin-gain-in-a-ford-explorer.56719)
- A COMSOL car-cabin model shows that low-frequency peaks and dips coincide with computed cabin eigenfrequencies (modes). — [COMSOL model doc](https://doc.comsol.com/6.3/doc/com.comsol.help.models.aco.car_cabin_acoustics/models.aco.car_cabin_acoustics.pdf)
- An SAE paper notes that complex interior geometry makes low-frequency mode calculation "almost impossible", so measured cabin gain is used in practice (search-snippet only). — [SAE 950181](https://saemobilus.sae.org/content/950181)
- Harman's Chris Ludwig calls the car "an extremely challenging environment" with a small cabin, many reflective surfaces and difficulty placing listeners in the "sweet spot". — [Lexus Enthusiast, 2016](https://lexusenthusiast.com/2016/06/16/behind-the-scenes-developing-mark-levinson-audio-for-lexus-vehicles/)
- Meridian: engineers know where people sit and tune across all seats, because cabins have many reflective surfaces and speakers are rarely in ideal positions (search-snippet only). — [Range Rover/Meridian](https://www.rangerover.com/en-us/explore/range-rover-chapters/meridian-sound-system.html)

**Hardware choices that address reflections and bass**
- Volvo/B&W puts a "tweeter-on-top" on the dashboard so high frequencies are aimed at listeners rather than bounced off the windshield. A free-air subwoofer built into the body uses the cabin volume for bass. — [The Drive, 2016-09-14](https://www.thedrive.com/article/4859/a-rolling-concert-hall)
- McLaren/B&W integrates the subwoofers into the carbon-fibre tub for stiffer mounting and less distortion. — [B&W blog, 2022](https://www.bowerswilkins.com/blog/sound-lab/true-sound-in-motion)
- Corvette/Bose uses two 10-inch woofers in the lower doors, with the door cavities ported as enclosures and no bass box. The asymmetric cockpit and the mid-engine behind the occupants were cited as challenges. — [Bose Automotive](https://automotive.bose.com/winning-combination-bose-performance-series-new-corvette-stingray)
- Bentley says its DSP steers music to occupants with "precision down to 5 mm" (marketing claim). Its subwoofers sit in the floor near the driver. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- Volvo S90 (Dirac software): sound can be focused on a specific seat or spread across the cabin. — [The Drive, 2016](https://www.thedrive.com/article/4859/a-rolling-concert-hall)

### Inferences
- Large measured bass gain from the cabin is part of why a +13 dB bass preference (section 3) is physically achievable without huge amplifier power.
- Seat asymmetry is handled through per-seat or "driver / all seats / rear" focus presets (Volvo, Bose Centerpoint and Advanced Staging) rather than one global tune.

### Gaps
- No OEM document explains how multiple subwoofers are used for cabin mode management in cars, for example Welti-style multi-sub optimisation. Todd Welti's room multi-sub work is well known, but I found no automotive application paper in this session.
- No public data on glass-reflection treatment beyond speaker aiming.

---

## 5. Objective tuning steps (crossovers, levels, delay, EQ, phase, loudness and noise compensation)

### Takeaway
Public OEM sources confirm time alignment, speed-dependent EQ and volume, and microphone-based noise compensation (Bose AudioPilot, Burmester). They give almost no numbers for crossover points, EQ band counts or phase-alignment procedures. Those details stay proprietary.

### Cited Findings
**Alignment and DSP**
- Panasonic Automotive (Acura ELS Studio 3D, 16 speakers, 710 W) aligns tweeters, midranges and overhead speakers so that sound arrives at the ear at the same time (Mark Ziemba, audio systems manager). — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- Bentley's equaliser adjusts with each step up in speed. Its modes include "classical" (reduced harshness, active bass boost against engine and road noise), "spoken word", Bluetooth/digital-media enhancement, and an "enhanced" dealer-demo mode that boosts bass and treble. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- Burmester/Maybach: tuning was done with a computer and DSP. Adjustments for road, wind and engine noise at different speeds are "burned into the system" and applied in real time, based on microphones placed throughout the car. — [Cool Hunting, 2015](https://coolhunting.com/design/dieter-burmester-mercedes-maybach-pullman/)

**Bose AudioPilot (noise compensation)**
- A cabin microphone monitors sustained background noise. Bose DSP separates the music from the noise and continuously changes equalisation, not just volume.
- Bose contrasts it with simple speed-compensated volume. Owner manuals say it is most effective at low volume settings, with little or no adjustment at high volume.
- It is not active noise cancellation, although some consumer articles call it that.
- Sources: GM owner manuals and forum quotes of Bose's site (secondhand). — [2009 Corvette manual (ManualOwl)](https://www.manualowl.com/am/Chevrolet/2009-Corvette/Manual/435?page=223); [Rennlist forum](https://rennlist.com/forums/997-forum/202432-audiopilot-on-bose.html); [autotrends](https://autotrends.org/speed-compensated-volume/)
- AudioPilot 2 on the Corvette uses cabin-noise microphones in the upper rear doors. AudioPilot 2, Centerpoint 2 and Advanced Staging were each customised for the Corvette's cabin and driving dynamics. — [Bose Automotive](https://automotive.bose.com/winning-combination-bose-performance-series-new-corvette-stingray)
- Speed-compensated volume (SCV) is a separate function from AudioPilot and raises volume with vehicle speed. Some Bose-equipped GM cars have both. — [autotrends](https://autotrends.org/speed-compensated-volume/)

### Inferences
- Noise-dependent processing is itself a tuning deliverable, tuned on road or proving ground (Bose Corvette, Burmester). That explains the long on-road phase and the "thousands of kilometres" quoted by Burmester.

### Gaps
- No OEM or brand source gives crossover frequencies, slopes, EQ band counts, FIR vs IIR choice, or the sub-to-mid phase alignment procedure. Aftermarket guides cover these, but they are outside this OEM-focused scope.
- No primary Bose technical document on AudioPilot's algorithm was fetched.
- Harman's own signal-processing features were not researched this session (Clari-Fi compressed-audio restoration, QuantumLogic Surround, Lexicon "Logic7"). I found no primary source for them, so no claims are made.

---

## 6. Subjective tuning (golden ears, reference tracks, panels, duration, iteration)

### Takeaway
Subjective listening is described consistently as the final authority. Brands mention dedicated tuners, expert panels and on-road sessions. Durations run to "hundreds of hours" (B&O: about 400 hours, 2016). Named tuners and reference material are mentioned only anecdotally.

### Cited Findings
**Named tuners and reference material**
- Harman's Natan Budiono (Senior Principal Acoustic Engineer) "tune[s] car audio systems daily" and helped tune the Mark Levinson Sonic Signature for Lexus. He also competes in car-audio Sound Quality competitions judged on tonal balance, soundstage, imaging, ambience, linearity, system noise and ergonomics. — [Harman blog, 2018-03-09](https://news.harman.com/blog/car-audio-champion-a-q-a-with-harmans-natan-budiono)
- Acura/Panasonic used Grammy-winning producer Elliot Scheiner to validate the system with his own reference recordings, including Steely Dan's *Aja* and *Gaucho*. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)

**Listening process and duration**
- Bentley's team spends hours listening to each system at different speeds, in repeated trials. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- B&O/Aston Martin: about 400 hours of tuning, static and dynamic (driving) assessments, then expert panel review and sign-off. — [Just Auto, 2016](https://www.just-auto.com/interview/bang-olufsen-on-developing-smart-audio-solutions-qa/)
- Burmester: "many hours" of listening and tuning, plus thousands of kilometres of driving. Customers can specify preferred genres for a final pre-delivery tune, a Maybach-specific service. — [Cool Hunting, 2015](https://coolhunting.com/design/dieter-burmester-mercedes-maybach-pullman/)
- Land Rover/Meridian: the final sign-off for every system is "done by ear" with a broad, multi-genre playlist (search-snippet only). Meridian automotive engineer Samuel Smith is a former drummer who studied music and sound recording. — [Range Rover/Meridian](https://www.rangerover.com/en-us/explore/range-rover-chapters/meridian-sound-system.html)
- Bowers & Wilkins: the same acoustic engineers who tune its home products tune every car, now based at Southwater Research & Engineering in the UK. Many are musicians. — [B&W blog, 2022](https://www.bowerswilkins.com/blog/sound-lab/true-sound-in-motion)
- Bose/Corvette: "Many hours" of on-road tuning with GM test drivers (Mark Armitage). Tobe Barksdale is Bose Automotive's Chief Audio Engineer. — [Bose Automotive](https://automotive.bose.com/winning-combination-bose-performance-series-new-corvette-stingray)
- Bose/Cadillac (older Seville program): four engineers worked late fine-tuning for a demonstration (search-snippet only). — [Design News](https://www.designnews.com/design-software/concert-hall-in-a-cadillac)
- An older Mark Levinson marketing description of the 2001 Lexus LS 430 claimed that engineers "spent thousands of hours in prototype vehicles". This is quoted secondhand on a forum and unverified. — [ClubLexus forum](https://www.clublexus.com/forums/ls-3rd-gen-2001-2006/512589-getting-rid-of-mark-levinson-system-2.html)
- Mvoid's Alfred Svobodnik: simulation and measurement are used partly to reduce reliance on individual listeners' opinions. An overpowered speaker sounds "stressed", both spectrally and spatially. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)

### Inferences
- The typical pattern is a small core team (1–3 tuners, with about 8 engineers on the wider system team), hundreds of hours of tuning, both static and driving sessions, and a separate panel or OEM sign-off. Hour figures are brand-supplied and unaudited, so treat them as marketing-adjacent.

### Gaps
- No published listening-panel sizes, rating scales or statistical sign-off criteria from any OEM or brand.
- No reference-track lists from Harman, Bose, B&O, Burmester or Meridian, apart from the Acura/Scheiner anecdote.
- No interviews were found for Sony, Dynaudio (VW/Volvo history), Focal (Peugeot/Renault), Naim (Bentley beyond team size), Sonus faber (Maserati), Revel (Lincoln) or Lexicon (Hyundai/Genesis) tuners. Time ran out for these.

---

## 7. Brand-specific philosophies and public details

### Takeaway
Most brand "philosophy" material is marketing. The concrete, verifiable details are mostly hardware and features: B&W tweeter-on-top and Diamond domes, Volvo/Dirac concert-hall modes, Bose AudioPilot/Centerpoint, B&O 400-hour tuning, Burmester partition and noise tuning, Meridian's around-8-engineer team.

### Cited Findings
**Bowers & Wilkins**
- BMW Diamond Surround (first in the 7 Series, 2015) uses Diamond Dome tweeters derived from the 800 Series.
- Volvo and McLaren use Tweeter-on-Top and Continuum midranges.
- Partners: BMW, Volvo, Maserati, McLaren, Polestar.
- Volvo sound modes recreate Gothenburg Concert Hall and the Nefertiti Jazz Club. — [B&W blog, 2022](https://www.bowerswilkins.com/blog/sound-lab/true-sound-in-motion)

**Volvo**
- Volvo engineers used Dirac Research software to map Gothenburg Concert Hall's acoustics for the S90 (19 speakers). — [The Drive, 2016](https://www.thedrive.com/article/4859/a-rolling-concert-hall)
- The XC90 press release says the software recreates the hall's acoustic qualities. — [Volvo Cars press release](https://www.volvocars.com/us/media/press-releases/94EEFDDDA0DD503B/)

**Harman**
- Harman measures world-class venues to build DSP algorithms that simulate those spaces. In-cabin microphones sense interior activity (Brad Hamme, senior manager of acoustic engineering). — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)
- The IEEE Spectrum (2017) article described Harman as supplying premium audio to more than 80% of the world's luxury cars (marketing claim). — [IEEE Spectrum/COMSOL, 2017](https://spectrum.ieee.org/virtually-tuning-topnotch-automotive-audio-systems)
- Harman's 2025 release says more than 50 million vehicles on the road carry Harman audio and connected-car systems. — [BusinessWire, 2025](https://www.businesswire.com/news/home/20250923135384/en)

**Burmester**
- Philosophy is emotional engagement ("goosebumps and tears"), with a musician-led tuning approach. — [Cool Hunting, 2015](https://coolhunting.com/design/dieter-burmester-mercedes-maybach-pullman/)

**Meridian**
- A perception-first approach, designed in from the start. JLR partnership covers Range Rover, Defender, Discovery and Jaguar and extends to JLR's next all-electric architectures. John Buchanan is Meridian CEO. — [Sharp Magazine, 2026](https://sharpmagazine.com/2026/08/12/meridian-audio-inside-a-range-rover/)
- Every Meridian sound mode for AVATR has bespoke tuning (search-snippet only). — [autoevtimes](https://autoevtimes.com/meridian-engineers-immersive-audio-experience-for-avatrs-new-luxury-sedan/)

**Bose**
- Bose engineers work with each automaker's program team to meet vehicle-specific targets (search-snippet only). Its feature set includes AudioPilot, Centerpoint (upmixing) and Advanced Staging. — [Bose Automotive](https://automotive.bose.com/winning-combination-bose-performance-series-new-corvette-stingray)

**Consumer context**
- IHS Markit: U.S. buyers would pay $573 on average for premium audio, and 81% say a branded audio system influences purchase. — [The Drive, 2018](https://www.thedrive.com/tech/23076/automakers-and-audio-companies-are-pushing-in-car-music-technology-farther-than-ever)

### Inferences
- A brand label often covers drivers, amplifier and tuning, but the actual tuning engineers may be the supplier's (Harman for Mark Levinson, Revel and B&O automotive) rather than the hi-fi company's own staff.
- Bowers & Wilkins says its own Southwater engineers tune its cars, which differs from the Harman-licensed model. The relationship may evolve after Harman's 2025 purchase of Sound United.

### Gaps
- Not covered by sources this session:
  - Mark Levinson Clari-Fi technical details
  - Revel/Lincoln tuning details
  - Dynaudio's VW/Volvo history (Dynaudio Confidence in VW; Volvo pre-2015)
  - Focal, Naim, Sonus faber, Sony, Lexicon
- Whether B&O's automotive tuning is still done by Harman staff in 2026 was not verified.
- No source gives brand-specific target-curve differences.
