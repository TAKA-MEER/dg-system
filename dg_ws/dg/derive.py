"""行き先・残りの距離・いま開いている操作画面を決める（詳細設計 -real §3・§4）。純関数。

推し量った値には `basis` を付けて渡す。**どれも取れなければ None**（確かでない行き先を作らない。spec `DG-P3`）。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .scene import panel_label, panel_name

# ESTOP・CARRY の間は、その前のモードの行き先を引き継ぐ（th venue_navigator と同じ）
PASS_THROUGH_MODES = ("ESTOP", "CARRY")
HOME_NAME = "待機場所"
SUMMON_NAME = "呼んだ人のところ"

Point = Sequence[float]


# --- 経路 ---

def thin_path(points: Sequence[Point], step_m: float = 0.1, max_n: int = 300) -> List[List[float]]:
    """step_m おきに間引く（始点と終点は残す）。それでも多ければ一様に max_n 点まで減らす。"""
    pts = [[float(p[0]), float(p[1])] for p in points]
    if len(pts) <= 2:
        return [[round(x, 3), round(y, 3)] for x, y in pts]
    out = [pts[0]]
    for p in pts[1:-1]:
        if math.dist(p, out[-1]) >= step_m:
            out.append(p)
    out.append(pts[-1])
    if len(out) > max_n:
        idx = [round(i * (len(out) - 1) / (max_n - 1)) for i in range(max_n)]
        out = [out[i] for i in idx]
    return [[round(x, 3), round(y, 3)] for x, y in out]


def remaining_along(points: Sequence[Point], x: float, y: float) -> float:
    """機体にいちばん近い点から終点までの道のりの長さ。"""
    if not points:
        return 0.0
    near = min(range(len(points)), key=lambda i: math.dist(points[i], (x, y)))
    length = math.dist((x, y), points[near])
    for a, b in zip(points[near:], points[near + 1:]):
        length += math.dist(a, b)
    return length


# --- 行き先（§3） ---

def _effective_mode(robot: Dict[str, Any]) -> str:
    mode = robot.get("mode") or ""
    if mode in PASS_THROUGH_MODES:
        return robot.get("prev_mode") or ""
    return mode


def _nearest_pin(pins: Sequence[Dict[str, Any]], kind: str, x: float, y: float, within: float):
    best, best_d = None, within
    for p in pins:
        if p.get("kind") != kind:
            continue
        d = math.dist((p["x"], p["y"]), (x, y))
        if d <= best_d:
            best, best_d = p, d
    return best


def _first_pin(pins: Sequence[Dict[str, Any]], kind: str):
    return next((p for p in pins if p.get("kind") == kind), None)


def _goal(name, x, y, yaw, kind, basis, panel_id=None) -> Dict[str, Any]:
    return {"name": name, "x": float(x), "y": float(y), "yaw": None if yaw is None else float(yaw),
            "kind": kind, "basis": basis, "panel_id": panel_id}


def pin_label(pins: Sequence[Dict[str, Any]], pin_id: str) -> Optional[str]:
    """th の盤のピンを「N番の盤」と呼ぶ（N は th の盤の並び〔/onsite/pins の順〕で 1 から。デザイン §2.1「盤は数字で呼ぶ」）。"""
    panels = [p for p in pins if p.get("kind") == "PANEL"]
    for i, p in enumerate(panels, 1):
        if p.get("id") == pin_id:
            return panel_name(i)
    return None


def resolve_goal(robot: Optional[Dict[str, Any]], measure: Optional[Dict[str, Any]],
                 pins: Optional[Sequence[Dict[str, Any]]], effect_goal: Optional[Dict[str, Any]],
                 summon_goal: Optional[Dict[str, Any]], route: Optional[Dict[str, Any]],
                 pose: Optional[Dict[str, Any]], match_m: float = 0.5,
                 panel_goal: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """th のモードごとに行き先を決め、残りの距離を足して返す。決められなければ None。

    古い区分は呼ぶ側で None にして渡す。
    """
    if not robot:
        return None
    mode = _effective_mode(robot)
    pins = pins or []
    measure = measure or {}
    route_pts = (route or {}).get("points") or []
    route_end = route_pts[-1] if route_pts else None
    goal = None

    if mode == "AUTO_MEASURE":
        pid = measure.get("panel_id") or None
        name = panel_label(pid) if pid else None
        g = measure.get("goal")  # fk が AutoState.goal_* を足したらこちらが先（fk names §4.1 の案）
        if g:
            goal = _goal(name, g["x"], g["y"], g.get("yaw"), "panel", "fk", pid)
        elif effect_goal:
            goal = _goal(name, effect_goal["x"], effect_goal["y"], effect_goal.get("yaw"), "panel", "effect", pid)
        elif route_end is not None:
            goal = _goal(name, route_end[0], route_end[1], None, "panel", "plan", pid)
    elif mode in ("PANEL_NAV", "AT_PANEL") and panel_goal:
        # th が選んだピンを出している（/onsite/panel_goal）。AT_PANEL は着く前に受けたものを dg が残している。
        # 名前はピンの一覧から引く
        pid = panel_goal["panel_id"]
        goal = _goal(pin_label(pins, pid), panel_goal["x"], panel_goal["y"], panel_goal.get("yaw"), "panel", "th", pid)
    elif mode in ("PANEL_NAV", "AT_PANEL"):
        # th が行き先を出していない（th が古い・dg が着いたあとに繋いだ）ときは、経路の終点に近いピンから推し量る
        if route_end is not None:
            pin = _nearest_pin(pins, "PANEL", route_end[0], route_end[1], match_m)
            if pin is not None:
                goal = _goal(pin_label(pins, pin.get("id")), pin["x"], pin["y"], pin.get("yaw"), "panel", "plan_pin",
                             pin.get("id"))
    elif mode == "HOME_NAV" or (mode == "PREP" and robot.get("state") == "RETURN"):
        pin = _first_pin(pins, "HOME")
        if pin is not None:
            goal = _goal(HOME_NAME, pin["x"], pin["y"], pin.get("yaw"), "home", "pin")
    elif mode == "SUMMON":
        if summon_goal:
            goal = _goal(SUMMON_NAME, summon_goal["x"], summon_goal["y"], summon_goal.get("yaw"), "summon", "summon")

    if goal is None:
        return None
    goal["remaining_m"], goal["remaining_basis"] = _remaining(goal, route_pts, pose, match_m)
    return goal


def _remaining(goal, route_pts, pose, match_m) -> Tuple[Optional[float], Optional[str]]:
    if not pose:
        return None, None
    if route_pts and math.dist(route_pts[-1], (goal["x"], goal["y"])) <= match_m:
        return round(remaining_along(route_pts, pose["x"], pose["y"]), 2), "path"
    return round(math.dist((pose["x"], pose["y"]), (goal["x"], goal["y"])), 2), "line"


# --- いま開いている操作画面（§4） ---

def _is_human(section: Optional[Dict[str, Any]]) -> bool:
    return bool(section) and section.get("operator") == "human"


def decide_face(now: float, screens: Optional[Dict[str, Dict[str, Any]]],
                lift: Optional[Dict[str, Any]], camera_pose: Optional[Dict[str, Any]],
                measure: Optional[Dict[str, Any]], window_s: float = 10.0,
                screen_stale_s: float = 3.0) -> Tuple[str, str]:
    """(面, 根拠) を返す。面は th／hve／fk、根拠は owner／active_screen／state／default。"""
    if _is_human(lift) or _is_human(camera_pose):
        return "hve", "owner"
    best = None
    for cid, s in (screens or {}).items():
        if now - s.get("recv", -1e9) > screen_stale_s:
            continue  # 申告が途絶えた端末
        last = s.get("last_input")
        if not s.get("interacting") or last is None or now - last > window_s:
            continue
        if best is None or last > best[1]:
            best = (cid, last)
    if best is not None:
        return ("fk" if best[0].startswith("fk-") else "th"), "active_screen"
    phase = ((measure or {}).get("phase") or "").upper()
    if phase not in ("", "IDLE"):
        return "fk", "state"
    return "th", "default"


class Settle:
    """値が settle_s 同じだったら採る（短い間の行き来で揺らさない）。"""

    def __init__(self, settle_s: float, initial: Any = None):
        self.settle_s = settle_s
        self.value = initial
        self._cand = initial
        self._since = None

    def step(self, now: float, value: Any) -> Any:
        if value == self.value:
            self._cand, self._since = value, None
            return self.value
        if value != self._cand or self._since is None:
            self._cand, self._since = value, now
        if now - self._since >= self.settle_s:
            self.value, self._since = value, None
        return self.value


# --- 実演発表ビュー第 2 案の区切り（デザイン §3.8。DG-D17） ---

# §3.8「区切りの決め方」: 場面 → 区切り
SECTION_BY_SCENE = {
    "offline": "drive", "idle": "drive", "at_panel": "drive",
    "goal": "drive", "finish": "drive", "panel_nav": "drive", "home": "drive", "summon": "drive",
    "manual": "drive", "follow": "drive", "replay": "drive", "remap": "drive",
    "recheck": "camera", "raise": "camera", "scan": "camera", "estimate": "camera", "lower": "camera",
    "camera_view": "camera", "lift": "camera",
    "measure": "measure", "arm_manual": "measure",
    "witness_prep": "measure", "witness_deploy": "measure", "witness_measure": "measure", "witness_stow": "measure",
}
# 止まっている間（非常停止・安全のための停止・一時停止）と、表に無い場面は区切りを替えない
KEEP_SCENES = ("estop", "halted", "paused")
FACE_SECTION = {"th": "drive", "hve": "camera", "fk": "measure"}
MANUAL_MODES = ("MANUAL", "TEACH_MANUAL")
LIFT_FOCUS = ("raise", "lower", "lift")


def stage_view(scene_key: str, face: str, robot: Optional[Dict[str, Any]],
               lift: Optional[Dict[str, Any]], camera: Optional[Dict[str, Any]],
               prev: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """区切り（drive／camera／measure）・3D の寄り先（cart／head／lift／arm）・手動か。

    止まっている場面は前の区切りと寄り先のまま（赤い枠は表示側が場面で出す）。表に無い場面は前の区切り、
    前も無ければ操作者が開いている画面で決める。
    """
    mode = (robot or {}).get("mode") or ""
    manual = mode in MANUAL_MODES or _is_human(lift) or _is_human(camera) or scene_key == "arm_manual"
    if scene_key in KEEP_SCENES and prev:
        return {"section": prev["section"], "focus": prev["focus"], "manual": manual}
    section = SECTION_BY_SCENE.get(scene_key) or (prev or {}).get("section") or FACE_SECTION.get(face, "drive")
    if section == "camera":
        focus = "lift" if scene_key in LIFT_FOCUS else "head"
    elif section == "measure":
        focus = "arm"
    else:
        focus = "cart"
    return {"section": section, "focus": focus, "manual": manual}


# --- 測定の工程のカード（デザイン §3.8） ---

AUTO_STEPS = {"goal": 0, "recheck": 1, "raise": 2, "scan": 3, "estimate": 4, "measure": 5, "lower": 6}
WITNESS_STEPS = {"panel_nav": 0, "camera_view": 2, "arm_manual": 3,
                 "witness_prep": 3, "witness_deploy": 3, "witness_measure": 3, "witness_stow": 3, "home": 4}
WITNESS_SUBS = {"witness_deploy": 0, "witness_measure": 1, "witness_stow": 2}
DRIVE_BY_HAND = ("manual", "follow", "replay")


class ProcTracker:
    """測定の工程のカードの、済んだ段・いまの段を覚える。

    自律測定（fk の段が動いている・th が AUTO_MEASURE）は 7 段を順に進める（いまの段より前は済み）。
    お立会の実演は 5 段で、**順が入れ替わってもよい**: いまの段を離れたら済みにする（カメラと測定が逆でもよい）。
    盤の前に着いたら「盤へ向かう」「盤の前に着く」を済みにする。盤へ向かい直したら最初からにする。
    止まっている場面・表に無い場面では、済み・いまを替えない。
    """

    def __init__(self):
        self.done: set = set()
        self.on = -1
        self.sub = -1
        self.measured: List[str] = []   # お立会の実演で測った盤（th のピンの id）
        self._panel = None

    def step(self, scene_key: str, flow: str, lift: Optional[Dict[str, Any]], goal: Optional[Dict[str, Any]]):
        if flow == "auto":
            self.done, self.sub = set(), -1
            if scene_key in AUTO_STEPS:
                self.on = AUTO_STEPS[scene_key]
            elif scene_key == "finish":
                self.on = 7
            return
        if goal and goal.get("kind") == "panel":
            self._panel = goal.get("panel_id")
        step = WITNESS_STEPS.get(scene_key)
        if scene_key == "lift" and _is_human(lift):
            step = 2   # 人がカメラで見るために昇降機を上げ下げしている
        if scene_key in DRIVE_BY_HAND:
            self.on, self.sub = -1, -1   # 人が走らせている間は、どの段も「いま」にしない
            return
        if step == 0 and (0 in self.done or 4 in self.done):
            self.done, self.on, self.sub = set(), -1, -1   # 盤へ向かい直した
        if scene_key == "at_panel" or (step is not None and step >= 2):
            self.done |= {0, 1}
        if scene_key in ("at_panel", "idle") or step is not None:
            if self.on >= 0 and self.on != step:
                self._finish(self.on)
            self.on = -1 if step is None else step
            self.sub = WITNESS_SUBS.get(scene_key, -1) if self.on == 3 else -1

    def _finish(self, step: int) -> None:
        self.done.add(step)
        if step == 3 and self._panel and self._panel not in self.measured:
            self.measured.append(self._panel)

    def view(self, flow: str, results: Optional[Sequence[Dict[str, Any]]]) -> Dict[str, Any]:
        from .scene import PROC_FLOWS
        steps, subs, sub_at = PROC_FLOWS[flow]
        if flow == "auto":
            done = list(range(min(self.on, len(steps))))
            on = self.on if self.on < len(steps) else -1
            count = sum(1 for r in results or [] if r.get("result") == "DONE")
            sub = -1
        else:
            done, on, sub = sorted(self.done), self.on, self.sub
            count = len(self.measured)
        sub_done = list(range(len(subs))) if sub_at in done else list(range(max(sub, 0)))
        return {"flow": flow, "steps": list(steps), "subs": list(subs), "sub_at": sub_at,
                "done": done, "on": on, "sub_on": sub, "sub_done": sub_done if on == sub_at or sub_at in done else [],
                "count": count, "measured": list(self.measured)}


def proc_flow(robot: Optional[Dict[str, Any]], measure: Optional[Dict[str, Any]]) -> str:
    phase = ((measure or {}).get("phase") or "").upper()
    if phase not in ("", "IDLE") or _effective_mode(robot or {}) == "AUTO_MEASURE":
        return "auto"
    return "witness"
