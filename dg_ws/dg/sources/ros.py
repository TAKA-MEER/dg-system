"""th・fk・ss を ROS 2 で読む（詳細設計 §2）。コンテナの中でだけ動く。

- **購読だけ**。パブリッシャ・サービス・アクションのクライアントを作らない（spec `DG-P1`）。
- 型が取り込めない相手は購読しない（その区分は「接続待ち」のまま。spec `DG-P3`）。
- フィールドは getattr で既定値つきで読む（相手の型の足し引きで落ちない）。
- コールバックは rclpy のスレッドで走るので、Hub へは asyncio のループに渡して書く。

- QoS は相手の発行に合わせる（transient_local の相手を volatile で読むと、繋いだ直後の値を受け取れない）。
- 読むものと理由は詳細設計 -real §2（2026-12-09 の相手のコミットで確かめた）。

**未検証**: 実機・sim の th／fk／ss に繋いで確かめていない（ImplementationPlan `WP-ROS-01`・`WP-REAL-08`）。
"""
from __future__ import annotations

import importlib
import json
import logging
import math
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from ..derive import thin_path
from ..mapimg import grid_to_png

log = logging.getLogger("dg.ros")

MAP_FRAME, BASE_FRAME = "map", "base_link"  # th の名前（th_ws の設定で base_link）
TF_POSE_HZ = 5.0
TF_FALLBACK_AFTER_S = 3.0
# 知っている口の版。違えば警告を記録するだけ（止めない）
KNOWN_VERSIONS = {"th /measure/status": "1", "ss /ss/locate/status": "4"}
# ESTOP・CARRY を挟んでも行き先・経路を捨てない（th venue_navigator と同じ）
KEEP_ACROSS = ("ESTOP", "CARRY")


def _g(msg: Any, name: str, default: Any = None) -> Any:
    return getattr(msg, name, default)


def _load(module: str, name: str):
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError) as e:
        log.warning("型 %s.%s が無いので購読しない: %s", module, name, e)
        return None


# --- 変換（純関数。試験はこれを偽のメッセージで縛る） ---

def _yaw(q) -> float:
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def _secs(t) -> Optional[float]:
    """builtin_interfaces/Time → 秒。0 は「無い」。"""
    if t is None:
        return None
    v = float(_g(t, "sec", 0)) + float(_g(t, "nanosec", 0)) * 1e-9
    return v if v > 0 else None


def conv_system_state(m) -> Dict[str, Any]:
    return {"mode": _g(m, "mode", ""), "state": _g(m, "state", ""),
            "prev_mode": _g(m, "prev_mode", ""), "pause_reason": _g(m, "pause_reason", ""),
            "working": bool(_g(m, "working", False)),
            "estop_from_ui": bool(_g(m, "estop_from_ui", False)),
            "estop": bool(_g(m, "estop_ui", False) or _g(m, "estop_hw", False))}


def conv_active_faults(m) -> List[Dict[str, str]]:
    types = list(_g(m, "types", []) or [])
    sev = list(_g(m, "severities", []) or [])
    return [{"type": t, "severity": sev[i] if i < len(sev) else ""} for i, t in enumerate(types)]


def conv_measure_status(m) -> Optional[Dict[str, float]]:
    if not _g(m, "pose_valid", False):
        return None
    return {"x": float(_g(m, "x", 0.0)), "y": float(_g(m, "y", 0.0)), "yaw": float(_g(m, "yaw", 0.0))}


def conv_auto_state(m) -> Dict[str, Any]:
    # goal_* は fk の型にまだ無い（fk names §4.1 の案）。入ったら読む。無い間は th の measure_goal（-real §3）
    goal = None
    if _g(m, "goal_valid", False):
        goal = {"x": float(_g(m, "goal_x", 0.0)), "y": float(_g(m, "goal_y", 0.0)), "yaw": float(_g(m, "goal_yaw", 0.0))}
    return {"phase": _g(m, "phase", ""), "panel_id": _g(m, "panel_id", ""), "queue": list(_g(m, "queue", []) or []),
            "side": _g(m, "side", ""), "queue_side": list(_g(m, "queue_side", []) or []),
            "halt_reason": _g(m, "halt_reason", ""), "gate_reason": _g(m, "gate_reason", ""),
            "goal_kind": _g(m, "goal_kind", ""), "reentry_required": bool(_g(m, "reentry_required", False)),
            "lift_at_bottom": bool(_g(m, "lift_at_bottom", False)), "arm_stowed": bool(_g(m, "arm_stowed", False)),
            "goal": goal}


