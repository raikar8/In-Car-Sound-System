"""Multichannel and Dolby sources: from a file to the car's channel bed.

The engine's virtual channel bed is FL FR C LFE SL SR BL BR TFL TFR TBL TBR (+ headrests):
the 7.1.4 layout of ITU-R BS.2051 System J [ITU-R-BS2051], which is also the bed of Dolby Atmos.
So a 5.1, 7.1 or 7.1.4 programme needs no upmix at all: each channel goes to its bed
channel, and the fold-down rules (channels.py) move channels the car has no speakers for.

- **WAV/FLAC**: which channel is which comes from the WAVE_FORMAT_EXTENSIBLE channel mask
  [MS-WAVEFORMATEX] (one bit per speaker position, channels stored in bit order). Without a
  mask the usual layout for the channel count is assumed.
- **Dolby Digital (AC-3), Dolby Digital Plus (E-AC-3) and Dolby TrueHD** are decoded to PCM by
  FFmpeg [FFmpeg], [ATSC-A52]. A Dolby Atmos stream carries a channel bed plus moving objects;
  FFmpeg decodes the bed (5.1 or 7.1), not the objects. Rendering the objects needs Dolby's
  licensed renderer, which is what car makers license for "Dolby Atmos in the car".
- A 5.1 programme's surrounds (at about +-110 deg) play on the side/rear-door channels SL/SR,
  whether the file labels them "back" or "side".
"""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# WAVE_FORMAT_EXTENSIBLE speaker bits, in the order channels are stored.
SPEAKER_BITS = [(0x1, "FL"), (0x2, "FR"), (0x4, "C"), (0x8, "LFE"), (0x10, "BL"), (0x20, "BR"),
                (0x40, "FLC"), (0x80, "FRC"), (0x100, "BC"), (0x200, "SL"), (0x400, "SR"), (0x800, "TC"),
                (0x1000, "TFL"), (0x2000, "TFC"), (0x4000, "TFR"), (0x8000, "TBL"), (0x10000, "TBC"),
                (0x20000, "TBR")]
BIT = {name: bit for bit, name in SPEAKER_BITS}
MASK_714 = sum(BIT[c] for c in ("FL", "FR", "C", "LFE", "BL", "BR", "SL", "SR", "TFL", "TFR", "TBL", "TBR"))
DEFAULT_MASKS = {1: 0x4, 2: 0x3, 3: 0x7, 4: 0x33, 5: 0x607, 6: 0x60F, 8: 0x63F, 10: 0x63F | 0x5000, 12: MASK_714}
DECODE_SUFFIXES = {".ac3", ".eac3", ".ec3", ".thd", ".mlp", ".mka", ".mkv", ".mp4", ".m4a", ".mov", ".flac",
                   ".ogg", ".opus", ".mp3", ".aac", ".wv", ".dts"}
_S = 10 ** (-3 / 20)
# Channels without a bed channel of their own: shared between neighbours at equal power.
_SPREAD = {"FLC": (("FL", 0.924), ("C", 0.383)), "FRC": (("FR", 0.924), ("C", 0.383)),
           "BC": (("BL", _S), ("BR", _S)), "TFC": (("TFL", _S), ("TFR", _S)), "TBC": (("TBL", _S), ("TBR", _S)),
           "TC": (("TFL", 0.5), ("TFR", 0.5), ("TBL", 0.5), ("TBR", 0.5))}


@dataclass
class MediaInfo:
    path: str
    codec: str = "pcm"
    codec_name: str = "PCM"
    profile: str = ""
    channels: int = 0
    layout: str = ""                         # e.g. 5.1, 7.1, 7.1.4
    labels: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    seconds: float = 0.0

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("path", "codec", "codec_name", "profile", "channels", "layout",
                                               "labels", "notes", "seconds")}


def wav_channel_mask(path: str | Path) -> int | None:
    """dwChannelMask of a WAVE_FORMAT_EXTENSIBLE file, or None."""
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
            return None
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                return None
            cid, size = hdr[:4], struct.unpack("<I", hdr[4:])[0]
            if cid == b"fmt ":
                fmt = f.read(size)
                tag = struct.unpack("<H", fmt[:2])[0]
                if tag == 0xFFFE and len(fmt) >= 24:
                    return struct.unpack("<I", fmt[20:24])[0]
                return None
            f.seek(size + (size & 1), 1)


def labels_for(channels: int, mask: int | None) -> list[str]:
    mask = mask if mask else DEFAULT_MASKS.get(channels, 0)
    names = [name for bit, name in SPEAKER_BITS if mask & bit]
    if len(names) < channels:                                    # mask too short: name the rest by number
        names += [f"ch{i + 1}" for i in range(len(names), channels)]
    return names[:channels]


def layout_name(labels: list[str]) -> str:
    lfe = "LFE" in labels
    tops = sum(1 for x in labels if x.startswith("T"))
    main = len([x for x in labels if x != "LFE" and not x.startswith("T") and not x.startswith("ch")])
    if main <= 2 and not tops and not lfe:
        return "mono" if main == 1 else "stereo"
    return f"{main}.{int(lfe)}" + (f".{tops}" if tops else "")


