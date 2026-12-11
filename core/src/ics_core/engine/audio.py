"""Audio backends: where the engine's blocks go.

- HeadphoneOutput: speaker feeds -> BinauralRenderer -> a stereo device (headphones).
- MultichannelOutput: speaker feeds -> a multichannel interface via a channel map (bench
  with real amplifiers and drivers; Phase 1 hardware path).
- VirtualClock: no device; renders in real time so meters and the monitor still run.

All of them call `pull()` once per block from their own thread. An exception in the audio
path outputs silence for that block and is recorded (never raised inside the callback).
"""

from __future__ import annotations

import threading
import time
import traceback
from collections.abc import Callable

import numpy as np

from .auralizer import BinauralRenderer
from .runtime import Engine


class _Backend:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.errors: list[str] = []
        self.xruns = 0
        self.running = False

    def _safe(self, fn: Callable[[int], np.ndarray], n: int, channels: int) -> np.ndarray:
        try:
            return fn(n)
        except Exception:                      # never let an exception reach the audio driver
            if len(self.errors) < 20:
                self.errors.append(traceback.format_exc(limit=3))
            return np.zeros((channels, n))


class HeadphoneOutput(_Backend):
    def __init__(self, engine: Engine, renderer: BinauralRenderer, device: int | str | None = None) -> None:
        super().__init__(engine)
        self.renderer, self.device = renderer, device
        self._stream = None

    def pull(self, n: int) -> np.ndarray:
        ids, y = self.engine.render(n)
        return self.renderer.process(ids, y)

    def start(self) -> None:
        import sounddevice as sd

        def callback(outdata, frames, _time, status) -> None:
            if status.output_underflow:
                self.xruns += 1
            outdata[:] = self._safe(self.pull, frames, 2).T.astype(np.float32)

        self._stream = sd.OutputStream(samplerate=self.engine.fs, channels=2, blocksize=self.engine.block,
                                       dtype="float32", device=self.device, latency="high", callback=callback)
        self._stream.start()
        self.running = True

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
        self.running = False


class MultichannelOutput(_Backend):
    """channel_map: output id ('o:FL_PILLAR') -> device channel index (0-based)."""

    def __init__(self, engine: Engine, channel_map: dict[str, int], device: int | str | None = None) -> None:
        super().__init__(engine)
        self.channel_map, self.device = channel_map, device
        self.channels = max(channel_map.values()) + 1 if channel_map else 2
        self._stream = None

    def pull(self, n: int) -> np.ndarray:
        ids, y = self.engine.render(n)
        out = np.zeros((self.channels, n))
        for k, oid in enumerate(ids):
            ch = self.channel_map.get(oid)
            if ch is not None:
                out[ch] = y[k]
        return out

    def start(self) -> None:
        import sounddevice as sd

        def callback(outdata, frames, _time, status) -> None:
            if status.output_underflow:
                self.xruns += 1
            outdata[:] = self._safe(self.pull, frames, self.channels).T.astype(np.float32)

        self._stream = sd.OutputStream(samplerate=self.engine.fs, channels=self.channels, blocksize=self.engine.block,
                                       dtype="float32", device=self.device, latency="high", callback=callback)
        self._stream.start()
        self.running = True

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
        self.running = False


class VirtualClock(_Backend):
    """Renders at real-time pace without a device (optionally through the renderer)."""

    def __init__(self, engine: Engine, renderer: BinauralRenderer | None = None) -> None:
        super().__init__(engine)
        self.renderer = renderer
        self._thread: threading.Thread | None = None

    def pull(self, n: int) -> np.ndarray:
        ids, y = self.engine.render(n)
        return self.renderer.process(ids, y) if self.renderer else y

    def start(self) -> None:
        self.running = True

        def loop() -> None:
            period = self.engine.block / self.engine.fs
            t_next = time.perf_counter()
            while self.running:
                self._safe(self.pull, self.engine.block, 2)
                t_next += period
                lag = time.perf_counter() - t_next
                if lag < 0:
                    time.sleep(-lag)
                elif lag > 0.2:
                    # Starved: a real device would have glitched. Count it and resynchronise.
                    # (Smaller lags are OS timer granularity, ~15 ms on Windows: render on to catch up.)
                    self.xruns += 1
                    t_next = time.perf_counter()

        self._thread = threading.Thread(target=loop, name="virtual-audio", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.running = False
        if self._thread:
            self._thread.join(timeout=1)
