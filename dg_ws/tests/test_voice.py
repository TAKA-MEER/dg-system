"""読み上げ（2026-12-12 ユーザー決定。/stage で鳴らす。声は VOICEVOX Nemo）。"""

from dg import server
from dg.hub import Hub
from dg.narrator import Narrator
from dg.scene import SCENES, VOICES, decide, voice_clips, voice_id
from dg.server import make_app

ALL = {"th": True, "fk": True, "ss": True, "lift": True}
ROBOT = {"mode": "", "state": "", "estop": False, "faults": []}


def test_every_scene_but_offline_has_a_voice():
    keys = set(SCENES) - {"offline", "lift"}
    assert keys <= set(VOICES)
    assert {"lift_up", "lift_down"} <= set(VOICES)


def test_panel_voice_is_numbered_up_to_ten():
    clips = voice_clips()
    assert clips["goal_2"] == "地図を作りながら、2番の盤へ向かいます"
    assert clips["panel_nav_10"] == "10番の盤へ向かいます"
    assert "panel_nav_11" not in clips and clips["panel_nav_x"] == "盤へ向かいます"
    assert voice_id("panel_nav", 11) == "panel_nav_x" and voice_id("panel_nav", None) == "panel_nav_x"
    assert all("腕" not in t for t in clips.values())  # 「腕」は「アーム」（2026-12-12 ユーザー決定）


def test_decide_names_the_voice():
    sc = decide({"robot": ROBOT, "measure": {"phase": "GOAL", "panel_id": "P003"}}, ALL)
    assert sc["title"] == "3番の盤へ向かっています" and sc["voice"] == "goal_3"
    sc = decide({"robot": dict(ROBOT, estop=True)}, ALL)
    assert sc["voice"] == "estop"
    sc = decide({"robot": ROBOT, "lift": {"dir": "up"}}, ALL)
    assert sc["voice"] == "lift_up"
    assert decide({}, {})["voice"] is None  # 準備中は言わない


def test_narrator_events_carry_voice():
    n = Narrator(scene_settle_s=0.0)
    sc = {"key": "scan", "title": "配電盤を探しています", "detail": "", "panel": None, "voice": "scan"}
    n.step(0.0, sc, {}, {"th": True})
    evs = n.step(0.1, sc, {"layout": {"panels": [{}, {}]},
                           "results": [{"panel_id": "P001", "result": "DONE"},
                                       {"panel_id": "P002", "result": "SKIPPED", "reason": "no_path"}]}, {"th": True})
    assert {e["kind"]: e["voice"] for e in evs} == {"scene": "scan", "found": "found_2", "done": "done_1",
                                                     "skipped": "skipped_2"}


async def test_manifest_lists_only_made_clips(aiohttp_client, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "VOICE_DIR", tmp_path)
    (tmp_path / "estop.mp3").write_bytes(b"ID3")
    client = await aiohttp_client(make_app(Hub()))
    m = await (await client.get("/voice/manifest.json")).json()
    assert m["clips"] == {"estop": "非常停止ボタンで止めました"} and "estop" in m["urgent"]
    assert (await client.get("/voice/estop.mp3")).status == 200
    assert (await client.get("/voice/goal_1.mp3")).status == 404     # 表にあるが作っていない
    assert (await client.get("/voice/secret.mp3")).status == 404     # 表に無い
