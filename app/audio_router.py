"""Low-latency WASAPI audio capture + drift-compensated passthrough router.

Captures PS5 audio from a Windows WASAPI input (or WASAPI loopback) device,
feeds timestamped float32 PCM blocks to the GameSub recognition bridge, and
simultaneously routes the audio ONLY to the selected Windows system output
device (default: Windows WASAPI default audio output) with smooth clock-drift
compensation.
"""

from __future__ import annotations

from concurrent.futures import Future
import ctypes
import math
import queue
import sys
import threading
import time
from typing import Any, Callable

import numpy as np


class _AudioThread:
    """Dedicated single thread for all PortAudio / WASAPI / PyAudioWPatch calls.

    Windows WASAPI requires COM apartment consistency across Pa_Initialize,
    device queries, and stream start/stop calls. Running all PortAudio API
    operations on one dedicated STA/MTA thread eliminates cross-thread -9999
    host errors when triggered from HTTP request handler threads.
    """

    def __init__(self) -> None:
        self._q: queue.Queue[tuple[Callable[[], Any], Future]] = queue.Queue()
        self._tid: int | None = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="WasapiControlThread", daemon=True)
        self._thread.start()
        self._ready.wait()

    def _run(self) -> None:
        self._tid = threading.get_ident()
        if sys.platform == "win32":
            try:
                # COINIT_APARTMENTTHREADED (0x2) matches PortAudio WASAPI default expectation
                ctypes.windll.ole32.CoInitializeEx(None, 0x2)
            except Exception:
                pass
        self._ready.set()
        while True:
            fn, fut = self._q.get()
            try:
                fut.set_result(fn())
            except BaseException as exc:
                fut.set_exception(exc)

    def call(self, fn: Callable[[], Any]) -> Any:
        if threading.get_ident() == self._tid:
            return fn()
        fut: Future = Future()
        self._q.put((fn, fut))
        return fut.result()


_AUDIO_THREAD = _AudioThread()


def _channel_mask(channels: int) -> int:
    if channels == 1:
        return 0x4
    if channels == 2:
        return 0x3
    if channels == 6:
        return 0x3F
    if channels == 8:
        return 0x63F
    return (1 << max(1, min(8, channels))) - 1


def _find_wasapi_hostapi(sd) -> int | None:
    for idx, h in enumerate(sd.query_hostapis()):
        if "WASAPI" in str(h.get("name", "")):
            return idx
    return None


def list_audio_devices() -> dict[str, Any]:
    """Return available WASAPI input, loopback, and output devices."""
    return _AUDIO_THREAD.call(_list_audio_devices_impl)


def _list_audio_devices_impl() -> dict[str, Any]:
    import sounddevice as sd

    hosts = sd.query_hostapis()
    wasapi_idx = _find_wasapi_hostapi(sd)
    all_devs = sd.query_devices()

    default_in_idx = hosts[wasapi_idx]["default_input_device"] if wasapi_idx is not None else sd.default.device[0]
    default_out_idx = hosts[wasapi_idx]["default_output_device"] if wasapi_idx is not None else sd.default.device[1]

    inputs: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []

    for i, d in enumerate(all_devs):
        host_name = hosts[d["hostapi"]]["name"]
        if wasapi_idx is not None and d["hostapi"] != wasapi_idx:
            continue
        if d["max_input_channels"] > 0:
            inputs.append(
                {
                    "id": f"input:{d['name']}",
                    "index": i,
                    "kind": "input",
                    "name": d["name"],
                    "hostapi": host_name,
                    "samplerate": int(d["default_samplerate"]),
                    "channels": int(d["max_input_channels"]),
                    "is_default": i == default_in_idx,
                }
            )
        if d["max_output_channels"] > 0:
            outputs.append(
                {
                    "id": f"output:{d['name']}",
                    "index": i,
                    "kind": "output",
                    "name": d["name"],
                    "hostapi": host_name,
                    "samplerate": int(d["default_samplerate"]),
                    "channels": int(d["max_output_channels"]),
                    "is_default": i == default_out_idx,
                }
            )

    loopbacks: list[dict[str, Any]] = []
    if sys.platform == "win32":
        try:
            import pyaudiowpatch as pa

            with pa.PyAudio() as manager:
                for d in manager.get_loopback_device_info_generator():
                    if d["maxInputChannels"] > 0:
                        loopbacks.append(
                            {
                                "id": f"loopback:{d['name']}",
                                "index": int(d["index"]),
                                "kind": "loopback",
                                "name": d["name"],
                                "hostapi": "Windows WASAPI 回环",
                                "samplerate": int(d["defaultSampleRate"]),
                                "channels": int(d["maxInputChannels"]),
                                "is_default": False,
                            }
                        )
        except Exception:
            pass

    default_input_name = all_devs[default_in_idx]["name"] if isinstance(default_in_idx, int) and 0 <= default_in_idx < len(all_devs) else ""
    default_output_name = all_devs[default_out_idx]["name"] if isinstance(default_out_idx, int) and 0 <= default_out_idx < len(all_devs) else ""

    return {
        "inputs": inputs,
        "loopbacks": loopbacks,
        "outputs": outputs,
        "default_input_name": default_input_name,
        "default_output_name": default_output_name,
    }


