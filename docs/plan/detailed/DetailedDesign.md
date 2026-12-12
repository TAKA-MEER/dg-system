# 詳細設計書

[プログラム仕様書](../spec/Spec.md) をどう実装するか（見た目は [デザイン仕様書](../spec/Spec-design.md)）。**関連システムの名前は写しの正ではない**（正は相手の文書とコード。§2 の出典を見る）。

---

## 1. 構成

```
                    ┌──────────────── dg_collector（1 プロセス・コンテナ dg_robot） ────────────────┐
 th / fk / ss ─ROS 2─▶ sources/ros.py ─┐                                                              │
 hve 昇降部 ──WS────▶ sources/hve_lift.py ┼─▶ Hub（いまの様子）─▶ scene.py（場面）─▶ narrator.py（字幕）│
 hve カメラ ──MJPEG──▶ mjpeg.py（中継）   │        │                                                    │
 （開発・リハーサル） sources/fake.py ────┘        ▼                                                    │
                                            server.py（aiohttp）  /ws ・ /map.png ・ /camera.mjpg     │
                    └──────────────────────────────┬───────────────────────────────────────────────┘
                                                   ▼  ブラウザ（読むだけ）
                                  /stage（大画面） /guide（お立会） /caption（テロップ）
```

- **情報収集系＝`dg_collector` 1 つ**（spec `DG-D1`）。表示はすべてブラウザのページで、`/ws` から同じ「いまの様子」を受ける。
  表示を足すときは `web/` にページを足すだけで、収集系は変えない。
- **情報源（source）は差し替えられる。**実機は `ros` ＋ `hve_lift` ＋カメラの中継、機材が無いときは `fake`（筋書きを再生する）。
  どの情報源も `Hub.update(区分, 値)` を呼ぶだけで、Hub 以降は情報源を知らない。
- **読むだけ**（spec `DG-P1`）: ROS 2 は購読だけでパブリッシャ・サービスクライアント・アクションクライアントを作らない。
  昇降部へは `hello` の `role: "observe"` だけを送り、`hold`・`goto` は送らない。表示から `/ws` に来たものは捨てる。

## 2. 読むもの（出典）

**実機に繋ぐための読み方（QoS・行き先・開いている画面・繋がない相手・繋ぐ順番・負荷の測り方）は [DetailedDesign-real.md](DetailedDesign-real.md)（2026-12-09。案）が正。**下の表は 2026-12-02 の初版で、そちらと食い違うところは [-real](DetailedDesign-real.md) に従う（とくに `AutoState.goal_*` は fk の型に無い・`MeasureStatus` は th に入った・`/system/state` は transient_local）。

| 区分 | 相手 | 読むもの | 出典 |
| --- | --- | --- | --- |
| `robot` | th | `/system/state`（`th_system_msgs/SystemState`: `mode`・`state`・`estop_ui`・`estop_hw`） | th `DetailedDesign-names.md` §5.1 |
| `robot` | th | `/safety/active_faults`（`ActiveFaults`: `types`・`severities`） | 同上 |
| `pose` | th | `/measure/status`（`MeasureStatus`: `pose_valid`・`x`・`y`・`yaw`。map フレーム） | th `DetailedDesign-measure.md` §3.3 |
| `pose`（代わり） | th | TF `map` → `base_link`（5 Hz）。**`/measure/status` が 1 s 来ていない間だけ**使う。**`MeasureStatus` は 2026-12-02 時点で th の型（`th_system_msgs`）にまだ無い**（th の文書では案） | th `th_ws` の設定（`base_link`） |
| `map` | th | `/map`（`nav_msgs/OccupancyGrid`。transient_local） | 同上 §2 |
| `measure` | fk | `/fk/auto/state`（`fk_msgs/AutoState`: `phase`・`panel_id`・`queue`・`side`・`halt_reason`・`goal_*`） | fk `DetailedDesign-names.md` §3・§4 |
| `layout` | fk | `/fk/auto/layout`（`Layout.panels`: `panel_id`・`x`・`y`・`front_yaw`・`width_m`・`depth_m`） | 同上 |
| `results` | fk | `/fk/auto/results`（`PanelResults.results`: `panel_id`・`result`・`reason`・`side`） | 同上 |
| `vision` | ss | `/ss/locate/status`（`LocatorStatus.phase`: `IDLE`/`RUNNING`/`CLEANING`） | ss `DetailedDesign-names.md` §3 |
| `vision` | ss | `/ss/locate/panels/_action/feedback`（feedback の `phase`: `RAISING`/`SCANNING`/`ESTIMATING`） | 同上 |
| `lift` | hve 昇降部 | WS `/ws/module` の `state`（`height_mm`・`dir`・`bottom`・`owner_name`・`owner_operator`・`modules[].busy_label`・`goto`） | hve `DetailedDesign-protocol.md` §2.2・`-protocol-modules.md` §3 |
| （映像） | hve カメラ | HTTP `:8080/stream`（MJPEG） | hve `DetailedDesign-protocol.md` §1 |

