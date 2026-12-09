"""表示へ配る（詳細設計 §3・§6）。表示から来たものはすべて捨てる（spec `DG-P1`）。"""
from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import pathlib
from typing import Optional

from aiohttp import WSMsgType, web

from .hub import Hub
from .mjpeg import MjpegRelay

log = logging.getLogger("dg.server")

# 実演発表ビューの絵・字体・Draco（Python の型表に無いことがある）
try:  # aiohttp 3.9 以降は自分の型表を持つ
    from aiohttp.web_fileresponse import CONTENT_TYPES as _TYPES
except ImportError:
    _TYPES = mimetypes
for _ext, _type in ((".webp", "image/webp"), (".wasm", "application/wasm"), (".ttf", "font/ttf")):
    _TYPES.add_type(_type, _ext)

WEB_DIR = pathlib.Path(__file__).resolve().parent.parent / "web"
VIEWS = {"/": "index.html", "/stage": "stage.html", "/guide": "guide.html", "/caption": "caption.html"}
BOUNDARY = "dgframe"

# aiohttp 3.9 からは AppKey。コンテナ（Ubuntu 22.04 の python3-aiohttp）は 3.8 なので文字列に戻す
_AppKey = getattr(web, "AppKey", None)
HUB_KEY = _AppKey("hub", Hub) if _AppKey else "dg_hub"
RELAY_KEY = _AppKey("relay", object) if _AppKey else "dg_relay"


def make_app(hub: Hub, relay: Optional[MjpegRelay] = None) -> web.Application:
    app = web.Application()
    app[HUB_KEY] = hub
    app[RELAY_KEY] = relay
    for path, name in VIEWS.items():
        app.router.add_get(path, _page(name))
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/map.png", map_handler)
    app.router.add_get("/camera.mjpg", camera_handler)
    app.router.add_get("/api/state", state_handler)
    app.router.add_static("/static/", WEB_DIR, show_index=False)
    return app


def _page(name: str):
    async def handler(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / name, headers={"Cache-Control": "no-cache"})
    return handler


async def ws_handler(request: web.Request) -> web.WebSocketResponse:
    hub: Hub = request.app[HUB_KEY]
    ws = web.WebSocketResponse(heartbeat=10)
    await ws.prepare(request)
    q = hub.subscribe()
    for m in hub.hello_messages():
        await ws.send_str(m)

    async def drain_incoming():
        async for msg in ws:  # 読むだけ: 表示から来たものは捨てる
            if msg.type == WSMsgType.ERROR:
                break

    reader = asyncio.ensure_future(drain_incoming())
    try:
        while not ws.closed:
            get = asyncio.ensure_future(q.get())
            done, _ = await asyncio.wait({get, reader}, return_when=asyncio.FIRST_COMPLETED)
            if reader in done:
                get.cancel()
                break
            await ws.send_str(get.result())
            if q not in hub._subscribers:  # 溜めすぎて外された
                break
    except (ConnectionResetError, RuntimeError):
        pass
    finally:
        hub.unsubscribe(q)
        reader.cancel()
        await ws.close()
    return ws


async def map_handler(request: web.Request) -> web.Response:
    hub: Hub = request.app[HUB_KEY]
    if hub.map_png is None:
        raise web.HTTPNotFound(text="no map yet")
    return web.Response(body=hub.map_png, content_type="image/png", headers={"Cache-Control": "max-age=3600"})


async def state_handler(request: web.Request) -> web.Response:
    hub: Hub = request.app[HUB_KEY]
    snap = hub._build(hub.clock())[0]
    return web.json_response(snap, dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def camera_handler(request: web.Request) -> web.StreamResponse:
    relay: Optional[MjpegRelay] = request.app[RELAY_KEY]
    if relay is None:
        raise web.HTTPNotFound(text="camera not configured")
    resp = web.StreamResponse(headers={
        "Content-Type": f"multipart/x-mixed-replace; boundary={BOUNDARY}",
        "Cache-Control": "no-cache",
    })
    await resp.prepare(request)
    q = relay.add_viewer()
    try:
        while True:
            frame = await q.get()
            await resp.write(f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(frame)}\r\n\r\n".encode()
                             + frame + b"\r\n")
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    finally:
        relay.remove_viewer(q)
    return resp
