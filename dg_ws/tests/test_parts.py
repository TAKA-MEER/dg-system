"""小さな部品: 地図の画像化・MJPEG の切り出し・昇降部の state・ROS の変換・設定。"""
import struct
import zlib
from types import SimpleNamespace as NS

import pytest

from dg import config
from dg.mapimg import OCCUPIED, UNKNOWN, cell_to_gray, grid_to_png
from dg.mjpeg import split_jpegs
from dg.sources import ros
from dg.sources.hve_lift import HELLO, parse_state


# --- 地図 ---

def _decode_gray_png(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat = 8, b""
    w = h = 0
    while pos < len(png):
        n = struct.unpack(">I", png[pos:pos + 4])[0]
        tag, body = png[pos + 4:pos + 8], png[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
        elif tag == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    rows = [raw[r * (w + 1) + 1:(r + 1) * (w + 1)] for r in range(h)]
    return w, h, rows


def test_cell_to_gray():
    assert cell_to_gray(-1) == UNKNOWN
    assert cell_to_gray(100) == OCCUPIED
    assert cell_to_gray(0) == 255


def test_grid_to_png_flips_rows():
    # ROS: 行 0 が下。下の行だけ占有 → 画像では最後の行が黒
    data = [100, 100, 100, 0, 0, 0]
    w, h, rows = _decode_gray_png(grid_to_png(3, 2, data))
    assert (w, h) == (3, 2)
    assert list(rows[0]) == [255, 255, 255]
    assert list(rows[1]) == [0, 0, 0]


def test_grid_to_png_rejects_bad_size():
    with pytest.raises(ValueError):
        grid_to_png(3, 2, [0] * 5)


# --- MJPEG ---

def test_split_jpegs_keeps_partial():
    a, b = b"\xff\xd8AAA\xff\xd9", b"\xff\xd8BB\xff\xd9"
    buf = bytearray(b"--x\r\n" + a + b"\r\n--x\r\n" + b[:3])
    assert split_jpegs(buf) == [a]
    buf += b[3:]
    assert split_jpegs(buf) == [b]
    assert split_jpegs(buf) == []


# --- 昇降部 ---

def test_hello_is_observe_only():
    assert HELLO["role"] == "observe"
    assert HELLO["t"] == "hello"


def test_parse_lift_state():
    msg = {"t": "state", "dir": "up", "height_mm": 812, "height_ok": True, "bottom": False,
           "owner_name": "ss", "modules": [{"name": "ss", "busy_label": "画像認識で操作中"}],
           "goto": {"by": "fk", "target_mm": 1200, "status": "MOVING"}}
    lift = parse_state(msg)
    assert lift["height_mm"] == 812 and lift["dir"] == "up"
    assert lift["busy_label"] == "画像認識で操作中"
    assert lift["goto"] == {"target_mm": 1200, "status": "MOVING"}


def test_parse_lift_state_unknown_height_and_stop():
    lift = parse_state({"t": "state", "dir": "stop", "height_mm": 5, "height_ok": False})
    assert lift["height_mm"] is None and lift["dir"] is None
    assert parse_state({"t": "hello"}) is None


# --- ROS の変換（偽のメッセージ） ---

def test_conv_system_state():
    assert ros.conv_system_state(NS(mode="M", state="S", estop_ui=False, estop_hw=True))["estop"] is True


def test_conv_tolerates_missing_fields():
    st = ros.conv_auto_state(NS(phase="GOAL"))
    assert st["phase"] == "GOAL" and st["panel_id"] == "" and st["queue"] == [] and st["goal"] is None
    assert st["gate_reason"] == "" and st["arm_stowed"] is False


def test_conv_measure_status_needs_valid_pose():
    assert ros.conv_measure_status(NS(pose_valid=False, x=1, y=2, yaw=3)) is None
    assert ros.conv_measure_status(NS(pose_valid=True, x=1, y=2, yaw=3)) == {"x": 1.0, "y": 2.0, "yaw": 3.0}


def test_conv_layout_and_results():
    lay = ros.conv_layout(NS(panels=[NS(panel_id="P001", x=1, y=2, front_yaw=0.5, width_m=0.7, depth_m=0.86)]))
    assert lay["panels"][0]["id"] == "P001" and lay["panels"][0]["yaw"] == 0.5
    res = ros.conv_results(NS(results=[NS(panel_id="P001", result="DONE", reason="", side="front")]))
    assert res == [{"panel_id": "P001", "result": "DONE", "reason": "", "side": "front"}]


def test_conv_faults():
    assert ros.conv_active_faults(NS(types=["A", "B"], severities=["CRITICAL"])) == [
        {"type": "A", "severity": "CRITICAL"}, {"type": "B", "severity": ""}]


def test_conv_map():
    m = NS(info=NS(width=2, height=1, resolution=0.05, origin=NS(position=NS(x=-1.0, y=-2.0))), data=[0, 100])
    meta, png = ros.conv_map(m)
    assert meta == {"width": 2, "height": 1, "resolution": 0.05, "origin_x": -1.0, "origin_y": -2.0}
    assert png.startswith(b"\x89PNG")


# --- 設定 ---

def test_config_rejects_unknown(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"web_prot": 1}', encoding="utf-8")
    with pytest.raises(ValueError):
        config.load(str(p))
    with pytest.raises(ValueError):
        config.load(None, sources=["nope"])
    assert config.load(None, sources=["fake"])["sources"] == ["fake"]


def test_config_lift_url_from_env(tmp_path, monkeypatch):
    """昇降部の場所は start.sh がホストで引いて環境変数で渡す（設定ファイルの空を上書きする）。"""
    p = tmp_path / "c.json"
    p.write_text('{"hve_lift_url": ""}', encoding="utf-8")
    monkeypatch.delenv("DG_HVE_LIFT_URL", raising=False)
    assert config.load(str(p))["hve_lift_url"] == ""
    monkeypatch.setenv("DG_HVE_LIFT_URL", "ws://192.168.5.142/ws/module")
    assert config.load(str(p))["hve_lift_url"] == "ws://192.168.5.142/ws/module"
    monkeypatch.setenv("DG_HVE_LIFT_URL", "")
    assert config.load(str(p))["hve_lift_url"] == ""


def test_conv_transform_yaw():
    import math
    q = NS(x=0.0, y=0.0, z=math.sin(0.25), w=math.cos(0.25))  # yaw 0.5 rad
    t = NS(transform=NS(translation=NS(x=1.0, y=2.0, z=0.0), rotation=q))
    pose = ros.conv_transform(t)
    assert (pose["x"], pose["y"]) == (1.0, 2.0)
    assert abs(pose["yaw"] - 0.5) < 1e-9


# --- 実機との接続（詳細設計 -real §2） ---

def _q(yaw):
    import math
    return NS(x=0.0, y=0.0, z=math.sin(yaw / 2), w=math.cos(yaw / 2))


def test_conv_system_state_keeps_prev_mode():
    st = ros.conv_system_state(NS(mode="ESTOP", state="NONE", prev_mode="HOME_NAV", estop_ui=True))
    assert st["prev_mode"] == "HOME_NAV" and st["estop"] is True


def test_conv_active_screen():
    cid, s = ros.conv_active_screen(NS(client_id="fk-ab", screen_id="S-60", interacting=True,
                                       last_input=NS(sec=100, nanosec=500_000_000)), recv=101.0)
    assert cid == "fk-ab" and s == {"screen_id": "S-60", "interacting": True, "last_input": 100.5, "recv": 101.0}
    _, s = ros.conv_active_screen(NS(client_id="x", last_input=NS(sec=0, nanosec=0)), recv=1.0)
    assert s["last_input"] is None


def test_conv_pins():
    pin = NS(id="p1", name="盤 A", kind="PANEL", pose=NS(position=NS(x=1.0, y=2.0, z=0.0), orientation=_q(0.5)))
    out = ros.conv_pins(NS(pins=[pin]))
    assert out[0]["id"] == "p1" and out[0]["kind"] == "PANEL" and abs(out[0]["yaw"] - 0.5) < 1e-9


def test_conv_measure_goal_effect():
    assert ros.conv_measure_goal_effect(NS(name="measure_goal", args_json='{"x":1,"y":2,"yaw":3}')) == \
        {"x": 1.0, "y": 2.0, "yaw": 3.0}
    assert ros.conv_measure_goal_effect(NS(name="replan", args_json="{}")) is None
    assert ros.conv_measure_goal_effect(NS(name="measure_goal", args_json="{bad")) is None


def test_conv_path_thins():
    poses = [NS(pose=NS(position=NS(x=i * 0.01, y=0.0))) for i in range(201)]
    pts = ros.conv_path(NS(poses=poses))
    assert pts[0] == [0.0, 0.0] and pts[-1] == [2.0, 0.0] and len(pts) < 30


def test_parse_lift_state_owner_arm_modules():
    from dg.sources.hve_lift import camera_ip
    msg = {"t": "state", "dir": "stop", "height_mm": 0, "owner": "ui", "owner_operator": "human",
           "arm": {"link": True, "out": True},
           "modules": [{"name": "hve-cam", "ip": "192.168.5.129"}, {"name": "dg"}]}
    lift = parse_state(msg)
    assert lift["operator"] == "human" and lift["arm_out"] is True and lift["modules"] == ["hve-cam", "dg"]
    assert camera_ip(msg) == "192.168.5.129"
    assert parse_state({"t": "state", "arm": {"link": False, "out": True}})["arm_out"] is None
    assert camera_ip({"modules": [{"name": "ss", "ip": "1.2.3.4"}]}) is None


def test_parse_cam_state():
    from dg.sources.hve_cam import parse_cam_state
    base = {"t": "state", "boot_id": "b1", "pitch_deg": -20.0, "yaw_deg": 88.5, "yaw_zeroed": True, "io": "ok",
            "owner": "module", "owner_name": "ss", "owner_operator": "auto", "power": "ACTIVE"}
    p = parse_cam_state(base, "b1")
    assert p["known"] and p["yaw_deg"] == 88.5 and p["pitch_deg"] == -20.0 and p["operator"] == "auto"
    assert parse_cam_state(dict(base, yaw_zeroed=False), "b1")["yaw_deg"] is None
    assert parse_cam_state(dict(base, yaw_deg=None), "b1")["known"] is False
    assert parse_cam_state(dict(base, boot_id="b2"), "b1")["known"] is False   # 再起動した
    assert parse_cam_state({"t": "hello"}) is None


def test_parse_witness():
    from dg.sources.fk_witness import parse_witness
    w = parse_witness({"view": {"phase": "MEASURE", "arm_deployed": True, "extra": 1, "show_stow_confirm": True}, "defaults": {}})
    assert w["phase"] == "MEASURE" and w["arm_deployed"] is True and "extra" not in w and w["result"] is None
    assert w["show_stow_confirm"] is True
    assert parse_witness({"nope": 1}) is None and parse_witness([1]) is None


def test_conv_panel_goal():
    pose = NS(position=NS(x=1.0, y=2.0, z=0.0), orientation=_q(0.3))
    g = ros.conv_panel_goal(NS(panel_id="pin-3", pose=pose))
    assert g["panel_id"] == "pin-3" and (g["x"], g["y"]) == (1.0, 2.0) and abs(g["yaw"] - 0.3) < 1e-9
    assert ros.conv_panel_goal(NS(panel_id="", pose=pose)) is None


def test_camera_stream_url_drops_ws_port():
    from dg.__main__ import camera_stream_url
    assert camera_stream_url("192.168.5.129") == "http://192.168.5.129:8080/stream"
    assert camera_stream_url("127.0.0.1:18000") == "http://127.0.0.1:8080/stream"
    assert camera_stream_url("") == ""


def test_camera_motion_without_owner_is_human():
    # hve の画面のスティック（look）は持ち主を立てない。持ち主の無い動きは人（詳細設計 -real §2.4）
    from dg.sources.hve_cam import HumanMotion, parse_cam_state
    m = HumanMotion(hold_s=2.0)

    def st(pitch, yaw, owner=None, home="DONE"):
        msg = {"t": "state", "pitch_deg": pitch, "yaw_deg": yaw, "yaw_zeroed": True, "yaw_home": home,
               "owner": owner, "owner_operator": "auto" if owner else None}
        return msg, parse_cam_state(msg)

    assert m.apply(*st(0.0, 10.0), now=0.0)["operator"] is None          # 初めは比べる元が無い
    assert m.apply(*st(0.0, 10.1), now=0.1)["operator"] is None          # 揺れは数えない
    assert m.apply(*st(-3.0, 10.1), now=0.2)["operator"] == "human"      # ピッチが動いた
    assert m.apply(*st(-3.0, 10.1), now=2.1)["operator"] == "human"      # 2 秒は残す
    assert m.apply(*st(-3.0, 10.1), now=2.3)["operator"] is None
    for i in range(1, 6):                                                 # ゆっくり回しても積もって数える
        p = m.apply(*st(-3.0, 10.1 + 0.2 * i), now=3.0 + i * 0.1)
    assert p["operator"] == "human"
    assert m.apply(*st(-3.0, 179.9), now=10.0)["operator"] == "human"
    assert m.apply(*st(-3.0, -179.9), now=13.0)["operator"] is None       # 180° をまたぐ 0.2° は動いていない
    p = m.apply(*st(-9.0, -179.9, owner="module"), now=14.0)              # 持ち主がいればその言い分
    assert p["operator"] == "auto" and p["owner"] == "module"
    m2 = HumanMotion()
    m2.apply(*st(0.0, 0.0, home="SEARCHING"), now=0.0)
    assert m2.apply(*st(0.0, 30.0, home="SEARCHING"), now=0.1)["operator"] is None   # 原点探しの回転は人ではない
