"""配信: ページ・/ws・地図・読むだけであること。"""
import asyncio
import json

from dg.hub import Hub
from dg.server import make_app


async def test_pages(aiohttp_client):
    client = await aiohttp_client(make_app(Hub()))
    for path in ("/", "/stage", "/guide", "/caption", "/static/dg.js", "/static/dg.css"):
        resp = await client.get(path)
        assert resp.status == 200, path


async def test_ws_hello_then_stream(aiohttp_client):
    hub = Hub(scene_settle_s=0.0)
    hub.update("robot", {"mode": "", "state": "", "estop": False, "faults": []})
    client = await aiohttp_client(make_app(hub))
    ws = await client.ws_connect("/ws")
    first = json.loads((await ws.receive(timeout=2)).data)
    second = json.loads((await ws.receive(timeout=2)).data)
    assert first["t"] == "snapshot" and first["scene"]["key"] == "idle"
    assert second["t"] == "history"

    hub.update("measure", {"phase": "GOAL", "panel_id": "P002", "queue": [], "side": "", "halt_reason": "", "goal": None})
    hub.pump(keepalive_s=10)
    hub.pump(keepalive_s=10)
    got = []
    for _ in range(3):
        try:
            got.append(json.loads((await ws.receive(timeout=1)).data))
        except asyncio.TimeoutError:
            break
    snaps = [m for m in got if m["t"] == "snapshot"]
    assert snaps and snaps[-1]["scene"]["title"] == "2番の盤へ向かっています"
    assert any(m["t"] == "event" and m["text"] == "2番の盤へ向かっています" for m in got)
    await ws.close()


async def test_ws_ignores_incoming(aiohttp_client):
    """表示から送られたものは何にも効かない（読むだけ。DG-P1）。"""
    hub = Hub()
    client = await aiohttp_client(make_app(hub))
    ws = await client.ws_connect("/ws")
    await ws.receive(timeout=2)
    await ws.receive(timeout=2)
    before = dict(hub.state)
    await ws.send_str(json.dumps({"t": "hold", "dir": "up"}))
    await asyncio.sleep(0.1)
    assert hub.state == before
    assert not ws.closed
    await ws.close()


async def test_map_png(aiohttp_client):
    hub = Hub()
    client = await aiohttp_client(make_app(hub))
    assert (await client.get("/map.png")).status == 404
    hub.update_map({"width": 1, "height": 1, "resolution": 0.05, "origin_x": 0, "origin_y": 0}, b"\x89PNGxx")
    resp = await client.get("/map.png?v=1")
    assert resp.status == 200 and resp.content_type == "image/png"
    assert await resp.read() == b"\x89PNGxx"


async def test_camera_404_when_not_configured(aiohttp_client):
    client = await aiohttp_client(make_app(Hub()))
    assert (await client.get("/camera.mjpg")).status == 404


async def test_api_state(aiohttp_client):
    client = await aiohttp_client(make_app(Hub()))
    resp = await client.get("/api/state")
    body = await resp.json()
    assert body["scene"]["key"] == "offline"
    assert body["camera"] == {"configured": False}
