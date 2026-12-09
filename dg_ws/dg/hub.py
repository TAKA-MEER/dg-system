"""いまの様子を 1 つに持ち、表示へ配る（詳細設計 §1・§3）。

情報源は `update()` を呼ぶだけ。Hub 以降は情報源を知らない。
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional, Set

from .derive import ProcTracker, Settle, decide_face, pin_label, proc_flow, resolve_goal, stage_view
from .narrator import Narrator
from .scene import decide, panel_label, skip_reason_text

# 区分 → 情報源
SECTION_SOURCE = {
    "robot": "th", "pose": "th", "map": "th",
    "screens": "th", "pins": "th", "effect_goal": "th", "summon_goal": "th", "route": "th", "panel_goal": "th",
    "measure": "fk", "layout": "fk", "results": "fk",
    "vision": "ss", "lift": "lift", "camera_pose": "cam_state", "witness": "witness",
}
SOURCES = ("th", "fk", "ss", "lift", "cam_state", "camera", "witness")
# 行き先・面を決める材料。表示へはそのまま出さない（決めた結果の `goal`・`screen` を出す）
INTERNAL = ("screens", "effect_goal", "summon_goal", "panel_goal")
# 人の操作の場面から「止まって待っている」場面へは、quiet_settle_s 続いてから移す
# （人の操作の合間〔昇降機を止めてカメラを動かすまで〕に題がちらつかないように）。ほかへはすぐ移す
QUIET_SCENES = ("at_panel", "idle")
HELD_SCENES = ("lift", "camera_view")  # 人が hve で昇降機・カメラを動かしている場面だけ
# 地図は滅多に変わらないので鮮度の判定に使わない
NO_FRESHNESS = {"map"}


class Hub:
    def __init__(self, stale_s: float = 3.0, scene_settle_s: float = 1.0,
                 repeat_guard_s: float = 10.0, history_size: int = 50,
                 clock: Callable[[], float] = time.time, screen_active_window_s: float = 10.0,
                 screen_settle_s: float = 2.0, goal_match_m: float = 0.5, quiet_settle_s: float = 3.0):
        self.stale_s = stale_s
        self.screen_active_window_s = screen_active_window_s
        self.goal_match_m = goal_match_m
        self._face = Settle(screen_settle_s, ("th", "default"))
        self.quiet_settle_s = quiet_settle_s
        self._shown_scene: Optional[Dict[str, Any]] = None
        self._quiet_since: Optional[float] = None
        self._stage: Optional[Dict[str, Any]] = None
        self._proc = ProcTracker()
        self.clock = clock
        self.state: Dict[str, Any] = {k: None for k in SECTION_SOURCE}
        self.last_seen: Dict[str, Optional[float]] = {s: None for s in SOURCES}
        # 区分ごとの最後の更新と、情報源が途切れる前の最後の時刻。途切れる前の値は、
        # 相手が戻っても新しく届くまで使わない（th を起こし直した直後に前のモードが出ないように。spec DG-P3）
        self.sec_seen: Dict[str, float] = {}
        self._lost: Dict[str, float] = {}
        self.map_png: Optional[bytes] = None
        self.camera_configured = False  # 映像の枠を出すか（鮮度は見ている表示がいるときだけ動く）
        self.narrator = Narrator(scene_settle_s, repeat_guard_s)
        self.history: Deque[Dict[str, Any]] = deque(maxlen=history_size)
        self._event_id = 0
        self._seq = 0
        self._subscribers: Set[asyncio.Queue] = set()
        self._last_body: Optional[str] = None
        self._last_sent: float = 0.0

    # --- 情報源から ---

    def update(self, section: str, value: Any) -> None:
        if section not in SECTION_SOURCE:
            raise KeyError(section)
        self.state[section] = value
        self.sec_seen[section] = self.clock()
        self.touch(SECTION_SOURCE[section])

    def update_map(self, meta: Dict[str, Any], png: bytes) -> None:
        prev = (self.state.get("map") or {}).get("version", 0)
        self.state["map"] = dict(meta, version=prev + 1)
        self.map_png = png
        self.touch("th")

    def touch(self, source: str) -> None:
        self.last_seen[source] = self.clock()

    # --- 組み立て ---

    def freshness(self, now: float) -> Dict[str, Dict[str, Any]]:
        out = {}
        for s in SOURCES:
            seen = self.last_seen[s]
            age = None if seen is None else max(0.0, now - seen)
            out[s] = {"ok": age is not None and age <= self.stale_s,
                      "age_s": None if age is None else round(age, 1)}
        return out

    def _build(self, now: float) -> tuple:
        sources = self.freshness(now)
        fresh = {s: v["ok"] for s, v in sources.items()}
        for s, ok in fresh.items():
            if not ok and self.last_seen[s] is not None:
                self._lost[s] = self.last_seen[s]
        current = {k: v for k, v in self.state.items() if k in NO_FRESHNESS or self._current(k)}
        def live(sec):  # 古い区分は無いものとして判定する（spec DG-P3）
            return current.get(sec) if fresh.get(SECTION_SOURCE[sec], False) else None

        goal = resolve_goal(live("robot"), live("measure"), live("pins"), live("effect_goal"),
                            live("summon_goal"), live("route"), live("pose"), self.goal_match_m,
                            live("panel_goal"))
        scene = self._hold_quiet(now, decide(current, fresh, goal))
        face, basis = self._face.step(now, decide_face(now, live("screens"), live("lift"), live("camera_pose"),
                                                       live("measure"), self.screen_active_window_s))
        stage = self._stage = stage_view(scene["key"], face, live("robot"), live("lift"), live("camera_pose"),
                                         self._stage)
        flow = proc_flow(live("robot"), live("measure"))
        self._proc.step(scene["key"], flow, live("lift"), goal)
        snap = {
            "scene": scene,
            "sources": sources,
            **{k: v for k, v in self.state.items() if k not in ("layout", "results") + INTERNAL},
            "screen": {"face": face, "basis": basis},
            "stage": stage,
            "goal": goal,
            "proc": self._proc.view(flow, self.state.get("results")),
            "pins": _label_pins(self.state.get("pins")),
            "layout": _label_layout(self.state.get("layout")),
            "results": _label_results(self.state.get("results")),
            "camera": {"configured": self.camera_configured},
        }
        return snap, fresh, current

    def _current(self, sec: str) -> bool:
        lost = self._lost.get(SECTION_SOURCE[sec])
        return lost is None or self.sec_seen.get(sec, float("-inf")) > lost

    def _hold_quiet(self, now: float, scene: Dict[str, Any]) -> Dict[str, Any]:
        shown = self._shown_scene
        if scene["key"] in QUIET_SCENES and shown is not None and shown["key"] in HELD_SCENES:
            if self._quiet_since is None:
                self._quiet_since = now
            if now - self._quiet_since < self.quiet_settle_s:
                return shown
        self._quiet_since = None
        self._shown_scene = scene
        return scene

    def tick(self) -> tuple:
        """(snapshot, 新しい字幕の一覧) を返す。字幕の判定を 1 歩進める。"""
        now = self.clock()
        snap, fresh, current = self._build(now)
        events = []
        for e in self.narrator.step(now, snap["scene"], current, fresh):
            self._event_id += 1
            ev = {"t": "event", "id": self._event_id, "time": round(now, 1), **e}
            self.history.append(ev)
            events.append(ev)
        return snap, events

    # --- 配る ---

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def hello_messages(self) -> List[str]:
        snap = self._build(self.clock())[0]
        return [self._wrap_snapshot(snap), json.dumps({"t": "history", "events": list(self.history)}, ensure_ascii=False)]

    def _wrap_snapshot(self, snap: Dict[str, Any]) -> str:
        self._seq += 1
        return json.dumps({"t": "snapshot", "seq": self._seq, "time": round(self.clock(), 1), **snap},
                          ensure_ascii=False)

    def pump(self, keepalive_s: float) -> List[str]:
        """1 周分の送るメッセージを作って全員に入れる。送ったものを返す（試験用）。"""
        snap, events = self.tick()
        msgs = [json.dumps(e, ensure_ascii=False) for e in events]
        body = json.dumps({k: v for k, v in snap.items() if k != "sources"}, ensure_ascii=False, sort_keys=True)
        src_ok = json.dumps({k: v["ok"] for k, v in snap["sources"].items()}, sort_keys=True)
        now = self.clock()
        if body + src_ok != self._last_body or now - self._last_sent >= keepalive_s:
            self._last_body = body + src_ok
            self._last_sent = now
            msgs.append(self._wrap_snapshot(snap))
        for m in msgs:
            self._broadcast(m)
        return msgs

    def _broadcast(self, msg: str) -> None:
        for q in list(self._subscribers):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                self._subscribers.discard(q)  # 受け取れない表示は切る（server 側が閉じる）

    async def run(self, hz: float, keepalive_s: float) -> None:
        period = 1.0 / max(hz, 0.1)
        while True:
            self.pump(keepalive_s)
            await asyncio.sleep(period)


def _label_pins(pins):
    """th のピンに「盤 N」の札を付ける（表示側に文言を持たない。spec DG-P4）。"""
    if not pins:
        return pins
    return [dict(p, label=pin_label(pins, p.get("id"))) if p.get("kind") == "PANEL" else dict(p) for p in pins]


def _label_layout(layout: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if layout is None:
        return None
    return dict(layout, panels=[dict(p, label=panel_label(p.get("id"))) for p in layout.get("panels") or []])


def _label_results(results: Optional[List[Dict[str, Any]]]) -> Optional[List[Dict[str, Any]]]:
    if results is None:
        return None
    out = []
    for r in results:
        out.append(dict(r, label=panel_label(r.get("panel_id")),
                        reason_text=skip_reason_text(r.get("reason")) if r.get("result") == "SKIPPED" else ""))
    return out
