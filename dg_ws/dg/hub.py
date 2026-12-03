"""いまの様子を 1 つに持ち、表示へ配る（詳細設計 §1・§3）。

情報源は `update()` を呼ぶだけ。Hub 以降は情報源を知らない。
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional, Set

from .narrator import Narrator
from .scene import decide, panel_label, skip_reason_text

# 区分 → 情報源
SECTION_SOURCE = {
    "robot": "th", "pose": "th", "map": "th",
    "measure": "fk", "layout": "fk", "results": "fk",
    "vision": "ss", "lift": "lift",
}
SOURCES = ("th", "fk", "ss", "lift", "camera")
# 地図は滅多に変わらないので鮮度の判定に使わない
NO_FRESHNESS = {"map"}


class Hub:
    def __init__(self, stale_s: float = 3.0, scene_settle_s: float = 1.0,
                 repeat_guard_s: float = 10.0, history_size: int = 50,
                 clock: Callable[[], float] = time.time):
        self.stale_s = stale_s
        self.clock = clock
        self.state: Dict[str, Any] = {k: None for k in SECTION_SOURCE}
        self.last_seen: Dict[str, Optional[float]] = {s: None for s in SOURCES}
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
        scene = decide(self.state, fresh)
        snap = {
            "scene": scene,
            "sources": sources,
            **{k: v for k, v in self.state.items() if k not in ("layout", "results")},
            "layout": _label_layout(self.state.get("layout")),
            "results": _label_results(self.state.get("results")),
            "camera": {"configured": self.camera_configured},
        }
        return snap, fresh

    def tick(self) -> tuple:
        """(snapshot, 新しい字幕の一覧) を返す。字幕の判定を 1 歩進める。"""
        now = self.clock()
        snap, fresh = self._build(now)
        events = []
        for e in self.narrator.step(now, snap["scene"], self.state, fresh):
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
        snap, _ = self._build(self.clock())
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


def _label_layout(layout: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if layout is None:
        return None
    return {"panels": [dict(p, label=panel_label(p.get("id"))) for p in layout.get("panels") or []]}


def _label_results(results: Optional[List[Dict[str, Any]]]) -> Optional[List[Dict[str, Any]]]:
    if results is None:
        return None
    out = []
    for r in results:
        out.append(dict(r, label=panel_label(r.get("panel_id")),
                        reason_text=skip_reason_text(r.get("reason")) if r.get("result") == "SKIPPED" else ""))
    return out