- **型が取り込めない相手は購読しない**（例: `fk_msgs` が無い）。起動は続け、その区分は「接続待ち」のまま（spec `DG-P3`）。
- **フィールドは `getattr` で既定値つきで読む。**相手の型に足し引きがあっても落ちない。
- **同じ PC の別コンテナから th を購読するには UDP だけの FastDDS のプロファイルが要る**（fk-system `CLAUDE.md` の記録。th `th_ws/scripts/vibe_measure/fastdds_udp.xml` を `FASTRTPS_DEFAULT_PROFILES_FILE` で渡す）。

## 3. いまの様子（`/ws` で配るもの）

UTF-8 の JSON テキスト。1 フレーム 1 メッセージ、`t` で種類を分ける。

```json
{"t":"snapshot","seq":120,"time":1764660000.5,
 "scene":{"key":"goal","title":"盤 2 へ向かっています","detail":"地図を作りながら、盤の前まで自分で走ります。","panel":"P002"},
 "sources":{"th":{"ok":true,"age_s":0.1},"fk":{"ok":true,"age_s":0.3},"ss":{"ok":false,"age_s":null},"lift":{"ok":true,"age_s":0.1},"camera":{"ok":true,"age_s":0.2}},
 "robot":{"mode":"AUTO_MEASURE","state":"RUNNING","estop":false,"faults":[]},
 "pose":{"x":1.2,"y":0.4,"yaw":0.3},
 "map":{"version":3,"width":200,"height":150,"resolution":0.05,"origin_x":-2.0,"origin_y":-3.0},
 "lift":{"height_mm":0,"dir":null,"bottom":true,"owner_name":null,"busy_label":null},
 "measure":{"phase":"GOAL","panel_id":"P002","queue":["P003"],"side":"front","halt_reason":"","goal":{"x":1.8,"y":0.9,"yaw":1.57}},
 "layout":{"panels":[{"id":"P001","label":"盤 1","x":2.0,"y":1.0,"yaw":1.57,"width":0.7,"depth":0.86}]},
 "results":[{"panel_id":"P001","label":"盤 1","result":"DONE","reason":"","reason_text":""}],
 "vision":{"phase":"IDLE","step":null}}
```

```json
{"t":"event","id":42,"time":1764660001.0,"kind":"scene","text":"2番の盤へ向かっています","voice":"goal_2"}
```

| 種類 | いつ | 中身 |
| --- | --- | --- |
| `snapshot` | 繋いだ直後と、変わったとき（`broadcast_hz` で間引く）。変わらなくても `keepalive_s` ごと（鮮度の表示のため） | 上の形。区分は届いていなければ `null` |
| `event` | 字幕を出すとき（§5） | `kind`（`scene`/`found`/`done`/`skipped`/`link`）・`text`・`voice`（読み上げの音の名前。§5.1。言わないものは `null`） |
| `history` | 繋いだ直後に 1 回 | `events`（直近 `history_size` 件） |

