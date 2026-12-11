# Spatial Audio Processing in Cars: Upmixing, Immersive Audio, and Seat-Specific / Sound-Zone Tuning

Research notes compiled 2026-12-11. Labels used: **[MKT]** = manufacturer or marketing claim, not independently verified. **[TECH]** = technically documented (patent, peer-reviewed paper, or detailed engineering description). **[PRESS]** = press or enthusiast reporting. Dates are given where the source is older than about 2024.

---

## Q1. Upmixing algorithms (Logic7, QuantumLogic, Bose Centerpoint, Dolby Atmos, Sony 360RA, Dirac Virtuo, Meridian Trifield, Burmester, B&O, Clari-Fi): how they extract center, ambience and height, and what each speaker gets

### Takeaway
Every documented in-car upmixer follows the same basic method. The stereo (or multichannel) signal is split into a **direct/primary part** (correlated, localizable sources whose direction can be estimated from L/R level and phase differences) and an **ambient/reverberant part** (decorrelated content). Direct content is steered to the center and to front speakers according to its estimated angle. Ambient and reverberant content goes to surround and height speakers. The best technical documentation is for Harman/Lexicon (Griesinger's Logic 7 patents, and QuantumLogic's object-and-reverb extraction) and for Bose's center-extraction patents. Dirac, Sony, Burmester, B&O and Meridian publish only marketing-level descriptions. Native Dolby Atmos in cars renders object-based content directly and is explicitly *not* an upmix. Clari-Fi is a separate stage that restores lossy-compressed audio and does no spatial work.

### Cited Findings

