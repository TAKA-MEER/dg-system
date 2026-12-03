"""hve-system の昇降部を「読むだけ」で読む（詳細設計 §2・§7）。

送るのは繋いだ直後の `hello`（`role: observe`）だけ。`hold`・`goto` は送らない（spec `DG-P1`）。
**この接続は hve-system との取り決めが済むまで既定で切ってある**（spec `DG-O10`）。
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, Optional

log = logging.getLogger("dg.hve_lift")

HELLO = {"t": "hello", "name": "dg", "role": "observe", "operator": "auto", "ceiling_sensor": False, "fw": "0.1.0"}


def parse_state(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """昇降部の `state` を dg の `lift` 区分にする。`state` でなければ None。"""
    if msg.get("t") != "state":
        return None
    owner_name = msg.get("owner_name")
    busy = None
    for m in msg.get("modules") or []:
        if owner_name and m.get("name") == owner_name:
            busy = m.get("busy_label")
    d = msg.get("dir")
    goto = msg.get("goto") or None
    return {
        "height_mm": msg.get("height_mm") if msg.get("height_ok", True) else None,
        "dir": d if d in ("up", "down") else None,
        "bottom": bool(msg.get("bottom")),
        "owner_name": owner_name,
        "busy_label": busy,
        "goto": {"target_mm": goto.get("target_mm"), "status": goto.get("status")} if goto else None,
    }


class HveLiftSource:
    def __init__(self, hub, url: str, stale_s: float = 0.6, retry_s: float = 2.0):
        self.hub = hub
        self.url = url
        self.stale_s = stale_s
        self.retry_s = retry_s

    async def run(self) -> None:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    async with session.ws_connect(self.url, heartbeat=None, timeout=2.0) as ws:  # 3.8 でも通る形
                        await ws.send_str(json.dumps(HELLO))
                        log.info("connected %s", self.url)
                        await self._read(ws)
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                    log.debug("lift: %s", e)
                await asyncio.sleep(self.retry_s)

    async def _read(self, ws) -> None:
        import aiohttp

        while True:
            # 昇降部が再起動すると古い TCP は黙って死ぬので、届かなければ自分で閉じる（hve -protocol.md §1）
            msg = await ws.receive(timeout=max(self.stale_s * 5, 2.0))
            if msg.type != aiohttp.WSMsgType.TEXT:
                return
            try:
                lift = parse_state(json.loads(msg.data))
            except ValueError:
                continue
            if lift is not None:
                self.hub.update("lift", lift)