- **地図は `/ws` に載せない。**`map.version` が変わったら、表示が `GET /map.png?v=<version>` で取り直す（灰色の PNG。未知 205・空き 255・占有 0。上下を返して画像の上が地図の +y）。
- **鮮度**: 区分ごとに最後に受けた時刻を持ち、`stale_s`（既定 3 s。地図は対象外）を過ぎたら `ok: false`。古い区分の値は消さないが、場面の判定では無いものとして扱う（spec `DG-P3`）。相手が途切れてから戻ったときも、**途切れる前に受けた区分は同じ相手から新しく届くまで判定に使わない**（th を起こし直した直後に前のモードを出さない。2026-12-10 th の sim で見た）。

## 4. 場面の決め方（`scene.py`。純関数）

上から順に当てはめ、最初に当たったものにする。**古い区分は無いものとして判定する。**

| # | 条件 | `key` | 題（`title`） | 説明（`detail`） |
| --- | --- | --- | --- | --- |
| 1 | th が無い | `offline` | 準備中 | ロボットとの接続を待っています。 |
| 2 | `robot.estop`（ボタンが押されている）、または th のモードが `ESTOP` で `estop_from_ui`（UI のボタンで止めて、まだ戻していない） | `estop` | 非常停止中 | 非常停止ボタンで止めています。 |
| 3 | 測定の段が `HALTED`、または重大（`CRITICAL`）な異常、または th のモードが `ESTOP` でボタン起因でない（重大フォルトで th が止めた。2026-12-10 実機で `mode: ESTOP`・ボタンの印が両方 false・`speed_limit: stop` を見た。前は `prev_mode` の `MANUAL` で「人が操作して走らせています」と出ていた） | `halted` | 安全のため止まっています | 安全を確かめるまで、作業を止めています。 |
| 4 | 測定の段が `PAUSED` | `paused` | 一時停止中 | 人の操作で止めています。 |
| 5 | 段 `REENTRY` | `reentry` | 作業に戻る準備をしています | 中断したところから作業に戻ります。 |
| 6 | 段 `PREPARE` か `SURVEY`、または段が無く画像認識が `RUNNING` で、画像認識の途中経過が `RAISING` | `raise` | カメラを上げています | 配電盤の上を見渡すため、昇降機でカメラを持ち上げています。 |
| 7 | 同上で `SCANNING` | `scan` | 配電盤を探しています | カメラを回して、天板の四隅にある吊り金具を探しています。 |
| 8 | 同上で `ESTIMATING` | `estimate` | 配置を計算しています | 見つけた金具から、盤の位置と向きを割り出しています。 |
| 9 | 段 `PREPARE`・`SURVEY`（上に当たらない） | `survey` | 周りを調べています | 測る盤を見つけるため、周りを調べています。 |
| 10 | 段 `SELECT` | `select` | 測る盤を選んでいます | 見つけた盤の配置図から、測る盤を選びます。 |
| 11 | 段 `LOWER` | `lower` | 昇降機を下げています | 安全に走るため、昇降機をいちばん下まで下げます。 |
| 12 | 段 `GOAL` | `goal` | {盤} へ向かっています | 地図を作りながら、盤の前まで自分で走ります。 |
| 13 | 段 `RECHECK` | `recheck` | {盤} の位置を確かめています | 盤の前でもう一度カメラで見て、位置を合わせます。 |
| 14 | 段 `AT_PANEL` | `measure` | {盤} を測定しています | 測定器を盤の天面に垂直に押し当てます。 |
| 15 | 段 `FINISH` | `finish` | 測定が終わりました | 測った盤 N 面・測れなかった盤 M 面。 |
| 16 | 昇降機が動いている（`dir` が `up`/`down`） | `lift` | 昇降機を{上げ／下げ}ています | （`busy_label` があればそれ） |
| 17 | それ以外 | `idle` | 待機中 | 次の指示を待っています。 |

- **{盤}** は `panel_id` の数字から「盤 N」（`P002` → 盤 2）。数字が無ければ `panel_id` のまま。
- 軽い異常（`RECOVERABLE`）は場面を変えない（表示側で小さな印だけ）。異常の種類は出さない（spec `DG-O6` の暫定）。
- 文言の正は [デザイン仕様書](../spec/Spec-design.md) §2.1（`DG-O3` が決まるまでの暫定）。**文言は `scene.py` の表 1 か所にだけ置く**（表示側に持たない）。

