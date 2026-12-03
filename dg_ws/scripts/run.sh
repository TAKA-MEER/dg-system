#!/bin/bash
# コンテナの中で: 兄弟リポジトリの型をビルドしてから dg を起こす。
# 型が無い相手は購読しない（その区分は「接続待ち」のまま。spec DG-P3）ので、無いものは飛ばす。
set -e
source /opt/ros/humble/setup.bash
mkdir -p /root/msgs_ws/src
for d in /root/msgs_src/*/; do
  [ -f "$d/package.xml" ] && ln -sfn "$d" "/root/msgs_ws/src/$(basename "$d")"
done
if ls /root/msgs_ws/src/* >/dev/null 2>&1; then
  (cd /root/msgs_ws && colcon build --symlink-install --event-handlers console_direct- >/tmp/msgs_build.log 2>&1) \
    || { echo "型のビルドに失敗（/tmp/msgs_build.log）。型なしで起こす"; }
  [ -f /root/msgs_ws/install/setup.bash ] && source /root/msgs_ws/install/setup.bash
fi
cd /root/dg_ws
exec python3 -m dg --config "${DG_CONFIG:-config/dg.json}" "$@"
