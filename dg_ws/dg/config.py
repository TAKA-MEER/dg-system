"""設定（詳細設計 §8）。"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

DEFAULTS: Dict[str, Any] = {
    "web_port": 8092,
    "sources": ["ros", "hve_lift"],
    "broadcast_hz": 5.0,
    "keepalive_s": 1.0,
    "stale_s": 3.0,
    "scene_settle_s": 1.0,
    "repeat_guard_s": 10.0,
    "history_size": 50,
    "map_min_interval_s": 2.0,
    "hve_lift_url": "",
    "camera_url": "",
    "fake_speed": 1.0,
}
KNOWN_SOURCES = {"ros", "hve_lift", "fake"}


def load(path: Optional[str] = None, **overrides: Any) -> Dict[str, Any]:
    cfg = dict(DEFAULTS)
    if path:
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    unknown = set(cfg) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"知らない設定: {sorted(unknown)}")
    bad = set(cfg["sources"]) - KNOWN_SOURCES
    if bad:
        raise ValueError(f"知らない情報源: {sorted(bad)}")
    return cfg