**お立会試験を模した実演の場面（2026-12-09 `DG-D16`。文言はデザイン §2.1 の後半の表〔案〕）。**上の表の 15 と 16 の間に、次の順で入る。th の `PAUSE` は 4（`pause_reason` が `fault` なら 3）、fk のお立会の流れの `HALT` は 3 に入る。ESTOP・CARRY の間は前のモード（`prev_mode`）で見る。

| # | 条件 | `key` | 題 |
| --- | --- | --- | --- |
| 15a | fk のお立会の流れ（`witness.phase`）が `IDLE`・`DONE` 以外。段を 4 つに言い分ける: `CLEAR_SIDE` → `witness_prep`／`TURN_OUT`・`LIFT_UP`・`CHECK_DEPLOY`・`DEPLOY` → `witness_deploy`／`TURN_FRONT`・`MEASURE` → `witness_measure`／`TURN_BACK`・`CHECK_STOW`・`STOW`・`STOW_CONFIRM`・`TURN_HOME`・`LIFT_HOME` → `witness_stow`。知らない段は `witness_measure` | `witness_*` | {盤} を測る準備をしています／測定の腕を起こしています／{盤} を測定しています／測定の腕をしまっています |
| 15a2 | th のモードが `PREP`（`RETURN` 以外。実演では試験準備のやり直しのときだけ。spec §1.1） | `remap` | 会場の地図を作り直しています |
| 15b | th のモードが `PANEL_NAV`／`HOME_NAV`（`PREP` の `RETURN` も）／`SUMMON`／`MANUAL`・`TEACH_MANUAL`／`FOLLOW`・`TEACH_FOLLOW`／`REPLAY` | `panel_nav`／`home`／`summon`／`manual`／`follow`／`replay` | {盤} へ向かっています ほか |
| 15b2 | お立会の流れの外で、昇降部が腕が出ている（`lift.arm_out`）と言っている（人が画面で腕を動かした。fk の腕の操作の持ち主は読めないので、腕の出入りで見る）。**ただし fk が格納の確かめのボタンを出している（`witness.show_stow_confirm`）間は出ていないとみなす**（格納位置のスイッチが無い間〔fk W-4〕、腕の制御器は人が確かめるまで `out` を「分からない」で送り、昇降部は「出ている」と同じに出す。ボタンは腕が止まっていて角度が格納位置のときだけ出る。2026-12-12 実機で見つけた） | `arm_manual` | 人が操作して測定しています |
| 15c | カメラモジュールの持ち主が人（`operator == human`） | `camera_view` | カメラで盤の上を見ています |
| 16 | 昇降機が動いている | `lift` | （上の表のまま） |
| 16a | th のモードが `AT_PANEL` | `at_panel` | {盤} の前に着きました |

- **区切り（`stage.section`。デザイン §3.8「区切りの決め方」）**は `derive.stage_view` で場面から決める: 走行 = `offline`・`idle`・`at_panel`・`goal`・`finish`・`panel_nav`・`home`・`summon`・`manual`・`follow`・`replay`・`remap`／カメラ = `recheck`・`raise`・`scan`・`estimate`・`lower`・`camera_view`・`lift`／測定 = `measure`・`arm_manual`・`witness_*`。`estop`・`halted`・`paused` は**前の区切りと寄り先のまま**（赤い枠は表示側が場面で出す）。表に無い場面（`reentry`・`survey`・`select`）も前の区切りのまま、前が無ければ開いている画面（th → 走行・hve → カメラ・fk → 測定）。
- **th の試験の流れの {盤}** は、行き先（[-real](DetailedDesign-real.md) §3）のピンを、th の盤のピンの並び（`/onsite/pins` の順。th の画面で決めた順番）で数えて「盤 N」とする（デザイン §2.1「盤は数字で呼ぶ」）。分からなければ「盤へ向かっています」（数字を出さない）。

## 5. 字幕（`narrator.py`）

