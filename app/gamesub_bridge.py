"""Managed GameSub veyra-worker sidecar bridge using VASR Protocol v2.

Spawns GameSub's embedded Python 3.12 runtime with all enabled resources
(radio, music, npc, police_unified), feeds live multichannel float32 PCM over
stdin with credit flow control, and maintains a thread-safe live HUD snapshot
and deduplicated transcript history for SSE clients.
"""

from __future__ import annotations

import copy
import json
import os
import queue
import struct
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .audio_router import AudioRouter

HEADER = struct.Struct("<IIQqII")
MAGIC = 0x52534156
FRAME_CONFIG = 1
FRAME_RESET = 2
FRAME_AUDIO = 3
FRAME_QUIT = 4
FRAME_GAP = 5

MAX_AUDIO_PAYLOAD = 8192  # Well below GameSub's 16384 byte ceiling
INITIAL_CREDIT = 256 * 1024


def clock_us() -> int:
    return time.perf_counter_ns() // 1000


class GameSubBridge:
    def __init__(self, audio_router: AudioRouter, on_event: Callable[[], None] | None = None) -> None:
        self.audio = audio_router
        self._on_event = on_event

        self._lock = threading.RLock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._stop_evt = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._writer_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None

        self._credit_cv = threading.Condition()
        self._credit_bytes = INITIAL_CREDIT
        self._stdin_lock = threading.Lock()
        self._ready_evt = threading.Event()

        self._epoch = 1
        self._npc_mode_revision = 1
        self._active_gamesub_dir = ""
        self._active_language = "zh-Hans"
        self._active_offset_ms = 0
        self._active_npc_mode = "precision"

        # Live recognition state
        self.worker_state = "stopped"  # stopped | starting | loading | running | error
        self.worker_error = ""
        self.stderr_tail: deque[str] = deque(maxlen=20)
        self.resources: dict[str, Any] = {
            "loaded": 0,
            "loading": 0,
            "channels": [],
            "issues": [],
        }

        self.caption: dict[str, Any] | None = None
        self.police_captions: list[dict[str, Any]] = []
        self.music: dict[str, Any] | None = None
        self.police_status: dict[str, Any] | None = None
        self.demo_active = False

        # Transcript history for portrait monitor review
        self._history: deque[dict[str, Any]] = deque(maxlen=200)
        self._history_seq = 0
        self._recent_keys: deque[str] = deque(maxlen=24)

    def _notify(self) -> None:
        if self._on_event is not None:
            try:
                self._on_event()
            except Exception:
                pass

    def _validate_gamesub_dir(self, gamesub_dir: str) -> tuple[Path, Path, Path]:
        root = Path(gamesub_dir)
        py = root / "runtime" / "python.exe"
        res = root / "resources.json"
        if not root.is_dir():
            raise RuntimeError(f"GameSub 目录不存在: {root}")
        if not py.is_file():
            raise RuntimeError(f"未找到 GameSub 内置 Python 运行时: {py}")
        if not res.is_file():
            raise RuntimeError(f"未找到 GameSub 资源清单: {res}")
        return root, py, res

    def start(self, cfg: dict[str, Any]) -> None:
        self.stop()
        gamesub_dir = str(cfg.get("gamesub_dir", ""))
        language = str(cfg.get("language", "zh-Hans"))
        offset_ms = int(cfg.get("offset_ms", 0))
        npc_mode = str(cfg.get("npc_mode", "precision"))

        root, py, res = self._validate_gamesub_dir(gamesub_dir)

        with self._lock:
            self._stop_evt.clear()
            self._ready_evt.clear()
            self.demo_active = False
            self.worker_state = "starting"
            self.worker_error = ""
            self.stderr_tail.clear()
            self.resources = {"loaded": 0, "loading": 0, "channels": [], "issues": []}
            self.caption = None
            self.police_captions = []
            self.music = None
            self.police_status = None
            self._epoch += 1
            self._active_gamesub_dir = gamesub_dir
            self._active_language = language
            self._active_offset_ms = offset_ms
            self._active_npc_mode = npc_mode

        with self._credit_cv:
            self._credit_bytes = INITIAL_CREDIT

        env = os.environ.copy()
        libs_dir = str(root / "libs")
        app_dir = str(root / "app")
        env["PYTHONPATH"] = f"{libs_dir};{app_dir}"
        env["GAMESUB_OBS_PORT"] = "0"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        creationflags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        proc = subprocess.Popen(
            [
                str(py),
                "-u",
                "-m",
                "gamesub",
                "--resources",
                str(res),
                "--language",
                language,
                "veyra-worker",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            cwd=str(root),
            creationflags=creationflags,
        )

        with self._lock:
            self._proc = proc
            self._reader_thread = threading.Thread(target=self._read_stdout, args=(proc,), name="GameSubStdout", daemon=True)
            self._stderr_thread = threading.Thread(target=self._read_stderr, args=(proc,), name="GameSubStderr", daemon=True)
            self._writer_thread = threading.Thread(target=self._pump_audio, args=(proc,), name="GameSubAudioPump", daemon=True)
            self._reader_thread.start()
            self._stderr_thread.start()
            self._writer_thread.start()
        self._notify()

    def stop(self) -> None:
        self._stop_evt.set()
        with self._credit_cv:
            self._credit_cv.notify_all()

        with self._lock:
            proc = self._proc
            self._proc = None

        if proc is not None:
            try:
                self._write_frame(proc, FRAME_QUIT, self._epoch, 0, b"")
            except Exception:
                pass
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    pass

        with self._lock:
            if not self.demo_active:
                self.worker_state = "stopped"
                self.caption = None
                self.police_captions = []
                self.music = None
                self.police_status = None
        self._notify()

    def apply_live_settings(self, cfg: dict[str, Any]) -> bool:
        """Apply offset_ms / npc_mode live without restarting; returns True if restart needed."""
        with self._lock:
            if self._proc is None or self.worker_state not in ("loading", "running"):
                return False
            if (
                str(cfg.get("gamesub_dir", "")) != self._active_gamesub_dir
                or str(cfg.get("language", "zh-Hans")) != self._active_language
            ):
                return True
            new_offset = int(cfg.get("offset_ms", 0))
            new_npc = str(cfg.get("npc_mode", "precision"))
            if new_offset != self._active_offset_ms or new_npc != self._active_npc_mode:
                if new_npc != self._active_npc_mode:
                    self._npc_mode_revision += 1
                self._active_offset_ms = new_offset
                self._active_npc_mode = new_npc
                self._send_config(self._proc)
        return False

    def reset_state(self) -> None:
        """Send RESET frame to clear active lock & police state."""
        with self._lock:
            self.demo_active = False
            self.caption = None
            self.police_captions = []
            self.music = None
            self.police_status = None
            proc = self._proc
            if proc is not None and self._ready_evt.is_set():
                self._epoch += 1
                try:
                    self._write_frame(proc, FRAME_RESET, self._epoch, clock_us(), b"")
                    self._send_config(proc)
                except Exception:
                    pass
        self._notify()

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()
            self._recent_keys.clear()
        self._notify()

    def _write_frame(self, proc: subprocess.Popen[bytes], kind: int, epoch: int, playout_us: int, payload: bytes) -> None:
        if proc.stdin is None:
            return
        packet = HEADER.pack(MAGIC, kind, epoch, playout_us, len(payload), 0) + payload
        with self._stdin_lock:
            proc.stdin.write(packet)
            proc.stdin.flush()

    def _send_config(self, proc: subprocess.Popen[bytes]) -> None:
        payload = json.dumps(
            {
                "protocol": 2,
                "sample_rate": int(self.audio.input_rate),
                "channels": int(self.audio.input_channels),
                "channel_mask": int(self.audio.input_channel_mask),
                "sample_format": "f32le",
                "offset_ms": int(self._active_offset_ms),
                "npc_mode": self._active_npc_mode,
                "npc_mode_revision": int(self._npc_mode_revision),
            },
            separators=(",", ":"),
        ).encode("utf-8")
        self._write_frame(proc, FRAME_CONFIG, self._epoch, clock_us(), payload)

    def _pump_audio(self, proc: subprocess.Popen[bytes]) -> None:
        # Wait until worker emits `ready`
        while not self._stop_evt.is_set() and not self._ready_evt.wait(timeout=0.1):
            if proc.poll() is not None:
                return
        if self._stop_evt.is_set() or proc.poll() is not None:
            return

        try:
            self._send_config(proc)
        except Exception as exc:
            with self._lock:
                self.worker_error = f"发送音频配置失败: {exc}"
                self.worker_state = "error"
            self._notify()
            return

        last_end_us: int | None = None
        last_epoch = self._epoch

        while not self._stop_evt.is_set() and proc.poll() is None:
            try:
                capture_end_us, samples = self.audio.pcm_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if self._stop_evt.is_set() or proc.poll() is not None:
                break

            if self._epoch != last_epoch:
                last_epoch = self._epoch
                last_end_us = None

            rate = max(8000, int(self.audio.input_rate))
            channels = max(1, int(self.audio.input_channels))
            frame_bytes = 4 * channels
            max_frames = max(1, MAX_AUDIO_PAYLOAD // frame_bytes)

            if samples.dtype != np.float32:
                samples = samples.astype(np.float32, copy=False)
            if not np.isfinite(samples).all():
                samples = np.nan_to_num(samples, nan=0.0, posinf=0.0, neginf=0.0)
            samples = np.ascontiguousarray(samples, dtype="<f4")

            total_frames = samples.shape[0]
            block_dur_us = total_frames * 1_000_000 // rate
            measured_start_us = capture_end_us - block_dur_us

            # Keep timeline seamless across minor OS callback jitter (< 85ms)
            if last_end_us is not None and abs(last_end_us - measured_start_us) < 85_000:
                playout_us = last_end_us
            else:
                playout_us = measured_start_us

            # Ensure playout_us does not drift into the future beyond wall clock
            now = clock_us()
            if playout_us + block_dur_us > now + 20_000:
                playout_us = now - block_dur_us

            offset = 0
            while offset < total_frames and not self._stop_evt.is_set():
                chunk = samples[offset : offset + max_frames]
                raw = chunk.tobytes()
                chunk_frames = chunk.shape[0]
                chunk_dur_us = chunk_frames * 1_000_000 // rate

                # Wait for credit
                with self._credit_cv:
                    while self._credit_bytes < len(raw) and not self._stop_evt.is_set() and proc.poll() is None:
                        self._credit_cv.wait(timeout=0.05)
                    if self._stop_evt.is_set() or proc.poll() is not None:
                        return
                    self._credit_bytes -= len(raw)

                try:
                    self._write_frame(proc, FRAME_AUDIO, self._epoch, playout_us, raw)
                except OSError:
                    return

                playout_us += chunk_dur_us
                offset += chunk_frames

            last_end_us = playout_us

    def _read_stderr(self, proc: subprocess.Popen[bytes]) -> None:
        if proc.stderr is None:
            return
        for raw_line in iter(proc.stderr.readline, b""):
            text = raw_line.decode("utf-8", errors="replace").strip()
            if text:
                with self._lock:
                    self.stderr_tail.append(text)

    def _read_stdout(self, proc: subprocess.Popen[bytes]) -> None:
        if proc.stdout is None:
            return
        try:
            for raw_line in iter(proc.stdout.readline, b""):
                if not raw_line:
                    break
                try:
                    msg = json.loads(raw_line.decode("utf-8", errors="replace"))
                except ValueError:
                    continue
                try:
                    self._handle_worker_message(msg)
                except Exception as exc:
                    # Never let a single malformed event terminate the stdout/credit reader!
                    with self._lock:
                        self.stderr_tail.append(f"event_error: {type(exc).__name__}: {exc}")
        finally:
            if not self._stop_evt.is_set():
                code = proc.poll()
                if code is None:
                    try:
                        code = proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        code = proc.poll()
                with self._lock:
                    if self._proc is proc:
                        if self.worker_state != "error":
                            tail = " | ".join(list(self.stderr_tail)[-3:])
                            self.worker_error = f"识别进程意外退出 (code={code})" + (f": {tail}" if tail else "")
                            self.worker_state = "error"
                self._notify()

    def _record_history(
        self,
        *,
        channel: str,
        source_kind: str,
        translation: str | None,
        source: str | None,
        speaker: str | None = "",
        speaker_role: str | None = "",
        title: str | None = "",
        artist: str | None = "",
    ) -> None:
        clean_zh = str(translation or "").strip()
        clean_en = str(source or "").strip()
        text_main = clean_zh or clean_en
        if not text_main:
            return
        clean_channel = str(channel or "")
        clean_kind = str(source_kind or clean_channel)
        clean_role = str(speaker_role or "").strip()
        dedup_key = f"{clean_kind}|{clean_role}|{text_main}"
        if dedup_key in self._recent_keys:
            return
        self._recent_keys.append(dedup_key)
        self._history_seq += 1
        self._history.appendleft(
            {
                "id": self._history_seq,
                "ts_wall": time.time(),
                "time_str": time.strftime("%H:%M:%S"),
                "channel": clean_channel,
                "source_kind": clean_kind,
                "translation": clean_zh,
                "source": clean_en,
                "speaker": str(speaker or "").strip(),
                "speaker_role": clean_role,
                "title": str(title or "").strip(),
                "artist": str(artist or "").strip(),
            }
        )

    def _handle_worker_message(self, msg: dict[str, Any]) -> None:
        ev = msg.get("event")
        if ev == "credit":
            with self._credit_cv:
                self._credit_bytes += int(msg.get("bytes", 0))
                self._credit_cv.notify()
            return

        changed = False
        with self._lock:
            if ev == "ready":
                self.resources["channels"] = list(msg.get("channels", []))
                self.worker_state = "loading"
                self._ready_evt.set()
                changed = True
            elif ev == "resource_status":
                loaded = int(msg.get("loaded", 0))
                loading = int(msg.get("loading", 0))
                self.resources["loaded"] = loaded
                self.resources["loading"] = loading
                self.resources["issues"] = list(msg.get("issues", []))
                self.worker_state = "running" if loading == 0 and loaded > 0 else "loading"
                changed = True
            elif ev == "resource_error":
                issues = list(self.resources.get("issues", []))
                issues.append({"channel": msg.get("channel", ""), "message": msg.get("message", "")})
                self.resources["issues"] = issues[-10:]
                changed = True
            elif ev == "error":
                self.worker_error = str(msg.get("message", "未知错误"))
                self.worker_state = "error"
                changed = True
            elif ev == "caption":
                self._update_captions(msg)
                changed = True
            elif ev == "music":
                music = msg.get("music")
                self.music = music
                if isinstance(music, dict):
                    idx = music.get("current_index", -1)
                    cues = music.get("cues") or []
                    cur = next((c for c in cues if c.get("index") == idx), None)
                    if cur:
                        self._record_history(
                            channel="music",
                            source_kind="music",
                            translation=cur.get("translation", ""),
                            source=cur.get("original", ""),
                            title=music.get("title", ""),
                            artist=music.get("artist", ""),
                        )
                changed = True
            elif ev == "police":
                self.police_status = msg.get("status")
                changed = True

        if changed:
            self._notify()

    def _update_captions(self, msg: dict[str, Any]) -> None:
        channels_list = msg.get("channels")
        police_items: list[dict[str, Any]] = []
        primary_items: list[dict[str, Any]] = []

        if isinstance(channels_list, list):
            for ch in channels_list:
                if not isinstance(ch, dict):
                    continue
                kind = str(ch.get("source_kind") or ch.get("channel") or "")
                item = {
                    "channel": str(ch.get("channel") or kind),
                    "source_kind": kind,
                    "audio_id": str(ch.get("audio_id") or ""),
                    "source": str(ch.get("source_text") or ch.get("source") or ""),
                    "translation": str(ch.get("translated_text") or ch.get("translation") or ""),
                    "speaker": str(ch.get("speaker") or ""),
                    "speaker_role": str(ch.get("speaker_role") or ""),
                    "valid_until_us": ch.get("valid_until_us"),
                    "presentation_id": str(ch.get("presentation_id") or ""),
                    "police_started_us": ch.get("police_started_us"),
                }
                if not (item["source"] or item["translation"]):
                    continue
                if kind == "police" or item["channel"] == "police_unified":
                    police_items.append(item)
                else:
                    primary_items.append(item)
        else:
            src = str(msg.get("source") or "")
            zh = str(msg.get("translation") or "")
            kind = str(msg.get("source_kind") or "")
            if src or zh:
                item = {
                    "channel": kind or "radio",
                    "source_kind": kind or "radio",
                    "audio_id": str(msg.get("audio_id") or ""),
                    "source": src,
                    "translation": zh,
                    "speaker": str(msg.get("speaker") or ""),
                    "speaker_role": str(msg.get("speaker_role") or ""),
                    "valid_until_us": msg.get("valid_until_us"),
                    "presentation_id": str(msg.get("presentation_id") or ""),
                    "police_started_us": msg.get("police_started_us"),
                }
                if kind == "police":
                    police_items.append(item)
                else:
                    primary_items.append(item)

        self.police_captions = police_items[:3]
        for p in self.police_captions:
            self._record_history(
                channel="police",
                source_kind="police",
                translation=p["translation"],
                source=p["source"],
                speaker=p["speaker"],
                speaker_role=p["speaker_role"],
            )

        # Follow GameSub priority: radio/podcast hides NPC when both present
        if primary_items:
            broadcast = next((x for x in primary_items if x["source_kind"] in ("radio", "podcast")), None)
            chosen = broadcast or primary_items[0]
            self.caption = chosen
            self._record_history(
                channel=chosen["channel"],
                source_kind=chosen["source_kind"],
                translation=chosen["translation"],
                source=chosen["source"],
                speaker=chosen["speaker"],
                speaker_role=chosen["speaker_role"],
            )
        else:
            self.caption = None

    def trigger_demo(self, enabled: bool = True) -> None:
        """Populate realistic GTA6 sample telemetry so users can preview the portrait HUD anytime."""
        with self._lock:
            self.demo_active = bool(enabled)
            if not enabled:
                self.caption = None
                self.police_captions = []
                self.music = None
                self.police_status = None
                self._notify()
                return

            now_us = clock_us()
            now_s = now_us / 1_000_000.0
            far_until = now_us + 180_000_000

            self.caption = {
                "channel": "radio",
                "source_kind": "radio",
                "audio_id": "demo_radio_01",
                "translation": "各位罪恶城午夜听众晚上好！如果你现在正开着敞篷车在海洋大道飙车，记得把油门踩到底，因为今晚的天气预报是百分百热浪来袭。",
                "source": "Good evening, Vice City midnight cruisers! If you're tearing down Ocean Drive in a convertible, keep the pedal down — tonight's forecast is 100% pure heat.",
                "speaker": "DJ Fernando",
                "speaker_role": "",
                "valid_until_us": far_until,
                "presentation_id": "demo_radio",
            }
            self.music = {
                "audio_id": "demo_song_01",
                "title": "Love Is A Long Road",
                "artist": "Tom Petty",
                "instrumental": False,
                "current_index": 1,
                "position_seconds": 48.2,
                "playout_us": now_us,
                "valid_until_us": far_until,
                "cues": [
                    {
                        "index": 0,
                        "start_seconds": 40.0,
                        "end_seconds": 45.0,
                        "translation": "曾经有个女孩，我以为她懂我",
                        "original": "There was a girl I knew, she said she cared about me",
                    },
                    {
                        "index": 1,
                        "start_seconds": 45.2,
                        "end_seconds": 52.0,
                        "translation": "爱是一条漫漫长路，漫长而曲折的路",
                        "original": "Love is a long, long road",
                    },
                    {
                        "index": 2,
                        "start_seconds": 52.5,
                        "end_seconds": 58.0,
                        "translation": "我试图把世界交到她的手心",
                        "original": "I tried to make my world the way she thought it should be",
                    },
                ],
            }
            self.police_captions = [
                {
                    "channel": "police_unified",
                    "source_kind": "police",
                    "audio_id": "demo_pol_03",
                    "translation": "空中一号已锁定目标！嫌犯正驾驶一辆红色跑车沿海洋大道向北高速逃窜，请求地面单位在十字路口设置路障。",
                    "source": "Air-1 has eyes on the suspect! Driving a red sports car northbound on Ocean Drive at high speed, requesting ground units to set up a roadblock ahead.",
                    "speaker": "",
                    "speaker_role": "air",
                    "valid_until_us": far_until,
                    "presentation_id": "demo_pol_03",
                    "police_started_us": now_us - 2_000_000,
                },
                {
                    "channel": "police_unified",
                    "source_kind": "police",
                    "audio_id": "demo_pol_02",
                    "translation": "调度中心收到，已调派特警战术小队前往拦截，注意两名嫌犯确认携带重武器。",
                    "source": "Dispatch copies, SWAT tactical unit en route to intercept. Be advised both suspects are confirmed heavily armed.",
                    "speaker": "",
                    "speaker_role": "dispatch",
                    "valid_until_us": far_until,
                    "presentation_id": "demo_pol_02",
                    "police_started_us": now_us - 8_000_000,
                },
            ]
            self.police_status = {
                "visual": {"state": "visual", "source": "officer", "updatedAt": now_s - 4},
                "wantedPhase": {"state": "pursuit", "updatedAt": now_s - 25},
                "wantedStyle": {"state": "pursuit", "traitsKnown": True, "updatedAt": now_s - 25},
                "threat": {"label": "重武装嫌犯", "certainty": "confirmed", "updatedAt": now_s - 12},
                "suspects": {"state": "identified", "label": "露西娅·卡米诺斯", "identified": True, "updatedAt": now_s - 18},
                "mobility": {
                    "mode": "car",
                    "model": "猎豹经典版",
                    "vehicleClass": "跑车",
                    "colorKey": "red",
                    "colorLabel": "红色",
                    "description": "红色猎豹经典版",
                    "updatedAt": now_s - 6,
                },
                "displayLocation": {
                    "kind": "known",
                    "place": "海洋大道北段 · 罪恶海滩",
                    "role": "observed",
                    "source": "officer",
                    "updatedAt": now_s - 4,
                },
                "clothing": [
                    {
                        "subjectId": "suspect_a",
                        "parts": {
                            "head": {"type": "棒球帽", "colorKey": "black"},
                            "upper": {"type": "战术背心", "colorKey": "olive"},
                            "lower": {"type": "牛仔裤", "colorKey": "blue"},
                        },
                    }
                ],
                "deployments": [
                    {"unit": "air", "stage": "on_scene", "label": "空中支援已到场", "updatedAt": now_s - 5},
                    {"unit": "swat", "stage": "en_route", "label": "特警单位在途", "updatedAt": now_s - 10},
                    {"unit": "roadblock", "stage": "deployed", "label": "路障已设置", "updatedAt": now_s - 14},
                ],
            }
            self._record_history(
                channel="npc",
                source_kind="npc",
                translation="嘿！看路啊疯子，你差点刮到我刚洗好的车！",
                source="Hey! Watch where you're going, maniac, you almost scratched my fresh wash!",
            )
            self._record_history(
                channel="radio",
                source_kind="radio",
                translation=self.caption["translation"],
                source=self.caption["source"],
                speaker="DJ Fernando",
            )
            self._record_history(
                channel="police",
                source_kind="police",
                translation=self.police_captions[0]["translation"],
                source=self.police_captions[0]["source"],
                speaker_role="air",
            )
        self._notify()

    def snapshot(self, cfg: dict[str, Any]) -> dict[str, Any]:
        now_us = clock_us()
        now_s = now_us / 1_000_000.0
        ch_cfg = cfg.get("channels") or {}
        allow_radio = bool(ch_cfg.get("radio", True))
        allow_music = bool(ch_cfg.get("music", True))
        allow_npc = bool(ch_cfg.get("npc", True))
        allow_police = bool(ch_cfg.get("police", True))

        with self._lock:
            # Expire stale captions/music against QPC clock
            caption = self.caption
            if caption is not None:
                until = caption.get("valid_until_us")
                if until is not None and now_us >= until:
                    caption = None
                    self.caption = None

            music = self.music
            if music is not None:
                until = music.get("valid_until_us")
                if until is not None and now_us >= until:
                    music = None
                    self.music = None

            police_caps = [
                p for p in self.police_captions
                if p.get("valid_until_us") is None or now_us < p["valid_until_us"]
            ]
            if len(police_caps) != len(self.police_captions):
                self.police_captions = police_caps

            # Apply channel toggles & GameSub hiding rules (radio or music hides NPC)
            effective_caption = copy.deepcopy(caption) if caption else None
            if effective_caption is not None:
                kind = effective_caption.get("source_kind", "")
                if kind in ("radio", "podcast") and not allow_radio:
                    effective_caption = None
                elif kind == "npc" and (not allow_npc or (music is not None and allow_music)):
                    effective_caption = None

            effective_music = copy.deepcopy(music) if (music is not None and allow_music) else None
            effective_police_caps = copy.deepcopy(police_caps) if allow_police else []
            effective_police_status = copy.deepcopy(self.police_status) if allow_police else None

            return {
                "clock_us": now_us,
                "clock_seconds": round(now_s, 3),
                "demo_active": self.demo_active,
                "worker_state": "running" if self.demo_active and self.worker_state == "stopped" else self.worker_state,
                "worker_error": self.worker_error,
                "resources": copy.deepcopy(self.resources),
                "caption": effective_caption,
                "music": effective_music,
                "police_captions": effective_police_caps,
                "police_status": effective_police_status,
                "history": list(self._history),
            }
