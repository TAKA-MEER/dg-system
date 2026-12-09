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
              repeat_guard_s=cfg["repeat_guard_s"], history_size=cfg["history_size"],
              screen_active_window_s=cfg["screen_active_window_s"], screen_settle_s=cfg["screen_settle_s"],
              goal_match_m=cfg["goal_match_m"])
    auto_camera = cfg["camera_url"] == "auto"
    relay = None
    if cfg["camera_url"]:
        relay = MjpegRelay(hub, camera_stream_url(cfg["camera_host"]) if auto_camera else cfg["camera_url"])
    hub.camera_configured = relay is not None
    tasks = [asyncio.ensure_future(hub.run(cfg["broadcast_hz"], cfg["keepalive_s"]))]

    cam = None
    lifting = "hve_lift" in cfg["sources"] and cfg["hve_lift_url"]
    if lifting and cfg["hve_cam_ws"] or cfg["camera_host"] and cfg["hve_cam_ws"]:
        from .sources.hve_cam import HveCamSource
        cam = HveCamSource(hub, cfg["camera_host"])
        tasks.append(asyncio.ensure_future(cam.run()))

    def on_camera_ip(ip: str) -> None:
        if cfg["camera_host"]:
            return  # 設定で与えた場所を優先する
        if cam is not None:
            cam.set_host(ip)
        if relay is not None and auto_camera:
            relay.set_url(camera_stream_url(ip))

    if "fake" in cfg["sources"]:
        from .sources.fake import FakeSource, FakeWitnessSource
        cls = FakeWitnessSource if cfg["fake_scenario"] == "witness" else FakeSource
        tasks.append(asyncio.ensure_future(cls(hub, cfg["fake_speed"]).run()))
    if lifting:
        from .sources.hve_lift import HveLiftSource
        tasks.append(asyncio.ensure_future(HveLiftSource(hub, cfg["hve_lift_url"], on_camera_ip=on_camera_ip).run()))
    if cfg["witness_url"]:
        from .sources.fk_witness import FkWitnessSource
        tasks.append(asyncio.ensure_future(FkWitnessSource(hub, cfg["witness_url"], cfg["witness_period_s"]).run()))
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


def camera_stream_url(host: str) -> str:
    """カメラモジュールの映像（hve -protocol §1）。場所が分からなければ空。"""
    if not host:
        return ""
    return f"http://{host.rsplit(':', 1)[0] if ':' in host else host}:8080/stream"  # WS のポートは外す


def main() -> None:
    ap = argparse.ArgumentParser(prog="dg")
    ap.add_argument("--config", help="設定ファイル（JSON）")
    ap.add_argument("--port", type=int, dest="web_port")
    ap.add_argument("--fake", action="store_true", help="偽の情報源だけで動かす")
    ap.add_argument("--scenario", choices=["auto", "witness"], dest="fake_scenario",
                    help="偽の情報源の筋書き（witness: お立会試験を模した実演）")
    args = ap.parse_args()
    overrides = {"web_port": args.web_port, "fake_scenario": args.fake_scenario}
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