| 出来事 | 文 | `kind` |
| --- | --- | --- |
| 場面が変わって `scene_settle_s`（既定 1.0 s）続いた | 場面の題 | `scene` |
| 配置図の盤が増えた | 「盤を N 面見つけました」（N は合計） | `found` |
| 結果に `DONE` が増えた | 「{盤} の測定が終わりました」 | `done` |
| 結果に `SKIPPED` が増えた | 「{盤} は今回は測れませんでした。{理由}」 | `skipped` |
| 情報源が途切れた・戻った（th のみ） | 「ロボットとの接続が切れました」／「ロボットとつながりました」 | `link` |

- **落ち着くまで出さない**: 場面は `scene_settle_s` 同じ値が続いて初めて字幕にする。同じ場面の題を `repeat_guard_s`（既定 10 s）以内に再び出さない。
- 測れなかった理由（fk `PanelResult.reason`）の言い換え（字幕だけ。声では言わない）: `no_path` 通れる道が見つかりませんでした／`stand_blocked` 盤の前に立てる場所がありませんでした／`top_not_found` 天面が見つかりませんでした／それ以外 条件がそろいませんでした。

### 5.1 読み上げ（spec §4.5・`DG-D18`）

- **文の表は `scene.py` の `VOICES`**。`{panel}` を含む文は 1〜`VOICE_PANELS`（10）番ごとに `<key>_<N>`、番号が分からない・多すぎるときは `<key>_x`（「盤」と言う）。昇降機を人が動かすのは `lift_up`／`lift_down`。`voice_clips()` が作る音の全部（106 個）を返す。
- 場面の音の名前は `decide()` の `voice`、出来事の音の名前は `narrator.py` が `event.voice` に付ける。準備中（`offline`）は言わない。
- **音を作る**: `dg_ws/scripts/gen_voice.py`（VOICEVOX Nemo Engine `http://127.0.0.1:50121`・話者 10004・話速 1.15・抑揚 0.8。th と同じ）。`web/voice/<名前>.mp3`（96 kbps）に書き、作ったときの文を `web/voice/texts.json` に残して、文が変わった音だけ作り直す。
  読み違いは `gen_voice.py` の `READINGS` でエンジンの利用者辞書に入れて直す（「天面」→テンメン）。
  エンジンは th の PC（Linux）の `~/Applications/voicevox_nemo_engine/engine/` に入れた（公式 GitHub `VOICEVOX/voicevox_nemo_engine` 0.26.0 の linux-cpu-x64。2026-12-12）。作るときだけ `nice -n 10 ./run --host 127.0.0.1 --port 50121` で起こし、済んだら止める（th の邪魔をしない。`DG-P2`）。
- **配る**: `GET /voice/manifest.json` が作ってある音の `{名前: 文}` と割り込む音（`VOICE_URGENT`）を返す。`GET /voice/<名前>.mp3` は表にある名前だけ。どちらも `Cache-Control: no-cache`（ETag で確かめ、変わっていなければ 304。作り直した音はすぐ聞ける）。
- **鳴らす**: `/stage` は開いたときに一覧の音を全部読み込んで復号しておき、`event.voice` で鳴らす。`history`（繋いだ直後の記録）は鳴らさない。ブラウザは人が 1 度触るまで音を出さないので、それまで右下のクレジットに「画面に触れると音が出ます」と添える（キオスクは Chrome の `--autoplay-policy=no-user-gesture-required` で外せる）。

## 6. 表示（`dg_ws/web/`）

