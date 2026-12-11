"""設定（詳細設計 §8）。"""
from __future__ import annotations

import json
import os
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
    "camera_url": "",          # "auto" なら昇降部の modules の hve-cam の IP から作る（-real §1.1）
    "hve_cam_ws": True,        # カメラモジュールの状態を読む（hve 了承 2026-12-09。hve 703479f）
    "camera_host": "",         # カメラモジュールの IP を直に与える（空なら昇降部の modules から）
    "witness_url": "",         # fk のお立会の仮の流れ。空なら読まない（-real §2.2）
    "witness_period_s": 0.5,
    "screen_active_window_s": 10.0,
    "screen_settle_s": 2.0,
    "goal_match_m": 0.5,
    "fake_speed": 1.0,
    "fake_scenario": "auto",   # 偽の情報源の筋書き: auto（自律測定）／witness（お立会試験を模した実演。DG-D16）
}
KNOWN_SOURCES = {"ros", "hve_lift", "fake"}


def load(path: Optional[str] = None, **overrides: Any) -> Dict[str, Any]:
    cfg = dict(DEFAULTS)
    if path:
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    # 昇降部の場所は DHCP で変わるので設定ファイルに書かない。start.sh がホストで hve-lift.local を引いて渡す
    # （コンテナの中では .local を引けない。-real §1.1・fk 1ca1217 と同じ考え）
    if os.environ.get("DG_HVE_LIFT_URL"):
        cfg["hve_lift_url"] = os.environ["DG_HVE_LIFT_URL"]
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    unknown = set(cfg) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"知らない設定: {sorted(unknown)}")
    bad = set(cfg["sources"]) - KNOWN_SOURCES
    if bad:
        raise ValueError(f"知らない情報源: {sorted(bad)}")
    return cfg