def conv_layout(m) -> Dict[str, Any]:
    panels = []
    for p in _g(m, "panels", []) or []:
        panels.append({"id": _g(p, "panel_id", ""), "x": float(_g(p, "x", 0.0)), "y": float(_g(p, "y", 0.0)),
                       "yaw": float(_g(p, "front_yaw", 0.0)), "width": float(_g(p, "width_m", 0.0)),
                       "depth": float(_g(p, "depth_m", 0.0)), "top_height": float(_g(p, "top_height_m", 0.0)),
                       "confident": bool(_g(p, "confident", True))})
    return {"panels": panels, "survey_reason": _g(m, "survey_reason", "")}


def conv_results(m) -> List[Dict[str, str]]:
    return [{"panel_id": _g(r, "panel_id", ""), "result": _g(r, "result", ""), "reason": _g(r, "reason", ""),
             "side": _g(r, "side", "")} for r in _g(m, "results", []) or []]


def conv_transform(t) -> Dict[str, float]:
    """geometry_msgs/TransformStamped → 位置と向き（yaw）。"""
    tr = t.transform.translation
    return {"x": float(tr.x), "y": float(tr.y), "yaw": _yaw(t.transform.rotation)}


def conv_active_screen(m, recv: float) -> tuple:
    """ActiveScreen → (client_id, 端末の様子)。`recv` は受けた時刻（鮮度に使う）。"""
    return _g(m, "client_id", ""), {"screen_id": _g(m, "screen_id", ""), "interacting": bool(_g(m, "interacting", False)),
                                     "last_input": _secs(_g(m, "last_input", None)), "recv": recv}


def conv_pins(m) -> List[Dict[str, Any]]:
    out = []
    for p in _g(m, "pins", []) or []:
        pose = p.pose
        out.append({"id": _g(p, "id", ""), "name": _g(p, "name", ""), "kind": _g(p, "kind", ""),
                    "x": float(pose.position.x), "y": float(pose.position.y), "yaw": _yaw(pose.orientation)})
    return out


def conv_measure_goal_effect(m) -> Optional[Dict[str, float]]:
    """StateEffect の `measure_goal` → 行き先。それ以外の effect・読めない引数は None。"""
    if _g(m, "name", "") != "measure_goal":
        return None
    try:
        a = json.loads(_g(m, "args_json", "") or "{}")
        return {"x": float(a["x"]), "y": float(a["y"]), "yaw": float(a["yaw"])}
    except (ValueError, KeyError, TypeError):
        return None


def conv_panel_goal(m) -> Optional[Dict[str, Any]]:
    """PanelArrival（/onsite/panel_goal）→ 試験の「盤へ」の行き先。`panel_id` が空なら「行き先なし」で None。"""
    pid = _g(m, "panel_id", "")
    if not pid:
        return None
    p = m.pose
    return {"panel_id": pid, "x": float(p.position.x), "y": float(p.position.y), "yaw": _yaw(p.orientation)}


def conv_pose_stamped(m) -> Dict[str, float]:
    p = m.pose
    return {"x": float(p.position.x), "y": float(p.position.y), "yaw": _yaw(p.orientation)}


def conv_path(m) -> List[List[float]]:
    return thin_path([(ps.pose.position.x, ps.pose.position.y) for ps in _g(m, "poses", []) or []])


def conv_map(m) -> tuple:
    info = m.info
    meta = {"width": int(info.width), "height": int(info.height), "resolution": float(info.resolution),
            "origin_x": float(info.origin.position.x), "origin_y": float(info.origin.position.y)}
    return meta, grid_to_png(meta["width"], meta["height"], list(m.data))


