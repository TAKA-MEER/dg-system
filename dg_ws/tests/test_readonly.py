"""読むだけを試験で縛る（spec `DG-P1`・詳細設計 -real §6）。ソースの文字列を走査する（rclpy が無くても回る）。

ここが落ちたら、ロボットや相手システムを動かせる道を作りかけている。直す前に設計（-real §1.3）を読むこと。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = sorted((ROOT / "dg").rglob("*.py"))
CONFIG = sorted((ROOT / "config").glob("*.json"))


def _read(p):
    return p.read_text(encoding="utf-8")


def _hits(paths, pattern):
    rx = re.compile(pattern)
    return [f"{p.relative_to(ROOT)}:{i}" for p in paths for i, line in enumerate(_read(p).splitlines(), 1)
            if rx.search(line)]


def test_code_found():
    assert len(CODE) >= 10


def test_no_ros_writers():
    """ROS 2 の発行・サービス・アクションのクライアントやサーバを作らない。"""
    assert _hits(CODE, r"create_publisher|create_client|ActionClient|create_service|ActionServer") == []


def test_http_get_only():
    assert _hits(CODE, r"\.(post|put|patch|delete)\(|method=['\"](POST|PUT|PATCH|DELETE)") == []


def test_ws_sends_only_hello():
    """WS で相手へ送るのは、繋いだ直後の hello（role: observe）だけ。"""
    for name in ("hve_lift.py", "hve_cam.py"):
        src = _read(ROOT / "dg" / "sources" / name)
        sends = re.findall(r"ws\.send_\w+\((.*)\)", src)
        assert sends == ["json.dumps(HELLO)"], (name, sends)
    from dg.sources import hve_cam, hve_lift
    for hello in (hve_lift.HELLO, hve_cam.HELLO):
        assert hello["t"] == "hello" and hello["role"] == "observe" and hello["name"] == "dg"


def test_no_forbidden_peers():
    """繋がない相手（-real §1.3）の口の名前が、コードにも設定にも出てこない。"""
    forbidden = [r"/ws/pc", r"/ws/ui", r"fk-arm", r":9090", r":9091", r"/system/trigger", r"/measure/command",
                 r"/fk/auto/command", r"api/witness/", r"/system/set_flag", r"/onsite/(two_point|register_pin|edit_pin)"]
    assert _hits(CODE + CONFIG, "|".join(forbidden)) == []


def test_active_screen_is_only_read():
    """/ui/active_screen は th の速度上限の入力。購読はよいが、出す形のものを置かない。"""
    src = _read(ROOT / "dg" / "sources" / "ros.py")
    assert src.count('"/ui/active_screen"') == 1
    assert re.search(r'sub\("th_system_msgs\.msg", "ActiveScreen", "/ui/active_screen"', src)


def test_configs_parse():
    for p in CONFIG:
        json.loads(_read(p))
