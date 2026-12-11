# 5.1, 7.1 and Dolby Atmos in a car

How a surround or immersive recording becomes sound from a car's speakers, how this project does it,
and how to hear it in ICS Studio. Companion to the [tuning handbook](tuning-guide.md).

## 1. Channels, beds and objects

**Channel-based** formats store one signal per speaker position:

| Name | Channels | Speakers |
|---|---|---|
| 2.0 | 2 | front left, front right |
| 5.1 | 6 | + centre, two surrounds (about ±110°), LFE |
| 7.1 | 8 | surrounds split into side (±90°) and back (±135°) |
| 7.1.4 | 12 | + four height speakers, front and back, on each side |

The three numbers are: ear-level speakers, LFE (low-frequency effects) channels, height speakers.
7.1.4 is System J of ITU-R BS.2051 [ITU-R-BS2051]. It is also the channel bed of Dolby Atmos, and the
virtual channel bed of this project's engine (`FL FR C LFE SL SR BL BR TFL TFR TBL TBR`, plus the
headrests).

A channel mix is made for one speaker layout. Played on another layout it has to be **downmixed**
(more channels than speakers) or **upmixed** (fewer channels than speakers).

**Object-based** formats (Dolby Atmos, DTS:X, MPEG-H, the open ITU Audio Definition Model
[ITU-R-BS2076]) add **objects**: mono sounds with metadata, at minimum a position (x, y, z) that can
change over time, and a size. A programme is a **bed** (channels, usually 7.1.2 or 7.1.4) plus
objects. Nothing in it says which speaker plays what. That is decided at playback by a
**renderer** that knows where the speakers really are.

## 2. How the formats reach the car

| Format | What it carries | Where you meet it |
|---|---|---|
| Dolby Digital (AC-3) | up to 5.1, lossy [ATSC-A52] | DVD, broadcast |
| Dolby Digital Plus (E-AC-3) | up to 7.1, lossy; with **JOC** (joint object coding) it carries Atmos | streaming video and music |
| Dolby TrueHD | up to 7.1 lossless; Atmos as an extension | Blu-ray |
| AC-4 | Atmos for broadcast and mobile; IMS (immersive stereo) for headphones | broadcast, some streaming |

Dolby Atmos music services stream Dolby Digital Plus with JOC, at up to about 768 kbps. A Dolby
Digital Plus decoder that does not know JOC still plays the **5.1 or 7.1 core** inside the stream.
That backwards-compatible core is what an ordinary decoder (including FFmpeg [FFmpeg]) gives you.

## 3. What "Dolby Atmos in the car" does

Dolby describes a car implementation as three blocks [DolbyQualcomm]:

1. **Dolby Digital Plus decoder:** turns the stream into the bed plus the object signals and their metadata.
2. **Object audio renderer:** pans every object to its position, frame by frame.
3. **Automotive renderer:** maps the result onto the car's actual speakers, which no home layout
   matches: tweeters in the A-pillars, mids in the doors, a centre in the dash, speakers in the roof
   lining and the headrests.

After that comes the car's own tuning: crossovers, delays, EQ and limiters, tuned by the car maker
and Dolby together [DolbyAtmosAuto]. Two things are harder than in a living room:

- **No sweet spot.** Nobody sits in the middle. Each seat is close to one side and the speakers
  are at very different distances. Atmos mixes use **room-centric** positions: "at the left wall,
  halfway back", not "30° left of the listener". That kind of position means the same place for
  every seat, which suits a car.
- **Height.** A car roof is 20–40 cm above the ears, too close for a convincing "above". Cars
  use roof speakers where there is room, and steer the image with delay and level differences.

Most music is still stereo. A car that plays Dolby Atmos still needs a good stereo upmixer for
everything else.

## 4. How this project realizes it

