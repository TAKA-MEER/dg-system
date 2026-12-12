"""字幕を作る（詳細設計 §5）。時刻は引数で受け、自分では測らない（試験のため）。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from .scene import panel_label, panel_number, skip_reason_text, voice_id


class Narrator:
    def __init__(self, scene_settle_s: float = 1.0, repeat_guard_s: float = 10.0):
        self.scene_settle_s = scene_settle_s
        self.repeat_guard_s = repeat_guard_s
        self._pending_key: Optional[str] = None
        self._pending_title: str = ""
        self._pending_since: float = 0.0
        self._announced_key: Optional[tuple] = None
        self._last_said: Dict[str, float] = {}  # 文 → 最後に出した時刻
        self._panel_count = 0
        self._seen_results: Set[tuple] = set()
        self._th_ok: Optional[bool] = None

    def step(self, now: float, scene: Dict[str, Any], state: Dict[str, Any],
             fresh: Dict[str, bool]) -> List[Dict[str, str]]:
        """出す字幕の一覧（`kind`・`text`・`voice`〔読み上げの音の名前。無ければ None〕）を返す。"""
        out: List[Dict[str, str]] = []
        out += self._link(fresh.get("th", False))
        out += self._scene(now, scene)
        out += self._layout(state.get("layout"))
        out += self._results(state.get("results"))
        return out

    # --- 個々の出来事 ---

    def _link(self, th_ok: bool) -> List[Dict[str, str]]:
        prev, self._th_ok = self._th_ok, th_ok
        if prev is None or prev == th_ok:
            return []
        text = "ロボットとつながりました" if th_ok else "ロボットとの接続が切れました"
        return [{"kind": "link", "text": text, "voice": voice_id("link_on" if th_ok else "link_off")}]

    def _scene(self, now: float, scene: Dict[str, Any]) -> List[Dict[str, str]]:
        key, title = scene["key"], scene["title"]
        if (key, title) != (self._pending_key, self._pending_title):
            self._pending_key, self._pending_title, self._pending_since = key, title, now
            return []
        if now - self._pending_since < self.scene_settle_s:
            return []
        if self._announced_key == (key, title):
            return []
        self._announced_key = (key, title)
        if key == "offline":
            return []  # 接続の字幕（_link）で足りる
        last = self._last_said.get(title)
        if last is not None and now - last < self.repeat_guard_s:
            return []
        self._last_said[title] = now
        return [{"kind": "scene", "text": title, "voice": scene.get("voice")}]

    def _layout(self, layout: Optional[Dict[str, Any]]) -> List[Dict[str, str]]:
        n = len((layout or {}).get("panels") or [])
        prev, self._panel_count = self._panel_count, n
        if n > prev:
            return [{"kind": "found", "text": f"盤を {n} 面見つけました", "voice": voice_id("found", n)}]
        return []

    def _results(self, results: Optional[List[Dict[str, Any]]]) -> List[Dict[str, str]]:
        out = []
        for r in results or []:
            ident = (r.get("panel_id"), r.get("side"), r.get("result"))
            if ident in self._seen_results:
                continue
            self._seen_results.add(ident)
            label = panel_label(r.get("panel_id"))
            n = panel_number(r.get("panel_id"))
            if r.get("result") == "DONE":
                out.append({"kind": "done", "text": f"{label}の測定が終わりました", "voice": voice_id("done", n)})
            elif r.get("result") == "SKIPPED":
                out.append({"kind": "skipped",
                            "text": f"{label}は今回は測れませんでした。{skip_reason_text(r.get('reason'))}",
                            "voice": voice_id("skipped", n)})
        return out
