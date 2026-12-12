# Third-party notices

The project's own code is MIT-licensed ([`LICENSE`](LICENSE)); its documentation and the course
are CC BY 4.0 ([`docs/LICENSE.md`](docs/LICENSE.md)). This file lists what comes from others.

## Bundled in this repository

| Component | Where | Licence | Source |
|---|---|---|---|
| KaTeX 0.16.9 (maths typesetting) | `docs/course/vendor/katex/` | MIT, © Khan Academy and other contributors | https://github.com/KaTeX/KaTeX |
| Red Hat Display, Red Hat Text, Red Hat Mono (fonts) | `docs/course/vendor/fonts/` | SIL Open Font Licence 1.1, © The Red Hat Project Authors | https://github.com/RedHatOfficial/RedHatFont |

The licence texts are next to the files (`LICENSE` in each folder).

## Downloaded at run time, not redistributed

These data sets are fetched into `out/` by the user (see `docs/learn/tuning-guide.md`) and are
not part of the repository. Their licences apply to anyone who downloads them.

| Data | Licence | Source |
|---|---|---|
| SADIE II KEMAR head-related transfer functions (University of York, 2018) | Apache-2.0 | https://www.york.ac.uk/sadie-project/database.html |
| AutoEq headphone data: Beyerdynamic DT 770 Pro measurement and parametric EQ by oratory1990, diffuse-field target | AutoEq repository: MIT; measurements credited to their authors | https://github.com/jaakkopasanen/AutoEq |

## Standards whose published coefficients are used

The code evaluates equations and coefficient tables published in standards, with citations in
[`docs/references.md`](docs/references.md): ISO 226:2003 (equal-loudness contours, Eq. 1–2 and
Table 1), ITU-R BS.1770 (K-weighting filter coefficients), IEC 61260 (fractional-octave band
centres), ITU-R BS.775 and BS.2051 (loudspeaker layouts). The standards themselves are not
reproduced and remain the copyright of ISO, IEC and ITU.

## External programs and libraries

- **FFmpeg** decodes compressed multichannel formats when it is installed on the user's machine.
  It is not bundled. Licence: LGPL-2.1+ or GPL, depending on the build (https://ffmpeg.org/legal.html).
- **Python dependencies** are installed from PyPI by `uv` and are not bundled: NumPy (BSD-3-Clause),
  SciPy (BSD-3-Clause), jsonschema (MIT), PyYAML (MIT), h5py (BSD-3-Clause), sounddevice (MIT),
  Matplotlib (PSF-based Matplotlib licence), pytest (MIT), ruff (MIT).

## Trademarks

Dolby, Dolby Atmos, Dolby Digital, Dolby Digital Plus and Dolby TrueHD are trademarks of Dolby
Laboratories. DTS:X is a trademark of Xperi. Logic7 and QuantumLogic are trademarks of Harman
International; Centerpoint is a trademark of Bose Corporation. Other product names belong to their
owners. They are named only to describe compatibility or industry practice. This project is not
affiliated with or endorsed by any of these companies.
