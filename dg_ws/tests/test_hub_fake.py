"""Hub と偽の情報源: 筋書きを時間を待たずに流し、場面と字幕の順を縛る。"""
import json

from dg.hub import Hub
from dg.sources.fake import FakeSource


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def play(rate_hz=10.0):
    clock = Clock()
    hub = Hub(stale_s=3.0, scene_settle_s=1.0, repeat_guard_s=10.0, history_size=500, clock=clock)
    fake = FakeSource(hub, speed=1.0, rate_hz=rate_hz)
    scenes, captions = [], []
    for wait, sections in fake.frames():
        for k, v in sections.items():
            hub.update(k, v)
        snap, events = hub.tick()
        if not scenes or scenes[-1] != snap["scene"]["key"]:
            scenes.append(snap["scene"]["key"])
        captions += [e["text"] for e in events]
        clock.t += wait
    return hub, scenes, captions


def test_fake_scenario_scene_order():
    _, scenes, _ = play()
    expected_in_order = ["idle", "survey", "raise", "scan", "estimate", "survey", "select", "lower", "goal",
                         "recheck", "measure", "lower", "goal", "paused", "goal", "recheck", "measure",
                         "lower", "goal", "finish"]
    assert scenes == expected_in_order


def test_fake_scenario_captions():
    _, _, captions = play()
    assert captions[0] == "待機中"
    for must in ["配電盤を探しています", "盤を 3 面見つけました", "1番の盤へ向かっています", "1番の盤の測定が終わりました",
                 "一時停止中", "2番の盤の測定が終わりました",
                 "3番の盤は今回は測れませんでした。盤の前に立てる場所がありませんでした。", "測定が終わりました"]:
        assert must in captions, must
    assert captions.index("1番の盤の測定が終わりました") < captions.index("2番の盤の測定が終わりました")


def test_finish_detail_counts():
    hub, _, _ = play()
    snap, _ = hub.tick()
    assert snap["scene"]["key"] == "finish"
    assert snap["scene"]["detail"] == "測った盤 2 面・測れなかった盤 1 面。"
    assert [r["label"] for r in snap["results"]] == ["1番の盤", "2番の盤", "3番の盤"]
    assert snap["results"][2]["reason_text"] == "盤の前に立てる場所がありませんでした。"


def test_staleness_turns_offline_and_narrates_link():
    clock = Clock()
    hub = Hub(stale_s=3.0, scene_settle_s=0.0, clock=clock)
    hub.update("robot", {"mode": "", "state": "", "estop": False, "faults": []})
    snap, _ = hub.tick()
    assert snap["sources"]["th"]["ok"] and snap["scene"]["key"] == "idle"
    clock.t += 3.5
    snap, events = hub.tick()
    assert not snap["sources"]["th"]["ok"]
    assert snap["scene"]["key"] == "offline"
    assert "ロボットとの接続が切れました" in [e["text"] for e in events]
    assert snap["robot"] is not None  # 古い値は消さない


def test_pump_sends_snapshot_on_change_and_keepalive():
    clock = Clock()
    hub = Hub(clock=clock)
    q = hub.subscribe()
    hub.update("robot", {"mode": "", "state": "", "estop": False, "faults": []})
    first = hub.pump(keepalive_s=1.0)
    assert any(json.loads(m)["t"] == "snapshot" for m in first)
    clock.t += 0.2
    assert not any(json.loads(m)["t"] == "snapshot" for m in hub.pump(keepalive_s=1.0))  # 変わらない
    clock.t += 1.0
    assert any(json.loads(m)["t"] == "snapshot" for m in hub.pump(keepalive_s=1.0))  # 生存の知らせ
    assert q.qsize() >= 2


def test_map_version_increments():
    hub = Hub()
    hub.update_map({"width": 1, "height": 1, "resolution": 0.05, "origin_x": 0, "origin_y": 0}, b"png1")
    hub.update_map({"width": 1, "height": 1, "resolution": 0.05, "origin_x": 0, "origin_y": 0}, b"png2")
    snap, _ = hub.tick()
    assert snap["map"]["version"] == 2 and hub.map_png == b"png2"


def test_snapshot_has_goal_and_screen_but_hides_raw_inputs():
    hub, _, _ = play()
    snap, _ = hub.tick()
    assert "screen" in snap and "goal" in snap
    for raw in ("screens", "effect_goal", "summon_goal"):
        assert raw not in snap


def test_fake_autonomous_run_shows_fk_face_and_goal():
    clock = Clock()
    hub = Hub(stale_s=3.0, history_size=500, clock=clock, screen_settle_s=2.0)
    fake = FakeSource(hub, speed=1.0, rate_hz=10.0)
    faces, goals = set(), []
    for wait, sections in fake.frames():
        for k, v in sections.items():
            hub.update(k, v)
        snap, _ = hub.tick()
        faces.add(snap["screen"]["face"])
        if snap["measure"]["phase"] == "GOAL" and snap["goal"]:
            goals.append(snap["goal"])
        clock.t += wait
    assert faces == {"th", "fk"}
    assert goals and all(g["basis"] == "effect" for g in goals)
    assert any(g["remaining_basis"] == "path" for g in goals)
    assert goals[-1]["remaining_m"] < goals[0]["remaining_m"] or len({g["name"] for g in goals}) > 1