def _match_channels(frames: np.ndarray, out_channels: int) -> np.ndarray:
    in_ch = frames.shape[1]
    if in_ch == out_channels:
        return frames
    if in_ch == 1 and out_channels >= 2:
        return np.repeat(frames, out_channels, axis=1)
    if in_ch > out_channels:
        if out_channels == 2:
            return frames[:, :2]
        return np.mean(frames, axis=1, keepdims=True)
    # Pad extra output channels with zeros (e.g. stereo -> 5.1 front L/R)
    padded = np.zeros((frames.shape[0], out_channels), dtype=np.float32)
    padded[:, :in_ch] = frames
    return padded


class DriftCompensatedRingBuffer:
    """Thread-safe float32 ring buffer with smooth fractional-rate drift control.

    Absorbs clock mismatch between separate capture and playback audio hardware
    (e.g. motherboard USB audio input vs USB speaker DAC) without clicks or
    ever-growing latency.
    """

    def __init__(self, in_rate: int, out_rate: int, channels: int, target_ms: int = 30) -> None:
        self.in_rate = max(8000, int(in_rate))
        self.out_rate = max(8000, int(out_rate))
        self.channels = max(1, int(channels))
        self.base_ratio = self.in_rate / self.out_rate
        self.target_frames = max(256, int(round(self.in_rate * target_ms / 1000.0)))
        self.capacity = max(self.target_frames * 8, int(self.in_rate * 0.5))

        self._lock = threading.Lock()
        self._buf = np.zeros((self.capacity, self.channels), dtype=np.float32)
        self._read_pos = 0.0  # fractional read cursor in [0, capacity)
        self._write_idx = 0
        self._available = 0.0
        self._primed = False

        self.underruns = 0
        self.overruns = 0
        self.last_ratio = self.base_ratio
        self.last_fill_ms = 0.0

    def reset(self) -> None:
        with self._lock:
            self._read_pos = 0.0
            self._write_idx = 0
            self._available = 0.0
            self._primed = False

    def write(self, frames: np.ndarray) -> None:
        n = frames.shape[0]
        if n == 0:
            return
        if frames.shape[1] != self.channels:
            frames = _match_channels(frames, self.channels)
        with self._lock:
            # If buffer is dangerously full (> 3.2x target), trim smoothly to 1.3x target
            max_keep = min(self.capacity - n - 8, int(self.target_frames * 3.2))
            if self._available + n > max_keep and max_keep > self.target_frames:
                drop = (self._available + n) - int(self.target_frames * 1.3)
                if drop > 0:
                    self._read_pos = (self._read_pos + drop) % self.capacity
                    self._available = max(0.0, self._available - drop)
                    self.overruns += 1

            # If still larger than capacity, keep tail
            if n >= self.capacity - 4:
                frames = frames[-(self.capacity // 2) :]
                n = frames.shape[0]
                self._read_pos = 0.0
                self._write_idx = 0
                self._available = 0.0

            end = self._write_idx + n
            if end <= self.capacity:
                self._buf[self._write_idx : end] = frames
            else:
                first = self.capacity - self._write_idx
                self._buf[self._write_idx :] = frames[:first]
                self._buf[: n - first] = frames[first:]
            self._write_idx = end % self.capacity
            self._available = min(float(self.capacity - 2), self._available + n)
            if not self._primed and self._available >= self.target_frames * 0.85:
                self._primed = True

    def read(self, out_frames: int, gain: float) -> np.ndarray:
        out = np.zeros((out_frames, self.channels), dtype=np.float32)
        with self._lock:
            if not self._primed:
                self.last_fill_ms = self._available * 1000.0 / self.in_rate
                return out

            # Smooth proportional clock-drift adjustment (+/- 0.25% max, inaudible)
            err = (self._available - self.target_frames) / max(1.0, float(self.target_frames))
            corr = max(-0.0025, min(0.0025, err * 0.0012))
            step = self.base_ratio * (1.0 + corr)
            needed = out_frames * step + 1.0

            if self._available < needed:
                # Underrun: play whatever is left with a quick fade-out, then re-prime
                playable = int(max(0.0, (self._available - 1.0) / step))
                if playable > 1:
                    self._read_interpolated(out[:playable], playable, step)
                    fade = np.linspace(1.0, 0.0, min(playable, 64), dtype=np.float32)[:, None]
                    out[playable - len(fade) : playable] *= fade
                self._read_pos = float(self._write_idx)
                self._available = 0.0
                self._primed = False
                self.underruns += 1
                self.last_fill_ms = 0.0
                if gain != 1.0:
                    out *= gain
                return out

            self._read_interpolated(out, out_frames, step)
            consumed = out_frames * step
            self._read_pos = (self._read_pos + consumed) % self.capacity
            self._available = max(0.0, self._available - consumed)
            self.last_ratio = step
            self.last_fill_ms = self._available * 1000.0 / self.in_rate

        if gain != 1.0:
            out *= gain
            np.clip(out, -1.0, 1.0, out=out)
        return out

    def _read_interpolated(self, dst: np.ndarray, count: int, step: float) -> None:
        positions = (self._read_pos + np.arange(count, dtype=np.float64) * step) % self.capacity
        i0 = np.floor(positions).astype(np.int64)
        frac = (positions - i0).astype(np.float32)[:, None]
        i1 = (i0 + 1) % self.capacity
        dst[:] = self._buf[i0] * (1.0 - frac) + self._buf[i1] * frac


class AudioRouter:
    """Manages PS5 audio capture and optional low-latency system-output passthrough."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.running = False
        self.error = ""

        self._in_stream = None
        self._out_stream = None
        self._pa_manager = None
        self._is_loopback = False
        self._ring: DriftCompensatedRingBuffer | None = None

        self.pcm_queue: queue.Queue[tuple[int, np.ndarray]] = queue.Queue(maxsize=96)

        self.input_name = ""
        self.input_id = ""
        self.input_rate = 48000
        self.input_channels = 2
        self.input_channel_mask = 0x3

        self.output_name = ""
        self.output_id = ""
        self.output_rate = 48000
        self.output_channels = 2

        self.passthrough_requested = True
        self.passthrough_active = False
        self.passthrough_reason = ""
        self.volume = 1.0
        self.muted = False
        self.latency_ms = 30

        # Live metering (updated from audio callback)
        self.level_db = -90.0
        self.peak_db = -90.0
        self.signal_active = False
        self.dropped_pcm_blocks = 0
        self._last_callback_ts = 0.0

    def set_passthrough_controls(self, *, volume: float | None = None, muted: bool | None = None) -> None:
        with self._lock:
            if volume is not None:
                self.volume = max(0.0, min(1.5, float(volume)))
            if muted is not None:
                self.muted = bool(muted)

    def _resolve_input(self, requested_id: str, devs: dict[str, Any]) -> dict[str, Any]:
        if requested_id and requested_id != "auto":
            for item in devs["inputs"]:
                if item["id"] == requested_id:
                    return item
            for item in devs["loopbacks"]:
                if item["id"] == requested_id:
                    return item
        # Auto: prefer WASAPI default input
        for item in devs["inputs"]:
            if item.get("is_default"):
                return item
        if devs["inputs"]:
            return devs["inputs"][0]
        if devs["loopbacks"]:
            return devs["loopbacks"][0]
        raise RuntimeError("未找到可用的 Windows WASAPI 音频输入设备")

    def _resolve_output(self, requested_id: str, devs: dict[str, Any]) -> dict[str, Any]:
        if requested_id and requested_id != "system_default":
            for item in devs["outputs"]:
                if item["id"] == requested_id:
                    return item
        for item in devs["outputs"]:
            if item.get("is_default"):
                return item
        if devs["outputs"]:
            return devs["outputs"][0]
        raise RuntimeError("未找到可用的 Windows WASAPI 系统音频输出设备")

    def start(
        self,
        *,
        input_device: str,
        output_device: str,
        passthrough_enabled: bool,
        volume: float,
        muted: bool,
        latency_ms: int,
    ) -> dict[str, Any]:
        return _AUDIO_THREAD.call(
            lambda: self._start_impl(
                input_device=input_device,
                output_device=output_device,
                passthrough_enabled=passthrough_enabled,
                volume=volume,
                muted=muted,
                latency_ms=latency_ms,
            )
        )

    def _start_impl(
        self,
        *,
        input_device: str,
        output_device: str,
        passthrough_enabled: bool,
        volume: float,
        muted: bool,
        latency_ms: int,
    ) -> dict[str, Any]:
        self._stop_impl()
        with self._lock:
            self.error = ""
            self.dropped_pcm_blocks = 0
            self.level_db = -90.0
            self.peak_db = -90.0
            self.signal_active = False
            self.volume = max(0.0, min(1.5, float(volume)))
            self.muted = bool(muted)
            self.latency_ms = max(15, min(150, int(latency_ms)))
            self.passthrough_requested = bool(passthrough_enabled)

            # Drain old PCM queue
            while True:
                try:
                    self.pcm_queue.get_nowait()
                except queue.Empty:
                    break

            try:
                import sounddevice as sd

                devs = list_audio_devices()
                in_dev = self._resolve_input(input_device, devs)
                self._is_loopback = in_dev["kind"] == "loopback"
                self.input_name = in_dev["name"]
                self.input_id = in_dev["id"]
                self.input_rate = int(in_dev["samplerate"])
                self.input_channels = int(in_dev["channels"]) if self._is_loopback else min(2, int(in_dev["channels"]))
                self.input_channel_mask = _channel_mask(self.input_channels)

                # Decide passthrough (strictly disabled on loopback to prevent acoustic feedback!)
                want_passthrough = self.passthrough_requested
                self.passthrough_reason = ""
                if self._is_loopback and want_passthrough:
                    want_passthrough = False
                    self.passthrough_reason = "loopback_auto_disabled"

                if want_passthrough:
                    out_dev = self._resolve_output(output_device, devs)
                    self.output_name = out_dev["name"]
                    self.output_id = out_dev["id"]
                    self.output_rate = int(out_dev["samplerate"])
                    self.output_channels = min(2, int(out_dev["channels"]))
                    self._ring = DriftCompensatedRingBuffer(
                        self.input_rate,
                        self.output_rate,
                        self.output_channels,
                        target_ms=self.latency_ms,
                    )

                    def out_callback(outdata, frames, time_info, status):
                        ring = self._ring
                        if ring is None or self.muted:
                            if ring is not None:
                                # Still advance ring buffer when muted so unmute has zero stale audio
                                ring.read(frames, 0.0)
                            outdata.fill(0)
                            return
                        outdata[:] = ring.read(frames, self.volume)

                    self._out_stream = sd.OutputStream(
                        device=out_dev["index"],
                        samplerate=self.output_rate,
                        channels=self.output_channels,
                        dtype="float32",
                        latency="low",
                        callback=out_callback,
                    )
                    self._out_stream.start()
                    self.passthrough_active = True
                else:
                    # Still record resolved default output name for display
                    try:
                        out_dev = self._resolve_output(output_device, devs)
                        self.output_name = out_dev["name"]
                        self.output_id = out_dev["id"]
                    except Exception:
                        self.output_name = ""
                        self.output_id = ""
                    self._ring = None
                    self.passthrough_active = False

                # Start capture stream
                if self._is_loopback:
                    import pyaudiowpatch as pa

                    self._pa_manager = pa.PyAudio()
                    pa_ref = pa

                    def lb_callback(data, frame_count, clock, status):
                        try:
                            samples = np.frombuffer(data, dtype=np.float32).reshape(frame_count, self.input_channels).copy()
                            self._on_input_frames(samples)
                            return None, pa_ref.paContinue
                        except Exception as exc:
                            self.error = f"回环采集异常: {exc}"
                            return None, pa_ref.paAbort

                    self._in_stream = self._pa_manager.open(
                        input=True,
                        input_device_index=int(in_dev["index"]),
                        format=pa.paFloat32,
                        rate=self.input_rate,
                        channels=self.input_channels,
                        frames_per_buffer=0,
                        stream_callback=lb_callback,
                        start=False,
                    )
                    self._in_stream.start_stream()
                else:
                    def in_callback(indata, frames, time_info, status):
                        self._on_input_frames(indata.copy())

                    self._in_stream = sd.InputStream(
                        device=in_dev["index"],
                        samplerate=self.input_rate,
                        channels=self.input_channels,
                        dtype="float32",
                        latency="low",
                        callback=in_callback,
                    )
                    self._in_stream.start()

                self.running = True
                return self.status()
            except Exception as exc:
                self.error = str(exc)
                self._close_streams()
                raise

    def _on_input_frames(self, samples: np.ndarray) -> None:
        now_us = time.perf_counter_ns() // 1000
        self._last_callback_ts = time.monotonic()

        # 1) Feed low-latency passthrough ring buffer immediately
        ring = self._ring
        if ring is not None:
            ring.write(samples)

        # 2) Compute live level meter
        rms = float(np.sqrt(np.mean(samples * samples)))
        peak = float(np.max(np.abs(samples)))
        self.level_db = round(20.0 * math.log10(max(1e-5, rms)), 1)
        self.peak_db = round(20.0 * math.log10(max(1e-5, peak)), 1)
        self.signal_active = self.level_db > -58.0

        # 3) Enqueue for GameSub worker (non-blocking)
        try:
            self.pcm_queue.put_nowait((now_us, samples))
        except queue.Full:
            try:
                self.pcm_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self.pcm_queue.put_nowait((now_us, samples))
            except queue.Full:
                pass
            self.dropped_pcm_blocks += 1

    def _close_streams(self) -> None:
        in_stream = self._in_stream
        out_stream = self._out_stream
        pa_manager = self._pa_manager
        self._in_stream = None
        self._out_stream = None
        self._pa_manager = None
        self._ring = None
        self.passthrough_active = False
        self.running = False

        if in_stream is not None:
            try:
                if self._is_loopback:
                    in_stream.stop_stream()
                    in_stream.close()
                else:
                    in_stream.stop()
                    in_stream.close()
            except Exception:
                pass
        if pa_manager is not None:
            try:
                pa_manager.terminate()
            except Exception:
                pass
        if out_stream is not None:
            try:
                out_stream.stop()
                out_stream.close()
            except Exception:
                pass

    def stop(self) -> None:
        _AUDIO_THREAD.call(self._stop_impl)

    def _stop_impl(self) -> None:
        with self._lock:
            self._close_streams()
            self.level_db = -90.0
            self.peak_db = -90.0
            self.signal_active = False

    def status(self) -> dict[str, Any]:
        with self._lock:
            ring = self._ring
            stale = self.running and self._last_callback_ts > 0 and (time.monotonic() - self._last_callback_ts) > 1.5
            return {
                "running": self.running,
                "error": self.error,
                "stale": stale,
                "input_id": self.input_id,
                "input_name": self.input_name,
                "input_rate": self.input_rate,
                "input_channels": self.input_channels,
                "input_channel_mask": self.input_channel_mask,
                "is_loopback": self._is_loopback,
                "output_id": self.output_id,
                "output_name": self.output_name,
                "output_rate": self.output_rate,
                "output_channels": self.output_channels,
                "passthrough_requested": self.passthrough_requested,
                "passthrough_active": self.passthrough_active,
                "passthrough_reason": self.passthrough_reason,
                "volume": round(self.volume, 2),
                "muted": self.muted,
                "latency_ms": self.latency_ms,
                "buffer_fill_ms": round(ring.last_fill_ms, 1) if ring is not None else 0.0,
                "underruns": ring.underruns if ring is not None else 0,
                "overruns": ring.overruns if ring is not None else 0,
                "level_db": self.level_db if self.running else -90.0,
                "peak_db": self.peak_db if self.running else -90.0,
                "signal_active": self.signal_active if self.running else False,
                "dropped_pcm_blocks": self.dropped_pcm_blocks,
            }