def to_bed(data: np.ndarray, labels: list[str]) -> tuple[dict[str, np.ndarray], list[str]]:
    """(channels, n) -> bed channels. Returns (bed signals, notes)."""
    notes = []
    labels = list(labels)
    if {"BL", "BR"} <= set(labels) and not ({"SL", "SR"} & set(labels)):
        labels = ["SL" if x == "BL" else "SR" if x == "BR" else x for x in labels]
        notes.append("5.1 surrounds played on the side (rear-door) channels")
    bed: dict[str, np.ndarray] = {}
    for row, name in zip(data, labels, strict=False):
        if name in _SPREAD:
            for target, g in _SPREAD[name]:
                bed[target] = bed.get(target, 0) + g * row
            notes.append(f"{name} spread over {', '.join(t for t, _ in _SPREAD[name])}")
        elif name.startswith("ch"):
            notes.append(f"{name}: unknown position, not played")
        else:
            bed[name] = bed.get(name, 0) + row
    return bed, notes


# ---- FFmpeg -----------------------------------------------------------------------------------

def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def probe(path: str | Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "stream=codec_name,codec_long_name,profile,channels,channel_layout,sample_rate:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, timeout=60, check=False)
    if out.returncode != 0:
        raise ValueError(f"cannot read {Path(path).name}: {out.stderr.strip() or 'ffprobe failed'}")
    js = json.loads(out.stdout or "{}")
    if not js.get("streams"):
        raise ValueError(f"{Path(path).name} has no audio stream")
    s = js["streams"][0]
    s["duration"] = float(js.get("format", {}).get("duration") or 0)
    return s


CODEC_NAMES = {"ac3": "Dolby Digital (AC-3)", "eac3": "Dolby Digital Plus (E-AC-3)", "truehd": "Dolby TrueHD",
               "mlp": "Meridian Lossless Packing", "dts": "DTS", "flac": "FLAC", "aac": "AAC", "opus": "Opus",
               "mp3": "MP3", "vorbis": "Vorbis", "alac": "Apple Lossless"}


def decode(path: str | Path, cache_dir: str | Path, fs: int = 48000) -> tuple[Path, MediaInfo]:
    """Decode any FFmpeg-readable audio file to a 32-bit float WAV with its channel mask (cached)."""
    path = Path(path)
    if not ffmpeg_available():
        raise ValueError("FFmpeg is needed for this file type; install it (winget install Gyan.FFmpeg) or use WAV")
    st = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}|{fs}".encode()).hexdigest()[:16]
    cache = Path(cache_dir) / "decoded"
    cache.mkdir(parents=True, exist_ok=True)
    wav = cache / f"{key}.wav"
    s = probe(path)
    info = MediaInfo(str(path), s.get("codec_name", "?"), CODEC_NAMES.get(s.get("codec_name", ""), s.get("codec_long_name", "")),
                     s.get("profile", "") or "", int(s.get("channels", 0)), s.get("channel_layout", ""),
                     seconds=float(s.get("duration", 0)))
    if "atmos" in info.profile.lower():
        info.notes.append("Dolby Atmos: the channel bed is decoded and played; the moving objects need Dolby's "
                          "licensed renderer and are not decoded")
    if not wav.exists():
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(path), "-map", "0:a:0",
                            "-c:a", "pcm_f32le", "-ar", str(fs), str(wav)], capture_output=True, text=True,
                           timeout=600, check=False)
        if r.returncode != 0:
            wav.unlink(missing_ok=True)
            raise ValueError(f"FFmpeg could not decode {path.name}: {r.stderr.strip()[-300:]}")
    return wav, info


def load(path: str | Path, fs: int = 48000, cache_dir: str | Path | None = None) -> tuple[np.ndarray, list[str], MediaInfo]:
    """Read an audio file: (data (channels, n) at fs, channel labels, info)."""
    from scipy.io import wavfile
    from scipy.signal import resample_poly

    path = Path(path)
    if not path.exists():
        raise ValueError(f"file not found: {path}")
    info = MediaInfo(str(path))
    src = path
    if path.suffix.lower() in DECODE_SUFFIXES:
        src, info = decode(path, cache_dir or Path.cwd() / "out" / "cache", fs)
    rate, data = wavfile.read(str(src))
    data = np.asarray(data)
    if data.dtype.kind == "i":
        data = data.astype(np.float64) / float(np.iinfo(data.dtype).max)
    elif data.dtype.kind == "u":
        data = (data.astype(np.float64) - 128) / 128
    data = np.atleast_2d(data.astype(np.float64).T if data.ndim == 2 else data[None, :])
    if rate != fs:
        g = int(np.gcd(int(rate), fs))
        data = resample_poly(data, fs // g, int(rate) // g, axis=1)
    labels = labels_for(data.shape[0], wav_channel_mask(src))
    info.channels = data.shape[0]
    info.labels = labels
    info.layout = layout_name(labels)
    info.seconds = data.shape[1] / fs
    if info.codec == "pcm":
        info.codec_name = "PCM (WAV)"
    return data, labels, info


def write_wav(path: str | Path, data: np.ndarray, fs: int, mask: int) -> None:
    """32-bit float WAVE_FORMAT_EXTENSIBLE with a channel mask (so players know which channel is which)."""
    data = np.asarray(data, dtype="<f4")
    ch, n = data.shape
    sub = bytes.fromhex("0300000000001000800000aa00389b71")   # KSDATAFORMAT_SUBTYPE_IEEE_FLOAT
    fmt = struct.pack("<HHIIHHHHI", 0xFFFE, ch, fs, fs * ch * 4, ch * 4, 32, 22, 32, mask) + sub
    payload = data.T.tobytes()
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(payload)) + b"WAVE")
        f.write(b"fmt " + struct.pack("<I", len(fmt)) + fmt)
        f.write(b"data" + struct.pack("<I", len(payload)) + payload)
