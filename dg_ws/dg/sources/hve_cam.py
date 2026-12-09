"""hve-system のカメラモジュールの状態を「読むだけ」で読む（詳細設計 -real §2.4）。

送るのは繋いだ直後の `hello`（`role: observe`）だけ。カメラを向けるものは送らない（spec `DG-P1`）。
hve-system が 2026-12-09 に了承した（hve 703479f。spec `DG-O15`）。
**ピッチは目標角で、実際の角度ではない**（hve `H-V14`）。ヨーは原点を取る前・再起動のあとは分からない。
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, Optional

log = logging.getLogger("dg.hve_cam")

HELLO = {"t": "hello", "name": "dg", "role": "observe", "operator": "auto", "fw": "0.1.0"}
WS_PATH = "/ws/module"


def parse_cam_state(msg: Dict[str, Any], prev_boot_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """カメラモジュールの `state` を dg の `camera_pose` 区分にする。`state` でなければ None。"""
    if msg.get("t") != "state":
        return None
    yaw = msg.get("yaw_deg")
    boot_id = msg.get("boot_id")
    rebooted = prev_boot_id is not None and boot_id != prev_boot_id
    known = bool(msg.get("yaw_zeroed")) and yaw is not None and not rebooted and msg.get("io", "ok") == "ok"
    return {
        "yaw_deg": float(yaw) if known else None,
        "pitch_deg": float(msg["pitch_deg"]) if msg.get("pitch_deg") is not None else None,  # 目標角
        "known": known,
        "yaw_home": msg.get("yaw_home"),
        "boot_id": boot_id,
        "owner": msg.get("owner"),
        "owner_name": msg.get("owner_name"),
        "operator": msg.get("owner_operator"),
        "power": msg.get("power"),
    }


class HveCamSource:
    """カメラモジュールの場所は `set_host()` で後から渡す（昇降部の modules から引く）。"""

    def __init__(self, hub, host: str = "", retry_s: float = 3.0, timeout_s: float = 1.5):
        self.hub = hub
        self.host = host
        self.retry_s = retry_s  # 上限を超えて閉じられたときに詰めて繋ぎ直さない（hve の頼み）
        self.timeout_s = timeout_s
        self._boot_id: Optional[str] = None
        self._host_known = asyncio.Event()
        if host:
            self._host_known.set()

    def set_host(self, host: str) -> None:
        if host and host != self.host:
            log.info("camera module at %s", host)
            self.host = host
            self._host_known.set()

    @property
    def url(self) -> str:
        return f"ws://{self.host}{WS_PATH}"

    async def run(self) -> None:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            while True:
                await self._host_known.wait()
                try:
                    async with session.ws_connect(self.url, heartbeat=None, timeout=2.0) as ws:
                        await ws.send_str(json.dumps(HELLO))
                        log.info("connected %s", self.url)
                        await self._read(ws)
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                    log.debug("camera ws: %s", e)
                await asyncio.sleep(self.retry_s)

    async def _read(self, ws) -> None:
        import aiohttp

        while True:
            msg = await ws.receive(timeout=self.timeout_s)  # 100 ms ごとに来る。来なければ閉じて繋ぎ直す
            if msg.type != aiohttp.WSMsgType.TEXT:
                return
            try:
                pose = parse_cam_state(json.loads(msg.data), self._boot_id)
            except (ValueError, AttributeError):
                continue
            if pose is not None:
                if pose["boot_id"] != self._boot_id:
                    self._boot_id = pose["boot_id"]
                self.hub.update("camera_pose", pose)
