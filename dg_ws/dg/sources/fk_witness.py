"""fk-system のお立会試験の仮の流れを GET だけで読む（詳細設計 -real §2.2。spec `DG-O22`）。

fk の仮の画面の口（fk `W-2`）。**形は fk が保証していない**ので、知っている欄だけを拾い、無ければ None にする。
fk が 2026-12-09 に了承した（0.5 s ごとの GET）。fk の本来の画面ができて口が無くなったら、この情報源ごと外す。
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

log = logging.getLogger("dg.fk_witness")

# fk_auto/witness.py の WitnessView から、見せるのに使う欄だけ
FIELDS = ("phase", "halt_reason", "gate_reason", "message", "result", "th_mode", "th_state",
          "lift_height_mm", "arm_state", "arm_stowed", "arm_deployed", "meas_ready", "skip_measure",
          "lift_home_failed", "side", "meas_touched", "show_stow_confirm")


def parse_witness(body: Any) -> Optional[Dict[str, Any]]:
    """`{"view": {...}, "defaults": {...}}` → `witness` 区分。形が違えば None。"""
    view = body.get("view") if isinstance(body, dict) else None
    if not isinstance(view, dict) or "phase" not in view:
        return None
    return {k: view.get(k) for k in FIELDS}


class FkWitnessSource:
    def __init__(self, hub, url: str, period_s: float = 0.5, timeout_s: float = 2.0):
        self.hub = hub
        self.url = url
        self.period_s = period_s
        self.timeout_s = timeout_s

    async def run(self) -> None:
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=self.timeout_s)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            while True:
                try:
                    async with session.get(self.url) as resp:
                        if resp.status == 200:
                            w = parse_witness(await resp.json(content_type=None))
                            if w is not None:
                                self.hub.update("witness", w)
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as e:
                    log.debug("witness: %s", e)
                await asyncio.sleep(self.period_s)
