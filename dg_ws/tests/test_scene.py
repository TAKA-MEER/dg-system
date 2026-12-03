from dg.scene import decide, panel_label, skip_reason_text

ALL = {"th": True, "fk": True, "ss": True, "lift": True}
ROBOT = {"mode": "AUTO_MEASURE", "state": "RUNNING", "estop": False, "faults": []}


def st(**kw):
    base = {"robot": ROBOT, "measure": None, "vision": None, "lift": None, "results": None}
    base.update(kw)
    return base


def test_panel_label():
    assert panel_label("P002") == "盤 2"
    assert panel_label("P010") == "盤 10"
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
    assert sc["title"] == "盤 3 へ向かっています"
    assert sc["panel"] == "P003"
    assert decide(st(measure={"phase": "AT_PANEL", "panel_id": "P001"}), ALL)["title"] == "盤 1 を測定しています"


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
