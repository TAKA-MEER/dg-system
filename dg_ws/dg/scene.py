"""いまの様子から「場面」を決める（詳細設計 §4）。純関数。

観客・お客様向けの文言はこのファイルの表にだけ置く（表示側に持たない）。
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

# (key, 題, 説明)。題の {panel} は「N番の盤」に置き換える（2026-12-12 ユーザー決定。読み上げと揃える）。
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
    "goal": ("{panel}へ向かっています", "地図を作りながら、盤の前まで自分で走ります。"),
    "recheck": ("{panel}の位置を確かめています", "盤の前でもう一度カメラで見て、位置を合わせます。"),
    "measure": ("{panel}を測定しています", "測定器を盤の天面に垂直に押し当てます。"),
    "finish": ("測定が終わりました", "測った盤 {done} 面・測れなかった盤 {skipped} 面。"),
    "lift": ("昇降機を{verb}ています", "{label}"),
    "idle": ("待機中", "次の指示を待っています。"),
    # 自律測定以外（デザイン仕様書 §2.1 の後半の表。案 DG-O17）
    "manual": ("操作して走らせています", "コントローラで、ロボットを動かしています。"),
    "follow": ("人について走っています", "前を歩く人を見分けて、後ろをついて走ります。"),
    "replay": ("覚えた道を走っています", "前に走らせた道を、自分でたどります。"),
    "panel_nav": ("{panel}へ向かっています", "前日に作った地図をたよりに、盤の前まで自分で走ります。"),
    "at_panel": ("{panel}の前に着きました", "盤の前で止まり、次の作業を待っています。"),
    "home": ("待機場所へ戻っています", "決めておいた待機場所まで、自分で走ります。"),
    "summon": ("呼ばれた場所へ向かっています", "指定された場所まで、自分で走ります。"),
    "camera_view": ("カメラで盤の上を見ています", "画面でカメラを動かし、盤の上を確かめています。"),
    "arm_manual": ("操作して測定しています", "画面で、昇降機と測定のアームを動かしています。"),
    "remap": ("会場の地図を作り直しています", "地図が使えなくなったので、その場で会場の地図と盤の位置を覚え直します。"),
    # お立会の測定の流れ（fk の測定機能が腕を動かす）を 4 つに言い分ける（デザイン §2.1。案 DG-O25）
    "witness_prep": ("{panel}を測る準備をしています", "アームを起こしても周りに当たらないか確かめます。"),
    "witness_deploy": ("測定のアームを起こしています", "盤に当たらないよう横を向いて昇降機を上げ、アームを起こします。"),
    "witness_measure": ("{panel}を測定しています", "盤の方へ向き直り、距離を測りながら測定器を天面に近づけます。"),
    "witness_stow": ("測定のアームをしまっています", "横を向いてアームをたたみ、昇降機を下げます。"),
}

# th のモード → 場面（デザイン §2.1 の後半）。ESTOP・CARRY は前のモードで見る
TH_MODE_SCENES = {
    "MANUAL": "manual", "TEACH_MANUAL": "manual",
    "FOLLOW": "follow", "TEACH_FOLLOW": "follow",
    "REPLAY": "replay",
    "PANEL_NAV": "panel_nav", "AT_PANEL": "at_panel",
    "HOME_NAV": "home", "SUMMON": "summon",
}
# fk のお立会の流れ（fk witness.py）の段 → 場面（デザイン §2.1 の 4 つの言い分け）
WITNESS_IDLE = ("", "IDLE", "DONE")
WITNESS_SCENES = {
    "CLEAR_SIDE": "witness_prep",
    "TURN_OUT": "witness_deploy", "LIFT_UP": "witness_deploy", "CHECK_DEPLOY": "witness_deploy",
    "DEPLOY": "witness_deploy",
    "TURN_FRONT": "witness_measure", "MEASURE": "witness_measure",
    "TURN_BACK": "witness_stow", "CHECK_STOW": "witness_stow", "STOW": "witness_stow",
    "STOW_CONFIRM": "witness_stow", "TURN_HOME": "witness_stow", "LIFT_HOME": "witness_stow",
}
# 知らない段（fk が段を足した）は、題を盤の名前だけにした「準備」に寄せず、測定の流れとして出す
WITNESS_UNKNOWN = "witness_measure"
PANEL_SCENES = ("goal", "recheck", "measure", "panel_nav", "at_panel", "witness_prep", "witness_measure")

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


def panel_name(n: int) -> str:
    """盤の番号 → 「N番の盤」（2026-12-12 ユーザー決定。耳で聞き取れる呼び方に字幕も揃える）。"""
    return f"{n}番の盤"


def panel_label(panel_id: Optional[str]) -> str:
    """`P002` → `2番の盤`。数字が無ければそのまま。"""
    if not panel_id:
        return "盤"
    n = panel_number(panel_id)
    return panel_name(n) if n is not None else str(panel_id)


def panel_number(text: Optional[str]) -> Optional[int]:
    """`P002`・`2番の盤` → 2。数字が無ければ None。"""
    m = re.search(r"(\d+)", text or "")
    return int(m.group(1)) if m else None


# --- 読み上げ（2026-12-12 ユーザー決定。DG-O5 を「出す」に。/stage で鳴らす。声は VOICEVOX Nemo） ---
# 文は字幕と同じ時機に言う。耳で分かるよう、画面の題より少し言い足してある。
# 主語「人が」は言わない・書かない。主語の無い操作は人の操作とみなす（2026-12-12 ユーザー決定）。
# {panel} は「N番の盤」。番号ごとに 1〜VOICE_PANELS の音をまるごと作る（つなぎ合わせない）。
# 番号が分からない・VOICE_PANELS を超えるときは「盤」で言う（`_x` の音）。
VOICE_PANELS = 10
VOICES: Dict[str, str] = {
    "estop": "非常停止ボタンで止めました",
    "halted": "安全のため、止まっています",
    "paused": "人の操作で、一時停止しています",
    "reentry": "止まったところから、作業に戻ります",
    "raise": "カメラを持ち上げて、盤の上を見渡します",
    "scan": "カメラを回して、配電盤を探しています",
    "estimate": "見つけた盤の、位置と向きを計算しています",
    "survey": "測る盤を探して、周りを調べています",
    "select": "測る盤を選んでいます",
    "lower": "安全に走るため、昇降機を下げます",
    "goal": "地図を作りながら、{panel}へ向かいます",
    "recheck": "盤の位置を、カメラで確かめ直します",
    "measure": "測定器を、盤の天面に当てています",
    "finish": "測定がすべて終わりました",
    "lift_up": "昇降機を上げています",
    "lift_down": "昇降機を下げています",
    "idle": "次の指示を待っています",
    "manual": "コントローラで動かしています",
    "follow": "前を歩く人について走ります",
    "replay": "覚えた道を、自分でたどります",
    "panel_nav": "{panel}へ向かいます",
    "at_panel": "{panel}の前に着きました",
    "home": "待機場所へ戻ります",
    "summon": "呼ばれた場所へ向かいます",
    "camera_view": "カメラで、盤の上を確かめています",
    "arm_manual": "画面で、測定のアームを動かしています",
    "remap": "会場の地図を作り直します",
    "witness_prep": "アームを起こしても当たらないか、確かめます",
    "witness_deploy": "測定のアームを起こします",
    "witness_measure": "{panel}を測っています",
    "witness_stow": "測定のアームをしまいます",
    # 場面以外の出来事（narrator.py）
    "link_on": "ロボットとつながりました",
    "link_off": "ロボットとの接続が切れました",
    "found": "盤を{count}面見つけました",
    "done": "{panel}の測定が終わりました",
    "skipped": "{panel}は、今回は測れませんでした",
}
# 鳴っている途中でも割り込む音（ほかは鳴り終えてから、溜まったうち最新の 1 つだけ言う）
VOICE_URGENT = ("estop", "halted", "link_off")


def _voice_variant(key: str, n: Optional[int]) -> Optional[str]:
    if key not in VOICES:
        return None
    if "{panel}" not in VOICES[key] and "{count}" not in VOICES[key]:
        return key
    if n is not None and 1 <= n <= VOICE_PANELS:
        return f"{key}_{n}"
    return f"{key}_x"


def voice_id(key: str, panel_no: Optional[int] = None) -> Optional[str]:
    """読み上げの音の名前（`goal_2`・`estop` …）。読み上げない出来事は None。"""
    return _voice_variant(key, panel_no)


def voice_clips() -> Dict[str, str]:
    """作る音の全部（名前 → 読み上げる文）。scripts/gen_voice.py と /voice/manifest.json が使う。"""
    out: Dict[str, str] = {}
    for key, text in VOICES.items():
        if "{panel}" in text or "{count}" in text:
            for n in range(1, VOICE_PANELS + 1):
                out[f"{key}_{n}"] = text.format(panel=panel_name(n), count=n)
            # 番号が分からない・多すぎるとき
            out[f"{key}_x"] = "盤を見つけました" if key == "found" else text.format(panel="盤", count="")
        else:
            out[key] = text
    return out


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
        "vision": "ss", "lift": "lift", "camera_pose": "cam_state", "witness": "witness",
    }.get(section, section)


def decide(state: Dict[str, Any], fresh: Dict[str, bool], goal: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """場面を決める。

    state: 区分名 → 値（`robot`・`measure`・`vision`・`lift`・`results` …）
    fresh: 情報源名（`th`・`fk`・`ss`・`lift`）→ 新しいか
    goal: 決めた行き先（derive.resolve_goal）。th の試験の流れで盤の名前に使う
    """
    sec_fresh = {s: fresh.get(_source_of(s), False) for s in state}
    robot = _fresh(state, sec_fresh, "robot")
    measure = _fresh(state, sec_fresh, "measure") or {}
    vision = _fresh(state, sec_fresh, "vision") or {}
    lift = _fresh(state, sec_fresh, "lift") or {}
    camera = _fresh(state, sec_fresh, "camera_pose") or {}
    witness = _fresh(state, sec_fresh, "witness") or {}
    results = state.get("results") or []

    phase = (measure.get("phase") or "").upper()
    key = _decide_key(robot, phase, vision, lift, camera, witness)

    # 盤の名前: 自律測定は fk の panel_id、th の試験の流れ・お立会は th の行き先（derive）
    if phase not in ("", "IDLE"):
        panel = measure.get("panel_id") or None
        name = panel_label(panel) if panel else None
    else:
        panel = (goal or {}).get("panel_id") if (goal or {}).get("kind") == "panel" else None
        name = (goal or {}).get("name") if (goal or {}).get("kind") == "panel" else None
    title_t, detail_t = SCENES[key]
    done = sum(1 for r in results if r.get("result") == "DONE")
    skipped = sum(1 for r in results if r.get("result") == "SKIPPED")
    lift_dir = lift.get("dir")
    fmt = {
        "panel": name or "盤",
        "done": done,
        "skipped": skipped,
        "verb": "上げ" if lift_dir == "up" else "下げ",
        "label": lift.get("busy_label") or "",
    }
    title = title_t.format(**fmt)
    vkey = f"lift_{'up' if lift_dir == 'up' else 'down'}" if key == "lift" else key
    return {
        "key": key,
        "title": title,
        "detail": detail_t.format(**fmt),
        "panel": panel if key in PANEL_SCENES else None,
        "voice": voice_id(vkey, panel_number(name)),
    }


def _th_mode(robot: Dict[str, Any]) -> str:
    mode = robot.get("mode") or ""
    return (robot.get("prev_mode") or "") if mode in ("ESTOP", "CARRY") else mode


def _decide_key(robot, phase: str, vision: Dict[str, Any], lift: Dict[str, Any],
                camera: Optional[Dict[str, Any]] = None, witness: Optional[Dict[str, Any]] = None) -> str:
    camera = camera or {}
    witness = witness or {}
    wphase = (witness.get("phase") or "").upper()
    if robot is None:
        return "offline"
    if robot.get("estop"):
        return "estop"
    # th の ESTOP はボタンが離れても戻すまで続く。ボタン起因でなければ重大フォルトで th が止めた（th SystemState）
    if (robot.get("mode") or "") == "ESTOP":
        return "estop" if robot.get("estop_from_ui") else "halted"
    faults = robot.get("faults") or []
    th_paused = (robot.get("state") or "").upper() == "PAUSE"
    if (phase == "HALTED" or wphase == "HALT" or any(f.get("severity") == "CRITICAL" for f in faults)
            or (th_paused and robot.get("pause_reason") == "fault")):
        return "halted"
    if phase == "PAUSED" or th_paused:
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

    # お立会の測定（fk のお立会の流れが動いている間。盤の前で天面の中央 1 点を測る）
    if wphase not in WITNESS_IDLE:
        return WITNESS_SCENES.get(wphase, WITNESS_UNKNOWN)
    mode = _th_mode(robot)
    state = (robot.get("state") or "").upper()
    if mode == "PREP" and state != "RETURN":
        return "remap"  # 実演では試験準備はやり直しのときだけ（spec §1.1。DG-O26）
    if mode in ("PANEL_NAV", "HOME_NAV", "SUMMON", "MANUAL", "TEACH_MANUAL", "FOLLOW", "TEACH_FOLLOW", "REPLAY") \
            or (mode == "PREP" and state == "RETURN"):
        return TH_MODE_SCENES.get(mode, "home")
    # 測定機能の流れの外で腕が出ている＝人が画面で腕を動かした（hve の昇降部が知る腕の出入りで見る）。
    # 格納位置のスイッチが無い間（fk W-4）は、人が確かめるまで昇降部は「出ている」と出す。fk が格納の確かめの
    # ボタンを出している（腕が止まり、角度が格納位置）なら出ていない（詳細設計 §2 15b2）
    if lift.get("arm_out") and not witness.get("show_stow_confirm"):
        return "arm_manual"
    # 盤の前・待機中に、人が画面でカメラを動かしている
    if camera.get("operator") == "human":
        return "camera_view"
    if lift.get("dir") in ("up", "down"):
        return "lift"
    if mode == "AT_PANEL":
        return "at_panel"
    return "idle"


# --- 測定の工程のカード（デザイン §3.8「測定の工程」「測定の工程のカード」） ---
# (段, 細かい段, 細かい段を開く段の番号)
PROC_FLOWS = {
    # 自律測定の 7 段
    "auto": (("盤へ向かう", "位置を確かめる", "カメラを上げる", "盤を探す", "配置を計算する", "測定する", "昇降機を下げる"),
             ("アームを起こす", "押し当てる", "戻す", "たたむ"), 5),
    # お立会試験を模した実演の 5 段（案。2026-12-09）。測定器の先端はまだ上下しないので「近づける」
    "witness": (("盤へ向かう", "盤の前に着く", "カメラで見る", "測定する", "待機場所へ戻る"),
                ("アームを起こす", "近づける", "アームをしまう"), 3),
}
