"""偽の情報源: 自律測定 1 回分の筋書きを繰り返し流す（開発・リハーサル用）。

実機の名前・値の形（詳細設計 §2）に合わせてあるので、Hub 以降は実機と同じ道を通る。
"""
from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..mapimg import grid_to_png

RES = 0.05
ORIGIN = (-1.0, -4.0)
SIZE = (260, 160)  # 13 m × 8 m

PANELS = [
    {"id": "P001", "x": 3.5, "y": 2.4, "yaw": -math.pi / 2, "width": 0.70, "depth": 0.86},
    {"id": "P002", "x": 5.5, "y": 2.4, "yaw": -math.pi / 2, "width": 0.70, "depth": 0.86},
    {"id": "P003", "x": 9.0, "y": -2.6, "yaw": math.pi / 2, "width": 1.00, "depth": 0.86},
]


def stand_point(p: Dict[str, Any], dist: float = 1.2) -> Tuple[float, float, float]:
    """盤の正面 dist m の立ち位置（盤の方を向く）。"""
    x = p["x"] + dist * math.cos(p["yaw"])
    y = p["y"] + dist * math.sin(p["yaw"])
    return x, y, p["yaw"] + math.pi


@dataclass
class Step:
    dur: float
    phase: str
    panel: str = ""
    vision: Tuple[str, Optional[str]] = ("IDLE", None)
    lift: Tuple[float, float] = (0.0, 0.0)          # 高さ mm（始め・終わり）
    move: Optional[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = None
    show_layout: Optional[bool] = None              # True で配置図を出す
    result: Optional[Dict[str, str]] = None         # 終わりに足す結果
    busy_label: Optional[str] = None
    queue: List[str] = field(default_factory=list)


def scenario() -> List[Step]:
    home = (0.0, 0.0, 0.0)
    s1, s2, s3 = (stand_point(p) for p in PANELS)
    mid3 = (7.0, -0.6, -0.6)
    steps = [
        Step(4, "IDLE"),
        Step(2, "PREPARE"),
        Step(5, "SURVEY", vision=("RUNNING", "RAISING"), lift=(0, 1500), busy_label="画像認識で操作中"),
        Step(8, "SURVEY", vision=("RUNNING", "SCANNING"), lift=(1500, 1500), busy_label="画像認識で操作中"),
        Step(3, "SURVEY", vision=("RUNNING", "ESTIMATING"), lift=(1500, 1500), busy_label="画像認識で操作中"),
        Step(4, "SURVEY", vision=("CLEANING", None), lift=(1500, 0), show_layout=True, busy_label="画像認識で操作中"),
        Step(3, "SELECT"),
        Step(1.5, "LOWER", panel="P001", queue=["P002", "P003"]),
        Step(7, "GOAL", panel="P001", move=(home, s1), queue=["P002", "P003"]),
        Step(3, "RECHECK", panel="P001", vision=("RUNNING", "SCANNING"), queue=["P002", "P003"]),
        Step(6, "AT_PANEL", panel="P001", lift=(0, 900), busy_label="測定操作中", queue=["P002", "P003"],
             result={"panel_id": "P001", "result": "DONE", "reason": "", "side": "front"}),
        Step(2, "LOWER", panel="P002", lift=(900, 0), busy_label="測定操作中", queue=["P003"]),
        Step(3, "GOAL", panel="P002", move=(s1, ((s1[0] + s2[0]) / 2, s1[1] - 0.3, 0.0)), queue=["P003"]),
        Step(3, "PAUSED", panel="P002", queue=["P003"]),
        Step(3, "GOAL", panel="P002", move=(((s1[0] + s2[0]) / 2, s1[1] - 0.3, 0.0), s2), queue=["P003"]),
        Step(3, "RECHECK", panel="P002", vision=("RUNNING", "SCANNING"), queue=["P003"]),
        Step(6, "AT_PANEL", panel="P002", lift=(0, 900), busy_label="測定操作中", queue=["P003"],
             result={"panel_id": "P002", "result": "DONE", "reason": "", "side": "front"}),
        Step(2, "LOWER", panel="P003", lift=(900, 0), busy_label="測定操作中"),
        Step(6, "GOAL", panel="P003", move=(s2, mid3),
             result={"panel_id": "P003", "result": "SKIPPED", "reason": "stand_blocked", "side": "front"}),
        Step(8, "FINISH"),
    ]
    return steps


def make_map() -> Tuple[Dict[str, Any], bytes]:
    w, h = SIZE
    grid = [0] * (w * h)

    def fill(x0, y0, x1, y1, v=100):
        for gy in range(max(0, int((y0 - ORIGIN[1]) / RES)), min(h, int((y1 - ORIGIN[1]) / RES) + 1)):
            for gx in range(max(0, int((x0 - ORIGIN[0]) / RES)), min(w, int((x1 - ORIGIN[0]) / RES) + 1)):
                grid[gy * w + gx] = v

    # 見ていない所（外周 0.6 m）と壁
    for gy in range(h):
        for gx in range(w):
            if gx < 12 or gy < 12 or gx >= w - 12 or gy >= h - 12:
                grid[gy * w + gx] = -1
    x_max, y_max = ORIGIN[0] + w * RES, ORIGIN[1] + h * RES
    fill(ORIGIN[0] + 0.6, ORIGIN[1] + 0.6, x_max - 0.6, ORIGIN[1] + 0.7)
    fill(ORIGIN[0] + 0.6, y_max - 0.7, x_max - 0.6, y_max - 0.6)
    fill(ORIGIN[0] + 0.6, ORIGIN[1] + 0.6, ORIGIN[0] + 0.7, y_max - 0.6)
    fill(x_max - 0.7, ORIGIN[1] + 0.6, x_max - 0.6, y_max - 0.6)
    for p in PANELS:  # 盤は床の上の障害物として写る
        hw = (p["width"] if abs(math.sin(p["yaw"])) > 0.5 else p["depth"]) / 2
        hd = (p["depth"] if abs(math.sin(p["yaw"])) > 0.5 else p["width"]) / 2
        fill(p["x"] - hw, p["y"] - hd, p["x"] + hw, p["y"] + hd)
    fill(7.6, -1.9, 10.2, -1.6)  # 盤 3 の前を塞ぐ荷物（測れない筋書きのため）
    meta = {"width": w, "height": h, "resolution": RES, "origin_x": ORIGIN[0], "origin_y": ORIGIN[1]}
    return meta, grid_to_png(w, h, grid)


def _lerp(a: float, b: float, f: float) -> float:
    return a + (b - a) * f


def _lerp_pose(a, b, f):
    yaw = math.atan2(b[1] - a[1], b[0] - a[0]) if f < 0.9 else b[2]
    return {"x": _lerp(a[0], b[0], f), "y": _lerp(a[1], b[1], f), "yaw": yaw}


class FakeSource:
    def __init__(self, hub, speed: float = 1.0, rate_hz: float = 10.0):
        self.hub = hub
        self.speed = max(speed, 0.01)
        self.rate_hz = rate_hz

    async def run(self) -> None:
        meta, png = make_map()
        self.hub.update_map(meta, png)
        while True:
            await self._play_once()

    def frames(self):
        """筋書きを (待つ秒, 区分 → 値) の列にする。試験は時間を待たずにこれを読む。"""
        pose = {"x": 0.0, "y": 0.0, "yaw": 0.0}
        layout = {"panels": []}
        results: List[Dict[str, str]] = []
        dt = 1.0 / self.rate_hz
        t = 0.0  # カメラのヨーを回す時刻
        route = None
        route_v = 0
        effect_goal = None
        for st in scenario():
            if st.show_layout:
                layout = {"panels": [dict(p) for p in PANELS]}
            n = max(1, int(round(st.dur * self.rate_hz)))
            for i in range(n):
                f = (i + 1) / n
                if st.move:
                    pose = _lerp_pose(st.move[0], st.move[1], f)
                height = _lerp(st.lift[0], st.lift[1], f)
                going = st.lift[1] - st.lift[0]
                moving = abs(going) > 1 and f < 1.0
                # 実機と同じく、行き先は th の measure_goal（fk の AutoState に goal は無い）、道は /plan から
                if st.phase in ("GOAL", "RECHECK", "AT_PANEL", "LOWER") and st.panel:
                    gx, gy, gyaw = stand_point(next(p for p in PANELS if p["id"] == st.panel))
                    if effect_goal != {"x": gx, "y": gy, "yaw": gyaw}:
                        effect_goal = {"x": gx, "y": gy, "yaw": gyaw}
                    if st.move and i == 0:
                        route_v += 1
                        route = {"version": route_v, "points": [[round(st.move[0][0], 3), round(st.move[0][1], 3)],
                                                                [round(gx, 3), round(gy, 3)]]}
                t += dt
                yaw_cam = ((t * 12.0) % 360.0) - 180.0 if st.vision[1] == "SCANNING" else 0.0
                yield dt / self.speed, {
                    "robot": {"mode": "AUTO_MEASURE" if st.phase != "IDLE" else "IDLE", "state": "RUNNING",
                              "prev_mode": "", "pause_reason": "", "working": False, "estop": False, "faults": []},
                    "pose": dict(pose),
                    "measure": {"phase": st.phase, "panel_id": st.panel, "queue": list(st.queue),
                                "side": "front" if st.panel else "", "halt_reason": "", "goal": None},
                    "effect_goal": effect_goal,
                    "route": route,
                    "pins": [],
                    # 自律測定の間は fk の画面（S-60）が前にある
                    "screens": ({"fk-fake": {"screen_id": "S-60", "interacting": True,
                                             "last_input": self.hub.clock(), "recv": self.hub.clock()}}
                                if st.phase != "IDLE" else {}),
                    "camera_pose": {"yaw_deg": round(yaw_cam, 1), "pitch_deg": -20.0 if st.vision[0] == "RUNNING" else 0.0,
                                    "known": True, "yaw_home": "DONE", "boot_id": "fake", "owner": "module" if st.vision[0] == "RUNNING" else None,
                                    "owner_name": "ss" if st.vision[0] == "RUNNING" else None,
                                    "operator": "auto" if st.vision[0] == "RUNNING" else None, "power": "ACTIVE"},
                    "layout": layout,
                    "results": list(results),
                    "vision": {"phase": st.vision[0], "step": st.vision[1]},
                    "lift": {"height_mm": round(height), "dir": ("up" if going > 0 else "down") if moving else None,
                             "bottom": height < 1, "owner": "module" if moving else None,
                             "owner_name": ("ss" if st.vision[0] != "IDLE" else "fk") if moving else None,
                             "operator": "auto" if moving else None,
                             "busy_label": st.busy_label if moving else None, "goto": None, "arm_out": False,
                             "modules": ["hve-cam", "fk", "ss"]},
                }
            if st.result:
                results.append(dict(st.result))

    async def _play_once(self) -> None:
        for wait, sections in self.frames():
            for k, v in sections.items():
                self.hub.update(k, v)
            await asyncio.sleep(wait)
