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
    for must in ["配電盤を探しています", "盤を 3 面見つけました", "盤 1 へ向かっています", "盤 1 の測定が終わりました",
                 "一時停止中", "盤 2 の測定が終わりました",
                 "盤 3 は今回は測れませんでした。盤の前に立てる場所がありませんでした。", "測定が終わりました"]:
        assert must in captions, must
    assert captions.index("盤 1 の測定が終わりました") < captions.index("盤 2 の測定が終わりました")


def test_finish_detail_counts():
    hub, _, _ = play()
    snap, _ = hub.tick()
    assert snap["scene"]["key"] == "finish"
    assert snap["scene"]["detail"] == "測った盤 2 面・測れなかった盤 1 面。"
    assert [r["label"] for r in snap["results"]] == ["盤 1", "盤 2", "盤 3"]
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
    scenes, titles, faces = [], set(), []
    for wait, sections in fake.frames():
        for k, v in sections.items():
            hub.update(k, v)
        snap, _ = hub.tick()
        if not scenes or scenes[-1] != snap["scene"]["key"]:
            scenes.append(snap["scene"]["key"])
        titles.add(snap["scene"]["title"])
        if not faces or faces[-1] != snap["screen"]["face"]:
            faces.append(snap["screen"]["face"])
        clock.t += wait
    assert scenes == ["idle", "panel_nav", "at_panel", "measure", "at_panel", "camera_view", "at_panel", "home", "idle"]
    assert "盤 2 へ向かっています" in titles and "盤 2 を測定しています" in titles
    assert faces == ["th", "fk", "hve", "th"]   # 測定の直後に人がカメラを動かすので、th を挟まない（落ち着くまで移さない）
