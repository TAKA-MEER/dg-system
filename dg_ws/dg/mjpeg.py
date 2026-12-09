"""カメラの MJPEG を 1 本だけ受けて、見ている表示の数だけ配る（spec `DG-O11`・`DG-P2`）。

カメラモジュールへの接続は、見ている表示があるときだけ 1 本張る。
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional, Set

log = logging.getLogger("dg.mjpeg")

SOI, EOI = b"\xff\xd8", b"\xff\xd9"


def split_jpegs(buf: bytearray) -> list:
    """buf から完全な JPEG を取り出して返し、buf には残りを残す。"""
    out = []
    while True:
        s = buf.find(SOI)
        if s < 0:
            del buf[:max(0, len(buf) - 1)]
            return out
        e = buf.find(EOI, s + 2)
        if e < 0:
            del buf[:s]
            return out
        out.append(bytes(buf[s:e + 2]))
        del buf[:e + 2]


class MjpegRelay:
    def __init__(self, hub, url: str, retry_s: float = 2.0, max_buf: int = 4 << 20):
        self.hub = hub
        self.url = url
        self.retry_s = retry_s
        self.max_buf = max_buf
        self.latest: Optional[bytes] = None
        self._viewers: Set[asyncio.Queue] = set()
        self._task: Optional[asyncio.Task] = None

    def set_url(self, url: str) -> None:
        self.url = url

    def add_viewer(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2)
        self._viewers.add(q)
        if self._task is None or self._task.done():
            self._task = asyncio.ensure_future(self._pull())
        return q

    def remove_viewer(self, q: asyncio.Queue) -> None:
        self._viewers.discard(q)

    async def _pull(self) -> None:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            while self._viewers:
                if not self.url:  # "auto": カメラモジュールの場所がまだ分からない
                    await asyncio.sleep(self.retry_s)
                    continue
                try:
                    async with session.get(self.url, timeout=aiohttp.ClientTimeout(sock_read=5)) as resp:
                        buf = bytearray()
                        async for chunk in resp.content.iter_any():
                            if not self._viewers:
                                return  # 見ている表示がいなくなったら切る
                            buf += chunk
                            if len(buf) > self.max_buf:
                                buf.clear()
                            for frame in split_jpegs(buf):
                                self._publish(frame)
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
                    log.debug("camera: %s", e)
                await asyncio.sleep(self.retry_s)

    def _publish(self, frame: bytes) -> None:
        self.latest = frame
        self.hub.touch("camera")
        for q in list(self._viewers):
            if q.full():  # 遅い表示は古いコマを捨てる
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(frame)