class RosSource:
    def __init__(self, hub, loop, map_min_interval_s: float = 2.0):
        self.hub = hub
        self.loop = loop
        self.map_min_interval_s = map_min_interval_s
        self._pending_map = None
        self._status_pose_at = -1e9  # /measure/status から最後に位置を得た時刻（monotonic）
        self._vision: Dict[str, Any] = {"phase": "IDLE", "step": None}
        self._robot: Dict[str, Any] = {"mode": "", "state": "", "estop": False, "faults": []}
        self._screens: Dict[str, Dict[str, Any]] = {}
        self._route_version = 0
        self._warned: set = set()

    def _post(self, fn: Callable, *args) -> None:
        self.loop.call_soon_threadsafe(fn, *args)

    def start(self) -> threading.Thread:
        t = threading.Thread(target=self._spin, name="dg-ros", daemon=True)
        t.start()
        return t

    def _spin(self) -> None:
        import rclpy
        from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

        rclpy.init()
        node = rclpy.create_node("dg_collector")
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        default = QoSProfile(depth=5)
        volatile10 = QoSProfile(depth=10)

        def sub(module, name, topic, cb, qos):
            typ = _load(module, name)
            if typ is not None:
                node.create_subscription(typ, topic, cb, qos)

        sub("th_system_msgs.msg", "SystemState", "/system/state", self._on_system_state, latched)
        sub("th_system_msgs.msg", "ActiveFaults", "/safety/active_faults", self._on_faults, latched)
        sub("th_system_msgs.msg", "MeasureStatus", "/measure/status", self._on_measure_status, latched)
        sub("nav_msgs.msg", "OccupancyGrid", "/map", self._on_map, latched)
        sub("th_system_msgs.msg", "ActiveScreen", "/ui/active_screen", self._on_active_screen, default)
        sub("th_system_msgs.msg", "PinList", "/onsite/pins", lambda m: self._post(self.hub.update, "pins", conv_pins(m)), latched)
        sub("th_system_msgs.msg", "StateEffect", "/system/effect", self._on_effect, volatile10)
        sub("geometry_msgs.msg", "PoseStamped", "/onsite/summon_goal",
            lambda m: self._post(self.hub.update, "summon_goal", conv_pose_stamped(m)), default)
        sub("nav_msgs.msg", "Path", "/plan", self._on_plan, default)
        # 試験の「盤へ」で選んだピン（th 51c7e5df の spec。PANEL_NAV の間だけ中身がある）
        sub("th_system_msgs.msg", "PanelArrival", "/onsite/panel_goal", self._on_panel_goal, latched)
        sub("fk_msgs.msg", "AutoState", "/fk/auto/state", lambda m: self._post(self.hub.update, "measure", conv_auto_state(m)), latched)
        sub("fk_msgs.msg", "Layout", "/fk/auto/layout", lambda m: self._post(self.hub.update, "layout", conv_layout(m)), latched)
        sub("fk_msgs.msg", "PanelResults", "/fk/auto/results", lambda m: self._post(self.hub.update, "results", conv_results(m)), latched)
        sub("ss_msgs.msg", "LocatorStatus", "/ss/locate/status", self._on_ss_status, latched)
        action = _load("ss_msgs.action", "LocatePanels")
        if action is not None:
            node.create_subscription(action.Impl.FeedbackMessage, "/ss/locate/panels/_action/feedback",
                                     self._on_ss_feedback, default)
        node.create_timer(self.map_min_interval_s, self._flush_map)
        self._setup_tf(node)
        try:
            rclpy.spin(node)
        finally:
            node.destroy_node()
            rclpy.shutdown()

    # --- コールバック（rclpy のスレッド） ---

    def _check_version(self, key: str, got: str) -> None:
        want = KNOWN_VERSIONS[key]
        if got and got != want and key not in self._warned:
            self._warned.add(key)
            log.warning("%s の版が %s（dg が知っているのは %s）。読める欄だけ読む", key, got, want)

    def _on_system_state(self, m) -> None:
        prev_mode = self._robot.get("mode")
        self._robot.update(conv_system_state(m))
        mode = self._robot["mode"]
        if mode != prev_mode and mode not in KEEP_ACROSS:
            # モードが替わったら前の経路・行き先を捨てる（古い行き先を新しく見せない。-real §2.1）
            if not (prev_mode == "PANEL_NAV" and mode == "AT_PANEL"):
                self._post(self.hub.update, "route", None)
            if mode != "AUTO_MEASURE":
                self._post(self.hub.update, "effect_goal", None)
            if mode != "SUMMON":
                self._post(self.hub.update, "summon_goal", None)
            if mode not in ("PANEL_NAV", "AT_PANEL"):
                self._post(self.hub.update, "panel_goal", None)
        self._post(self.hub.update, "robot", dict(self._robot))

    def _on_faults(self, m) -> None:
        self._robot["faults"] = conv_active_faults(m)
        self._post(self.hub.update, "robot", dict(self._robot))

    def _on_measure_status(self, m) -> None:
        self._check_version("th /measure/status", _g(m, "interface_version", ""))
        self._status_pose_at = time.monotonic()
        # pose_valid が false なら「位置は無い」として渡す（古い位置を出し続けない）
        self._post(self.hub.update, "pose", conv_measure_status(m))

    def _on_active_screen(self, m) -> None:
        cid, s = conv_active_screen(m, time.time())
        if not cid:
            return
        self._screens[cid] = s
        now = s["recv"]
        self._screens = {k: v for k, v in self._screens.items() if now - v["recv"] < 30.0}
        self._post(self.hub.update, "screens", {k: dict(v) for k, v in self._screens.items()})

    def _on_panel_goal(self, m) -> None:
        goal = conv_panel_goal(m)
        # 盤に着く（AT_PANEL）と th は「行き先なし」を出すが、th の中では選んだ行き先が残っている（th 2026-12-09）。
        # 着いた盤の名前を出し続けるため、AT_PANEL・ESTOP・CARRY の間の「行き先なし」は捨てる
        if goal is None and self._robot.get("mode") in ("AT_PANEL",) + KEEP_ACROSS:
            return
        self._post(self.hub.update, "panel_goal", goal)

    def _on_effect(self, m) -> None:
        goal = conv_measure_goal_effect(m)
        if goal is not None:
            self._post(self.hub.update, "effect_goal", goal)

    def _on_plan(self, m) -> None:
        pts = conv_path(m)
        self._route_version += 1
        self._post(self.hub.update, "route", {"version": self._route_version, "points": pts} if pts else None)

    # th の MeasureStatus はまだ th の型に無い（2026-12-02 時点で案）。無い・来ない間は TF から位置を取る
    # TF（/tf は 100 Hz 近く来る）を Python で受け続けると重い（R1 で dg が 1 コアの 2 割を使った）。
    # 位置は /measure/status から取れるので、TF は /measure/status が TF_FALLBACK_AFTER_S 来ない間だけ受ける
    def _setup_tf(self, node) -> None:
        try:
            import tf2_ros  # noqa: F401
        except ImportError:
            log.warning("tf2_ros が無いので TF から位置を取らない")
            return
        self._node = node
        self._tf_listener = None
        node.create_timer(1.0, self._tf_switch)
        node.create_timer(1.0 / TF_POSE_HZ, self._tf_pose)

    def _tf_switch(self) -> None:
        import tf2_ros

        gap = time.monotonic() - self._status_pose_at
        if gap >= TF_FALLBACK_AFTER_S and self._tf_listener is None:
            log.info("/measure/status が %.0f s 来ないので TF から位置を取る", gap)
            self._tf_buffer = tf2_ros.Buffer()
            self._tf_listener = tf2_ros.TransformListener(self._tf_buffer, self._node)
        elif gap < 1.0 and self._tf_listener is not None:
            log.info("/measure/status が戻ったので TF を止める")
            for name in ("tf_sub", "tf_static_sub"):
                sub = getattr(self._tf_listener, name, None)
                if sub is not None:
                    self._node.destroy_subscription(sub)
            self._tf_listener = None

    def _tf_pose(self) -> None:
        if self._tf_listener is None or time.monotonic() - self._status_pose_at < 1.0:
            return  # /measure/status が来ている間はそちらを使う
        try:
            from rclpy.time import Time
            t = self._tf_buffer.lookup_transform(MAP_FRAME, BASE_FRAME, Time())
        except Exception:  # 地図がまだ無い・TF が来ていない
            return
        self._post(self.hub.update, "pose", conv_transform(t))

    def _on_map(self, m) -> None:
        self._pending_map = m  # 最新だけ持ち、周期で画像にする（spec DG-P2）

    def _flush_map(self) -> None:
        m, self._pending_map = self._pending_map, None
        if m is not None:
            meta, png = conv_map(m)
            self._post(self.hub.update_map, meta, png)

    def _on_ss_status(self, m) -> None:
        self._check_version("ss /ss/locate/status", _g(m, "interface_version", ""))
        phase = _g(m, "phase", "IDLE")
        self._vision["phase"] = phase
        if phase != "RUNNING":
            self._vision["step"] = None
        self._post(self.hub.update, "vision", dict(self._vision))

    def _on_ss_feedback(self, m) -> None:
        self._vision["step"] = _g(_g(m, "feedback", None), "phase", None)
        self._post(self.hub.update, "vision", dict(self._vision))
