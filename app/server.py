"""Local HTTP + SSE server and application controller for GTA6 Subtitle Monitor."""

from __future__ import annotations

import json
import mimetypes
import queue
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .audio_router import AudioRouter, list_audio_devices
from .config_store import ConfigStore
from .gamesub_bridge import GameSubBridge
from .lan_qr import discover_lan_ips, render_qr_svg


class AppController:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.web_dir = base_dir / "web"
        self.config_store = ConfigStore(base_dir / "settings.json")
        self.audio = AudioRouter()
        self.bridge = GameSubBridge(self.audio, on_event=self._broadcast_wakeup)

        self._lock = threading.RLock()
        self._subscribers_lock = threading.Lock()
        self._subscribers: set[queue.Queue[str]] = set()
        self._devices_cache: dict[str, Any] = {}
        self._ips_cache: list[str] = []
        self._ips_cache_ts: float = 0.0
        self.bind_host = "0.0.0.0"
        self.actual_port = 18765
        self._stop_ticker = threading.Event()
        self._ticker_thread = threading.Thread(target=self._telemetry_loop, name="SseTicker", daemon=True)
        self._ticker_thread.start()

        self.refresh_devices()

    def refresh_devices(self) -> dict[str, Any]:
        try:
            devs = list_audio_devices()
        except Exception as exc:
            devs = {
                "inputs": [],
                "loopbacks": [],
                "outputs": [],
                "default_input_name": "",
                "default_output_name": "",
                "error": str(exc),
            }
        with self._lock:
            self._devices_cache = devs
        return devs

    def start_monitoring(self) -> dict[str, Any]:
        with self._lock:
            cfg = self.config_store.get()
            self.refresh_devices()
            self.audio.start(
                input_device=cfg["input_device"],
                output_device=cfg["output_device"],
                passthrough_enabled=cfg["passthrough_enabled"],
                volume=cfg["passthrough_volume"],
                muted=cfg["passthrough_muted"],
                latency_ms=cfg["passthrough_latency_ms"],
            )
            try:
                self.bridge.start(cfg)
            except Exception:
                self.audio.stop()
                raise
        self._broadcast_wakeup()
        return self.full_state()

    def stop_monitoring(self) -> dict[str, Any]:
        with self._lock:
            self.bridge.stop()
            self.audio.stop()
        self._broadcast_wakeup()
        return self.full_state()

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            old_cfg = self.config_store.get()
            new_cfg = self.config_store.update(patch)
            was_running = self.audio.running or self.bridge.worker_state in ("starting", "loading", "running")

            # Live passthrough volume / mute (zero glitch)
            if (
                old_cfg["passthrough_volume"] != new_cfg["passthrough_volume"]
                or old_cfg["passthrough_muted"] != new_cfg["passthrough_muted"]
            ):
                self.audio.set_passthrough_controls(
                    volume=new_cfg["passthrough_volume"],
                    muted=new_cfg["passthrough_muted"],
                )

            if was_running and not self.bridge.demo_active:
                audio_changed = any(
                    old_cfg[k] != new_cfg[k]
                    for k in ("input_device", "output_device", "passthrough_enabled", "passthrough_latency_ms")
                )
                worker_restart_needed = self.bridge.apply_live_settings(new_cfg)
                if audio_changed:
                    old_fmt = (self.audio.input_rate, self.audio.input_channels, self.audio.input_channel_mask)
                    self.audio.start(
                        input_device=new_cfg["input_device"],
                        output_device=new_cfg["output_device"],
                        passthrough_enabled=new_cfg["passthrough_enabled"],
                        volume=new_cfg["passthrough_volume"],
                        muted=new_cfg["passthrough_muted"],
                        latency_ms=new_cfg["passthrough_latency_ms"],
                    )
                    new_fmt = (self.audio.input_rate, self.audio.input_channels, self.audio.input_channel_mask)
                    if new_fmt != old_fmt or worker_restart_needed:
                        self.bridge.start(new_cfg)
                        worker_restart_needed = False
                    else:
                        self.bridge.reset_state()
                if worker_restart_needed:
                    self.bridge.start(new_cfg)

        self._broadcast_wakeup()
        return self.full_state()

    def reset_recognition(self) -> dict[str, Any]:
        self.bridge.reset_state()
        self._broadcast_wakeup()
        return self.full_state()

    def clear_history(self) -> dict[str, Any]:
        self.bridge.clear_history()
        self._broadcast_wakeup()
        return self.full_state()

    def set_demo(self, enabled: bool) -> dict[str, Any]:
        self.bridge.trigger_demo(enabled)
        self._broadcast_wakeup()
        return self.full_state()

    def network_info(self, *, force_refresh: bool = False) -> dict[str, Any]:
        cfg = self.config_store.get()
        lan_enabled = self.bind_host in ("0.0.0.0", "::", "")
        now = time.monotonic()
        if lan_enabled and (force_refresh or not self._ips_cache or (now - self._ips_cache_ts) > 15.0):
            self._ips_cache = discover_lan_ips()
            self._ips_cache_ts = now
        ips = list(self._ips_cache) if lan_enabled else []
        port = self.actual_port
        mobile_urls = [f"http://{ip}:{port}/mobile" for ip in ips]
        desktop_urls = [f"http://{ip}:{port}/" for ip in ips]
        return {
            "lan_enabled": lan_enabled,
            "lan_config": bool(cfg.get("lan_access", True)),
            "bind_host": self.bind_host,
            "port": port,
            "ips": ips,
            "primary_ip": ips[0] if ips else "",
            "mobile_url": mobile_urls[0] if mobile_urls else f"http://127.0.0.1:{port}/mobile",
            "desktop_url": desktop_urls[0] if desktop_urls else f"http://127.0.0.1:{port}/",
            "mobile_urls": mobile_urls,
            "desktop_urls": desktop_urls,
        }

    def full_state(self) -> dict[str, Any]:
        cfg = self.config_store.get()
        return {
            "config": cfg,
            "audio": self.audio.status(),
            "recognition": self.bridge.snapshot(cfg),
            "devices": self._devices_cache,
            "network": self.network_info(),
        }

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=4)
        with self._subscribers_lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._subscribers_lock:
            self._subscribers.discard(q)

    def _broadcast_wakeup(self) -> None:
        payload = json.dumps(self.full_state(), ensure_ascii=False, separators=(",", ":"))
        with self._subscribers_lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    pass

    def _telemetry_loop(self) -> None:
        while not self._stop_ticker.wait(0.09):
            with self._subscribers_lock:
                has_subs = bool(self._subscribers)
            if has_subs:
                self._broadcast_wakeup()

    def shutdown(self) -> None:
        self._stop_ticker.set()
        try:
            self.bridge.stop()
        finally:
            self.audio.stop()


