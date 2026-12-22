"""Entrypoint for GTA6 PS5 Real-Time Audio Subtitle & Monitor Tool."""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_GAMESUB_DIR = BASE_DIR / "GameSub"


def _bootstrap_paths() -> None:
    """Ensure project root and GameSub's bundled libs are importable even under embedded Python ._pth."""
    if str(BASE_DIR) not in sys.path:
        sys.path.insert(0, str(BASE_DIR))
    candidates = [DEFAULT_GAMESUB_DIR]
    settings_file = BASE_DIR / "settings.json"
    if settings_file.is_file():
        try:
            import json

            cfg = json.loads(settings_file.read_text(encoding="utf-8"))
            if isinstance(cfg, dict) and cfg.get("gamesub_dir"):
                candidates.insert(0, Path(str(cfg["gamesub_dir"])))
        except Exception:
            pass
    for root in candidates:
        libs = root / "libs"
        if libs.is_dir() and str(libs) not in sys.path:
            sys.path.insert(0, str(libs))
            break


def _find_chromium_browser() -> Path | None:
    paths = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    ]
    for p in paths:
        if p.is_file():
            return p
    return None


def _open_app_window(url: str) -> subprocess.Popen[bytes] | None:
    browser = _find_chromium_browser()
    if browser is None:
        webbrowser.open(url)
        return None
    profile_dir = BASE_DIR / ".browser_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    args = [
        str(browser),
        f"--app={url}",
        f"--user-data-dir={profile_dir}",
        "--window-size=1180,2100",
        "--window-position=130,80",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    try:
        return subprocess.Popen(args)
    except OSError:
        webbrowser.open(url)
        return None


def main(argv: list[str] | None = None) -> int:
    _bootstrap_paths()

    from app.server import AppController, create_server

    parser = argparse.ArgumentParser(description="GTA6 PS5 实时音频字幕与监听终端")
    parser.add_argument("--host", default="", help="监听地址（默认开启局域网 0.0.0.0，或指定 127.0.0.1）")
    parser.add_argument("--port", type=int, default=0, help="HTTP 端口（默认读取 settings.json）")
    parser.add_argument("--no-browser", action="store_true", help="仅启动后台服务，不自动弹出窗口")
    parser.add_argument("--no-autostart", action="store_true", help="启动时不自动开始监听")
    parser.add_argument("--demo", action="store_true", help="启动后开启演示预览模式")
    parser.add_argument("--exit-with-window", action="store_true", help="关闭独立应用窗口时自动结束后台服务")
    args = parser.parse_args(argv)

    controller = AppController(BASE_DIR)
    cfg = controller.config_store.get()
    bind_host = args.host.strip() if args.host.strip() else ("0.0.0.0" if cfg.get("lan_access", True) else "127.0.0.1")
    port = args.port if args.port > 0 else int(cfg.get("port", 18765))

    server = None
    for try_port in (port, 0):
        try:
            server = create_server(controller, bind_host, try_port)
            break
        except OSError:
            if try_port == 0:
                raise
    assert server is not None
    actual_port = server.server_address[1]
    browser_host = "127.0.0.1" if bind_host in ("0.0.0.0", "::", "") else bind_host
    url = f"http://{browser_host}:{actual_port}"

    srv_thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.25}, name="HttpServer", daemon=True)
    srv_thread.start()
    net = controller.network_info()
    print(f"[GTA6字幕终端] 本地服务已启动: {url} (bind={bind_host})", flush=True)
    if net["lan_enabled"] and net["ips"]:
        print(f"[GTA6字幕终端] 局域网手机字幕页: {net['mobile_url']}", flush=True)

    if args.demo:
        controller.set_demo(True)
    elif cfg.get("auto_start", True) and not args.no_autostart:
        try:
            controller.start_monitoring()
            print("[GTA6字幕终端] 已自动启动 PS5 音频监听与 GameSub 语音识别。", flush=True)
        except Exception as exc:
            print(f"[GTA6字幕终端] 自动启动失败（可在界面设置中调整设备）: {exc}", flush=True)

    browser_proc = None
    if not args.no_browser:
        browser_proc = _open_app_window(url)

    stop_evt = threading.Event()

    def _handle_sig(signum, frame):
        stop_evt.set()

    signal.signal(signal.SIGINT, _handle_sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_sig)

    try:
        while not stop_evt.is_set():
            if args.exit_with_window and browser_proc is not None and browser_proc.poll() is not None:
                break
            time.sleep(0.25)
    finally:
        print("[GTA6字幕终端] 正在停止音频直通与识别引擎...", flush=True)
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
        controller.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
