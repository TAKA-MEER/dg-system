"""実演発表ビュー（/stage。デザイン §3.8 第 2 案）の置き物。会場でネットが無くても映り、モックアップと同じ絵を使う。"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
MOCK = ROOT.parent / "docs" / "plan" / "spec" / "mockup"


def test_stage_uses_no_outside_hosts():
    """字体・three.js・Draco を手元から読む（外の CDN に頼らない）。"""
    src = (WEB / "stage.html").read_text(encoding="utf-8")
    assert re.findall(r"https?://", src) == []
    for p in re.findall(r'(?:src|href)="/static/([^"?]+)(?:\?[^"]*)?"', src) + re.findall(r'"/static/(vendor/[^"]+\.js)"', src):
        assert (WEB / p).exists(), p
    for p in ("vendor/three/addons/loaders/GLTFLoader.js", "vendor/three/addons/loaders/DRACOLoader.js",
              "vendor/three/addons/environments/RoomEnvironment.js", "vendor/three/addons/utils/BufferGeometryUtils.js",
              "vendor/draco/draco_decoder.wasm", "vendor/draco/draco_wasm_wrapper.js",
              "fonts/BIZUDPGothic-Regular.ttf", "fonts/BIZUDPGothic-Bold.ttf", "fonts/IBMPlexSans-VF.ttf"):
        assert (WEB / p).exists(), p


def test_stage_sends_nothing():
    """表示は /ws を受けるだけ（spec DG-P1）。送る道を持たない。"""
    for name in ("stage.html", "dg.js"):
        src = (WEB / name).read_text(encoding="utf-8")
        assert not re.search(r"\.send\(|method:\s*['\"]POST", src), name


@pytest.mark.skipif(not MOCK.exists(), reason="デザインのモックアップが無い")
@pytest.mark.parametrize("name", ["stage2-robot.js", "chara/a.webp", "chara/b.webp", "chara/c.webp", "chara/d.webp"])
def test_assets_match_mockup(name):
    """機体の模型・案内のキャラクターはデザインのモックアップの写し。デザインが直したら写し直す。"""
    assert (WEB / ("stage2-robot.js" if name == "stage2-robot.js" else name)).read_bytes() == (MOCK / name).read_bytes()
