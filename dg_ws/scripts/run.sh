#!/bin/bash
# コンテナの中で: 兄弟リポジトリの型をビルドしてから dg を起こす。
# 型が無い相手は購読しない（その区分は「接続待ち」のまま。spec DG-P3）ので、無いものは飛ばす。
#
# 型のビルドは C++ のコンパイルで数分 1 コアを埋める。th と同じ PC なので（spec DG-P2）、
# - ビルドの結果は名前付きの volume（/root/msgs_ws）に残し、型のソースが変わっていなければビルドし直さない
# - ビルドし直すときは nice 19・1 並列で回す
set -e
source /opt/ros/humble/setup.bash
mkdir -p /root/msgs_ws/src
for d in /root/msgs_src/*/; do
  [ -f "$d/package.xml" ] && ln -sfn "$d" "/root/msgs_ws/src/$(basename "$d")"
done
if ls /root/msgs_ws/src/* >/dev/null 2>&1; then
  hash=$(cd /root/msgs_src && find -L . -type f \( -name '*.msg' -o -name '*.srv' -o -name '*.action' -o -name 'package.xml' -o -name 'CMakeLists.txt' \) -print0 \
         | sort -z | xargs -0 sha1sum | sha1sum | cut -d' ' -f1)
  if [ -f /root/msgs_ws/install/setup.bash ] && [ "$(cat /root/msgs_ws/.src_hash 2>/dev/null)" = "$hash" ]; then
    echo "型は前のビルドのまま使う（$hash）"
  else
    echo "型をビルドする（nice 19・1 並列）"
    (cd /root/msgs_ws && nice -n 19 colcon build --symlink-install --parallel-workers 1 --event-handlers console_direct- \
       >/tmp/msgs_build.log 2>&1 && echo "$hash" > /root/msgs_ws/.src_hash) \
      || { echo "型のビルドに失敗（/tmp/msgs_build.log）。型なしで起こす"; }
  fi
  [ -f /root/msgs_ws/install/setup.bash ] && source /root/msgs_ws/install/setup.bash
fi
cd /root/dg_ws
exec python3 -m dg --config "${DG_CONFIG:-config/dg.json}" "$@"
