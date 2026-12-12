"""行き先・残りの距離・いま開いている操作画面（詳細設計 -real §3・§4）。"""
import math

from dg.derive import Settle, decide_face, remaining_along, resolve_goal, thin_path

PINS = [
    {"id": "h", "name": "待機", "kind": "HOME", "x": 0.0, "y": 0.0, "yaw": 0.0},
    {"id": "a", "name": "盤 A", "kind": "PANEL", "x": 4.0, "y": 0.0, "yaw": 0.0},
    {"id": "b", "name": "盤 B", "kind": "PANEL", "x": 4.0, "y": 3.0, "yaw": 0.0},
]
ROUTE_A = {"version": 1, "points": [[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [4.0, 0.1]]}
POSE0 = {"x": 0.0, "y": 0.0, "yaw": 0.0}


# --- 経路 ---

def test_thin_path_keeps_ends_and_spacing():
    pts = [(i * 0.01, 0.0) for i in range(101)]  # 1 m を 1 cm 刻み
    out = thin_path(pts, step_m=0.1)
    assert out[0] == [0.0, 0.0] and out[-1] == [1.0, 0.0]
    assert 10 <= len(out) <= 12


def test_thin_path_caps_count():
    assert len(thin_path([(i, 0) for i in range(1000)], step_m=0.1, max_n=300)) == 300


def test_remaining_along_from_nearest_point():
    pts = [[0, 0], [2, 0], [2, 2]]
    assert math.isclose(remaining_along(pts, 2.0, 0.0), 2.0)
    assert math.isclose(remaining_along(pts, 0.0, 0.0), 4.0)


# --- 行き先 ---

def test_auto_measure_uses_effect_goal_and_panel_name():
    g = resolve_goal({"mode": "AUTO_MEASURE"}, {"panel_id": "P002"}, PINS, {"x": 4.0, "y": 0.1, "yaw": 1.0},
                     None, ROUTE_A, POSE0)
    assert g["name"] == "2番の盤" and g["basis"] == "effect" and g["kind"] == "panel"
    assert g["remaining_basis"] == "path" and math.isclose(g["remaining_m"], 2 + 2 + math.hypot(2, 1.9), abs_tol=0.01)


def test_fk_goal_wins_when_fk_adds_it():
    g = resolve_goal({"mode": "AUTO_MEASURE"}, {"panel_id": "P001", "goal": {"x": 1, "y": 1, "yaw": 0}},
                     PINS, {"x": 4.0, "y": 0.1, "yaw": 1.0}, None, None, POSE0)
    assert g["basis"] == "fk" and (g["x"], g["y"]) == (1.0, 1.0)


def test_auto_measure_falls_back_to_plan_end_when_effect_missed():
    g = resolve_goal({"mode": "AUTO_MEASURE"}, {"panel_id": "P001"}, PINS, None, None, ROUTE_A, POSE0)
    assert g["basis"] == "plan" and (g["x"], g["y"]) == (4.0, 0.1)


def test_panel_nav_guesses_pin_from_plan_end():
    g = resolve_goal({"mode": "PANEL_NAV"}, None, PINS, None, None, ROUTE_A, POSE0)
    assert g["name"] == "1番の盤" and g["basis"] == "plan_pin" and g["panel_id"] == "a"


def test_panel_nav_without_matching_pin_gives_nothing():
    far = {"version": 1, "points": [[0, 0], [9, 9]]}
    assert resolve_goal({"mode": "PANEL_NAV"}, None, PINS, None, None, far, POSE0) is None
    assert resolve_goal({"mode": "PANEL_NAV"}, None, PINS, None, None, None, POSE0) is None


def test_home_nav_and_prep_return_use_home_pin():
    for robot in ({"mode": "HOME_NAV"}, {"mode": "PREP", "state": "RETURN"}):
        g = resolve_goal(robot, None, PINS, None, None, None, {"x": 3.0, "y": 4.0, "yaw": 0})
        assert g["kind"] == "home" and g["remaining_basis"] == "line" and g["remaining_m"] == 5.0
    assert resolve_goal({"mode": "PREP", "state": "MAPPING"}, None, PINS, None, None, None, POSE0) is None


def test_summon_uses_summon_goal():
    g = resolve_goal({"mode": "SUMMON"}, None, PINS, None, {"x": 1.0, "y": 0.0, "yaw": 0.0}, None, POSE0)
    assert g["kind"] == "summon" and g["remaining_m"] == 1.0


def test_estop_keeps_previous_mode_goal():
    g = resolve_goal({"mode": "ESTOP", "prev_mode": "HOME_NAV"}, None, PINS, None, None, None, POSE0)
    assert g["kind"] == "home"


def test_no_goal_for_manual_or_missing_robot():
    assert resolve_goal({"mode": "MANUAL"}, None, PINS, None, None, ROUTE_A, POSE0) is None
    assert resolve_goal(None, None, PINS, None, None, ROUTE_A, POSE0) is None


def test_no_pose_means_no_remaining():
    g = resolve_goal({"mode": "HOME_NAV"}, None, PINS, None, None, None, None)
    assert g["remaining_m"] is None


# --- 面 ---

def _scr(sid, last, recv):
    return {"screen_id": sid, "interacting": True, "last_input": last, "recv": recv}


def test_face_human_on_hve_wins():
    assert decide_face(100, {"fk-1": _scr("S-60", 99, 99)}, {"operator": "human"}, None, None) == ("hve", "owner")
    assert decide_face(100, None, None, {"operator": "human"}, None) == ("hve", "owner")


def test_face_from_latest_active_screen():
    screens = {"fk-1": _scr("S-60", 95, 99.5), "th-a": _scr("S-21", 98, 99.5)}
    assert decide_face(100, screens, None, None, None) == ("th", "active_screen")
    screens["fk-1"]["last_input"] = 99
    assert decide_face(100, screens, None, None, None) == ("fk", "active_screen")


def test_face_ignores_idle_and_silent_screens():
    screens = {"fk-1": _scr("S-60", 80, 99.5),                      # 操作が古い
               "th-a": dict(_scr("S-11", 99, 99.5), interacting=False),
               "th-b": _scr("S-11", 99, 90)}                         # 申告が途絶えた
    assert decide_face(100, screens, None, None, {"phase": "GOAL"}) == ("fk", "state")
    assert decide_face(100, screens, None, None, {"phase": "IDLE"}) == ("th", "default")


def test_settle_holds_until_stable():
    s = Settle(2.0, "th")
    assert s.step(0, "fk") == "th"
    assert s.step(1, "th") == "th"   # 戻った
    assert s.step(1.5, "fk") == "th"
    assert s.step(3.0, "fk") == "th"
    assert s.step(3.5, "fk") == "fk"


def test_panel_nav_uses_th_panel_goal_first():
    pg = {"panel_id": "b", "x": 4.0, "y": 3.0, "yaw": 0.0}
    g = resolve_goal({"mode": "PANEL_NAV"}, None, PINS, None, None, ROUTE_A, POSE0, panel_goal=pg)
    assert g["name"] == "2番の盤" and g["basis"] == "th" and g["remaining_basis"] == "line"
    g = resolve_goal({"mode": "PANEL_NAV"}, None, [], None, None, None, POSE0, panel_goal=pg)
    assert g["name"] is None and g["panel_id"] == "b"   # ピンの一覧が無ければ番号は分からない
    # th が「行き先なし」（None）なら推し量りに戻る
    assert resolve_goal({"mode": "PANEL_NAV"}, None, PINS, None, None, ROUTE_A, POSE0)["basis"] == "plan_pin"


def test_at_panel_keeps_th_panel_goal():
    pg = {"panel_id": "a", "x": 4.0, "y": 0.0, "yaw": 0.0}
    g = resolve_goal({"mode": "AT_PANEL"}, None, PINS, None, None, None, {"x": 4.0, "y": 0.0, "yaw": 0}, panel_goal=pg)
    assert g["name"] == "1番の盤" and g["basis"] == "th" and g["remaining_m"] == 0.0


def test_stage_view_sections():
    from dg.derive import stage_view
    assert stage_view("panel_nav", "th", {"mode": "PANEL_NAV"}, None, None) == \
        {"section": "drive", "focus": "cart", "manual": False}
    assert stage_view("lift", "hve", {"mode": "AT_PANEL"}, {"operator": "human"}, None) == \
        {"section": "camera", "focus": "lift", "manual": True}
    assert stage_view("camera_view", "hve", None, None, {"operator": "human"})["focus"] == "head"
    assert stage_view("measure", "fk", None, None, None) == {"section": "measure", "focus": "arm", "manual": False}
    # 盤の前・待機中は走行（§3.8 区切りの決め方）
    assert stage_view("at_panel", "fk", None, None, None)["section"] == "drive"
    assert stage_view("idle", "th", {"mode": "MANUAL"}, None, None) == {"section": "drive", "focus": "cart", "manual": True}
    assert stage_view("remap", "th", {"mode": "PREP"}, None, None)["section"] == "drive"
    for key in ("witness_prep", "witness_deploy", "witness_measure", "witness_stow"):
        assert stage_view(key, "th", None, None, None)["section"] == "measure"
    assert stage_view("arm_manual", "hve", None, None, None) == {"section": "measure", "focus": "arm", "manual": True}


def test_stage_view_keeps_section_while_stopped():
    from dg.derive import stage_view
    prev = stage_view("lift", "hve", None, {"operator": "human"}, None)
    assert stage_view("estop", "th", {"mode": "ESTOP"}, None, None, prev) == \
        {"section": "camera", "focus": "lift", "manual": False}
    assert stage_view("halted", "fk", None, None, None, {"section": "measure", "focus": "arm"})["section"] == "measure"
    # 表に無い場面（自律測定の周りを調べる・選ぶ）は前の区切りのまま
    assert stage_view("survey", "fk", None, None, None, prev)["section"] == "camera"
    assert stage_view("estop", "th", None, None, None, None)["section"] == "drive"


# --- 測定の工程のカード ---

def _run(keys, lift=None, goal=None):
    from dg.derive import ProcTracker
    t = ProcTracker()
    seen = []
    for k in keys:
        t.step(k, "witness", lift, goal)
        v = t.view("witness", None)
        seen.append((v["on"], tuple(v["done"]), v["sub_on"]))
    return t, seen


def test_proc_witness_in_order():
    g = {"kind": "panel", "panel_id": "b"}
    t, seen = _run(["idle", "panel_nav", "at_panel", "camera_view", "at_panel", "witness_prep", "witness_deploy",
                    "witness_measure", "witness_stow", "at_panel", "home", "idle"], goal=g)
    assert seen[1] == (0, (), -1)
    assert seen[2] == (-1, (0, 1), -1)            # 着いて止まったら済み
    assert seen[3] == (2, (0, 1), -1)
    assert seen[6] == (3, (0, 1, 2), 0) and seen[7][2] == 1 and seen[8][2] == 2
    assert seen[-2] == (4, (0, 1, 2, 3), -1) and seen[-1] == (-1, (0, 1, 2, 3, 4), -1)
    assert t.measured == ["b"] and t.view("witness", None)["count"] == 1


def test_proc_witness_measure_before_camera_and_estop_keeps():
    t, seen = _run(["panel_nav", "at_panel", "witness_deploy", "estop", "witness_stow", "at_panel", "lift", "at_panel"],
                   lift={"operator": "human"})
    assert seen[3] == seen[2]                      # 非常停止の間は替えない
    assert seen[5] == (-1, (0, 1, 3), -1)          # 測定が先に済む
    assert seen[6][0] == 2 and seen[7] == (-1, (0, 1, 2, 3), -1)


def test_proc_resets_on_new_trip_and_hides_now_while_driving_by_hand():
    t, seen = _run(["panel_nav", "at_panel", "home", "idle", "manual", "panel_nav"])
    assert seen[4][0] == -1
    assert seen[5] == (0, (), -1)


def test_proc_auto_is_linear():
    from dg.derive import ProcTracker
    t = ProcTracker()
    t.step("scan", "auto", None, None)
    v = t.view("auto", [{"result": "DONE"}, {"result": "SKIPPED"}])
    assert v["on"] == 3 and v["done"] == [0, 1, 2] and v["count"] == 1 and len(v["steps"]) == 7
    t.step("finish", "auto", None, None)
    assert t.view("auto", None)["done"] == list(range(7)) and t.view("auto", None)["on"] == -1
