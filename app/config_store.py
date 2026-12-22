"""Persistent configuration store for GTA6 Subtitle Monitor."""

from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from typing import Any

DEFAULT_GAMESUB_DIR = str(Path(__file__).resolve().parent.parent / "GameSub")

DEFAULT_CONFIG: dict[str, Any] = {
    "gamesub_dir": DEFAULT_GAMESUB_DIR,
    "input_device": "auto",  # "auto" | "input:<name>" | "loopback:<name>"
    "output_device": "system_default",  # "system_default" | "output:<name>"
    "passthrough_enabled": True,
    "passthrough_volume": 1.0,
    "passthrough_muted": False,
    "passthrough_latency_ms": 30,
    "language": "zh-Hans",  # "zh-Hans" | "zh-Hant"
    "display_mode": "bilingual",  # "bilingual" | "zh" | "source"
    "font_scale": "lg",  # "sm" | "md" | "lg" | "xl"
    "offset_ms": 0,
    "npc_mode": "precision",  # "precision" | "completion"
    "channels": {
        "radio": True,
        "music": True,
        "npc": True,
        "police": True,
    },
    "police_detail": True,
    "show_history": True,
    "history_order": "bottom",  # "bottom" (newest at bottom) | "top" (newest at top)
    "lan_access": True,
    "auto_start": True,
    "port": 18765,
    "layout": {
        "mode": "flow",  # "flow" | "free"
        "panels": {},
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> dict[str, Any]:
        with self._lock:
            if self.path.exists():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        self._data = _deep_merge(DEFAULT_CONFIG, raw)
                except (OSError, ValueError):
                    self._data = copy.deepcopy(DEFAULT_CONFIG)
            self._sanitize()
            return copy.deepcopy(self._data)

    def _sanitize(self) -> None:
        d = self._data
        if d.get("language") not in ("zh-Hans", "zh-Hant"):
            d["language"] = "zh-Hans"
        if d.get("display_mode") not in ("bilingual", "zh", "source"):
            d["display_mode"] = "bilingual"
        if d.get("font_scale") not in ("sm", "md", "lg", "xl"):
            d["font_scale"] = "lg"
        if d.get("npc_mode") not in ("precision", "completion"):
            d["npc_mode"] = "precision"
        try:
            d["offset_ms"] = max(-3000, min(3000, int(d.get("offset_ms", 0))))
        except (TypeError, ValueError):
            d["offset_ms"] = 0
        try:
            d["passthrough_volume"] = max(0.0, min(1.5, float(d.get("passthrough_volume", 1.0))))
        except (TypeError, ValueError):
            d["passthrough_volume"] = 1.0
        try:
            d["passthrough_latency_ms"] = max(15, min(150, int(d.get("passthrough_latency_ms", 30))))
        except (TypeError, ValueError):
            d["passthrough_latency_ms"] = 30
        try:
            port = int(d.get("port", 18765))
            d["port"] = port if 1024 <= port <= 65535 else 18765
        except (TypeError, ValueError):
            d["port"] = 18765
        ch = d.get("channels")
        if not isinstance(ch, dict):
            ch = {}
        d["channels"] = {
            "radio": bool(ch.get("radio", True)),
            "music": bool(ch.get("music", True)),
            "npc": bool(ch.get("npc", True)),
            "police": bool(ch.get("police", True)),
        }
        d["passthrough_enabled"] = bool(d.get("passthrough_enabled", True))
        d["passthrough_muted"] = bool(d.get("passthrough_muted", False))
        d["police_detail"] = bool(d.get("police_detail", True))
        d["show_history"] = bool(d.get("show_history", True))
        if d.get("history_order") not in ("bottom", "top"):
            d["history_order"] = "bottom"
        d["lan_access"] = bool(d.get("lan_access", True))
        d["auto_start"] = bool(d.get("auto_start", True))
        layout = d.get("layout")
        if not isinstance(layout, dict):
            layout = {"mode": "flow", "panels": {}}
        mode = layout.get("mode", "flow")
        if mode not in ("flow", "free"):
            mode = "flow"
        panels_raw = layout.get("panels")
        panels_clean: dict[str, dict[str, Any]] = {}
        if isinstance(panels_raw, dict):
            for pid, rect in panels_raw.items():
                if pid in ("stage", "police", "music", "history") and isinstance(rect, dict):
                    try:
                        panels_clean[pid] = {
                            "x": max(0, min(4000, int(round(float(rect.get("x", 0)))))),
                            "y": max(0, min(6000, int(round(float(rect.get("y", 0)))))),
                            "w": max(240, min(3000, int(round(float(rect.get("w", 600)))))),
                            "h": max(110, min(3000, int(round(float(rect.get("h", 240)))))),
                            "z": max(1, min(999, int(rect.get("z", 1)))),
                        }
                    except (TypeError, ValueError):
                        pass
        d["layout"] = {"mode": mode, "panels": panels_clean}

    def get(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if not isinstance(patch, dict):
                return copy.deepcopy(self._data)
            layout_override = patch.get("layout")
            self._data = _deep_merge(self._data, patch)
            if isinstance(layout_override, dict):
                # Replace layout atomically so resetting panels to {} actually clears old panel rects
                self._data["layout"] = copy.deepcopy(layout_override)
            self._sanitize()
            self.save()
            return copy.deepcopy(self._data)

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