| パス | 表示 | 要点 |
| --- | --- | --- |
| `/stage` | 実演発表ビュー第 2 案（デザイン §3.8・`DG-D17`） | **モックアップ `mockup/stage2.html` の写し**（2026-12-09）。見た目の部分（CSS・割り付け・3D・札・カード・背景）はそのまま、自動デモの筋書きを `/ws` の値で動かす `apply()` に替えた。区切り・寄り先・手動は `stage`、工程のカードは `proc`、題は `scene`、字幕は出来事。機体の可動部は受けた値へ寄せる: 昇降機は `lift.height_mm` を中段・上段に同じ割合で分ける（模型の伸びの範囲に収める）、カメラは `camera_pose` の `yaw_deg`（`known` のときだけ）・`pitch_deg`、腕は出ている（`witness.arm_deployed` か、`witness.show_stow_confirm` でないときの `lift.arm_out`。15b2 と同じ）なら起こす、測定器の先端は 0。地図は th の地図（空き＝白・壁＝黒い点・分からない＝淡い地に塗り替える）、無ければピン・機体・経路を囲む範囲に格子だけ。盤の印は th の盤のピン（盤の前で止まる位置。と自律の配置図の盤）に輪を描く。LiDAR は走査線と扇だけで点は出さない（点群を読まない。`DG-O7`）。アームの札は「展開／格納」の言葉だけ（2026-12-12 ユーザー決定）。映像は `/camera.mjpg` の上に照準・向きの目盛りを重ねる。**three.js 0.170・Draco・字体（BIZ UDPGothic・IBM Plex Sans。OFL）は `web/vendor/`・`web/fonts/` に置き、外の CDN を使わない**（会場でネットが無くても映る）。機体の模型 `stage2-robot.js` と案内のキャラクター `chara/` はモックアップの写し（同じかを試験で見る）。2026-12-09 デザイン 79c3ff7（`DG-O28` の答え）を写した |
| `/guide` | お立会の説明ビュー（デザイン §4・プログラム §4.3） | 場面と説明文、盤ごとの結果の表、出来事の記録。地図は小さく。縦横どちらでも崩れない |
| `/caption` | 字幕・実況テロップ（デザイン §5・プログラム §4.4） | 最新の字幕を下に大きく。`?bg=transparent` で背景を透かす（配信ソフトに重ねる）。`?lines=N` で残す行数 |

- 共通の `dg.js` が `/ws` に繋ぎ、切れたら 2 秒ごとに繋ぎ直す。**送るものは無い**（読むだけ）。
- 区分が古い・無いときは、その部分を灰色にして「接続待ち」と出す（地図・映像の枠は残す）。

## 7. 名前・ポート

| 名前 | 値 | 出どころ |
| --- | --- | --- |
| コンテナ | `dg_robot` | th `th_robot`・fk `fk_robot` に揃えた（案） |
| 表示のポート `web_port` | **8092** | th 5173・9090、fk 8091・9091 と重ならない（案） |
| 昇降部の名乗り | `{"t":"hello","name":"dg","role":"observe","operator":"auto","ceiling_sensor":false}` | hve `-protocol-modules.md` §1.1。**名前 `dg` は hve との取り決めが要る**（spec `DG-O10`） |
| `ROS_DOMAIN_ID` | 実機 10（th と同じ）／試験・sim **80** | 2026-12-09 th のユーザーが決めた（th bf47c716。th の CLAUDE.md に記録）。th のエージェント 77・fk の sim 78・th の実装管理担当の検証 79 |
| 設定ファイル | `dg_ws/config/dg.json`（実機）・`dg_ws/config/fake.json`（偽の情報源） | — |

## 8. 設定（`dg.json`）

| 鍵 | 既定 | 意味 |
| --- | --- | --- |
| `web_port` | 8092 | 表示を配るポート |
| `sources` | `["ros","hve_lift"]` | 使う情報源（`ros`・`hve_lift`・`fake`） |
| `broadcast_hz` | 5 | `snapshot` を送る上限の頻度 |
| `keepalive_s` | 1.0 | 変わらなくても送る間隔 |
| `stale_s` | 3.0 | 区分を古いとみなすまで |
| `scene_settle_s`・`repeat_guard_s` | 1.0・10.0 | §5 |
| `history_size` | 50 | 字幕の記録の件数 |
| `map_min_interval_s` | 2.0 | 地図を画像にし直す最短の間隔（spec `DG-P2`） |
| `hve_lift_url` | `ws://hve-lift.local/ws/module` | 昇降部。空なら繋がない |
| `camera_url` | 空 | カメラの MJPEG（例 `http://<カメラモジュールの IP>:8080/stream`）。空なら中継せず、映像の枠を出さない。**カメラモジュールの決まった名前は hve の文書に無い**ので、現地で IP を与える |
| `fake_speed` | 1.0 | 偽の情報源の再生の速さ |
