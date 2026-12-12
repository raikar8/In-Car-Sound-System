# References

This page lists the published work, standards, tools and product documentation behind the design and code in this repository.

Code docstrings cite these with keys in square brackets, such as `[Farina2000]`.

**How these sources were used.** All code here is an original implementation of published methods. No code was copied from any library or product. Where we followed a tool's *behavior* (for example REW's guidance on minimum-phase EQ, or MSO's multi-seat bass optimization), that is stated as inspiration, not as a port.

**Confidence.** A few entries could only be checked through abstracts, search summaries or secondary copies. They are marked *(details unconfirmed)*. Please verify them against the original before quoting them elsewhere.

The deeper survey these choices came from is in [research/car-audio-tuning-and-speaker-eq.md](research/car-audio-tuning-and-speaker-eq.md) and the notes in [research/notes/](research/notes/). Those documents carry their own inline links, around 150 sources in total.

## Where each source is used

| Module | What it does | Sources |
|---|---|---|
| `core/src/ics_core/dsp.py`, `crossover.py` | Biquads, Linkwitz-Riley crossovers, allpass phase matching | [RBJ], [Linkwitz1976], [Toole2018], [D'Appolito1998] |
| `topology.py`, `channels.py` | Bass management, channel bed, fold-down | [Toole2018], [ITU-R-BS775], [ITU-R-BS2051], [DolbyAtmosAuto] |
| `materials.py` | Absorption of interior surfaces, seats, occupants | [Long2014], [Everest2015], [Kuttruff2016], [Beranek2004], [ISO354] |
| `cabin.py` | Modal model, image sources, reverberation, diffuse tail | [Kuttruff2016], [Morse1968], [AllenBerkley1979], [Eyring1930], [Sabine1922], [Lehmann2008], [Lehmann2010], [Schroeder1996]; related: [COMSOL-Cabin], [Pyroomacoustics] |
| `measure.py` | Swept-sine measurement, deconvolution, mic arrays around each head | [Farina2000], [Kirkeby1998], [AES-TCAA] |
| `fieldmeasure.py` | Real sweep measurements: timing reference, noise/SNR, harmonic distortion, linearity, repeatability, mic calibration files | [Farina2000], [Muller2001], [ISO18233], [REW] |
| `eqfit.py` | Spatial averaging, variable smoothing, cut-biased parametric EQ | [Elliott1989], [Cecchi2011], [Hatziantoniou2000], [REW-MinPhase], [REW-EQ], [Toole2018], [RBJ], [Farina2002] |
| `binaural.py`, `engine/` | Head model, binaural cabin responses, real-time graph engine, headphone convolution, pink noise | [BrownDuda1998], [Woodworth1938], [Moller1992], [Wefers2015], [SmithSASP], [AllenBerkley1979] |
| `calibrate.py` | Target curve, wiring checks, levels, delays, sub alignment, several subwoofers optimized together | [Dennis2015], [Olive2013], [Welti2006], [MSO], [TI-TAS6424] |
| `linphase.py` | Linear-phase (FIR) crossovers and latency matching | [Lipshitz1983], [Linkwitz1976], [SmithSASP] |
| `robustness.py` | The tune under moved listeners and added passengers | [Elliott1989], [Cecchi2011], [Kuttruff2016] |
| `native/ics_dsp.cpp`, `engine/native.py` | C++ graph core; float32 and fixed-point arithmetic, error feedback, small blocks | [Jackson1970], [Dattorro1988], [ADI-ADAU1452] |
| `locate.py` | Finding a module mounted anywhere from its arrival times (multilateration) | [Kay1993], [Gustafsson2003] |
| `analysis.py`, `fieldmap.py` | Seat analysis in 1/3-octave bands, precedence, spatial pressure maps | [IEC61260], [Litovsky1999], [Morse1968], [Kuttruff2016], [AllenBerkley1979] |
| `manual.py`, `engine/processor.py` | Manual tuning layer, protection rule (filter shape, not level) | [Toole2018], [Klippel], [RBJ] |
| `engine/dynamics.py` | Gain staging, dynamic bass EQ, look-ahead peak limiter, excursion (closed-box) and thermal protection | [Small1973], [Klippel], [Giannoulis2012], [LarsenAarts2004] |
| `engine/bassext.py` | Virtual bass: harmonics of notes the speakers cannot play (missing fundamental) | [LarsenAarts2002], [LarsenAarts2004] |
| `zones.py` | Personal sound zones: regularized pressure matching, contrast and robustness, FIR filters in the graph | [Cheer2013], [Elliott2012], [Druyvesteyn1997] |
| `anc.py` | Road-noise cancellation: accelerometer references, multichannel filtered-x LMS, coherence and causality limits, stability | [Elliott2001], [Elliott2000], [Kuo1996], [Sutton1994], [Oh2002], [Morgan1980], [Bendat2010], [Widrow1985], [Oppenheim2010] |
| `loudness.py`, `listening.py` | Level-matched comparisons, blind preference and ABX tests | [ITU-R-BS1770], [Toole2018], [ITU-R-BS1116], [Clark1982] |
| `evals/` | Sound-engineering scorecard: reverberation, cues, crossovers, safety | [ISO3382], [Schroeder1965], [Linkwitz1976], [Woodworth1938] |
| `hrtf.py` | Measured heads from SOFA files, diffuse-field equalization, nearest-direction lookup | [AES69], [Armstrong2018], [Algazi2001], [Moller1992], [Blauert1997] |
| `headphones.py` | Headphone correction: AutoEQ profiles, diffuse-field fit | [AutoEQ], [Moller1992], [Moller1995], [Olive2013], [RBJ] |
| `iso226.py`, `engine/cascade.py` | Equal-loudness contours, volume-dependent loudness EQ, click-free coefficient changes | [ISO226], [Fletcher1933], [RBJ] |
| `roadnoise.py` | Driving noise: speed laws, cabin levels, diffuse-field interaural coherence, speed-dependent volume | [SandbergEjsmont2002], [Curle1955], [Cook1955], [Lindevald1986], [IEC61672] |
| `imaging.py` | Where a centred voice appears at each seat: binaural localization, precedence, image centring | [WittekTheile2002], [Sengpiel-Localisation], [WightmanKistler1992], [Pulkki1999], [Litovsky1999], [ISO3382], [Toole2018] |
| `engine/upmix.py` | Stereo to the channel bed: direct/ambience decomposition, centre extraction | [AvendanoJot2004], [Faller2006], [Merimaa2007], [Litovsky1999], [Toole2018] |
| `objects.py`, `media.py` | Object rendering (allocentric panning), multichannel and Dolby files, channel masks, the immersive demo | [ITU-R-BS2051], [ITU-R-BS2076], [ITU-R-BS2127], [MS-WAVEFORMATEX], [ATSC-A52], [FFmpeg], [DolbyAtmosAuto], [PetersonBarney1952] |
| `engine/alerts.py` | Safety and priority mixer: guaranteed output set, ducking, alert sounds | [ISO15006], [Edworthy1991], [UNECE-R48] |
| `docs/learn/immersive-audio.md` | How 5.1, 7.1 and Dolby Atmos are realized in a car | [ITU-R-BS2051], [ITU-R-BS2127], [DolbyAtmosAuto], [DolbyQualcomm], [ATSC-A52] |
| `docs/learn/tuning-guide.md` | Learner's handbook: tuning workflow, placement, evaluation | [Toole2018], [Dennis2015], [Olive2013], [Welti2006], [ITU-R-BS1116], [ITU-R-BS1534], [Tervo2013] |
| Architecture (`docs/architecture/`) | Bus, module identity, diagnostics, upmix, tuning workflow | [ADI-A2B], [TI-TAS6424], [Klippel], [Logic7], [QuantumLogic], patents below |

## Measurement and deconvolution

- **[Farina2000]** A. Farina, "Simultaneous Measurement of Impulse Response and Distortion with a Swept-Sine Technique," *AES 108th Convention*, Paris, 2000, preprint 5093.
  - Source of the exponential sine sweep used in `measure.py`.
- **[Muller2001]** S. Müller, P. Massarani, "Transfer-Function Measurement with Sweeps," *J. Audio Eng. Soc.* 49(6):443–471, 2001.
  - Sweep measurements in practice: noise, SNR, timing, harmonic separation and their pitfalls.
- **[ISO18233]** ISO 18233:2006, *Acoustics — Application of new measurement methods in building and room acoustics.*
  - Swept-sine and MLS measurement in rooms, including background-noise and time-variance checks.
- **[REW]** J. Mulcahy, *Room EQ Wizard* help: "Making measurements", "Timing reference", "Calibration files". https://www.roomeqwizard.com/help/help_en-GB/html/
  - Acoustic timing reference, loopback, and the microphone calibration file format (frequency, dB, phase).
- **[Kirkeby1998]** O. Kirkeby, P. A. Nelson, H. Hamada, F. Orduna-Bustamante, "Fast Deconvolution of Multichannel Systems Using Regularization," *IEEE Trans. Speech and Audio Processing* 6(2):189–194, 1998.
  - Source of the frequency-dependent regularization in `deconvolve()`.
- **[AES-TCAA]** AES Technical Committee on Automotive Audio, white paper on in-car acoustic measurements, v1.0. *(Details unconfirmed: seen only as a Scribd copy and in GRAS's TechNote that summarizes it: https://www.scribd.com/document/843642380/TC-AA-white-paper-in-car-acoustic-measurements-v1-0-2)*
  - Inspiration for using several microphone positions around each head instead of a single point.
- **[Farina2002]** A. Farina, G. Bellini, F. Romagnoli, "Digital Tools for the Equalization of Car Audio Systems" *(exact title unconfirmed)*, *AES 112th Convention*, 2002, paper 5541. https://angelofarina.it/Public/papers/167-AES112DIGItools.PDF
  - Prior art for in-car correction filters computed from cabin measurements.

## Room and cabin acoustics

- **[Kuttruff2016]** H. Kuttruff, *Room Acoustics*, 6th ed., CRC Press, 2016.
  - Room modes and modal damping, Sabine and Eyring reverberation, diffuse-field energy and critical distance.
- **[Morse1968]** P. M. Morse, K. U. Ingard, *Theoretical Acoustics*, McGraw-Hill, 1968.
  - Normal modes of a rectangular enclosure and the modal sum used in `cabin.py`.
- **[AllenBerkley1979]** J. B. Allen, D. A. Berkley, "Image Method for Efficiently Simulating Small-Room Acoustics," *J. Acoust. Soc. Am.* 65(4):943–950, 1979.
  - Image sources with per-wall reflection factors β = √(1−α).
- **[Eyring1930]** C. F. Eyring, "Reverberation Time in 'Dead' Rooms," *J. Acoust. Soc. Am.* 1(2A):217–241, 1930.
  - The reverberation formula used, because a car cabin is a highly absorbent ("dead") room.
- **[Sabine1922]** W. C. Sabine, *Collected Papers on Acoustics*, Harvard University Press, 1922. Background for [Eyring1930].
- **[Schroeder1996]** M. R. Schroeder, "The 'Schroeder Frequency' Revisited," *J. Acoust. Soc. Am.* 99(5):3240–3241, 1996.
  - The transition between the modal region and the statistical region, where the two models are cross-faded.
- **[Lehmann2008]** E. A. Lehmann, A. M. Johansson, "Prediction of Energy Decay in Room Impulse Responses Simulated with an Image-Source Model," *J. Acoust. Soc. Am.* 124(1):269–277, 2008.
- **[Lehmann2010]** E. A. Lehmann, A. M. Johansson, "Diffuse Reverberation Model for Efficient Image-Source Simulation of Room Impulse Responses," *IEEE Trans. Audio, Speech, and Language Processing* 18(6):1429–1439, 2010.
  - Both [Lehmann2008] and [Lehmann2010] support combining low-order image sources with a statistical diffuse tail.
- **[COMSOL-Cabin]** COMSOL, "Car Cabin Acoustics" application model. https://doc.comsol.com/6.3/doc/com.comsol.help.models.aco.car_cabin_acoustics/models.aco.car_cabin_acoustics.pdf
  - Related work showing how a full finite-element model of a cabin handles the same problem. This code does not use it.
- **[Pyroomacoustics]** R. Scheibler, E. Bezzam, I. Dokmanić, "Pyroomacoustics: A Python Package for Audio Room Simulation and Array Processing Algorithms," *Proc. IEEE ICASSP*, 2018.
  - A related open-source image-source simulator. It is not used and none of its code was copied. The cabin model here adds a modal low-frequency region and per-band material absorption that pyroomacoustics' default box model does not focus on.

## Binaural rendering and the real-time engine (Phase 1)

- **[BrownDuda1998]** C. P. Brown, R. O. Duda, "A Structural Model for Binaural Sound Synthesis," *IEEE Trans. Speech and Audio Processing* 6(5):476–488, 1998.
  - Spherical-head shadow filter and pinna-echo model used by `HeadModel` in `binaural.py`.
  - The pinna echo table is transcribed from the paper's model as commonly reproduced. *(Values worth re-checking against the original table.)*
- **[Woodworth1938]** R. S. Woodworth, *Experimental Psychology*, Holt, 1938. The frequency-independent interaural time delay of a rigid sphere.
- **[Moller1992]** H. Møller, "Fundamentals of Binaural Technology," *Applied Acoustics* 36(3–4):171–218, 1992. Diffuse-field equalization of head-related responses for headphone playback.
- **[Wefers2015]** F. Wefers, *Partitioned Convolution Algorithms for Real-Time Auralization*, Logos Verlag Berlin, 2015 (PhD thesis, RWTH Aachen). Uniformly partitioned overlap-save convolution in `engine/auralizer.py`.
- **[SmithSASP]** J. O. Smith III, *Spectral Audio Signal Processing*, W3K Publishing, 2011, section on generating pink (1/f) noise. https://ccrma.stanford.edu/~jos/sasp/
  - The 3-pole/3-zero pinking filter in `engine/runtime.py`.

## Listening conditions: heads, headphones, loudness, noise

- **[AES69]** Audio Engineering Society, *AES69-2022: AES standard for file exchange – Spatial acoustic data file format* (SOFA). Conventions used here: SimpleFreeFieldHRIR. https://www.sofaconventions.org/
- **[Armstrong2018]** C. Armstrong, L. Thresh, D. Murphy, G. Kearney, "A Perceptual Evaluation of Individual and Non-Individual HRTFs: A Case Study of the SADIE II Database," *Applied Sciences* 8(11):2029, 2018. Source of the measured KEMAR set (D1, 48 kHz, 8 802 directions, Apache-2.0). https://www.york.ac.uk/sadie-project/database.html
- **[Algazi2001]** V. R. Algazi, R. O. Duda, D. M. Thompson, C. Avendano, "The CIPIC HRTF Database," *Proc. IEEE WASPAA*, 2001, pp. 99–102. Measured HRTFs; interaural cues and pinna features across subjects.
- **[Blauert1997]** J. Blauert, *Spatial Hearing: The Psychophysics of Human Sound Localization*, revised ed., MIT Press, 1997. Localization blur (about 1° straight ahead, several degrees to the side).
- **[Moller1995]** H. Møller, C. B. Jensen, D. Hammershøi, M. F. Sørensen, "Transfer Characteristics of Headphones Measured on Human Ears," *J. Audio Eng. Soc.* 43(4):203–217, 1995. Why binaural playback needs headphones equalized to a known (e.g. diffuse-field) response.
- **[AutoEQ]** J. Pasanen, *AutoEq: Automatic headphone equalization from frequency responses*, https://github.com/jaakkopasanen/AutoEq. Beyerdynamic DT 770 Pro measurement and parametric EQ by oratory1990 (GRAS 43AG-7), and the "Diffuse field GRAS KEMAR" target. Downloaded to `out/headphones/dt770pro/`, not redistributed here.
- **[ISO226]** ISO 226:2003, *Acoustics – Normal equal-loudness-level contours*, Eq. (1)–(2) and Table 1 (the 2023 revision changes levels by at most about 0.6 dB). https://www.iso.org/standard/34222.html
- **[Fletcher1933]** H. Fletcher, W. A. Munson, "Loudness, Its Definition, Measurement and Calculation," *J. Acoust. Soc. Am.* 5(2):82–108, 1933. The first equal-loudness contours; why quiet music sounds thin.
- **[SandbergEjsmont2002]** U. Sandberg, J. A. Ejsmont, *Tyre/Road Noise Reference Book*, Informex, Kisa (Sweden), 2002. Tyre/road noise grows as A + B·log10(v) with B typically 30–40 dB per decade for car tyres.
- **[Curle1955]** N. Curle, "The Influence of Solid Boundaries upon Aerodynamic Sound," *Proc. Royal Society A* 231(1187):505–514, 1955. Surface (dipole) sources: radiated power ~ U⁶, the basis of the 60·log10(v) wind-noise law.
- **[Cook1955]** R. K. Cook, R. V. Waterhouse, R. D. Berendt, S. Edelman, M. C. Thompson Jr., "Measurement of Correlation Coefficients in Reverberant Sound Fields," *J. Acoust. Soc. Am.* 27(6):1072–1077, 1955. Coherence sin(kd)/(kd) between two points of a diffuse field.
- **[Lindevald1986]** I. M. Lindevald, A. H. Benade, "Two-ear correlation in the statistical sound fields of rooms," *J. Acoust. Soc. Am.* 80(2):661–664, 1986. With a head between them, the two ears decorrelate like two points further apart than the ears.
- **[IEC61672]** IEC 61672-1:2013, *Electroacoustics – Sound level meters – Part 1: Specifications*. A-weighting.

## Analysis, localization and evaluation (Phase 1)

- **[IEC61260]** IEC 61260-1:2014, *Electroacoustics: Octave-band and fractional-octave-band filters, Part 1: Specifications.*
  - The nominal 1/3-octave centre frequencies and band edges used by the seat analyzer.
- **[Litovsky1999]** R. Y. Litovsky, H. S. Colburn, W. A. Yost, S. J. Guzman, "The precedence effect," *J. Acoust. Soc. Am.* 106(4):1633–1654, 1999.
  - Why the first arrivals within about 1 ms place the image ("◆ image" in the arrival list).
- **[Kay1993]** S. M. Kay, *Fundamentals of Statistical Signal Processing, Volume I: Estimation Theory*, Prentice Hall, 1993.
  - Least-squares position estimation and its uncertainty, used to locate modules in free slots.
- **[Gustafsson2003]** F. Gustafsson, F. Gunnarsson, "Positioning using time-difference of arrival measurements," *Proc. IEEE ICASSP*, 2003.
  - Time-of-arrival / TDOA positioning formulation behind `locate.py`.
- **[ISO3382]** ISO 3382-1:2009 and ISO 3382-2:2008, *Acoustics: Measurement of room acoustic parameters.*
  - Reverberation time from the decay curve (T20/T30 evaluation ranges) used in the evals.
- **[Schroeder1965]** M. R. Schroeder, "New method of measuring reverberation time," *J. Acoust. Soc. Am.* 37(3):409–412, 1965.
  - Backward integration of the impulse response, used to check the cabin model's decay.
- **[Tervo2013]** S. Tervo, J. Pätynen, A. Kuusinen, T. Lokki, "Spatial decomposition method for room impulse responses," *J. Audio Eng. Soc.* 61(1/2):17–28, 2013.
  - Directional analysis of reflections at a listening position (mentioned in the handbook as a further spatial view).
- **[ITU-R-BS1116]** Recommendation ITU-R BS.1116-3, *Methods for the subjective assessment of small impairments in audio systems*, 2015.
- **[ITU-R-BS1534]** Recommendation ITU-R BS.1534-3, *Method for the subjective assessment of intermediate quality level of audio systems (MUSHRA)*, 2015.
  - Both: formal listening-test methods referenced in the handbook's evaluation section.
- **[ITU-R-BS1770]** Recommendation ITU-R BS.1770-4, *Algorithms to measure audio programme loudness and true-peak audio level*, 2015.
  - K-weighting (head shelf + RLB high-pass) used to level-match tunes at the listener's ears.
- **[Clark1982]** D. Clark, "High-resolution subjective testing using a double-blind comparator," *J. Audio Eng. Soc.* 30(5):330–338, 1982.
  - The ABX method: X is secretly A or B, scored against guessing with the binomial distribution.
- **[WittekTheile2002]** H. Wittek, G. Theile, "The recording angle – based on localisation curves," *AES 112th Convention*, Munich, 2002. *(details unconfirmed: preprint number)*
  - Localization curves for a standard stereo pair: the phantom image moves 25/50/75/100% of the way to one speaker for 3/6.5/11/18 dB or 0.23/0.48/0.81/1.5 ms. The image model is checked against these values.
- **[Sengpiel-Localisation]** E. Sengpiel, "Calculation of the direction of phantom sources," sengpielaudio.com, https://sengpielaudio.com/calculator-localisationcurves.htm
  - The tabulated values above, as used in `imaging.py` (time-intensity trading for arrival-time differences between speakers).
- **[WightmanKistler1992]** F. L. Wightman, D. J. Kistler, "The dominant role of low-frequency interaural time differences in sound localization," *J. Acoust. Soc. Am.* 91(3):1648–1661, 1992.
  - Why the low-frequency time cue carries most weight when the interaural cues disagree.
- **[Pulkki1999]** V. Pulkki, M. Karjalainen, J. Huopaniemi, "Analyzing virtual sound source attributes using a binaural auditory model," *J. Audio Eng. Soc.* 47(4):203–217, 1999. *(details unconfirmed: page numbers)*
  - Binaural-model analysis of panned sources: amplitude panning gives consistent cues, time panning gives cues that disagree across frequency. So the image model handles time differences with the published trading curve instead of steady-state cues.
- **[Small1973]** R. H. Small, "Closed-box loudspeaker systems, Part I: Analysis," *J. Audio Eng. Soc.* 20(10):798–808, 1972; Part II: Synthesis, 21(1):11–18, 1973.
  - Cone displacement of a sealed-box driver as a 2nd-order low-pass at the system resonance (fc, Qtc): the excursion model.
- **[LarsenAarts2002]** E. Larsen, R. M. Aarts, "Reproducing low-pitched signals through small loudspeakers," *J. Audio Eng. Soc.* 50(3):147–164, 2002. *(details unconfirmed: issue and pages)*
  - Virtual bass: a nonlinear device makes harmonics of the band a small speaker cannot play, and the ear hears the missing fundamental.
- **[LarsenAarts2004]** E. Larsen, R. M. Aarts, *Audio Bandwidth Extension: Application of Psychoacoustics, Signal Processing and Loudspeaker Design*, Wiley, 2004.
  - Low-frequency bandwidth extension and its interaction with loudspeaker excursion limits.
- **[Cheer2013]** J. Cheer, S. J. Elliott, M. F. Simón Gálvez, "Design and implementation of a car cabin personal audio system," *J. Audio Eng. Soc.* 61(6):412–424, 2013. *(details unconfirmed: pages)*
  - Sound zones in a real car cabin with the car's own and added speakers: acoustic contrast and pressure matching compared, and why the low band is limited.
- **[Elliott2012]** S. J. Elliott, J. Cheer, J.-W. Choi, Y. Kim, "Robustness and regularization of personal audio systems," *IEEE Trans. Audio, Speech, Lang. Process.* 20(7):2123–2133, 2012.
  - Regularization (array effort) as the price of robustness: unregularized zones collapse when the plant changes slightly.
- **[Druyvesteyn1997]** W. F. Druyvesteyn, J. Garas, "Personal sound," *J. Audio Eng. Soc.* 45(9):685–701, 1997.
  - The first personal-sound systems; nearby (headrest) sources as the natural high-frequency zone.
- **[Elliott2001]** S. J. Elliott, *Signal Processing for Active Control*, Academic Press, 2001.
  - Multichannel feedforward control, filtered-x LMS and its convergence (eigenvalues of the secondary-path matrix), causality, the zone of quiet, road-noise control.
- **[Elliott2000]** S. J. Elliott, "Optimal controllers and adaptive controllers for multichannel feedforward control of stochastic disturbances," *IEEE Trans. Signal Process.* 48(4):1053–1060, 2000. *(details unconfirmed: pages)*
  - Why plain FxLMS converges slowly with coloured plants and references, and preconditioning (whitening the references, inverting the minimum-phase part of the plant) to fix it.
- **[Kuo1996]** S. M. Kuo, D. R. Morgan, *Active Noise Control Systems: Algorithms and DSP Implementations*, Wiley, 1996.
  - FxLMS and its practical variants (block and frequency-domain updates, leakage, secondary-path modelling).
- **[Sutton1994]** T. J. Sutton, S. J. Elliott, A. M. McDonald, T. J. Saunders, "Active control of road noise inside vehicles," *Noise Control Eng. J.* 42(4):137–147, 1994. *(details unconfirmed)*
  - Road-noise control with accelerometer references on the suspension and loudspeakers in the cabin; reductions of a few dB broadband, limited by reference coherence.
- **[Oh2002]** S.-H. Oh, H.-S. Kim, Y. Park, "Active control of road booming noise in automotive interiors," *J. Acoust. Soc. Am.* 111(1):180–188, 2002. *(details unconfirmed)*
  - Road booming noise, reference selection by multiple coherence.
- **[Morgan1980]** D. R. Morgan, "An analysis of multiple correlation cancellation loops with a filter in the auxiliary path," *IEEE Trans. Acoust., Speech, Signal Process.* 28(4):454–467, 1980.
  - The origin of the filtered-x structure and the 90-degree phase-error condition for convergence.
- **[Bendat2010]** J. S. Bendat, A. G. Piersol, *Random Data: Analysis and Measurement Procedures*, 4th ed., Wiley, 2010.
  - Multiple coherence, and the bound it puts on how much of a signal any linear filter of the references can predict.
- **[Widrow1985]** B. Widrow, S. D. Stearns, *Adaptive Signal Processing*, Prentice-Hall, 1985.
  - LMS convergence, eigenvalue spread and misadjustment (the noise left in the weights grows with the step size).
- **[Oppenheim2010]** A. V. Oppenheim, R. W. Schafer, *Discrete-Time Signal Processing*, 3rd ed., Pearson, 2010.
  - Minimum-phase filters from a magnitude response (homomorphic / cepstral method).
- **[Giannoulis2012]** D. Giannoulis, M. Massberg, J. D. Reiss, "Digital dynamic range compressor design: a tutorial and analysis," *J. Audio Eng. Soc.* 60(6):399–408, 2012.
  - Gain-computer, attack/release and look-ahead structure of the per-speaker limiter.

## Interior materials

The material table is representative, not measured. The values follow the typical magnitudes in these references. No single table was copied.

- **[Long2014]** M. Long, *Architectural Acoustics*, 2nd ed., Academic Press, 2014. Absorption coefficients of glass, carpet, fabrics and hard trims.
- **[Everest2015]** F. A. Everest, K. C. Pohlmann, *Master Handbook of Acoustics*, 6th ed., McGraw-Hill, 2015. Absorption tables and membrane (panel) absorption at low frequencies, as for thin glass.
- **[Beranek2004]** L. L. Beranek, *Concert Halls and Opera Houses: Music, Acoustics, and Architecture*, 2nd ed., Springer, 2004. Treats seats and occupants as absorbing objects (absorption area per seat or person), applied here to car seats and passengers.
- **[ISO354]** ISO 354:2003, *Acoustics — Measurement of sound absorption in a reverberation room*. The method suppliers use to measure absorption; use it to replace the representative values.

## Filters, crossovers and equalization

- **[RBJ]** R. Bristow-Johnson, "Cookbook Formulae for Audio EQ Biquad Filter Coefficients," published as the W3C *Audio EQ Cookbook* note. https://www.w3.org/TR/audio-eq-cookbook/
  - Source of the peaking, shelving, low-pass, high-pass and allpass biquads in `dsp.py`.
- **[Linkwitz1976]** S. H. Linkwitz, "Active Crossover Networks for Noncoincident Drivers," *J. Audio Eng. Soc.* 24(1):2–8, 1976. See also https://www.linkwitzlab.com/filters.htm
  - Linkwitz-Riley LR4/LR8 alignments, and the fact that the LP+HP sum is an allpass, which the code uses for phase matching.
- **[Lipshitz1983]** S. P. Lipshitz, J. Vanderkooy, "A Family of Linear-Phase Crossover Networks of High Slope Derived by Time Delay," *J. Audio Eng. Soc.* 31(1/2):2–20, 1983.
  - Crossovers whose outputs sum to a pure delay. `linphase.py` gets the same result by giving each Linkwitz-Riley magnitude a linear-phase FIR of equal length.
- **[Jackson1970]** L. B. Jackson, "On the Interaction of Roundoff Noise and Dynamic Range in Digital Filters," *Bell System Technical Journal* 49(2):159–184, 1970.
  - How rounding noise inside a recursive filter is amplified by its poles; the reason low-frequency biquads are the hard case in fixed point.
- **[Dattorro1988]** J. Dattorro, "The Implementation of Recursive Digital Filters for High-Fidelity Audio," *J. Audio Eng. Soc.* 36(11):851–878, 1988.
  - Direct form I with a double-width accumulator and error feedback (noise shaping of the rounding) for low-frequency filters; modes 2–6 of the C++ core.
- **[ADI-ADAU1452]** Analog Devices, ADAU1452 SigmaDSP data sheet (8.24 fixed-point data, 64-bit accumulation) and the ADAU170x family (5.23, 28-bit). https://www.analog.com/en/products/adau1452.html
  - The word formats the fixed-point modes reproduce.
- **[D'Appolito1998]** J. D'Appolito, *Testing Loudspeakers*, Audio Amateur Press, 1998. Crossover placement relative to driver bandwidth and acoustic offsets.
- **[Elliott1989]** S. J. Elliott, P. A. Nelson, "Multiple-Point Equalization in a Room Using Adaptive Digital Filters," *J. Audio Eng. Soc.* 37(11):899–907, 1989. https://www.aes.org/e-lib/browse.cfm?elib=6063
  - Equalizing over several points, in a room the size of a car interior, avoids the damage single-point EQ does elsewhere. This is the basis for the spatial averaging in `eqfit.py`.
- **[Cecchi2011]** S. Cecchi, L. Palestini, P. Peretti, L. Romoli, F. Piazza, A. Carini, "Evaluation of a Multipoint Equalization System Based on Impulse Response Prototype Extraction," *J. Audio Eng. Soc.* 59(3):110–123, 2011. https://aes2.org/publications/elibrary-page/?id=15779 *(issue number unconfirmed)*
- **[Hatziantoniou2000]** P. D. Hatziantoniou, J. N. Mourjopoulos, "Generalized Fractional-Octave Smoothing of Audio and Acoustic Responses," *J. Audio Eng. Soc.* 48(4):259–280, 2000.
  - Frequency-dependent smoothing; here, 1/12 octave in the modal region, widening to 1/3 octave at high frequencies.
- **[REW-MinPhase]** J. Mulcahy, Room EQ Wizard documentation, "Minimum Phase." https://www.roomeqwizard.com/help/help/html/minimumphase.html
  - Explains why narrow, position-dependent dips must not be boosted. This is the cut-biased rule in `fit_peq()`.
- **[REW-EQ]** Room EQ Wizard documentation, "EQ Window" and "Equaliser preferences." https://www.roomeqwizard.com/help/help/html/eqwindow.html
  - Inspiration for the "match response to target" workflow and boost limits. No REW code is used.
- **[Toole2018]** F. E. Toole, *Sound Reproduction: The Acoustics and Psychoacoustics of Loudspeakers and Rooms*, 3rd ed., Routledge, 2018.
  - EQ is effective at low frequencies, while above the transition region a better loudspeaker is needed. It also covers bass management and why a loudspeaker should be flat before installation.

## Target curves and bass optimization

- **[Dennis2015]** P. Dennis (Nissan North America), "In-Vehicle Audio System Sound Quality Preference Study," *AES 139th Convention*, 2015, paper 9393. https://www.aes.org/e-lib/browse.cfm?elib=17950 *(confirmed from the AES abstract; full text is paywalled and was not read)*
  - Listeners adjusted bass, treble, fade and balance to preference on three music programs; on average they set about +13 dB bass and −2 dB treble relative to flat, with significant differences between individuals. The abstract does not say whether the test was blind. The default `TargetCurve` sits below this (+8 dB) and is meant to be set by listening tests.
- **[Olive2013]** S. E. Olive, T. Welti, E. McMullin, "Listener Preferences for In-Room Loudspeaker and Headphone Target Responses," *AES 135th Convention*, 2013, paper 8994. https://aes.org/publications/elibrary-page/?id=17042
  - From the abstract: listeners adjusted bass and treble on a loudspeaker system equalized to a flat in-room target and on a headphone equalized to match it; on average they preferred about 2 dB more bass and treble from the loudspeakers than from the headphone, with significant variation due to taste and listener training. The abstract gives no absolute bass figure for the in-room target (the "+5 to +11 dB" range once quoted here is unconfirmed and has been removed).
- **[Welti2006]** T. Welti, A. Devantier, "Low-Frequency Optimization Using Multiple Subwoofers," *J. Audio Eng. Soc.* 54(5):347–364, 2006.
  - Optimizing bass across several seats, not one; the basis of the multi-seat subwoofer delay and polarity search.
- **[MSO]** A. C. (Andy C.), *Multi-Sub Optimizer* (software). https://www.andyc.diy-audio-engineering.org/mso/html/ *(URL unconfirmed; described in our research from user forums such as https://www.avforums.com/threads/multi-sub-optimizer-eq-for-multiple-subs.2221963/)*
  - Inspiration for jointly optimizing delay and polarity of bass sources over several listening positions.

## Channel layouts and upmixing (architecture)

- **[ITU-R-BS775]** ITU-R BS.775, *Multichannel stereophonic sound system with and without accompanying picture*. 5.1 layout and downmix practice.
- **[ITU-R-BS2051]** ITU-R BS.2051, *Advanced sound system for programme production*. Layouts with height channels.
- **[DolbyAtmosAuto]** Dolby, "Dolby Atmos for cars." https://www.dolby.com/en-gb/dolby-atmos-for-cars/
- **[ITU-R-BS2076]** ITU-R BS.2076, *Audio Definition Model*. The open metadata model for channel-, object- and scene-based programmes.
- **[ITU-R-BS2127]** ITU-R BS.2127, *Audio Definition Model renderer for advanced sound systems*. §7.3.11: the allocentric (room-centric, Cartesian) panner used by `objects.py`.
- **[DolbyQualcomm]** Dolby Laboratories and Qualcomm, white paper on Dolby Atmos in the car: a Dolby Digital Plus decoder, an object audio renderer and an automotive renderer. https://professional.dolby.com/globalassets/dolby-qualcomm-white-paper-1.pdf
- **[ATSC-A52]** ATSC A/52, *Digital Audio Compression (AC-3, E-AC-3) Standard*. The Dolby Digital and Dolby Digital Plus bitstreams.
- **[FFmpeg]** FFmpeg project, AC-3/E-AC-3/TrueHD decoders and the E-AC-3 encoder. https://ffmpeg.org/
- **[MS-WAVEFORMATEX]** Microsoft, `WAVEFORMATEXTENSIBLE` and its `dwChannelMask` speaker bits. https://learn.microsoft.com/en-us/windows/win32/api/mmreg/ns-mmreg-waveformatextensible
- **[AvendanoJot2004]** C. Avendano, J.-M. Jot, "A frequency-domain approach to multichannel upmix," *J. Audio Eng. Soc.* 52(7/8):740–749, 2004.
- **[Faller2006]** C. Faller, "Multiple-loudspeaker playback of stereo signals," *J. Audio Eng. Soc.* 54(11):1051–1064, 2006. The least-squares primary/ambient model used here.
- **[Merimaa2007]** J. Merimaa, M. M. Goodwin, J.-M. Jot, "Correlation-based ambience extraction from stereo recordings," AES 123rd Convention, paper 7282, 2007.
- **[PetersonBarney1952]** G. E. Peterson, H. L. Barney, "Control methods used in a study of the vowels," *J. Acoust. Soc. Am.* 24(2):175–184, 1952. Vowel formant frequencies for the synthetic voice.
- **[Logic7]** US 5,796,844 (Lexicon/Harman Logic7 matrix decoding). https://uspto.report/patent/grant/5796844
- **[QuantumLogic]** HARMAN, "How Lexicon QuantumLogic Immersion works." https://harman.helpjuice.com/en_US/how-lexicon-quantumlogic-immersion-works

## Alerts and the safety mixer

- **[ISO15006]** ISO 15006:2011, *Road vehicles — Ergonomic aspects of transport information and control systems — Specifications for in-vehicle auditory presentation*. §4.1 frequency range (200 Hz–8 kHz; main component 400 Hz–2 kHz), §4.2.5 onset to full loudness < ~30 ms, §5.2 temporal priority of safety warnings. Sample: https://cdn.standards.iteh.ai/samples/55322/c8be48b75bb14612b17a38e2ed52980f/ISO-15006-2011.pdf
- **[Edworthy1991]** J. Edworthy, S. Loxley, I. Dennis, "Improving auditory warning design: relationship between warning sound parameters and perceived urgency," *Human Factors* 33(2):205–231, 1991.
- **[UNECE-R48]** UN Regulation No. 48, installation of lighting and light-signalling devices: direction indicators flash at 90 ± 30 times per minute.

## Hardware, bus and diagnostics (architecture)

- **[ADI-A2B]** Analog Devices, A2B transceivers AD2432W (https://www.analog.com/en/products/AD2432W) and ADAA2456 (https://www.analog.com/en/products/ADAA2456.html); "A2B and Ethernet in Automotive Applications" (technical article).
  - Basis for the daisy-chained speaker bus and per-node discovery in the architecture.
- **[TI-TAS6424]** Texas Instruments, TAS6424-Q1 automotive class-D amplifier datasheet (DC/AC load diagnostics, https://ti.com/document-viewer/TAS6424R-Q1/datasheet/GUID-47894922-28D0-4B4E-9585-AB07392DD52F), and application note SLOA282 (https://ti.com/lit/pdf/sloa282).
  - Inspiration for the open, short and missing-speaker checks complementing the acoustic checks in `calibrate.py`.
- **[Klippel]** Klippel GmbH, Near-Field Scanner (NFS) and LSI3 large-signal identification documentation. https://www.klippel.de/products/rd-system/modules/nfs-near-field-scanner.html, https://docs.klippel.de/db-lab/transducer-parameter-identification/lsi3/lsi3.html
  - How driver data for module descriptors (band, sensitivity, excursion limits) would be produced in production.

## Patents studied (architecture background only)

These patents were read to understand how OEM systems approach in-car equalization, upmixing and sound zones. Nothing in this repository implements a patented claim on purpose. Have patents checked by a professional before commercial use.

- US 5,617,480: DSP-based vehicle equalization design system. https://patents.google.com/patent/US5617480
- US 5,796,844: Logic7 matrix decoder. See [Logic7].
- US 7,561,706 (Bose): https://patents.google.com/patent/US7561706B2/en
- US 8,620,006: https://patents.google.com/patent/US8620006
- US 6,859,538: https://patents.google.com/patent/US6859538
- US 9,961,465: https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/9961465
- US 9,743,180: https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/9743180

## In-repository research

- [research/car-audio-tuning-and-speaker-eq.md](research/car-audio-tuning-and-speaker-eq.md): the main report on loudspeaker EQ and how OEMs tune car audio.
- [research/notes/](research/notes/): detailed notes on speaker EQ fundamentals, the OEM tuning workflow, tools and auto-tuning, upmixing and sound zones.
- [speaker-frequency-ranges.md](speaker-frequency-ranges.md): which speaker covers which band.