```
 file / stream ──► media.py ──► 5.1 / 7.1 / 7.1.4 channels ──► channel bed ──┐
   (WAV, FLAC,        (FFmpeg for Dolby; channel mask                         │
    AC-3, E-AC-3,      says which channel is which)                           │
    TrueHD)                                                                   ▼
 stereo ───────────► upmix.py (direct/ambience, centre extraction) ──► channel bed ──► fold-down for
                                                                              ▲        missing speakers
 objects + bed ────► objects.py (allocentric renderer, any layout) ───────────┘        (channels.py)
                                                                                           │
                                                   graph: bass management, crossovers,     ▼
                                                   delays, EQ, per-seat presets ──► speakers
                                                                                           ▲
                                               alerts.py (safety mixer) joins here ────────┘
                                               (after volume, before the speaker protection)
```

- **Multichannel files** need no upmix. Each channel has a bed channel; the WAV channel mask
  [MS-WAVEFORMATEX] or the decoder's layout says which. A 5.1 programme's surrounds play on the
  side (rear-door) channels. A bed channel the car has no speaker for is folded to its neighbours by
  the same fold-down rules the topology uses.
- **Objects** are rendered by `objects.py` with the allocentric panner of ITU-R BS.2127
  [ITU-R-BS2127]. The cabin is a cube: x from left to right, y from back to front, z from ear height
  to the roof. A sound's gain on each speaker is the product of constant-power pans along z (between
  layers), y (between rows) and x (between speakers in a row). Bed channels the layout lacks are
  rendered as objects fixed at their nominal place, so nothing is dropped.
- **Stereo** goes through the upmixer (`engine/upmix.py`). In each frequency band it splits the
  signal into direct sound (panned between L and R) and ambience (uncorrelated), moves direct sound
  between the speakers to the centre speaker, and sends ambience to the doors, roof and headrests
  [AvendanoJot2004], [Faller2006].

What this project does not do is decode Atmos **objects** from a real Dolby stream. That needs
Dolby's licensed decoder and renderer, which is what car makers license. FFmpeg decodes the 5.1/7.1
core. The demo below is a free, synthesized object programme, so you can hear the object rendering
part.

## 5. Try it

The **Programme and alerts** card in the Control window:

1. **Immersive 7.1.4.** "Night drive": rain on the roof (bed), a bird circling overhead, a vehicle
   passing from front left to back right, a voice in the centre, bell notes moving round the cabin,
   thunder from behind and above, sub-bass in the LFE. The top-view plot shows where each object is.
2. **Render to 5.1, then 2.0.** The same programme on fewer speakers: the bird drops from the roof
   to the ear-level speakers, the passing vehicle loses its rear half on 2.0. This is what a
   channel-based mix gives up.
3. **Stereo scene, Upmix Stereo → Matrix → Spatial.** A centred voice, a hard-left string and a
   shaker on the right. With Spatial, the voice moves to the centre speaker and stays put when you
   switch seats; the string stays left. With Matrix, the string leaks into the centre too.
4. **File…** fills in `out/demo/night-drive-5.1.ec3`: the demo's 5.1 render, encoded to Dolby
   Digital Plus. It decodes back to six channels and plays on the bed. Make the files with:

   ```powershell
   uv run ics-core demo
   ```

   That writes 7.1.4, 7.1 and 5.1 WAV files (with channel masks), the object metadata (JSON) and the
   Dolby Digital Plus 5.1 encode, into `out/demo/`.

Your own multichannel music plays the same way: give the path of a 5.1/7.1 WAV or FLAC, or a Dolby
Digital, Dolby Digital Plus or TrueHD file (`.ac3`, `.ec3`, `.mkv`, `.mp4`, `.thd`). Atmos music
files play their 5.1/7.1 core.

## 6. Checks

`ics-core verify` checks this part of the chain:

- **upmix:** transparent when switched off, mono to the centre, hard left stays left, ambience out of the centre, power kept.
- **object-renderer:** constant power at every position and on every layout, bed passes bit-exact, smooth motion.
- **dolby-decode:** a 5.1 tone per channel through a real E-AC-3 encode and decode: each lands on its own channel.
