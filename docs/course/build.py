"""Build the course pages: wrap each lecture body in src/ with the shared head, header and footer.

    python docs/course/build.py

Each src/NN-slug.html starts with a JSON comment: {"search": "...", "toc": [["id", "label"], ...]}.
The lecture list below is the single source for titles, order and the index page.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
COURSE = "Car audio from first principles"

PARTS = [
    ("Part I · Foundations", [
        ("sound", "Sound and decibels", "Pressure waves, wavelength, the decibel, adding sources, octaves and bands."),
        ("sampling", "Sampling and the spectrum", "Nyquist, aliasing, quantization, the DFT and FFT, windows and resolution."),
        ("systems", "Linear systems and the impulse response", "Convolution, frequency response, phase, group delay, minimum phase."),
        ("filters", "Digital filters: the biquad", "Difference equations, poles and zeros, the RBJ cookbook, Q, cascades."),
    ]),
    ("Part II · Speakers and the cabin", [
        ("speakers", "Loudspeakers", "How a driver works, Thiele–Small parameters, the closed box, excursion and heat."),
        ("crossovers", "Crossovers and bass management", "Butterworth and Linkwitz–Riley, summation, choosing the crossover, bass redirection."),
        ("modes", "The cabin at low frequencies", "Standing waves, the modes of a box, the Schroeder frequency, cabin gain."),
        ("reflections", "The cabin at high frequencies", "Image sources, absorption, Sabine and Eyring, reverberation, occupants."),
    ]),
    ("Part III · Measuring and hearing", [
        ("measuring", "Measuring sound in a car", "Exponential sweeps, deconvolution, harmonics, SNR, microphone arrays, real sound cards."),
        ("hearing", "How we hear loudness and pitch", "The ear, equal loudness, A- and K-weighting, critical bands, masking, the missing fundamental."),
        ("spatial", "How we hear direction", "Interaural time and level, head models, HRTFs, the precedence effect, phantom images."),
    ]),
    ("Part IV · The system", [
        ("architecture", "A plug-and-play sound system", "Modules and descriptors, discovery, topology, the channel bed, the DSP graph."),
        ("eq", "Calibration I: the target and the EQ", "Target curves, spatial averaging, smoothing, minimum phase, cut-biased EQ fitting."),
        ("alignment", "Calibration II: time, level and bass", "Delays, levels, polarity, subwoofer alignment, several subs, locating modules, robustness."),
        ("realtime", "The real-time engine", "Blocks and latency, the CPU budget, fixed point and noise shaping, click-free changes."),
        ("protection", "Gain staging and protecting the speakers", "Headroom, look-ahead limiting, excursion and thermal models, dynamic bass EQ, virtual bass."),
    ]),
    ("Part V · Space, listening and judgement", [
        ("rendering", "Spatial rendering in the car", "Stereo imaging per seat, upmixing, the channel bed, objects and alerts."),
        ("auralization", "Hearing the car on headphones", "Binaural rendering, HRTFs, headphone correction, loudness compensation, road noise."),
        ("evaluation", "Judging sound fairly", "Loudness matching, blind tests, ABX statistics, the verification scorecard."),
    ]),
    ("Part VI · Beyond playback", [
        ("zones", "Personal sound zones", "Superposition, pressure matching, regularization, contrast and robustness."),
        ("lms", "Active noise control I: adaptive filters", "The Wiener filter, LMS, filtered-x LMS, step size and the 90° rule."),
        ("anc", "Active noise control II: road noise", "Reference sensors, coherence, causality, multichannel control, the zone of quiet."),
    ]),
    ("Part VII · In the car, by hand", [
        ("installation", "Installing speakers in a car", "Doors as enclosures, panels and rattles, aiming tweeters, amplifier gains, wiring and noise."),
        ("listening", "Critical listening", "Just-noticeable differences, a vocabulary for sound, ear training, reference tracks, avoiding bias."),
        ("tuning", "Tuning a car by hand", "Microphones and sweeps, crossovers, polarity, time alignment, subwoofer phase, levels, EQ, a sandbox."),
    ]),
    ("Capstone", [
        ("capstone", "The whole system, end to end", "From plugging in a module to music at the ears, and where to go next."),
    ]),
]
LECTURES = [(slug, title, blurb) for _, items in PARTS for slug, title, blurb in items]
N = len(LECTURES)
# Pages outside the numbered sequence: (file stem, title shown in the header).
EXTRAS = [
    ("00-toolkit", "Lecture 0 · The maths toolkit"),
    ("glossary", "Glossary and notation"),
    ("errata", "Errata"),
]

HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<meta name="claude:search" content="{search}">
<link rel="stylesheet" href="vendor/fonts/fonts.css">
<link rel="stylesheet" href="vendor/katex/katex.min.css">
<link rel="stylesheet" href="course.css">
<script src="course.js"></script>
</head>
<body>
<header class="top"><a href="index.html">{course}</a><span>{where}</span></header>
"""
TAIL = """<p class="licence">Text and figures: <a href="https://creativecommons.org/licenses/by/4.0/" rel="license">CC BY 4.0</a>. Lab code: MIT. Found an error? <a href="https://github.com/raikar8/In-Car-Sound-System/issues">Report it</a>; corrections are listed in the <a href="errata.html">errata</a>.</p>
<script defer src="vendor/katex/katex.min.js"></script>
<script defer src="vendor/katex/contrib/auto-render.min.js"></script>
</body>
</html>
"""


