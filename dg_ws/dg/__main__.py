"""起動: `python -m dg --config config/fake.json`。"""
from __future__ import annotations

import argparse
import asyncio
import logging

from aiohttp import web

from . import config as config_mod
from .hub import Hub
from .mjpeg import MjpegRelay
from .server import make_app


async def main_async(cfg) -> None:
    loop = asyncio.get_running_loop()
    hub = Hub(stale_s=cfg["stale_s"], scene_settle_s=cfg["scene_settle_s"],
              repeat_guard_s=cfg["repeat_guard_s"], history_size=cfg["history_size"])
    relay = MjpegRelay(hub, cfg["camera_url"]) if cfg["camera_url"] else None
    hub.camera_configured = relay is not None
    tasks = [asyncio.ensure_future(hub.run(cfg["broadcast_hz"], cfg["keepalive_s"]))]

    if "fake" in cfg["sources"]:
        from .sources.fake import FakeSource
        tasks.append(asyncio.ensure_future(FakeSource(hub, cfg["fake_speed"]).run()))
    if "hve_lift" in cfg["sources"] and cfg["hve_lift_url"]:
        from .sources.hve_lift import HveLiftSource
        tasks.append(asyncio.ensure_future(HveLiftSource(hub, cfg["hve_lift_url"]).run()))
    if "ros" in cfg["sources"]:
        from .sources.ros import RosSource
        RosSource(hub, loop, cfg["map_min_interval_s"]).start()

    runner = web.AppRunner(make_app(hub, relay))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", cfg["web_port"]).start()
    logging.getLogger("dg").info("http://localhost:%d/stage /guide /caption", cfg["web_port"])
    try:
        await asyncio.gather(*tasks)
    finally:
        await runner.cleanup()


def main() -> None:
    ap = argparse.ArgumentParser(prog="dg")
    ap.add_argument("--config", help="設定ファイル（JSON）")
    ap.add_argument("--port", type=int, dest="web_port")
    ap.add_argument("--fake", action="store_true", help="偽の情報源だけで動かす")
    args = ap.parse_args()
    overrides = {"web_port": args.web_port}
    if args.fake:
        overrides["sources"] = ["fake"]
    cfg = config_mod.load(args.config, **overrides)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    try:
        asyncio.run(main_async(cfg))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
