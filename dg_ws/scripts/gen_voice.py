#!/usr/bin/env python3
"""読み上げの音を作る（2026-12-12 ユーザー決定。声は VOICEVOX Nemo）。

文言の正は dg/scene.py の VOICES（spec DG-P4）。ここは表を読んで音にするだけ。
文を直したらこれを流し直す。文が変わった音だけ作り直す（web/voice/texts.json に作ったときの文を残す）。

前提: VOICEVOX Nemo Engine が起動していること（既定ポート 50121。VOICEVOX 本体の 50021 には Nemo の話者がいない）。
     MP3 にするのに ffmpeg が要る。
声と話し方は th-system の音声アナウンスに揃える（話者 10004「女声3」・話速 1.15・抑揚 0.8。th docs/voice-credits.md）。

使い方（dg_ws で）:
  python scripts/gen_voice.py                 # 文が変わった音だけ作る
  python scripts/gen_voice.py --all           # 全部作り直す
  python scripts/gen_voice.py --only goal_2,estop
  python scripts/gen_voice.py --list          # 作る音と文を並べるだけ（エンジン不要）
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dg.scene import voice_clips  # noqa: E402

OUT = ROOT / "web" / "voice"
SPEAKER = 10004
# 読み違いを直す（エンジンの利用者辞書に入れる）。表記 → (読み〔カタカナ〕, アクセント核の位置)
READINGS = {
    "天面": ("テンメン", 0),  # 辞書のままだと「アマツラ」
}
TUNING = {"speedScale": 1.15, "intonationScale": 0.8, "volumeScale": 1.0,
          "prePhonemeLength": 0.05, "postPhonemeLength": 0.1}


def api(host: str, path: str, params=None, data: bytes | None = None, method: str = "GET") -> bytes:
    url = host + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def synth(host: str, text: str, speaker: int) -> bytes:
    q = json.loads(api(host, "/audio_query", {"text": text, "speaker": speaker}, method="POST"))
    q.update(TUNING)
    return api(host, "/synthesis", {"speaker": speaker}, json.dumps(q).encode(), method="POST")


def register_readings(host: str) -> None:
    have = {w["surface"]: w for w in json.loads(api(host, "/user_dict")).values()}
    for surface, (yomi, accent) in READINGS.items():
        w = have.get(surface) or have.get(surface.translate(str.maketrans(  # エンジンは全角で持つことがある
            {chr(c): chr(c + 0xFEE0) for c in range(0x21, 0x7F)})))
        if w and w.get("pronunciation") == yomi and w.get("accent_type") == accent:
            continue
        api(host, "/user_dict_word", {"surface": surface, "pronunciation": yomi, "accent_type": accent,
                                      "word_type": "COMMON_NOUN"}, method="POST")


def to_mp3(wav: bytes, dst: pathlib.Path) -> None:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(wav)
        tmp = f.name
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-codec:a", "libmp3lame", "-b:a", "96k",
                        str(dst)], check=True)
    finally:
        pathlib.Path(tmp).unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://127.0.0.1:50121")
    ap.add_argument("--speaker", type=int, default=SPEAKER)
    ap.add_argument("--all", action="store_true", help="文が変わっていなくても作り直す")
    ap.add_argument("--only", help="カンマ区切りの音の名前だけ作る")
    ap.add_argument("--list", action="store_true", help="作る音と文を並べるだけ")
    args = ap.parse_args()

    clips = voice_clips()
    if args.list:
        for k, t in clips.items():
            print(f"{k}\t{t}")
        return 0
    if not shutil.which("ffmpeg"):
        print("MP3 にするのに ffmpeg が要ります", file=sys.stderr)
        return 1
    try:
        speakers = json.loads(api(args.host, "/speakers"))
    except (urllib.error.URLError, OSError) as e:
        print(f"VOICEVOX Nemo Engine に繋がりません（{args.host}）: {e}", file=sys.stderr)
        return 1
    if not any(st["id"] == args.speaker for sp in speakers for st in sp["styles"]):
        print(f"話者 {args.speaker} がいません。Nemo ではなく VOICEVOX 本体に繋いでいませんか", file=sys.stderr)
        return 1

    register_readings(args.host)
    OUT.mkdir(parents=True, exist_ok=True)
    record_path = OUT / "texts.json"
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.is_file() else {}
    if args.only:
        wanted = args.only.split(",")
        unknown = [w for w in wanted if w not in clips]
        if unknown:
            print(f"表に無い名前: {unknown}", file=sys.stderr)
            return 1
        todo = {k: clips[k] for k in wanted}
    else:
        todo = {k: t for k, t in clips.items()
                if args.all or record.get(k) != t or not (OUT / f"{k}.mp3").is_file()}
    for i, (k, t) in enumerate(todo.items(), 1):
        print(f"[{i}/{len(todo)}] {k}: {t}")
        to_mp3(synth(args.host, t, args.speaker), OUT / f"{k}.mp3")
        record[k] = t
    # 表から消えた音は消す（/voice/manifest.json には載らないが、残すと紛らわしい）
    for f in OUT.glob("*.mp3"):
        if f.stem not in clips:
            f.unlink()
            record.pop(f.stem, None)
    record_path.write_text(json.dumps({k: record[k] for k in clips if k in record}, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    print(f"作った音 {len(todo)} 個（全部で {len(clips)} 個）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
