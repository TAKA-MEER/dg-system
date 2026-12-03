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
    assert ros.conv_auto_state(NS(phase="GOAL")) == {"phase": "GOAL", "panel_id": "", "queue": [], "side": "",
                                                     "halt_reason": "", "goal": None}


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


def test_conv_transform_yaw():
    import math
    q = NS(x=0.0, y=0.0, z=math.sin(0.25), w=math.cos(0.25))  # yaw 0.5 rad
    t = NS(transform=NS(translation=NS(x=1.0, y=2.0, z=0.0), rotation=q))
    pose = ros.conv_transform(t)
    assert (pose["x"], pose["y"]) == (1.0, 2.0)
    assert abs(pose["yaw"] - 0.5) < 1e-9
