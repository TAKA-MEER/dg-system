from dg.scene import decide, panel_label, skip_reason_text

ALL = {"th": True, "fk": True, "ss": True, "lift": True}
ROBOT = {"mode": "AUTO_MEASURE", "state": "RUNNING", "estop": False, "faults": []}


def st(**kw):
    base = {"robot": ROBOT, "measure": None, "vision": None, "lift": None, "results": None}
    base.update(kw)
    return base


def test_panel_label():
    assert panel_label("P002") == "2番の盤"
    assert panel_label("P010") == "10番の盤"
    assert panel_label("abc") == "abc"
    assert panel_label("") == "盤"


def test_offline_when_th_missing_or_stale():
    assert decide(st(robot=None), ALL)["key"] == "offline"
    assert decide(st(), dict(ALL, th=False))["key"] == "offline"


def test_estop_beats_everything():
    s = st(robot=dict(ROBOT, estop=True), measure={"phase": "AT_PANEL", "panel_id": "P001"})
    assert decide(s, ALL)["key"] == "estop"


def test_critical_fault_halts_but_recoverable_does_not():
    crit = st(robot=dict(ROBOT, faults=[{"type": "X", "severity": "CRITICAL"}]), measure={"phase": "GOAL", "panel_id": "P001"})
    rec = st(robot=dict(ROBOT, faults=[{"type": "X", "severity": "RECOVERABLE"}]), measure={"phase": "GOAL", "panel_id": "P001"})
    assert decide(crit, ALL)["key"] == "halted"
    assert decide(rec, ALL)["key"] == "goal"


def test_vision_steps_during_survey():
    for step, key in (("RAISING", "raise"), ("SCANNING", "scan"), ("ESTIMATING", "estimate")):
        s = st(measure={"phase": "SURVEY"}, vision={"phase": "RUNNING", "step": step})
        assert decide(s, ALL)["key"] == key
    s = st(measure={"phase": "SURVEY"}, vision={"phase": "CLEANING", "step": None})
    assert decide(s, ALL)["key"] == "survey"


def test_vision_alone_without_fk():
    """fk が無くても ss が動いていれば探している場面になる（DG-P3）。"""
    s = st(vision={"phase": "RUNNING", "step": "SCANNING"})
    assert decide(s, dict(ALL, fk=False))["key"] == "scan"


def test_stale_vision_is_ignored():
    s = st(measure={"phase": "SURVEY"}, vision={"phase": "RUNNING", "step": "SCANNING"})
    assert decide(s, dict(ALL, ss=False))["key"] == "survey"


def test_panel_named_in_title():
    sc = decide(st(measure={"phase": "GOAL", "panel_id": "P003"}), ALL)
    assert sc["title"] == "3番の盤へ向かっています"
    assert sc["panel"] == "P003"
    assert decide(st(measure={"phase": "AT_PANEL", "panel_id": "P001"}), ALL)["title"] == "1番の盤を測定しています"


def test_recheck_wins_over_vision_step():
    s = st(measure={"phase": "RECHECK", "panel_id": "P001"}, vision={"phase": "RUNNING", "step": "SCANNING"})
    assert decide(s, ALL)["key"] == "recheck"


def test_finish_counts():
    res = [{"panel_id": "P001", "result": "DONE"}, {"panel_id": "P002", "result": "SKIPPED"},
           {"panel_id": "P003", "result": "DONE"}]
    sc = decide(st(measure={"phase": "FINISH"}, results=res), ALL)
    assert sc["detail"] == "測った盤 2 面・測れなかった盤 1 面。"


def test_lift_moving_without_fk():
    sc = decide(st(lift={"dir": "up", "busy_label": None}), dict(ALL, fk=False))
    assert sc["key"] == "lift" and sc["title"] == "昇降機を上げています"


def test_idle():
    assert decide(st(measure={"phase": "IDLE"}), ALL)["key"] == "idle"


def test_skip_reason_text():
    assert skip_reason_text("no_path") == "通れる道が見つかりませんでした。"
    assert skip_reason_text("something_new") == "条件がそろいませんでした。"


# --- お立会試験を模した実演の流れ（デザイン §2.1 の後半。DG-D16） ---

LIVE = {"th": True, "fk": True, "ss": True, "lift": True, "cam_state": True, "witness": True}
GOAL1 = {"kind": "panel", "name": "1番の盤", "panel_id": "pin-1"}