def test_fake_witness_scenario():
    from dg.sources.fake import FakeWitnessSource
    clock = Clock()
    hub = Hub(stale_s=3.0, history_size=500, clock=clock, screen_settle_s=2.0)
    fake = FakeWitnessSource(hub, speed=1.0, rate_hz=10.0)
    scenes, titles, faces, cuts = [], set(), [], []
    for wait, sections in fake.frames():
        for k, v in sections.items():
            hub.update(k, v)
        snap, _ = hub.tick()
        if not scenes or scenes[-1] != snap["scene"]["key"]:
            scenes.append(snap["scene"]["key"])
        titles.add(snap["scene"]["title"])
        if not faces or faces[-1] != snap["screen"]["face"]:
            faces.append(snap["screen"]["face"])
        if not cuts or cuts[-1] != snap["stage"]["section"]:
            cuts.append(snap["stage"]["section"])
        clock.t += wait
    # 実演の流れ（spec §1.1）: 盤へ → 盤の前 → 人が hve で昇降機・カメラ・昇降機 → th → 測定 → th → 待機場所へ
    assert scenes == ["idle", "panel_nav", "at_panel", "lift", "camera_view", "lift", "at_panel",
                      "witness_prep", "witness_deploy", "witness_measure", "witness_stow",
                      "at_panel", "home", "idle"]
    assert {"2番の盤へ向かっています", "2番の盤を測る準備をしています", "測定のアームを起こしています", "2番の盤を測定しています",
            "測定のアームをしまっています", "昇降機を上げています"} <= titles
    assert faces == ["th", "hve", "th", "fk", "th"]
    # 区切り（デザイン §3.8）: 走行 → カメラ（人が昇降機・カメラ）→ 走行（盤の前）→ 測定 → 走行
    assert cuts == ["drive", "camera", "drive", "measure", "drive"]
    # 測定の工程のカード（お立会の 5 段）: 最後は全部済み、2番の盤を 1 面測った
    proc = snap["proc"]
    assert proc["flow"] == "witness" and proc["done"] == [0, 1, 2, 3, 4] and proc["count"] == 1
    assert [p["label"] for p in snap["pins"] if p["kind"] == "PANEL"] == ["1番の盤", "2番の盤", "3番の盤"]


def test_quiet_scene_waits_after_human_operation_but_not_estop():
    clock = Clock()
    hub = Hub(stale_s=3.0, clock=clock, quiet_settle_s=3.0)
    hub.update("robot", {"mode": "AT_PANEL", "state": "NONE"})
    hub.update("lift", {"dir": "up", "operator": "human"})
    assert hub.tick()[0]["scene"]["key"] == "lift"
    hub.update("lift", {"dir": None})
    clock.t += 1.0
    assert hub.tick()[0]["scene"]["key"] == "lift"        # 合間はまだ前の題
    hub.update("camera_pose", {"operator": "human"})
    clock.t += 1.0
    assert hub.tick()[0]["scene"]["key"] == "camera_view"
    hub.update("camera_pose", {"operator": None})
    clock.t += 1.0
    assert hub.tick()[0]["scene"]["key"] == "camera_view"  # 合間（静かになってから 0 s）
    clock.t += 3.0
    hub.update("robot", {"mode": "AT_PANEL", "state": "NONE"})
    hub.update("lift", {"dir": None})
    hub.update("camera_pose", {"operator": None})
    assert hub.tick()[0]["scene"]["key"] == "at_panel"     # 3 s 続いたので移る
    hub.update("lift", {"dir": "down", "operator": "human"})
    hub.tick()
    hub.update("robot", {"mode": "ESTOP", "prev_mode": "AT_PANEL", "estop": True})
    assert hub.tick()[0]["scene"]["key"] == "estop"        # 非常停止はすぐ


def test_values_from_before_outage_wait_for_new_ones():
    """th を起こし直した直後、前のモード（盤へ向かっている）を新しく見せない（spec DG-P3。2026-12-10 th の sim で見た）。"""
    clock = Clock()
    hub = Hub(stale_s=3.0, scene_settle_s=0.0, clock=clock)
    hub.update("robot", {"mode": "PANEL_NAV", "state": "BLOCKED"})
    assert hub.tick()[0]["scene"]["key"] == "panel_nav"
    clock.t += 5.0
    assert hub.tick()[0]["scene"]["key"] == "offline"
    hub.update("pose", {"x": 0.0, "y": 0.0, "yaw": 0.0})  # 起こし直した th から位置だけ先に届く
    snap, _ = hub.tick()
    assert snap["sources"]["th"]["ok"] and snap["scene"]["key"] == "offline"
    assert snap["robot"]["mode"] == "PANEL_NAV"  # 古い値は消さない（表示が「古い」と出せるように）
    hub.update("robot", {"mode": "IDLE", "state": "NONE"})
    clock.t += 0.1
    assert hub.tick()[0]["scene"]["key"] == "idle"
