#!/bin/bash
# dg を 1 行で起こす。
#
#   ./start.sh              偽の情報源（自律測定の筋書き）で起こし、ブラウザを開く
#   ./start.sh witness      偽の情報源（お立会試験を模した筋書き。DG-D16）
#   ./start.sh real         実機（th と同じ PC）。コンテナ dg_robot を裏で起こす
#   ./start.sh stop         実機のコンテナ dg_robot を止める
#   ./start.sh logs         実機のコンテナ dg_robot のログを追う
#   ./start.sh test         試験
#   ./start.sh -f <モード>  ポートが使われていたら、聞かずに使っている側を止めて起こす
#
# 偽の情報源（実機の代わりに筋書きを流す）のときは、初回だけ .venv を作って依存を入れる。
# ポートが使われていたら、使っている側（実機の dg_robot・別の dg など）を示し、止めて上書きするか聞く。
# 環境変数 DG_PORT でポートを変える（既定 8092）。DG_NO_BROWSER=1 でブラウザを開かない。DG_FORCE=1 は -f と同じ。
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
WS="$ROOT/dg_ws"
PORT="${DG_PORT:-8092}"
FORCE="${DG_FORCE:-}"
if [ "$1" = "-f" ] || [ "$1" = "--force" ]; then FORCE=1; shift; fi
MODE="${1:-fake}"
[ $# -gt 0 ] && shift

if [ -x "$ROOT/.venv/Scripts/python" ]; then PY="$ROOT/.venv/Scripts/python"; else PY="$ROOT/.venv/bin/python"; fi

ensure_venv() {
  if [ ! -x "$PY" ]; then
    echo "初回: .venv を作って依存を入れる"
    python3 -m venv "$ROOT/.venv"
    if [ -x "$ROOT/.venv/Scripts/python" ]; then PY="$ROOT/.venv/Scripts/python"; else PY="$ROOT/.venv/bin/python"; fi
  fi
  if ! "$PY" -c "import aiohttp, pytest_aiohttp" >/dev/null 2>&1; then
    "$PY" -m pip install -q -r "$WS/requirements-dev.txt"
  fi
}

open_browser() {
  [ -n "$DG_NO_BROWSER" ] && return
  local url="http://localhost:$PORT/"
  (
    for _ in $(seq 1 50); do
      if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then break; fi
      sleep 0.2
    done
    if command -v xdg-open >/dev/null && [ -n "$DISPLAY$WAYLAND_DISPLAY" ]; then xdg-open "$url" >/dev/null 2>&1
    elif command -v open >/dev/null; then open "$url"
    elif command -v cmd.exe >/dev/null; then cmd.exe /c start "$url" >/dev/null 2>&1
    fi
  ) &
}

port_busy() {
  [ -n "$(ss -ltnH "sport = :$PORT" 2>/dev/null)" ]
}

confirm_stop() {  # $1: 止める相手の説明
  echo "ポート $PORT は使われている: $1" >&2
  [ -n "$FORCE" ] && return 0
  if [ ! -t 0 ]; then
    echo "止めて上書きするには ./start.sh -f $MODE（または DG_FORCE=1）で起こし直す" >&2
    exit 1
  fi
  read -r -p "止めて上書きする？ [y/N] " ans
  case "$ans" in y|Y|yes) return 0 ;; *) echo "やめた" >&2; exit 1 ;; esac
}

wait_port_free() {
  for _ in $(seq 1 50); do port_busy || return 0; sleep 0.2; done
  return 1
}

# ポートを空ける。$1=keep_robot のときは dg_robot を止めない（実機の起こし直しはコンテナを作り直すので）
free_port() {
  port_busy || return 0
  if [ "$(docker inspect -f '{{.State.Running}}' dg_robot 2>/dev/null)" = true ]; then
    # 実機の起こし直しなら、使っているのは dg_robot 自身。compose が作り直すのでそのままでよい
    [ "$1" = keep_robot ] && return 0
    confirm_stop "コンテナ dg_robot（実機の dg）"
    docker stop dg_robot >/dev/null
    wait_port_free && return 0
  fi
  local pids
  pids="$(ss -ltnpH "sport = :$PORT" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u | tr '\n' ' ')"
  if [ -z "$pids" ]; then
    port_busy || return 0
    echo "ポート $PORT を使っているプロセスが見えない（別ユーザ・root のもの）。sudo ss -ltnp で確かめて止める" >&2
    exit 1
  fi
  # shellcheck disable=SC2086
  confirm_stop "$(ps -o pid=,args= -p ${pids// /,} | sed 's/^ */pid /' | paste -sd ';' -)"
  # shellcheck disable=SC2086
  kill $pids 2>/dev/null || true
  if ! wait_port_free; then
    # shellcheck disable=SC2086
    kill -9 $pids 2>/dev/null || true
    wait_port_free || { echo "ポート $PORT が空かない" >&2; exit 1; }
  fi
  echo "止めた。ポート $PORT を使う" >&2
}

show_urls() {
  echo "  観客ビュー     http://localhost:$PORT/stage"
  echo "  説明ビュー     http://localhost:$PORT/guide"
  echo "  字幕           http://localhost:$PORT/caption"
}

case "$MODE" in
  fake|witness)
    ensure_venv
    free_port
    args=(--fake --port "$PORT")
    [ "$MODE" = witness ] && args+=(--scenario witness)
    echo "dg を偽の情報源で起こす（$MODE）。止めるには Ctrl+C"
    show_urls
    open_browser
    cd "$WS" && exec "$PY" -m dg "${args[@]}" "$@"
    ;;
  real)
    # 昇降部の場所をこの PC で引く（コンテナの中では .local を引けない）。DG_HVE_LIFT_URL を与えればそれを使う
    if [ -z "$DG_HVE_LIFT_URL" ]; then
      lift_ip="$(getent ahostsv4 hve-lift.local 2>/dev/null | awk 'NR==1{print $1}')"
      if [ -n "$lift_ip" ]; then
        export DG_HVE_LIFT_URL="ws://$lift_ip/ws/module"
        echo "昇降部 hve-lift.local → $lift_ip"
      else
        echo "昇降部 hve-lift.local の名前を引けない（電源・無線を確かめて起こし直す）。昇降部・カメラは繋がないまま起こす" >&2
      fi
    fi
    free_port keep_robot
    cd "$WS" && docker compose up -d --build
    echo "dg_robot を起こした。初回は型のビルドで数分かかる（./start.sh logs で様子を見る）"
    show_urls
    ;;
  stop)
    cd "$WS" && docker compose stop dg_robot
    ;;
  logs)
    docker logs -f --tail 100 dg_robot
    ;;
  test)
    ensure_venv
    cd "$WS" && exec "$PY" -m pytest "$@"
    ;;
  -h|--help|help)
    sed -n 2,14p "$0" | sed 's/^# \{0,1\}//'
    ;;
  *)
    echo "知らないモード: $MODE（./start.sh help）" >&2
    exit 2
    ;;
esac
