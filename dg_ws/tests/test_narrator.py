from dg.narrator import Narrator

FRESH = {"th": True}


def scene(key, title):
    return {"key": key, "title": title, "detail": "", "panel": None}


def texts(evs):
    return [e["text"] for e in evs]


def test_scene_waits_until_settled():
    n = Narrator(scene_settle_s=1.0, repeat_guard_s=10.0)
    assert n.step(0.0, scene("scan", "配電盤を探しています"), {}, FRESH) == []
    assert n.step(0.5, scene("scan", "配電盤を探しています"), {}, FRESH) == []
    assert texts(n.step(1.0, scene("scan", "配電盤を探しています"), {}, FRESH)) == ["配電盤を探しています"]
    assert n.step(2.0, scene("scan", "配電盤を探しています"), {}, FRESH) == []  # 1 度だけ


def test_flapping_scene_is_not_narrated():
    n = Narrator(scene_settle_s=1.0)
    t = 0.0
    for i in range(10):
        key = ("a", "A") if i % 2 else ("b", "B")
        assert n.step(t, scene(*key), {}, FRESH) == []
        t += 0.4


def test_repeat_guard():
    n = Narrator(scene_settle_s=0.0, repeat_guard_s=10.0)
    n.step(0, scene("a", "A"), {}, FRESH)
    assert texts(n.step(0.1, scene("a", "A"), {}, FRESH)) == ["A"]
    n.step(1, scene("b", "B"), {}, FRESH)
    assert texts(n.step(1.1, scene("b", "B"), {}, FRESH)) == ["B"]
    n.step(2, scene("a", "A"), {}, FRESH)
    assert n.step(2.1, scene("a", "A"), {}, FRESH) == []  # 10 s 以内に同じ文
    n.step(20, scene("b", "B"), {}, FRESH)
    n.step(20.1, scene("b", "B"), {}, FRESH)
    n.step(21, scene("a", "A"), {}, FRESH)
    assert texts(n.step(21.1, scene("a", "A"), {}, FRESH)) == ["A"]


def test_found_done_skipped():
    n = Narrator(scene_settle_s=100)
    s = {"layout": {"panels": [{"id": "P001"}, {"id": "P002"}]}, "results": []}
    assert texts(n.step(0, scene("x", "X"), s, FRESH)) == ["盤を 2 面見つけました"]
    assert n.step(1, scene("x", "X"), s, FRESH) == []
    s["results"] = [{"panel_id": "P001", "result": "DONE", "side": "front"}]
    assert texts(n.step(2, scene("x", "X"), s, FRESH)) == ["1番の盤の測定が終わりました"]
    s["results"].append({"panel_id": "P002", "result": "SKIPPED", "reason": "no_path", "side": "front"})
    assert texts(n.step(3, scene("x", "X"), s, FRESH)) == ["2番の盤は今回は測れませんでした。通れる道が見つかりませんでした。"]
    assert n.step(4, scene("x", "X"), s, FRESH) == []


def test_link_lost_and_back():
    n = Narrator(scene_settle_s=100)
    assert n.step(0, scene("x", "X"), {}, {"th": True}) == []  # 最初の状態は言わない
    assert texts(n.step(1, scene("x", "X"), {}, {"th": False})) == ["ロボットとの接続が切れました"]
    assert texts(n.step(2, scene("x", "X"), {}, {"th": True})) == ["ロボットとつながりました"]


def test_offline_scene_is_not_narrated():
    n = Narrator(scene_settle_s=0)
    n.step(0, scene("offline", "準備中"), {}, {"th": False})
    assert n.step(1, scene("offline", "準備中"), {}, {"th": False}) == []
