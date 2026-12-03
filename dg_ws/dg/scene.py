"""いまの様子から「場面」を決める（詳細設計 §4）。純関数。

観客・お客様向けの文言はこのファイルの表にだけ置く（表示側に持たない）。
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

# (key, 題, 説明)。題の {panel} は「盤 N」に置き換える。
SCENES: Dict[str, tuple] = {
    "offline": ("準備中", "ロボットとの接続を待っています。"),
    "estop": ("非常停止中", "非常停止ボタンで止めています。"),
    "halted": ("安全のため止まっています", "安全を確かめるまで、作業を止めています。"),
    "paused": ("一時停止中", "人の操作で止めています。"),
    "reentry": ("作業に戻る準備をしています", "中断したところから作業に戻ります。"),
    "raise": ("カメラを上げています", "配電盤の上を見渡すため、昇降機でカメラを持ち上げています。"),
    "scan": ("配電盤を探しています", "カメラを回して、天板の四隅にある吊り金具を探しています。"),
    "estimate": ("配置を計算しています", "見つけた金具から、盤の位置と向きを割り出しています。"),
    "survey": ("周りを調べています", "測る盤を見つけるため、周りを調べています。"),
    "select": ("測る盤を選んでいます", "見つけた盤の配置図から、測る盤を選びます。"),
    "lower": ("昇降機を下げています", "安全に走るため、昇降機をいちばん下まで下げます。"),
    "goal": ("{panel} へ向かっています", "地図を作りながら、盤の前まで自分で走ります。"),
    "recheck": ("{panel} の位置を確かめています", "盤の前でもう一度カメラで見て、位置を合わせます。"),
    "measure": ("{panel} を測定しています", "測定器を盤の天面に垂直に押し当てます。"),
    "finish": ("測定が終わりました", "測った盤 {done} 面・測れなかった盤 {skipped} 面。"),
    "lift": ("昇降機を{verb}ています", "{label}"),
    "idle": ("待機中", "次の指示を待っています。"),
}

VISION_STEPS = {"RAISING": "raise", "SCANNING": "scan", "ESTIMATING": "estimate"}
PHASE_SCENES = {
    "REENTRY": "reentry",
    "SELECT": "select",
    "LOWER": "lower",
    "GOAL": "goal",
    "RECHECK": "recheck",
    "AT_PANEL": "measure",
    "FINISH": "finish",
}

SKIP_REASONS = {
    "no_path": "通れる道が見つかりませんでした。",
    "stand_blocked": "盤の前に立てる場所がありませんでした。",
    "top_not_found": "天面が見つかりませんでした。",
}
SKIP_REASON_DEFAULT = "条件がそろいませんでした。"


def panel_label(panel_id: Optional[str]) -> str:
    """`P002` → `盤 2`。数字が無ければそのまま。"""
    if not panel_id:
        return "盤"
    m = re.search(r"(\d+)", panel_id)
    return f"盤 {int(m.group(1))}" if m else str(panel_id)


def skip_reason_text(reason: Optional[str]) -> str:
    return SKIP_REASONS.get(reason or "", SKIP_REASON_DEFAULT)


def _fresh(state: Dict[str, Any], fresh: Dict[str, bool], key: str) -> Optional[Dict[str, Any]]:
    """古い区分は無いものとして扱う（詳細設計 §3 鮮度）。"""
    if not fresh.get(key, False):
        return None
    return state.get(key)


def _source_of(section: str) -> str:
    return {
        "robot": "th", "pose": "th", "map": "th",
        "measure": "fk", "layout": "fk", "results": "fk",
        "vision": "ss", "lift": "lift",
    }.get(section, section)


def decide(state: Dict[str, Any], fresh: Dict[str, bool]) -> Dict[str, Any]:
    """場面を決める。

    state: 区分名 → 値（`robot`・`measure`・`vision`・`lift`・`results` …）
    fresh: 情報源名（`th`・`fk`・`ss`・`lift`）→ 新しいか
    """
    sec_fresh = {s: fresh.get(_source_of(s), False) for s in state}
    robot = _fresh(state, sec_fresh, "robot")
    measure = _fresh(state, sec_fresh, "measure") or {}
    vision = _fresh(state, sec_fresh, "vision") or {}
    lift = _fresh(state, sec_fresh, "lift") or {}
    results = state.get("results") or []

    phase = (measure.get("phase") or "").upper()
    panel = measure.get("panel_id") or None

    key = _decide_key(robot, phase, vision, lift)
    title_t, detail_t = SCENES[key]
    done = sum(1 for r in results if r.get("result") == "DONE")
    skipped = sum(1 for r in results if r.get("result") == "SKIPPED")
    lift_dir = lift.get("dir")
    fmt = {
        "panel": panel_label(panel),
        "done": done,
        "skipped": skipped,
        "verb": "上げ" if lift_dir == "up" else "下げ",
        "label": lift.get("busy_label") or "",
    }
    return {
        "key": key,
        "title": title_t.format(**fmt),
        "detail": detail_t.format(**fmt),
        "panel": panel if key in ("goal", "recheck", "measure") else None,
    }


def _decide_key(robot, phase: str, vision: Dict[str, Any], lift: Dict[str, Any]) -> str:
    if robot is None:
        return "offline"
    if robot.get("estop"):
        return "estop"
    faults = robot.get("faults") or []
    if phase == "HALTED" or any(f.get("severity") == "CRITICAL" for f in faults):
        return "halted"
    if phase == "PAUSED":
        return "paused"
    if phase == "REENTRY":
        return "reentry"

    surveying = phase in ("PREPARE", "SURVEY") or (
        phase in ("", "IDLE") and (vision.get("phase") or "").upper() == "RUNNING"
    )
    if surveying:
        step = VISION_STEPS.get((vision.get("step") or "").upper())
        if step and (vision.get("phase") or "").upper() == "RUNNING":
            return step
        if phase in ("PREPARE", "SURVEY"):
            return "survey"
    if phase in PHASE_SCENES:
        return PHASE_SCENES[phase]
    if lift.get("dir") in ("up", "down"):
        return "lift"
    return "idle"