def create_server(controller: AppController, host: str = "127.0.0.1", port: int = 18765) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

        def _send_bytes(self, data: bytes, content_type: str, status: int = 200, cache: str = "no-store") -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def _send_json(self, obj: Any, status: int = 200) -> None:
            raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._send_bytes(raw, "application/json; charset=utf-8", status=status)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            if length > 1024 * 1024:
                raise ValueError("请求体过大")
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON 必须为对象")
            return data

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)

            if path == "/api/state":
                self._send_json(controller.full_state())
                return
            if path == "/api/devices":
                devs = controller.refresh_devices()
                self._send_json(devs)
                return
            if path == "/api/network":
                self._send_json(controller.network_info(force_refresh=True))
                return
            if path == "/api/qr.svg":
                qs = parse_qs(parsed.query)
                target_url = (qs.get("url") or [""])[0].strip()
                if not target_url:
                    target_url = controller.network_info()["mobile_url"]
                try:
                    svg = render_qr_svg(target_url).encode("utf-8")
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                    return
                self._send_bytes(svg, "image/svg+xml; charset=utf-8", cache="no-store")
                return
            if path == "/api/events":
                self._handle_sse()
                return
            if path.startswith("/fonts/"):
                self._serve_font(path.removeprefix("/fonts/"))
                return

            if path == "/" or path == "/index.html":
                target = controller.web_dir / "index.html"
            elif path in ("/mobile", "/mobile/", "/m", "/phone"):
                target = controller.web_dir / "mobile.html"
            else:
                rel = path.lstrip("/")
                target = (controller.web_dir / rel).resolve()
                if not str(target).startswith(str(controller.web_dir.resolve())):
                    self.send_error(HTTPStatus.FORBIDDEN)
                    return

            if not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            mime, _ = mimetypes.guess_type(str(target))
            ctype = (mime or "application/octet-stream") + ("; charset=utf-8" if (mime or "").startswith("text/") or mime == "application/javascript" else "")
            self._send_bytes(target.read_bytes(), ctype)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            try:
                body = self._read_json_body()
                if path == "/api/start":
                    state = controller.start_monitoring()
                    self._send_json({"ok": True, "state": state})
                elif path == "/api/stop":
                    state = controller.stop_monitoring()
                    self._send_json({"ok": True, "state": state})
                elif path == "/api/config":
                    state = controller.update_config(body)
                    self._send_json({"ok": True, "state": state})
                elif path == "/api/reset":
                    state = controller.reset_recognition()
                    self._send_json({"ok": True, "state": state})
                elif path == "/api/history/clear":
                    state = controller.clear_history()
                    self._send_json({"ok": True, "state": state})
                elif path == "/api/demo":
                    state = controller.set_demo(bool(body.get("enabled", True)))
                    self._send_json({"ok": True, "state": state})
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)

        def _serve_font(self, filename: str) -> None:
            if "/" in filename or "\\" in filename or ".." in filename:
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            gamesub_dir = Path(controller.config_store.get().get("gamesub_dir", ""))
            font_path = gamesub_dir / "ui" / "fonts" / filename
            if not font_path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            ext = font_path.suffix.lower()
            ctype = "font/otf" if ext == ".otf" else "font/ttf" if ext == ".ttf" else "application/octet-stream"
            self._send_bytes(font_path.read_bytes(), ctype, cache="public, max-age=86400")

        def _handle_sse(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()

            q = controller.subscribe()
            try:
                initial = json.dumps(controller.full_state(), ensure_ascii=False, separators=(",", ":"))
                self.wfile.write(f"data: {initial}\n\n".encode("utf-8"))
                self.wfile.flush()
                while True:
                    try:
                        payload = q.get(timeout=5.0)
                        self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                controller.unsubscribe(q)

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    controller.bind_host = host
    controller.actual_port = server.server_address[1]
    return server