def test_th_test_modes():
    for mode, key in (("PANEL_NAV", "panel_nav"), ("HOME_NAV", "home"), ("SUMMON", "summon"),
                      ("MANUAL", "manual"), ("FOLLOW", "follow"), ("REPLAY", "replay")):
        sc = decide({"robot": {"mode": mode, "state": "NAV"}}, LIVE, GOAL1)
        assert sc["key"] == key, mode
    sc = decide({"robot": {"mode": "PANEL_NAV", "state": "NAV"}}, LIVE, GOAL1)
    assert sc["title"] == "1番の盤へ向かっています" and sc["panel"] == "pin-1"
    sc = decide({"robot": {"mode": "AT_PANEL", "state": "NONE"}}, LIVE, GOAL1)
    assert sc["title"] == "1番の盤の前に着きました"


def test_unknown_panel_name_has_no_gap():
    sc = decide({"robot": {"mode": "PANEL_NAV", "state": "NAV"}}, LIVE, None)
    assert sc["title"] == "盤へ向かっています"


def test_witness_flow_is_measure_and_halt_is_halted():
    st = {"robot": {"mode": "AT_PANEL", "state": "WORKING"}, "witness": {"phase": "LIFT_UP"}}
    sc = decide(st, LIVE, GOAL1)
    assert sc["key"] == "witness_deploy" and sc["title"] == "測定のアームを起こしています" and sc["panel"] is None
    for ph, key, title in (("CLEAR_SIDE", "witness_prep", "1番の盤を測る準備をしています"),
                           ("MEASURE", "witness_measure", "1番の盤を測定しています"),
                           ("STOW_CONFIRM", "witness_stow", "測定のアームをしまっています"),
                           ("SOMETHING_NEW", "witness_measure", "1番の盤を測定しています")):
        st["witness"] = {"phase": ph}
        sc = decide(st, LIVE, GOAL1)
        assert (sc["key"], sc["title"]) == (key, title)
    assert "近づけます" in sc["detail"] and "押し当て" not in sc["detail"]
    st["witness"] = {"phase": "HALT"}
    assert decide(st, LIVE, GOAL1)["key"] == "halted"
    st["witness"] = {"phase": "DONE"}
    assert decide(st, LIVE, GOAL1)["key"] == "at_panel"
    # お立会の流れの情報が古いなら無いものとして扱う
    st["witness"] = {"phase": "MEASURE"}
    assert decide(st, dict(LIVE, witness=False), GOAL1)["key"] == "at_panel"


def test_human_camera_at_panel():
    st = {"robot": {"mode": "AT_PANEL", "state": "NONE"}, "camera_pose": {"operator": "human"}}
    assert decide(st, LIVE, GOAL1)["key"] == "camera_view"
    st["robot"]["mode"] = "PANEL_NAV"   # 走っている間は走行の場面
    assert decide(st, LIVE, GOAL1)["key"] == "panel_nav"


def test_th_pause_and_estop_keep_mode():
    st = {"robot": {"mode": "PANEL_NAV", "state": "PAUSE", "pause_reason": "jog"}}
    assert decide(st, LIVE, GOAL1)["key"] == "paused"
    st["robot"]["pause_reason"] = "fault"
    assert decide(st, LIVE, GOAL1)["key"] == "halted"
    assert decide({"robot": {"mode": "ESTOP", "prev_mode": "PANEL_NAV", "estop": True}}, LIVE, GOAL1)["key"] == "estop"


def test_th_estop_mode_is_never_shown_as_moving():
    """2026-12-10 実機: mode ESTOP・ボタンの印が両方 false で「人が操作して走らせています」と出ていた。"""
    st = {"robot": {"mode": "ESTOP", "prev_mode": "MANUAL", "state": "NONE", "estop": False}}
    assert decide(st, LIVE, GOAL1)["key"] == "halted"
    st["robot"]["estop_from_ui"] = True   # UI のボタンで止めて、ボタンは離したがまだ戻していない
    assert decide(st, LIVE, GOAL1)["key"] == "estop"


def test_arm_out_outside_witness_is_human_measuring():
    st = {"robot": {"mode": "AT_PANEL", "state": "NONE"}, "lift": {"arm_out": True, "operator": "human"}}
    assert decide(st, LIVE, GOAL1)["title"] == "人が操作して測定しています"
    st["witness"] = {"phase": "IDLE", "show_stow_confirm": True}   # 格納位置で人の確かめ待ち（fk W-4）は出ていない
    assert decide(st, LIVE, GOAL1)["key"] == "at_panel"
    st["witness"] = {"phase": "DEPLOY"}   # 測定機能が動かしているならそちら
    assert decide(st, LIVE, GOAL1)["key"] == "witness_deploy"


def test_prep_is_remap_except_return():
    assert decide({"robot": {"mode": "PREP", "state": "MAPPING"}}, LIVE)["title"] == "会場の地図を作り直しています"
    assert decide({"robot": {"mode": "PREP", "state": "RETURN"}}, LIVE)["key"] == "home"