**Harman / Lexicon Logic 7 (the predecessor matrix steering logic)** [TECH]
- US 5,796,844 was granted 1998-08-18 to David H. Griesinger, assigned to Lexicon, titled "Multichannel active matrix sound reproduction with maximum lateral separation." Its claims describe a decoder that derives **left-right and center-surround steering signals** and uses them to control **variable matrix coefficients**. In other words, it is an active matrix decoder steered by direction estimates. — [uspto.report US5796844](https://uspto.report/patent/grant/5796844)
- Later Harman-assigned continuations, US 6,697,491 (filed 1998) and US 7,107,211 (2006), "5-2-5 matrix encoder and decoder system," call the decoders built on this work "Logic 7" decoders. — [Google Patents US6697491](https://patents.google.com/patent/US6697491); [Justia US7107211](https://patents.justia.com/patent/7107211)
- Related Harman/Lexicon patent: US 7,035,413, "Dynamic spectral matrix surround system" (title only seen). It suggests a later move from wideband to frequency-dependent steering. — [Google Patents US7035413](https://patents.google.com/patent/US7035413)
- None of these patent search results mention automotive use explicitly. The link between Logic 7 and in-car systems (historically Lexicon in Lexus, Rolls-Royce/BMW, Hyundai/Kia) comes from Harman's ownership and product branding, not from the patents. — [uspto.report US5796844](https://uspto.report/patent/grant/5796844)

**Harman QuantumLogic / QuantumLogic Immersion (QLI)** [TECH-light, mostly MKT]
- HARMAN's help page for the Lexicon QLI-32 (a cinema processor using the same QuantumLogic technology) says it accepts mono, stereo, 5.1 or 7.1 and outputs up to 32 channels. It "analyzes the audio mix in order to identify its unique properties," such as reverb and sound objects, using "proprietary extraction technologies." — [HARMAN Help Center: How Lexicon QuantumLogic Immersion works](https://harman.helpjuice.com/en_US/how-lexicon-quantumlogic-immersion-works)
- **Signal routing as HARMAN describes it:** the processor determines the location and movement of each sound object (a voice, an instrument, a race car) and reinforces those objects through additional independent surround speakers for smoother movement. **Extracted reverb drives the height channels** to recreate the acoustic space of the original recording. The page does not describe center routing. — [HARMAN Help Center](https://harman.helpjuice.com/en_US/how-lexicon-quantumlogic-immersion-works)
- QLI places identified sound objects in the sound stage "without adding elements to the original mix." — [Soundtech UK QLI-32 product page](https://soundtech.co.uk/professional-audio/lexicon/cinema/qli-32); [Soundtech press release](https://www.soundtech.co.uk/harmans-lexicon-qli-32-quantum-logic-immersion-processor-for-cin/)
- [PRESS, enthusiast] A 2011 forum account of the earlier QuantumLogic Surround says the extracted streams **sum back to the original track** (the decomposition is reversible). This is not official documentation. — [WhatsBestForum post](https://www.whatsbestforum.com/goto/post?id=66861)
- In cars, Mark Levinson's QuantumLogic Surround (Lexus) is described as upmixing stereo into a multichannel surround field. One owner-oriented source calls it "not true surround sound like a DVD-Audio track" but effective. — [Ken Shaw Lexus](https://www.kenshawlexus.com/mark-levinson-sound-system-lexus-vehicles/) [PRESS/dealer]
- Feature availability varies by trim. A UX 300e review notes that the standard system cannot select surround or Clari-Fi. — [L&B Tech Reviews, Lexus UX 300e](https://www.lbtechreviews.com/test/lexus-ux-300e-with-mark-levinson-sound-system)

**Mark Levinson / Harman Clari-Fi (restoration, not spatial)** [MKT]
- Clari-Fi analyzes lossy-compressed sources (streaming, YouTube) and reconstructs data lost in compression to restore clarity and detail. It runs ahead of the spatial processing and does no upmixing itself. — [Ken Shaw Lexus](https://www.kenshawlexus.com/mark-levinson-sound-system-lexus-vehicles/)

**Bose center extraction / Centerpoint** [TECH for the patents; how they map to the "Centerpoint" product name is unconfirmed]
- US 8,620,006 B2, "Center channel rendering" (Bose; inventors Berardi, Lehnert, Torio; filed 2009-05-13, granted 2013-12-31), splits center content into two parts. A **dialogue channel** (about 150 Hz to 5 kHz) is extracted by speech-band band-pass filtering, inter-channel correlation analysis, or speech-pattern detection. A **center music channel** (about 50 Hz to 9 kHz) comes from a center extractor that also outputs **modified L′ and R′** (the center is removed from the sides). Dialogue is radiated with a highly directional pattern, under about 120° between the −6 dB points in the speech band. Center music uses a wider, more diffuse pattern. With no dedicated center speaker, center music is summed back into L/R. The patent cites US 2005/0271215, US 7,016,501 and US 6,928,169 for the extraction details. Its text is home-theater oriented and does not discuss vehicles. — [Google Patents US8620006](https://patents.google.com/patent/US8620006)
- Bose earlier filed a stereo-upmixing "audio signal enhancing device" (filed 2010-10-21, granted 2014). I did not confirm its number. — [Justia class 381/27 list](https://patents.justia.com/patents-by-us-classification/381/27?page=2)
- Bose says Centerpoint Surround Sound "delivers an immersive audio experience," and it was demonstrated in the Porsche Macan (14 individually driven Bose speakers) at CES 2025. — [Bose Automotive CES 2025](https://automotive.bose.com/news-stories/bringing-immersive-car-audio-experiences-ces-2025) [MKT]
- Other center-extraction patents, for context: US 11,445,320 has a center extraction unit that extracts a center signal from L and R, with claims covering two adjacent car seats (assignee not confirmed). STMicroelectronics' US 8,705,769 covers 2-to-3 channel upmixing for center derivation. US 9,820,073 B1 is titled "Extracting a common signal from multiple audio signals" (assignee not confirmed). — [uspto.report US11445320](https://uspto.report/patent/grant/11,445,320); [US8705769 PDF](https://patentimages.storage.googleapis.com/49/63/f1/98d0d46823a983/US8705769.pdf); [Google Patents US9820073](https://patents.google.com/patent/US9820073)

**Dolby Atmos in cars** [MKT plus press]
- Lucid Air was the first vehicle with integrated Dolby Atmos (announced 2021-03-17). Its 21-speaker "Surreal Sound" system has front, rear, side and **height** speakers and was tuned against Capitol Records Studio C as a reference. Atmos is also used for directional safety cues, for example a blind-spot warning that comes from the side of the hidden car and a turn-signal sound from the indicated side. (2021 sources; the spec may have changed.) — [Dolby press release](https://news.dolby.com/en-WW/197447-lucid-air-is-the-world-s-first-vehicle-to-integrate-dolby-atmos/); [Electrek 2021](https://electrek.co/2021/03/17/lucid-air-will-be-the-worlds-first-vehicle-to-integrate-dolby-atmos/); [Pocket-lint](https://www.pocket-lint.com/cars/news/dolby/156194-dolby-atmos-is-bringing-immersive-audio-to-cars-adds-directional-driver-warnings/)
- Mercedes-Benz: Atmos is available in the S-Class, EQE, EQS and Maybach and is integrated into the Burmester 4D and 3D Surround systems. It requires an Apple Music, Amazon Music or Audible connection in MBUX. — [BGR](https://bgr.com/2184580/cars-support-dolby-atmos-audio); [Dolby / Mercedes announcement](https://news.dolby.com/en-WW/203864-mercedes-benz-ag-gears-up-to-bring-dolby-atmos-music-experience-to-its-cars/)
- Dolby's current consumer "Atmos for cars" page lists BMW 7 Series (up to 36 B&W Diamond speakers), Mercedes S-Class and Maybach, Audi Q8, A8 and e-tron GT (select models from July 2025), Cadillac 2025 OPTIQ, the 2026 EV lineup and the 2026 Escalade, the Pioneer SPHERA aftermarket system, and upcoming Android Auto Atmos support. Its only rendering claim is that Atmos "intelligently adapts to every seat in your car" [MKT]. It gives no technical detail. — [Dolby Atmos in Cars](https://www.dolby.com/en-gb/dolby-atmos-for-cars/)
- A Dolby newsroom item says about 30 car brands have adopted Dolby audio experiences. — [Dolby newsroom: 30 car brands](https://news.dolby.com/en-WW/254151-dolby-revolutionizes-entertainment-on-four-wheels-30-car-brands-embrace-immersive-audio-experiences/)
- Rivian is listed among Atmos brands, via Apple Music. — [BGR](https://bgr.com/2184580/cars-support-dolby-atmos-audio) [PRESS]
- Dolby stresses that its in-car solution "isn't just about boosting or up-mixing stereo tracks." It renders native Atmos content. Separately, Audioholics notes that systems upmixing stereo deliver "an enhanced mix of stereo signal being routed through multiple speakers, not genuine surround." — [Dolby Professional: Volvo](https://professional.dolby.com/en-in/music/dolby-atmos-for-cars/volvo/); [Audioholics](https://www.audioholics.com/news/atmos-cinemo)
- Bose's CES 2025 GMC Yukon Denali concept combined PSR with Dolby Atmos and works "with or without overhead speakers." This implies Atmos height objects can be virtualized onto ear-level and near-field speakers. — [Bose Automotive CES 2025](https://automotive.bose.com/news-stories/bringing-immersive-car-audio-experiences-ces-2025) [MKT]

**Sony 360 Reality Audio / 360 Auto Acoustics** [MKT]
- Sony's automotive page describes "360 Auto Acoustics Cabin," a 3D cabin sound field that plays 360 Reality Audio and Dolby Atmos natively and **upmixes ordinary stereo into 3D**. — [Sony automotive](https://www.sony.co.jp/en/Products/automotive/)
- AFEELA 1 (Sony Honda Mobility): a December 2025 report says all 20 cabin speakers except the seat speakers are used for 360-degree sound, using newly developed drivers. The same site also shows a "'Sony Car' canceled" headline, so the program's status as of Dec 2026 **needs verification**. — [CE Outlook, 2025-12-10](https://www.ceoutlook.com/2025/12/10/audio-system-in-sony-car-afeela1-revealed/)

**Dirac Virtuo** [MKT]
- Dirac's upmixer debuted at CES 2022 as part of Dirac Virtuo. It "analyzes source content and splits into component parts with different spatial attributes," then generates a multichannel version for the car's speakers. Dirac describes the algorithms as patent-pending and designed to minimize artifacts. The upgraded Virtuo debuted at the AES Automotive Audio Conference, June 8–10, 2022, in Detroit. — [AudioXpress](https://audioxpress.com/news/dirac-introduces-upmixing-technology-for-transforming-stereo-content-into-immersive-multichannel-audio); [AudioXpress, upgraded Virtuo](https://audioxpress.com/news/dirac-launches-upgraded-version-of-its-dirac-virtuo-solution-for-the-automotive-market)
- A 2023 "Dynamic Spatial" upmixer was shown at IAA Mobility 2023 and bundled into Dirac's "Intelligent Audio Platform." — [Dirac press, IAA 2023](https://www.dirac.com/press/dirac-showcases-a-new-paradigm-in-immersive-automotive-audio-at-iaa-mobility-show); [Audioholics](https://www.audioholics.com/news/dirac-cars)

**Burmester (Mercedes)** [MKT/PRESS]
- The top Burmester tier in the S-Class is the "High-End 3D Surround" system: **24 speakers, 24 amplifier channels** (older autoevolution article, about 10 years old). The Burmester 4D and 3D systems integrate with MBUX and Atmos in the Maybach, EQS, EQE and S-Class. — [autoevolution](https://www.autoevolution.com/news/these-are-the-most-exquisite-audio-systems-optionally-available-in-cars-112409.html); [BGR](https://bgr.com/2184580/cars-support-dolby-atmos-audio)

**Bowers & Wilkins (BMW, Volvo)** [MKT]
- Volvo EX90 B&W: 25 speakers, 1,610 W, including 4 aluminium **headrest** speakers and **4 "3D" (overhead) speakers**. Standard audio is a 14-speaker Bose system. — [B&W: Volvo](https://www.bowerswilkins.com/en/about-us/collaborations/volvo.html); [Volvo Cars media](https://www.media.volvocars.com/global/en-gb/media/pressreleases/311889/immersive-sound-and-premium-design-come-together-in-the-new-volvo-ex90-all-electric-suv); [Bose: Volvo EX90](https://automotive.bose.com/vehicles/volvo/ex90)
- BMW 7 Series: the standard B&W system has up to 18 speakers and 655 W. The optional **Diamond** system has up to **36 speakers and 1,965 W** and is Atmos-capable. — [Yahoo Autos](https://autos.yahoo.com/new-vehicles-and-reviews/articles/bmw-dolby-atmos-friendly-7-082747350.html); [B&W: BMW](https://www.bowerswilkins.com/en-us/about-us/collaborations/bmw.html); [Dolby Atmos in Cars](https://www.dolby.com/en-gb/dolby-atmos-for-cars/)

**Academic/alternative upmix approaches** [TECH]
- IRCAM describes HSR (a hybrid spatial-rendering approach) as a stereo upmix for multi-speaker systems, conceptually related to primary/ambient decomposition. It is useful background but is not the method used by any car OEM. — [IRCAM forum article](https://forum.ircam.fr/article/detail/on-the-use-of-an-hsr-as-an-upmix-solution-for-stereo-reproduction-on-multi-speaker-systems/)

### Inferences
- The shared architecture across vendors is as follows. (1) Time-frequency analysis, either STFT or a filterbank (Lexicon's move from the wideband Logic 7 to a "dynamic spectral matrix" points to per-band steering). (2) Per-band estimation of inter-channel correlation and level or phase difference, giving a **direction** and a **direct-to-ambient ratio**. (3) Direct components are panned to the nearest real speakers, so center-panned content goes to the center speaker and is removed from L/R, as in Bose's L′/R′. (4) Ambient or decorrelated components, often further decorrelated, go to the surround, rear and side speakers. (5) Reverberant tails go to the height speakers (stated explicitly by HARMAN for QLI). This inference rests on the HARMAN, Bose and Dirac descriptions above plus standard primary-ambient decomposition literature. The details of any specific automotive implementation are proprietary.
- Feeds by speaker type, synthesized from the sources: **center** gets extracted, highly correlated content (vocals and dialogue, often band-limited to about 150 Hz–5 kHz for dialogue or about 50 Hz–9 kHz for music, per Bose's patent). **Front L/R** get the residual direct content. **Surrounds and rears** get steered objects plus ambience. **Heights** get reverb and ambience (HARMAN) or Atmos height objects. **Headrests** get near-field direct or virtualized content and zone-specific content (see Q4). **Subwoofer** gets low-frequency content, usually summed mono.
- Clari-Fi is a front-end restoration stage and should not be grouped with the spatial upmixers.
- "Atmos in cars" covers two different things: native object-based rendering of Atmos streams (Apple Music, Amazon Music, Tidal), and the OEM's own upmixer handling stereo sources. The OEM upmixer is usually a supplier algorithm (Harman, Bose, Dirac, Sony) and not a Dolby one, given that Dolby says its car solution is not about upmixing.

### Gaps
- No primary technical source was found for **Meridian Trifield / Trifield 3D** (Jaguar Land Rover, Kia/Hyundai Genesis-era), **B&O 3D sound** (Audi), **Burmester 4D**'s seat-integrated exciters, or **Bose Centerpoint 2 / SoundStage** algorithms. I found no confirmed mapping between the "Centerpoint" product name and a specific Bose patent.
- I found no technical description of how Mercedes, BMW, Volvo or Rivian route stereo sources when Atmos is on (whether they upmix or play stereo as-is).
- QuantumLogic's in-car "On Stage" vs. "Audience" presets (which I recall from Lexus and Mark Levinson manuals) were not documented in any source I retrieved.
- The AFEELA status in December 2026 is unclear: the launch report conflicts with a "canceled" headline.

---

## Q2. How the center speaker creates a centered image for both driver and passenger, and how Driver / All Seats / Rear presets change delays and EQ

### Takeaway
The core problem is that each front occupant sits much closer to one door speaker than the other. The precedence effect pulls a phantom center toward the nearer speaker, so a stereo phantom center cannot sit in front of both seats at once. Real systems handle this in three ways. They put extracted center content on a **real dash-center speaker**. They optionally create **per-seat phantom images** with independently set level and delay for the left and right dash speakers. They **delay rear speakers** so front occupants hear the center from the front first (Bose patent). "Driver" presets time-align and EQ every channel to the driver's head. "All seats" presets drop the single-seat delay alignment in favor of balanced level and timing across seats.

### Cited Findings
- Bose US 7,561,706, "Reproducing center channel information in a vehicle multichannel audio system" (inventors Holmi, Greenberger, Prager, Torio; filed 2004-05-04, granted 2009-07-14; now expired) [TECH]:
  - The layout has a dash-center speaker (211), left and right dash speakers (212 and 213), and a center-mounted speaker (201) for the rear seats.
  - The center can go only to the dash-center speaker, so it is localized at that speaker. Alternatively, it can also go to 212 and 213 "to create a phantom image of the center channel information" displaced left and right for the driver and passenger.
  - "Delay can be added to the center channel signal applied to speaker 201" (the rear center), "to ensure that center channel information arrives in front seats ... first from speaker 211," so the front image is not pulled rearward.
  - Side effect: that delay shifts the rear-seat phantom image toward rear speakers 202 and 203. This is compensated by **reducing level to 202/203, adding delay to them, or both**. This is an explicit multi-seat compromise.
  - If dash geometry is asymmetric, the level and delay to 212 and 213 are set independently.
  - The patent describes directional arrays effective from about 200 Hz to 1.5 kHz, with element spacing of about 4.5 in for control up to 1.5 kHz and about 7 in for control up to 1 kHz. It also describes elevation EQ (a peak near 5.7 kHz and a dip near 11 kHz for ±45° elevation change, in the 4–14 kHz region) to shift the perceived image height from low-mounted speakers.
  - — [Google Patents US7561706](https://patents.google.com/patent/US7561706B2/en)
- Bose US 8,620,006 radiates extracted dialogue/center from a **narrow-directivity** array (under about 120° between the −6 dB points in the speech band) aimed at the listener, and center music with a wider pattern. — [Google Patents US8620006](https://patents.google.com/patent/US8620006) [TECH]
- AES 1998, Hans Lahti (Volvo), "Dolby Surround Systems in Cars," describes a center-image method for front passengers using a **center loudspeaker and a modified Pro Logic decoder**. It frames the problem as listeners being "located closer to one of the stereo channel's loudspeakers than the other." — [AES E-Library elib 8098](http://www.aes.org/e-lib/browse.cfm?elib=8098) [TECH, 1998]
- A seat-position tuning patent (US 10,421,422) maps an absolute seat position to a predetermined set of **delay, gain and EQ** parameters stored in a lookup table. In effect it is a preset system keyed on seat position. — [USPTO US10421422 PDF](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10421422) [TECH]
- Bose PersonalSpace and TrueSpace processing let drivers control the sound field "from narrow to wide." Bose's SeatCentric features include **Front Row Zone** and **Driver Zone** presets, **Call Placement** (phone audio routed to the driver headrest), and **SeatCentric Volume Control** (per-front-seat volume for the same music). — [Bose India automotive](https://automotive.boseindia.com/node/104); [Bose LatAm](https://automotive.boselatam.com/node/121); [MotorBiscuit](https://www.motorbiscuit.com/bose-seatcentric-revolutionizing-in-car-sound) [MKT]

### Inferences
- A "Driver" preset typically time-aligns all speakers to the driver's ear position. The farthest driver is the zero-delay reference, and the nearer drivers get delay equal to the path difference divided by c, about 0.074 ms per inch (per the [Audio Intensity DSP guide](https://audiointensity.com/blogs/guides/complete-car-audio-dsp-tuning-guide)). A driver preset may also apply per-channel EQ and level offsets. An "All Seats" preset relaxes or removes these seat-specific delays, keeping symmetric or average timing and leaning more on the real center speaker and upmixed ambience. "Rear" presets shift level and fade, and possibly delay, toward the rear row. Section-specific numbers by OEM were not found (see Gaps).
- The physical center speaker is the main tool that makes the image work for both front seats. Extracted center content is localized at a real source, so it does not depend on equal path lengths. This is why both the Bose patents and the 1998 Volvo AES paper extract a center signal and do not rely on phantom imaging.

### Gaps
- I found no OEM documentation giving the actual delay or EQ values that change between "Driver," "All Seats" and "Rear" (or Mark Levinson "Driver/All," Harman/Lexicon "On Stage/Audience," BMW "Driver focus") presets.
- No measured data was found comparing center-image position at the driver and passenger seats with the center speaker on vs. off.

---

## Q3. Seat-specific tuning compromises: optimizing for several seats at once, weighting, trade-offs

### Takeaway
Arrival-time alignment can only be exact for one head position. Tuning for several seats requires either a compromise such as averaged or weighted multi-microphone measurements, or switchable presets (lookup tables keyed on seat or occupancy). Fixing the image at one seat (for example by delaying the rear speakers) disturbs it at another, and that has to be recovered with level and delay trims. Current OEM systems lean on per-seat processing (Bose PSR, near-field headrests) instead of one global tune.

### Cited Findings
- Practical tuning guides describe single-seat time alignment as standard and say multi-seat tuning is "a compromise no DSP can fully resolve." A 1-inch distance error equals 0.074 ms of delay error. — [Audio Intensity DSP guide, 2026](https://audiointensity.com/blogs/guides/complete-car-audio-dsp-tuning-guide) [PRESS/practitioner]
- Enthusiast tuners place the measurement microphone midway between the front seats for two-seat tunes. They describe this as needing "some trickery" and accepting "big compromises on the center being solid," with the size of the compromise tied to driver-to-ear path differences. — [DIYMA: Tuning for two front seats](https://www.diymobileaudio.com/threads/tuning-for-two-front-seats.420503/) [PRESS/forum]
- Audiofrog's one-seat tuning note (2018) explains why stereo tuning is done for one seat. — [Audiofrog PDF](https://testgear.audiofrog.com/wp-content/uploads/2018/03/A-Straightforward-Stereo-Tuning-Process-and-Some-Notes-About-Why-it-Works.pdf) [practitioner]
- The Bose US 7,561,706 trade-off: delaying the rear-center speaker to protect the front image moves the rear-seat image, which is then corrected with rear-speaker level and delay trims. — [Google Patents US7561706](https://patents.google.com/patent/US7561706B2/en) [TECH]
- Seat-position lookup tables of delay, gain and EQ — [USPTO US10421422](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10421422) [TECH]. An audio-system patent (US 8,520,862) appeared in the same search but was not reviewed. — [USPTO US8520862](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8520862)
- Bose's Perceptual Sound Rendering (PSR) "creates a per-seat sound profile." In the Porsche Macan it drives 14 individually driven speakers. In the Porsche Cayenne concept, "Quad Zone SeatCentric" gives each seat its own control and can "create or cancel frequencies in specific areas," replacing traditional fade and balance. — [Bose Automotive CES 2025](https://automotive.bose.com/news-stories/bringing-immersive-car-audio-experiences-ces-2025) [MKT]
- Dolby claims Atmos "intelligently adapts to every seat." — [Dolby](https://www.dolby.com/en-gb/dolby-atmos-for-cars/) [MKT, no method given]

### Inferences
- OEM tunings usually use multi-microphone arrays (for example, the AES six-microphone head-position array used in the Nanjing paper in Q4) at each seat. They optimize a **weighted cost**, with heavier weight on the driver, across seats for the global EQ. Delays are then handled per preset. This is an inference from the measurement practice in the sound-zone literature and the preset lookup-table patents. No source gave an OEM's actual weighting scheme.
- A frequency-dependent approach is physically sensible. Below roughly 200–300 Hz, cabin modes dominate and are seat-dependent, so EQ is set as a weighted compromise. Above that, the directivity of the center, arrays and headrests can serve individual seats. This is consistent with the Bose patent's array control band of about 200 Hz to 1.5 kHz.

### Gaps
- No published OEM weighting scheme was found (for example "driver 50%, passenger 30%, rear 20%").
- I found no AES paper that directly quantifies multi-seat delay or EQ compromises in production systems.

---

## Q4. Personal and independent sound zones (headrests, acoustic contrast control, beamforming, crosstalk cancellation) and ANC/RNC (HALOsonic, Bose QuietComfort RNC) and how they interact with audio tuning

### Takeaway
Production "sound zones" combine **near-field headrest speakers** (high direct-to-reverberant ratio at the occupant's ears) with **multichannel filter matrices** (acoustic contrast control or pressure matching, plus crosstalk cancellation) that drive the headrest and cabin speakers together. Measured isolation is modest, about 8–15 dB of acoustic contrast and less above about 800 Hz. Even HARMAN says its zones do not fully isolate occupants. In practice zones are used for phone calls, navigation prompts and per-seat volume or sound-stage width, not for fully independent programs. Road-noise cancellation uses chassis accelerometers and cabin microphones with anti-noise played through the same speakers. It therefore shares the speakers, amplifier headroom and DSP with the music tune and has to be co-designed with it.

### Cited Findings

**Peer-reviewed / academic** [TECH]
- Chen, Zhou, Zhang and Tao (Nanjing University), *Acoustics* 2026, 8(3), 52, ran in-car experiments with **acoustic contrast control (ACC)**, using 4,000-tap real-time FIR filters and regularization of 10⁻⁵ × the maximum eigenvalue. The rear-right seat was the bright zone and both front seats were dark. Measured contrast over 88–4,525 Hz:
  - 2 headrest speakers: **8.5 dB**
  - 2-seat, 4-speaker: **11.5 dB**
  - Single-seat 4-speaker layouts: **12.0–12.4 dB** (vertical best at 12.4 dB; simulated with AES six-mic, 15.9 dB)
  - Single-seat arrays gained about 6 dB below 800 Hz but only 2–3 dB above 800 Hz. They also need higher "array effort" (drive energy) at low frequency, which made measurements deviate from simulation.
  - Pressure matching (simulated only) gave lower contrast but lower bright-zone reproduction error below 800 Hz.
  - Limits: one car only; window state, temperature and occupant position were not fully tested.
  - — [MDPI Acoustics 8(3):52](https://www.mdpi.com/2624-599X/8/3/52)
- Prior work cited in that paper: Cheer et al. (2013) used 8 headrest speakers across 4 seats and got about 15 dB above 200 Hz for front bright zones but under 10 dB above 800 Hz for rear zones. Elliott & Jones (2006) and Jones & Elliott (2008) studied headrest arrays. Choi & Kim (2002) formulated ACC. Cheer & Elliott (2013) compared control strategies. — [MDPI Acoustics 8(3):52](https://www.mdpi.com/2624-599X/8/3/52)
- A University of Southampton paper, "Personal Audio in a Headrest," reports that crosstalk cancellation is necessary for the headrest arrangement. — [ePrints Soton 466405](https://eprints.soton.ac.uk/466405/1/1131822.pdf)
- SANN-PSZ (arXiv 2411.00772) uses a spatially adaptive neural network for **head-tracked** personal sound zones, addressing the sensitivity of zone filters to head movement. — [arXiv 2411.00772](https://arxiv.org/pdf/2411.00772)
- Physics World reports on a new acoustic algorithm for personalized passenger audio. — [Physics World](https://physicsworld.com/a/car-passengers-could-soon-listen-to-personalized-audio-using-a-new-acoustic-algorithm/) [PRESS]

**HARMAN Individual Sound Zones (ISZ) / Personal Sound Zones** [MKT]
- ISZ is "acoustic design and complementary digital signal processing that maximizes speaker directivity and minimizes crosstalk in and between the zones." It uses two micro-speakers per headrest combined with the standard car speakers through a dedicated **ISZ filter matrix** that modifies the wave field. HARMAN concedes that ISZ "does not eliminate all sound signals." — [HARMAN newsroom](https://news.harman.com/blog/next-generation-infotainment); [Drive.com.au](https://www.drive.com.au/news/harman-individual-sound-zones-allows-occupants-to-tune-out-in-car-noise/); [New Atlas](https://newatlas.com/harman-individual-sound-zones-car-audio/35477/); [HARMAN PSZ release PDF](http://mb.cision.com/Main/10782/9702701/329105.pdf)
- Harman patent US 9,591,420, "Generation of individual sound zones within a listening room" (issued 2017-03-07). — [Justia US9591420](https://patents.justia.com/patent/9591420) [TECH]

**Bose near-field / headrest** [MKT plus patents]
- Bose **UltraNearfield** speakers are engineered for headrest use. In small vehicles Bose puts them in the driver's headrest. **PersonalSpace** processing, built on TrueSpace, produces 360° sound with a narrow-to-wide sound-field control. — [Bose Small Vehicle Series](https://automotive.boseindia.com/technology-systems/small-vehicle-series); [Bose India](https://automotive.boseindia.com/node/104)
- SeatCentric uses UltraNearfield speakers plus PSR to control sound in specific seat areas (Driver Zone, Front Row Zone, Quad Zone). — [Bose Automotive CES 2025](https://automotive.bose.com/news-stories/bringing-immersive-car-audio-experiences-ces-2025)
- Related patents (titles seen, contents not reviewed): US 9,215,545, "Sound stage controller for a near-field speaker-based audio system"; US 9,327,628, "Automobile headrest"; US 9,699,537, "Vehicle headrest with speakers." — [US9215545](https://patents.google.com/patent/US9215545); [US9327628](https://patents.google.com/patent/US9327628); [US9699537](https://patents.google.com/patent/US9699537)
- Noise-canceling headrest patent US 11,367,428 (an integrated loudspeaker defines a personal sound zone). — [USPTO US11367428](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11367428)

**Road noise cancellation (RNC) and ANC**
- HARMAN HALOsonic RNC (2014 reporting) uses **4 in-cabin microphones and 4 chassis accelerometers**. The accelerometers detect road vibration before it becomes audible noise, and the system generates anti-noise about 180° out of phase through the audio speakers. — [IEEE Spectrum](https://spectrum.ieee.org/harman-cancels-road-noise); [Digital Trends](https://www.digitaltrends.com/cars/harman-wants-quiet-ride-using-tech-behind-noise-cancelling-headphones/); [TechXplore 2014 PDF](https://techxplore.com/news/2014-11-harman-minimizes-road-noise.pdf)
- HARMAN's current page lists a **High-Frequency RNC (HF-RNC)** algorithm that reduces road and tire noise **up to 1,000 Hz**. — [HARMAN HALOsonic](https://car.harman.com/solutions/car-audio/halosonic); [HALOsonic ANC](https://car.harman.com:443/solutions/car-audio/halosonic/active-noise-cancellation)
- Bose QuietComfort Road Noise Control (with Analog Devices) uses accelerometers and microphones networked over **A2B** and plays cancellation signals through the car's speakers. A 2014 report said road noise was then still hard for Bose, whose earlier system targeted mainly low-frequency engine noise. — [Analog Devices: Bose immersive cabin](https://www.analog.com/en/signals/articles/bose-creating-immersive-auto-cabin-experiences.html); [IEEE Spectrum](https://spectrum.ieee.org/harman-cancels-road-noise)
- Analog Devices also discusses zones and noise control as features of software-defined vehicles. — [ADI: next frontier of the SDV](https://www.analog.com/en/signals/articles/next-frontier-of-the-sdv.html)
- HARMAN describes its ISZ marketing as letting occupants "tune out in-car noise," linking zones and noise management. — [Drive.com.au](https://www.drive.com.au/news/harman-individual-sound-zones-allows-occupants-to-tune-out-in-car-noise/)

### Inferences
- How RNC/ANC interacts with tuning: anti-noise goes through the same woofers and subwoofers as music, so it uses up amplifier and excursion headroom and has to be summed **after** the music EQ, with an error path that sees both. Error microphones hear music as well as noise, so the adaptive filter must remove the known music signal from the error signal (the standard FxLMS-with-reference-subtraction practice). Changes to the low-frequency music tune change the secondary-path model. These are standard ANC engineering facts. None of the retrieved sources documents them for a specific OEM.
- Acoustic contrast of about 10–15 dB, and under 10 dB above about 800 Hz, is enough to make a navigation prompt or phone call clearly dominant at one seat. It is not enough to play two unrelated music programs without audible leakage. This matches HARMAN's own admission and the Nanjing and Southampton results.
- Headrest speakers do two jobs. They supply zone-specific content, and they act as near-field surround and virtualization sources (Bose PersonalSpace, the B&W headrests in the Volvo EX90 and BMW Diamond systems), giving rear and overhead cues without in-roof speakers.

### Gaps
- No primary source was found on the **Continental/Sennheiser** in-car system ("Ac2ated Sound" speakerless actuators plus Sennheiser immersive tuning) or on Sennheiser AMBEO automotive sound zones.
- No independent measurements were found of production Bose SeatCentric or HARMAN ISZ zone isolation.
- No current (2025–2026) primary spec was found for Bose QuietComfort RNC's frequency range or deployments.

---

## Q5. Speaker counts and layouts in flagship systems

### Takeaway
Flagship OEM systems in 2025–2026 have 20–40 speakers. The common pattern is about 3-way front stages, a dash center, door and rear surrounds, **overhead/"3D" height speakers**, **headrest near-field speakers**, and one or more subwoofers, often with individually amplified channels. Speaker count is mostly an upper-trim marketing figure. Channel count and tuning matter as much.

### Cited Findings
| System | Vehicle | Speakers | Notes | Source |
|---|---|---|---|---|
| B&W Diamond Surround | BMW 7 Series (G70) | up to **36** | 1,965 W; Atmos; headrest speakers. Standard B&W has up to 18 speakers and 655 W | [Yahoo Autos](https://autos.yahoo.com/new-vehicles-and-reviews/articles/bmw-dolby-atmos-friendly-7-082747350.html); [Dolby](https://www.dolby.com/en-gb/dolby-atmos-for-cars/); [CarBuzz](https://carbuzz.com/news/the-new-bmw-7-series-has-a-banging-stereo-with-diamonds-in-the-speakers/) |
| B&W | Volvo EX90 | **25** | 1,610 W; 4 aluminium headrest speakers plus 4 "3D" overhead speakers. Standard: 14-speaker Bose | [B&W Volvo](https://www.bowerswilkins.com/en/about-us/collaborations/volvo.html); [Volvo media](https://www.media.volvocars.com/global/en-gb/media/pressreleases/311889/immersive-sound-and-premium-design-come-together-in-the-new-volvo-ex90-all-electric-suv) |
| AKG Studio Reference | Cadillac Escalade (2021+) | **36** (some configs reported up to 40) | Not Bose. The current Escalade uses AKG (Harman); the 2026 Escalade is listed by Dolby as Atmos-capable | [DAX Street](https://daxstreet.com/cars/417347/8-cars-with-the-most-speakers-fitted-at-the-factory/); [Dolby](https://www.dolby.com/en-gb/dolby-atmos-for-cars/) |
| Burmester High-End 3D Surround | Mercedes S-Class | **24** speakers / 24 amp channels | Older article. Burmester 4D and 3D carry Atmos in S, EQS, EQE, Maybach | [autoevolution](https://www.autoevolution.com/news/these-are-the-most-exquisite-audio-systems-optionally-available-in-cars-112409.html); [BGR](https://bgr.com/2184580/cars-support-dolby-atmos-audio) |
| Lucid Surreal Sound (Atmos) | Lucid Air | **21** | front, rear, side, height; 2021 spec | [Dolby PR 2021](https://news.dolby.com/en-WW/197447-lucid-air-is-the-world-s-first-vehicle-to-integrate-dolby-atmos/) |
| Sony 360 Auto Acoustics | AFEELA 1 | about **20** plus seat speakers | Program status uncertain | [CE Outlook 2025](https://www.ceoutlook.com/2025/12/10/audio-system-in-sony-car-afeela1-revealed/) |
| Bose (PSR, Centerpoint) | Porsche Macan | **14**, individually driven | CES 2025 demo | [Bose CES 2025](https://automotive.bose.com/news-stories/bringing-immersive-car-audio-experiences-ces-2025) |
| Bose Premium | Volvo EX90 (standard) | **14** | | [Bose EX90](https://automotive.bose.com/vehicles/volvo/ex90) |

- Bose is also supplying audio for the Volvo EX60 (2026). — [Bose: Volvo EX60](https://automotive.bose.com/node/349)

### Inferences
- The premise "Bose in Cadillac Escalade/Lyriq" is outdated for current models. Cadillac's flagship audio moved to AKG Studio (Harman) with the 2021 Escalade. Bose was the supplier for earlier Escalades. I did not verify the Lyriq's AKG speaker count in this session.
- Height and headrest channels are now standard in flagships (EX90: 4 + 4; Lucid has heights; BMW Diamond has headrests). This matches the upmix architecture in Q1, where heights carry reverb or Atmos height objects and headrests carry near-field and zone content.

### Gaps
- I could not retrieve primary sources for: Cadillac Lyriq AKG speaker count; Mark Levinson flagship counts (for example Lexus LS/LX, often reported as 23–25); B&O 3D Advanced (Audi A8/Q8); Meridian Signature Reference (Range Rover, often reported as 35); Burmester 4D current (2025+) S-Class and Maybach count with seat exciters; Rivian's speaker counts; and Lucid Gravity's Surreal Sound Pro count. These need verification before use.