def page_name(i: int) -> str:
    return f"{i + 1:02d}-{LECTURES[i][0]}.html"


def footer(i: int) -> str:
    prev = (f'<a href="{page_name(i - 1)}"><small>Previous · Lecture {i}</small>{html.escape(LECTURES[i - 1][1])}</a>'
            if i > 0 else '<a href="index.html"><small>Back to</small>Course overview</a>')
    nxt = (f'<a href="{page_name(i + 1)}"><small>Next · Lecture {i + 2}</small>{html.escape(LECTURES[i + 1][1])}</a>'
           if i < N - 1 else '<a href="index.html"><small>Finished?</small>Course overview</a>')
    return f'<footer class="band"><div class="wrap pn">{prev}{nxt}</div></footer>\n'


def build_lecture(i: int) -> None:
    slug, title, _ = LECTURES[i]
    src = HERE / "src" / page_name(i)
    if not src.exists():
        return
    text = src.read_text(encoding="utf-8")
    m = re.match(r"<!--(.*?)-->\s*", text, re.S)
    meta = json.loads(m.group(1)) if m else {}
    body = text[m.end():] if m else text
    toc = "".join(f'<a href="#{a}">{html.escape(b)}</a>' for a, b in meta.get("toc", []))
    body = body.replace("<!--TOC-->", f'<nav class="toc" aria-label="Sections">{toc}</nav>')
    out = (HEAD.format(title=html.escape(title), search=html.escape(meta.get("search", ""), quote=True), course=COURSE,
                       where=f"Lecture {i + 1} of {N}")
           + body.rstrip() + "\n" + footer(i) + TAIL)
    (HERE / page_name(i)).write_text(out, encoding="utf-8")


def build_extra(stem: str, where: str) -> bool:
    src = HERE / "src" / f"{stem}.html"
    if not src.exists():
        return False
    text = src.read_text(encoding="utf-8")
    m = re.match(r"<!--(.*?)-->\s*", text, re.S)
    meta = json.loads(m.group(1)) if m else {}
    body = text[m.end():] if m else text
    toc = "".join(f'<a href="#{a}">{html.escape(b)}</a>' for a, b in meta.get("toc", []))
    body = body.replace("<!--TOC-->", f'<nav class="toc" aria-label="Sections">{toc}</nav>')
    title = meta.get("title", where)
    foot = ('<footer class="band"><div class="wrap pn"><a href="index.html"><small>Back to</small>Course overview</a>'
            f'<a href="{page_name(0)}"><small>Start · Lecture 1</small>{html.escape(LECTURES[0][1])}</a></div></footer>\n')
    out = (HEAD.format(title=html.escape(title), search=html.escape(meta.get("search", ""), quote=True), course=COURSE,
                       where=html.escape(where))
           + body.rstrip() + "\n" + foot + TAIL)
    (HERE / f"{stem}.html").write_text(out, encoding="utf-8")
    return True


def build_index() -> None:
    src = HERE / "src" / "index.html"
    text = src.read_text(encoding="utf-8")
    m = re.match(r"<!--(.*?)-->\s*", text, re.S)
    meta = json.loads(m.group(1))
    body = text[m.end():]
    k = 0
    parts = []
    for name, items in PARTS:
        cards = []
        for slug, title, blurb in items:
            cards.append(f'<a href="{page_name(k)}"><small>Lecture {k + 1}</small><b>{html.escape(title)}</b>'
                         f'<span>{html.escape(blurb)}</span></a>')
            k += 1
        parts.append(f'<h2>{html.escape(name)}</h2>\n<div class="grid-cards">{"".join(cards)}</div>')
    body = body.replace("<!--LECTURES-->", "\n".join(parts))
    out = (HEAD.format(title=COURSE, search=html.escape(meta["search"], quote=True), course=COURSE, where=f"{N} lectures")
           + body.rstrip() + "\n" + TAIL)
    (HERE / "index.html").write_text(out, encoding="utf-8")


if __name__ == "__main__":
    for i in range(N):
        build_lecture(i)
    extras = sum(build_extra(stem, where) for stem, where in EXTRAS)
    build_index()
    print(f"{extras} extra pages; ", end="")
    print(f"built {sum((HERE / page_name(i)).exists() for i in range(N))} of {N} lectures + index")
