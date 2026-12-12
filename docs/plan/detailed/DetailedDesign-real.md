# 詳細設計 — 実機との接続

[プログラム仕様書](../spec/Spec.md) §2（情報収集系）を、**本物の th・fk・ss・hve に繋いで**満たすための設計。全体の形は [DetailedDesign.md](DetailedDesign.md)。
**状態: 2026-12-09 初版。ユーザーが「この設計で進める」と決めた（2026-12-09 `DG-D15`）。**同じ日に 4 システムの担当へ申し送り、返事を §11 に記録した。「案」は仮値・相手の返事待ちのもの。

**関連システムの名前・型は写しの正ではない。**下の表は 2026-12-09 に次のコミットで読んだ（相手が進めたら読み直す）。

| 相手 | ブランチ・コミット | 読んだところ |
| --- | --- | --- |
| th-system | `main` `4b9af8c6` | `th_ws/src/th_system_msgs/msg/`・`DetailedDesign-names.md` §2・§5・`DetailedDesign-measure.md` §3・§4・`th_onsite/scripts/venue_navigator.py` |
| fk-system | `main` `fd8f211` | `fk_ws/src/fk_msgs/msg/`・`DetailedDesign-names.md` §3〜§6・`DetailedDesign-witness.md` §4 |
| ss-system | `main` `bbe10b3` | `ss_ws/src/ss_msgs/`・`DetailedDesign-names.md` §3 |
| hve-system | `main` `96fe751` | `DetailedDesign-protocol-modules.md`・`-protocol-ss.md`・`-protocol-arm.md`・`DetailedDesign.md` §2 |

---

## 0. 結論

| 項目 | 決めたこと（案） |
| --- | --- |
| 繋ぎ方 | th・fk・ss は **ROS 2（DDS）を直に購読**する。rosbridge（th 9090・fk 9091）は使わない（rosbridge は発行もできる口なので、読むだけを口の形で守れない）。hve は昇降部とカメラモジュールの WS へ **`role: observe`** で 1 本ずつ。fk のお立会は `GET /api/witness` だけ |
| 読むだけの守り方 | ①コードの形（購読・GET・`hello` だけ）②**試験で縛る**（§6。ソースを走査して、発行・サービス・アクションのクライアント・POST・`hello` 以外の送信が無いことを確かめる）③**繋がない相手を名指しで決める**（§1.3） |
| 前回（2026-12-02）からの直し | `AutoState.goal_*` は fk の型に入っていない（案のまま）→ 行き先は th の `/system/effect` から取る（§3）。`/measure/status` は th に入った → TF の代わりは保険として残す。`/system/state` は transient_local で購読し直す。開いている画面は th の `/ui/active_screen` で読める（§4） |
| 型 | **th・fk が今動いている作業ツリーの型をそのまま使う**（同じ PC で `th_robot`・`fk_robot` がビルドしている木を読み取り専用でマウントする。今の `docker-compose.yml` のまま）。版の欄（`interface_version`）を起動時に記録し、知っている版と違えば警告を出す（止めない） |
| 進め方 | fk の sim → th 実機（止めたまま）→ th 実機（走らせる）→ hve → 通しのリハーサル、の 5 段（§7）。各段で th の負荷を測る（§8） |

## 1. 構成

```
th_robot（th-system）           fk_robot（fk-system）       ss のコンテナ
  │ DDS（UDP・domain 10）          │ DDS                      │ DDS
  └──────────┬──────────────────┴──────────┬─────────────┘
             ▼ 購読だけ                        ▼ GET /api/witness（:8091。仮の流れの間だけ）
        ┌─────────────── dg_robot（network_mode: host） ───────────────┐
        │ sources/ros.py   sources/fk_witness.py                       │
        │ sources/hve_lift.py ◀─ WS（observe）── 昇降部 hve-lift :80/ws/module │
        │ sources/hve_cam.py  ◀─ WS（observe）── カメラモジュール :80/ws/module │
        │ mjpeg.py            ◀─ HTTP ────────── カメラモジュール :8080/stream  │
        │            Hub → scene → narrator → server :8092                │
        └──────────────────────────────────────────────────────────────┘
```

### 1.1 網

| 項目 | 値 | 理由・出どころ |
| --- | --- | --- |
| コンテナ | `dg_robot`・`network_mode: host` | th・fk と同じ（th `th_robot`・fk `fk_robot`） |
| `ROS_DOMAIN_ID` | 実機 10／fk の sim に繋ぐときは sim に合わせる（fk の試験 78）／dg 単独の試験・sim は 80（2026-12-09 th のユーザー決定。79 は th の実装管理担当の検証） | th `CLAUDE.md` 2026-09-23（混線） |
| FastDDS | UDP だけのプロファイル（th `th_ws/scripts/vibe_measure/fastdds_udp.xml`） | 同じ PC の別コンテナは `/dev/shm` を共有しない（fk-system の記録） |
| 昇降部の場所 | `hve_lift_url`。**設定ファイルでは空（繋がない）**。`./start.sh real` が**ホストで `hve-lift.local` を引き**、`DG_HVE_LIFT_URL=ws://<IP>/ws/module` としてコンテナに渡す（設定ファイルの値を上書きする。2026-12-11）。引けなければ昇降部・カメラは繋がないまま起こす | コンテナの中では `.local` を引けない（hve `-hardware.md` §2・fk `1ca1217` も同じ形で直した）。IP は `th-rpi-ap` の DHCP で変わるので書き込まない |
| カメラモジュールの場所 | **昇降部の `state.modules` で `name` が `hve-cam` の `ip` から作る**。`camera_host` を設定で与えたらそちらを使う | hve `-protocol-ss.md` §1.2（居場所をコードに直書きしない） |

### 1.2 読む口と本数

| 相手 | 口 | 本数 | 上限・相手の決まり | 取り決め |
| --- | --- | --- | --- | --- |
| th・fk・ss | DDS の購読 | 参加者 1 つ（ノード `dg_collector`） | — | 不要（購読は相手の動きを変えない）。**負荷は §8 で測る** |
| 昇降部 | `ws://…/ws/module` | 1 | `LIFT_MODULE_MAX_CONN` 仮 6（`hve-cam`・`fk`・`ss`・`fk-arm` で 4 本） | **了承**（hve `703479f`。`DG-D14`） |
| カメラモジュール（状態） | `ws://<cam>/ws/module` | 1 | 上限 仮 4 本（`ss` で 1 本）。超えると新しい方が閉じられるので、繋ぎ直しは 3 s あける | **了承**（同上） |
| カメラモジュール（映像） | `http://<cam>:8080/stream` | **見ている表示があるときだけ** 1 | JPEG は 1 回作って全接続に配るので UnitV2 の CPU はほぼ増えない。増えるのは無線の量（未測定） | **了承**（同上） |
| fk のお立会の流れ | `GET http://127.0.0.1:8091/api/witness` | 0.5 s ごとに 1 回 | 仮の画面（fk `W-2`。本来の画面ができたら無くなる。**形は保証されない**） | **了承**（fk 2026-12-09。`DG-D14`） |

### 1.3 繋がない相手（名指し）

**次へは繋がない。コードに URL・トピック名を書かない。**試験（§6）でこの名前が出てこないことを確かめる。

| 相手 | 理由 |
| --- | --- |
| 腕の制御器 `ws://fk-arm.local/ws/pc` | **1 本だけ受ける口**（fk `-arm.md` §13.1）。dg が先に繋ぐと fk が腕を動かせなくなる |
| 昇降部 `/ws/ui` | 画面用の口。`hello` を送ると昇降部が閉じる。`ui_clients` の数を変えると昇降部の画面の表示を変える |
| カメラモジュール `/ws`（画面用） | 画面の口は人の操作（持ち主 `ui`）として扱われる |
| th の rosbridge（9090）・fk の rosbridge（9091） | 発行できる口。DDS を直に読めば要らない |
| **`/ui/active_screen` への発行** | **th の速度上限・ゾーン・自動ブレーキを決める入力**（th names §4.1）。dg が出すと、誰も見ていない画面を「使用中」に見せて th の安全の判定を変えてしまう。購読だけする |
| `/system/trigger`・`/measure/command`・`/fk/auto/command`・`/ss/locate/panels`（ゴールの送信）・`/onsite/*` のサービス | 指示の口 |
| fk の `POST /api/witness/*` | 指示の口 |

## 2. 読むもの（区分ごと）

`読み方` の QoS は**相手の発行に合わせる**（transient_local の相手を volatile で読むと、繋いだ直後の値を受け取れない）。

### 2.1 th

| 区分 | トピック・型 | 読む欄 | QoS（相手） | 読み方 |
| --- | --- | --- | --- | --- |
| `robot` | `/system/state`（`SystemState`） | `mode`・`state`・`estop_ui`・`estop_hw`・`pause_reason`・`working`・`since` | transient_local・depth 1・reliable。10 Hz＋変化時 | 同じ QoS |
| `robot.faults` | `/safety/active_faults`（`ActiveFaults`） | `types`・`severities` | reliable | reliable・depth 5 |
| `pose` | `/measure/status`（`MeasureStatus`） | `pose_valid`・`x`・`y`・`yaw`・`map_instance_id`・`blocked`・`reentry_required`・`interface_version` | latched（th `measure_link.py`） | transient_local・depth 1。**`pose_valid` が false なら位置は「無い」**（古い位置を出し続けない） |
| `pose`（保険） | TF `map`→`base_link` | — | — | `/measure/status` が 1 s 来ない間だけ 5 Hz（前回の作りのまま）。**`measure_link` が落ちたときの保険** |
| `map` | `/map`（`OccupancyGrid`） | 全体 | transient_local・depth 1 | 前回のまま（最新だけ持ち、`map_min_interval_s` ごとに画像に） |
| `screens` | `/ui/active_screen`（`ActiveScreen`） | `screen_id`・`client_id`・`interacting`・`last_input`・受けた時刻 | reliable・depth 5・2 Hz（端末ごと） | 端末（`client_id`）ごとに最後の値を持つ。**3 s 来ない端末は消す**（§4） |
| `pins` | `/onsite/pins`（`PinList`） | `pins[].id`・`name`・`kind`（`HOME`/`PANEL`）・`pose`・`map_instance_id` | transient_local・depth 1 | 同じ QoS。待機場所・試験の盤の位置と名前 |
| `goal`（材料） | `/system/effect`（`StateEffect`） | `name == "measure_goal"` の `args_json` の `x`・`y`・`yaw` | reliable・depth 10・事象時 | **volatile なので dg が後から繋ぐと取りこぼす。**取りこぼしたら §3 の次の手で補う |
| `goal`（材料） | `/onsite/summon_goal`（`PoseStamped`） | `pose` | （venue_navigator の購読に合わせる） | 呼び寄せの行き先 |
| `goal`（材料） | `/onsite/panel_goal`（`PanelArrival`） | `panel_id`（空なら行き先なし）・`pose` | reliable・transient_local・depth 1。変わったときだけ | 試験の「盤へ」で選んだピン。**`PANEL_NAV` の間だけ中身がある**（th マージ `c6a7f7ed`。実機は th の `colcon build` し直しのあと・th R-117）。盤に着くと th は「行き先なし」を出すが th の中では残っているので、**dg は `AT_PANEL`・`ESTOP`・`CARRY` の間の「行き先なし」を捨て、着いた盤の名前を出し続ける** |
| `route` | `/plan`（`nav_msgs/Path`） | `poses` | Nav2 `planner_server` の既定（volatile） | 走る道。th は経路を 1 回計算して使い回す（venue_navigator）ので、計算したときだけ届く。**`/system/state` が走行の段を抜けたら捨てる** |
| `scan` | `/scan`（`LaserScan`） | `ranges`・角度 | SensorDataQoS（best_effort） | **`DG-O7` が決まるまで購読しない**（§5） |

### 2.2 fk

| 区分 | トピック・口 | 読む欄 | 読み方 |
| --- | --- | --- | --- |
| `measure` | `/fk/auto/state`（`AutoState`） | `phase`・`panel_id`・`queue`・`side`・`queue_side`・`halt_reason`・`gate_reason`・`goal_kind`・`reentry_required`・`lift_at_bottom`・`arm_stowed` | transient_local・depth 1・reliable（fk names §3） |
| `layout` | `/fk/auto/layout`（`Layout`） | `panels[]`（`panel_id`・`x`・`y`・`front_yaw`・`width_m`・`depth_m`・`top_height_m`・`confident`）・`survey_reason`・`unseen_from_rad`・`unseen_to_rad` | 同上 |
| `results` | `/fk/auto/results`（`PanelResults`） | `results[]`（`panel_id`・`result`・`reason`・`side`） | 同上 |
| `witness` | `GET http://127.0.0.1:8091/api/witness`（JSON） | 段・止まった理由・結果・昇降機の高さ・腕の状態（`stowed`・`deployed`・角度） | **0.5 s ごと・2 s で打ち切り。**繋がらない・404 は「無い」。fk の本来の画面ができて口が消えたら、この情報源ごと外す（仮） |

- **`AutoState.goal_*`（`goal_valid`・`goal_x`・`goal_y`・`goal_yaw`）は fk の型に無い**（fk names §4.1 で「案」）。前回の `conv_auto_state` は `goal_valid` を読んで常に `None` を返していた。**`goal` は §3 で th から取る。**fk が足したら、それを第 1 の出どころにする（`getattr` なので型が変わっても落ちない）。

### 2.3 ss

| 区分 | トピック | 読む欄 | 読み方 |
| --- | --- | --- | --- |
| `vision` | `/ss/locate/status`（`LocatorStatus`） | `phase`（`IDLE`/`RUNNING`/`CLEANING`）・`interface_version`（**`"4"`**。ss 2026-12-09。版 4 は結果に `lugs` を足しただけで、status・feedback は版 3 と同じ） | transient_local・depth 1・reliable。phase が変わるとすぐ出る |
| `vision` | `/ss/locate/panels/_action/feedback`（`LocatePanels` の feedback） | `phase`（`RAISING`/`SCANNING`/`ESTIMATING`） | reliable・volatile（rclpy の既定）。**段が変わるときに 1 回ずつしか出ない**ので、後から繋ぐとその段の値は届かない（場面は fk の段で補う）。**隠しトピックの購読はアクションのクライアントを作らない**（ss 了承） |
| `vision.lugs`（案） | 同じアクションの結果 `/ss/locate/panels/_action/get_result` | — | **読まない。**結果はサービスの応答で、読むには要求を出す必要がある（`DG-P1`）。見つけた金具は fk の `Layout` で足りる |

### 2.4 hve

| 区分 | 口 | 読む欄 | 読み方 |
| --- | --- | --- | --- |
| `lift` | 昇降部 `/ws/module` の `state` | `height_mm`・`height_ok`・`dir`・`bottom`・`owner`・`owner_name`・`owner_operator`・`modules[]`（`name`・`ip`・`busy_label`）・`goto`・**`arm`（`link`・`out`）** | `hello` `{"t":"hello","name":"dg","role":"observe","operator":"auto","ceiling_sensor":false,"fw":"…"}` だけを送る。`state` が 1.5 s 来なければ自分で閉じて 2 s 後に繋ぎ直す |
| `camera_pose` | カメラモジュール `/ws/module` の `state` | `pitch_deg`（**目標角**）・`yaw_deg`（`null` あり）・`yaw_zeroed`・`yaw_home`・`boot_id`・`owner`・`owner_name`・`owner_operator`・`power`・`io` | `hello` `{"t":"hello","name":"dg","role":"observe","operator":"auto","fw":"…"}` だけ。**`yaw_zeroed` が false・`yaw_deg` が null・`boot_id` が変わった直後は向き「不明」**（hve `H-V14`） |
| （映像） | カメラモジュール `:8080/stream` | MJPEG | 前回のまま（見ている表示があるときだけ 1 本） |

- **人が動かしているか**: 昇降部・カメラモジュールの `owner_operator` が `human`（`owner` が `ui`）なら「人」。`auto` なら `owner_name`（`fk`・`ss`・`fk-arm`）で画像認識・測定に分ける。
  - **カメラは、持ち主が無い（`owner` が `null`）のに向きが変わったら「人」とみなし、最後に変わってから 2 秒そのままにする**（`owner: ui`・`operator: human` に置き換える）。hve の画面のスティック（`look`）は持ち主を立てない（hve `app.py` の `build_module_state`。持ち主を立てるのは `hold` だけ）ので、人が動かしても `owner_operator` が出ないため（2026-12-12 実機で見つけた）。モジュールが動かすときは持ち主が出るので、持ち主が無い動きは画面（人）だけ。ピッチ（目標角）は 0.2° を超えて、ヨーは原点を取り終えている（`yaw_home == DONE`）ときだけ 0.5° を超えて変わったら数える（原点を探す間はヨーがひとりでに回る）。hve へ申し送り（[ImplementationPlan.md](../ImplementationPlan.md) §6 #2c）
- **カメラモジュールが `SAVE`（省電力）**の間は映像を止めている。映像の枠は「接続待ち」ではなく「休止中」として渡す（見せ方はデザインに返す。`DG-O23`）。

## 3. 行き先と残りの距離（`DG-O16` の答えの案）

th のモードごとに、行き先の出どころを決める。**どれも取れなければ `goal: null`**（推し量った行き先を作らない）。

| th のモード | 行き先 | 名前 | 出どころの確かさ |
| --- | --- | --- | --- |
| `AUTO_MEASURE` | fk `AutoState.goal_*`（入ったら。fk は当面入れる計画なし）→ `/system/effect` の `measure_goal`（最後に受けたもの。`/measure/status` に行き先の欄は無い） | fk `AutoState.panel_id` を「盤 N」に | 確か。**dg が後から繋いで取りこぼしたら**、`/plan` の終点を使う（下） |
| `PANEL_NAV`・`AT_PANEL` | **th の `/onsite/panel_goal`**（th `c6a7f7ed`。`AT_PANEL` は着く前に受けたものを dg が残す） | ピン ID からピンの `name`（無ければ ID） | 確か |
| 同上（受けていないとき） | `/plan` の終点に 0.5 m 以内で最も近い `PANEL` のピン | ピンの `name` | 推し量り（`basis: plan_pin`）。th が古い・dg が着いたあとに繋いだとき |
| `HOME_NAV`・`PREP`（戻る） | `kind == HOME` のピン | 「待機場所」 | 確か（th と同じ決め方。venue_navigator `_current_goal`） |
| `SUMMON` | `/onsite/summon_goal` | 「呼んだ人のところ」 | 確か |
| `REPLAY` | 経路の終点（`/route/preview` の最後。`odom` フレームなので地図に重ねない） | `/route/status` の `current.name` | 名前だけ確か。位置は出さない。**未実装**（`/route/status` をまだ読んでいない） |
| それ以外 | `null` | — | — |

- **残りの距離**: `route`（`/plan`）が今の行き先と終点が 0.5 m 以内で合っていれば、**機体にいちばん近い点から終点までの道のりの長さ**。合っていなければ**直線の距離**とし、`"basis":"line"` を付けて渡す（見せ方を変えるかはデザインに返す）。
- 0.5 m（`goal_match_m`）は仮値。

## 4. いま開いている操作画面（`DG-O12` の答えの案）

**th の `/ui/active_screen` に、th の画面と fk の画面の両方が載っている**（fk の画面は `client_id` が `fk-` で始まり、`screen_id` は自律測定 `S-60`・お立会 `S-21`。th `DetailedDesign-measure.md` §4）。hve の画面は載らない。

| 順 | 条件 | 面 | 根拠 |
| --- | --- | --- | --- |
| 1 | 非常停止・安全のための停止 | （面より優先。プログラム仕様書 §4.2） | — |
| 2 | 昇降部かカメラモジュールの持ち主が人（`owner_operator == "human"`） | **hve** | 人が hve の画面で昇降・カメラを動かしている |
| 3 | `/ui/active_screen` の端末のうち、`interacting` が真で `last_input` が `screen_active_window_s`（仮 10 s）以内のものがあれば、**`last_input` がいちばん新しい端末**で決める: `client_id` が `fk-` → **fk**、それ以外 → **th** | fk／th | th の「使用中」の数え方と同じ（th `DetailedDesign-safety.md` の `ui_active_window_s`） |
| 4 | 3 が無く、fk の段が `IDLE` 以外 | **fk** | 前回の暫定（状態から推し量る） |
| 5 | それ以外 | **th** | プログラム仕様書 §4.2（分からないときは th） |

- **揺らさない**: 決めた面が `screen_settle_s`（仮 2.0 s）続いてから渡す（今の `scene_settle_s` と同じ作り）。
- **hve の画面を開いているだけ（動かしていない）は分からない。**hve は「前に出ている」を外へ出していない。ここまでで足りなければ hve への申し送り（`DG-O12` の (a)）。
- 第 2 案の「区切り」（走行・カメラ・測定。`DG-O21`）を面で決めるか場面で決めるかはデザインの決定待ち。どちらでも `snapshot` に `screen` と `scene` の両方を載せるので、表示側で選べる。

## 5. 重いもの

| もの | 大きさの目安 | 間引き方 |
| --- | --- | --- |
| 地図 `/map` | 数百 KB／回。地図作りの間は 1 Hz 程度で届く | 前回のまま（最新だけ持ち、2 s ごとに PNG に。`map.version` を上げ、表示は取り直す） |
| 経路 `/plan` | 数百点 | 計算したときだけ届く。表示へは**0.1 m おきに間引いた点**（最大 300 点）を `route.points` で渡す。変わったときだけ |
| LiDAR `/scan`（`DG-O7`。第 2 案） | 1080 点・10 Hz 程度 | **案**: 2 Hz に落とし、5 点に 1 点（216 点）にし、TF（スキャンの時刻の `map`→レーザー）で地図の座標にして、**`/ws` に別の種類 `{"t":"scan"}`** で送る（`snapshot` に混ぜない）。`DG-O7` が「見せる」に決まるまで購読しない |
| 映像 | 480p MJPEG | 前回のまま。見ている表示が 0 なら切る |

## 6. 読むだけを試験で縛る（`DG-P1`）

`tests/test_readonly.py`（新設）。**ソースの文字列を走査する**（rclpy が無い Windows でも回る）。

| 確かめること | 方法 |
| --- | --- |
| ROS 2 の発行・サービス・アクションのクライアントを作らない | `dg/` の全 `.py` に `create_publisher`・`create_client`・`ActionClient`・`create_service` が無い |
| WS で送るのは `hello` だけ | `hve_lift.py`・`hve_cam.py` の `send_str`・`send_json` がそれぞれ 1 か所で、送るものが `HELLO` の定数だけ |
| HTTP は GET だけ | `dg/` に `.post(`・`.put(`・`.delete(`・`method="POST"` が無い |
| 繋がない相手が出てこない | `dg/` と `config/` に `/ws/pc`・`/ws/ui`・`fk-arm`・`:9090`・`:9091`・`/system/trigger`・`/measure/command`・`/fk/auto/command`・`api/witness/` が無い |
| `/ws` に来たものを捨てる | 前回の試験のまま（`test_server.py`） |

あわせて、**実機に繋いだあとに** th の側から確かめる: `ros2 node info /dg_collector` の Publishers が `/rosout`・`/parameter_events` 以外に無い、Service Servers は rclpy の既定（パラメータ）だけ、Action Clients が無い（§7 の各段）。

## 7. 繋ぐ順番

**各段で、表示を見るのと同時に th の負荷（§8）を測る。**前の段が通るまで次へ進まない。

| 段 | 相手 | `ROS_DOMAIN_ID` | 確かめること | 必要なもの |
| --- | --- | --- | --- | --- |
| R0 | なし（偽の情報源） | 80 | §6 の試験。直した変換（§2）の試験 | — |
| R1 | **fk の sim**（th の本物の Gazebo＋Nav2・hve の偽の昇降部・本物の ss・fk） | sim に合わせる | 自律測定 1 回分で、場面・行き先・盤の結果・`/ui/active_screen`（fk の画面）・`vision` が表示に出る。sim は腕なしなので腕・お立会は確かめられない | **起こし方と落とし穴は写さない。**fk の [fk_ws/sim/README.md](../../../../fk-system/fk_ws/sim/README.md) と fk [CLAUDE.md](../../../../fk-system/CLAUDE.md)「環境の癖・注意点」を読む（fk の頼み 2026-12-09。写しは fk が直ったときに古くなる）。**起こす前に fk のユーザーに声をかける**（PC を共有する） |
| R2 | **th の実機（止めたまま）** | 10 | `ros2 node info /dg_collector` が読むだけ（§6）。地図・位置・ピン・画面の前後が出る。**th の周期が落ちない**（§8） | ユーザーが th を起こしているとき。`th_robot` には触らない |
| R3 | th の実機（走らせる） | 10 | 手動走行・試験（盤へ・待機場所へ）で、行き先・残りの距離・面の切り替えが合う。地図作りの間の負荷 | 同上。ユーザーが操作する |
| R4 | hve（昇降部・カメラモジュール） | — | `state.modules` に `dg` が `observe` で載る。人が昇降・カメラを動かすと hve の面に移る。映像の中継で無線の量が足りる。省電力のときは映像が止まって見える（エラーにならない）ので `power` で見分ける | 現地で昇降部の IP（`hve_lift_url`） |
| R5 | 全部（リハーサル） | 10 | 自律測定・お立会の通し。1 つ落としても（コンテナを止める・WS を抜く）画面が止まらない | 発表会の前 |

## 8. 負荷の測り方（`DG-P2`）

th の PC（GPU なし）。**dg を起こす前と後で比べる**（同じ操作をそれぞれ 3 分）。

| 測るもの | 方法 | 目安（案） |
| --- | --- | --- |
| dg の CPU・メモリ | `docker stats dg_robot` | CPU 1 コアの 15 % 以下・メモリ 300 MB 以下 |
| th の周期 | `ros2 topic hz /system/state`・`/scan`・`/map`・`/safety/limiter_status`（20 Hz。**best_effort なので best_effort で購読して測る**。th 2026-12-09） | 前と後で 5 % 以上落ちない |
| th の制御の遅れ | th の `obstacle_limiter` の `state_stale`・Nav2 の `controller_server` の「周期に間に合わない」警告が増えない | 0 件のまま |
| 網 | 表示 1 台あたりの `/ws`・映像の帯域 | — |

目安は仮値。**落ちたら dg のほうを削る**（購読を減らす・間引きを強める）。th 側を変えてもらわない。

## 9. `/ws` に足すもの

[DetailedDesign.md](DetailedDesign.md) §3 の `snapshot` に、次の区分を足す（届いていなければ `null`。鮮度は `sources` に足す）。

```json
{"screen":{"face":"fk","basis":"active_screen"},
 "goal":{"name":"盤 2","x":1.8,"y":0.9,"yaw":1.57,"kind":"panel","basis":"effect","remaining_m":3.4,"remaining_basis":"path"},
 "route":{"version":7,"points":[[0.1,0.2],[0.3,0.25]]},
 "pins":[{"id":"pin-3","name":"盤 A","kind":"PANEL","x":2.0,"y":1.0,"yaw":1.57}],
 "camera_pose":{"yaw_deg":88.5,"pitch_deg":-20.0,"known":true,"owner":"ss","operator":"auto","power":"ACTIVE"},
 "lift":{"height_mm":820,"dir":"up","bottom":false,"owner_name":"ss","operator":"auto","busy_label":"画像認識で操作中","arm_out":false},
 "witness":{"phase":"MEASURE","result":null}}
```

2026-12-09 に実演発表ビュー第 2 案（`DG-D17`）のために足した区分:

```json
{"stage":{"section":"measure","focus":"arm","manual":false},
 "proc":{"flow":"witness","steps":["盤へ向かう","盤の前に着く","カメラで見る","測定する","待機場所へ戻る"],
         "subs":["腕を起こす","近づける","腕をしまう"],"sub_at":3,"done":[0,1,2],"on":3,"sub_on":1,"sub_done":[0],
         "count":0,"measured":[]},
 "pins":[{"id":"pin-3","name":"A","kind":"PANEL","x":2.0,"y":1.0,"yaw":1.57,"label":"盤 1"}]}
```

- `stage`: 区切り（`drive`／`camera`／`measure`）・3D の寄り先（`cart`／`head`／`lift`／`arm`）・手動か（[DetailedDesign.md](DetailedDesign.md) §4 の区切りの決め方）。
- `proc`: 測定の工程のカード。`flow` は `auto`（fk の段が動いている・th が `AUTO_MEASURE`。7 段を順に）か `witness`（5 段。**いまの段を離れたら済み**にするので順が入れ替わってもよい。盤の前に着いたら 0・1 を済み。盤へ向かい直したら最初から。止まっている間は替えない）。段の言葉は `scene.py` の `PROC_FLOWS`（`DG-P4`）。`count` は自律は結果の `DONE` の数、お立会は測り終えた盤（th のピン）の数。`measured` はその盤の id。`derive.ProcTracker`。
- `pins[].label`: th の盤のピンを「盤 N」と呼ぶ札（`PANEL` だけ）。

`sources` に足す鍵: `cam_state`（カメラモジュールの状態）・`witness`。`screen.basis` は `active_screen`／`owner`（hve の持ち主）／`state`（推し量り）／`default`。

## 10. 設定（`dg.json` に足す鍵）

| 鍵 | 既定 | 意味 |
| --- | --- | --- |
| `hve_cam_ws` | `true` | 昇降部の `modules` から引いたカメラモジュールの状態を読むか（hve 了承） |
| `camera_url` | 空 | `"auto"` なら昇降部の `modules` の `hve-cam` の IP（か `camera_host`）から `http://<IP>:8080/stream` を作る |
| `camera_host` | 空 | カメラモジュールの IP を直に与える（空なら昇降部の `modules` から） |
| `witness_url` | 空 | fk のお立会の流れ（例 `http://127.0.0.1:8091/api/witness`）。空なら読まない |
| `screen_active_window_s`・`screen_settle_s` | 10.0・2.0 | §4 |
| `goal_match_m` | 0.5 | §3 |
| `scan_hz`・`scan_step` | 0（読まない）・5 | §5。**未実装**（`DG-O7` 待ち） |
| `witness_period_s` | 0.5 | §2.2 |

## 11. 申し送りの返事（2026-12-09）

| 相手 | 返事 | dg でしたこと |
| --- | --- | --- |
| hve | 昇降部・カメラモジュールの `/ws/module` へ `observe` で 1 本ずつ、映像 1 本の中継、IP を `modules` から引くこと、**すべて了承（ユーザー承認済み。hve `703479f` に記録）**。`observe` は省電力の判定で「操作」に数えない。hve の画面が前に出ていることを出す予定は無い（持ち主が `human` かで決める案でよい） | 接続を既定で入れた（`hve_cam_ws: true`。昇降部は現地で `hve_lift_url` を与える） |
| fk | `GET /api/witness` 0.5 s ごとは可（形は保証しない・W-3・W-4 の欄は中間発表のあと消える）。`AutoState.goal_*` を入れる計画は無い。腕の角度を外へ出す予定は無い（腕の制御器の USB シリアルも開かないこと）。sim は th の本物の Gazebo＋Nav2・domain 78 | 欄を拾い読みにし、無ければ None。§7 R1 を直した。`DG-O24` は `arm_out`・`arm_stowed`・お立会の間は witness の `arm_*` で見せる |
| ss | 購読は問題なし。版は **`"4"`**。feedback は段が変わるときに 1 回だけ | 知っている版を 4 にした |
| th | `PANEL_NAV` の行き先のピンを出すのは **承認された**（th spec `51c7e5df`。`/onsite/panel_goal`・`PanelArrival`・transient_local。main にマージ `c6a7f7ed`。launch_testing で確認済み・実機は未確認〔th R-117〕）。`/system/effect` は volatile、`/ui/active_screen` は開いている画面が無いと何も来ない、`/safety/limiter_status` は best_effort | `/onsite/panel_goal` を先に読むようにした（無ければ推し量りに戻る）。実物での確認は R2・R3 で |

## 12. R1（fk の sim）の結果（2026-12-09）

fk のユーザーの承認を得て、fk の sim（th `4c26c3be` の Gazebo＋Nav2・hve の偽物・ss・fk）を起こし、dg を domain 78・`config/sim.json` で繋いだ。**自律測定は最後まで流れなかった**（下の 1）。

| 確かめたこと | 結果 |
| --- | --- |
| 5 つの相手から届くか | **届いた**: th（`/system/state`・`/measure/status` の位置・`/map`）・fk（`AutoState`・`Layout`）・ss（status・feedback の `RAISING`）・偽の昇降部（`modules` に `dg` が載った）・偽のカメラモジュール（向き・`yaw_home`）。型は th の main を使い、sim の th（`4c26c3be`）と通信の形が同じことを確かめた（差はコメントと dg が読まない `MapSessionStatus` だけ） |
| 場面・面 | `idle` → `raise` → `survey` → `select` と出た。面は fk の画面の申告（`/ui/active_screen`。`client_id` `fk-…`）で fk に移った（`basis: active_screen`） |
| 読むだけ | `ros2 node info /dg_collector`: 発行は `/rosout`・`/parameter_events` だけ、Service Clients 0、Action Clients に `/ss/locate/panels` が**出る**（feedback の隠しトピックを購読しているので、ROS 2 の一覧が名前から推し量って出すだけ。ゴールを送る口は無い） |
| 行き先・残りの距離・盤の結果 | **確かめられなかった**（1 のため GOAL に進まない） |

1. **sim の ss が配置図を作れず、SELECT で止まる**（`survey_reason: camera_too_low`）。dg を繋がなくても同じ。原因は fk が切り分けた: hve の偽の昇降部が WP-LIFT-24（hve `b338e8a`）で上端 1145 mm になり、ss が出す 1300 mm への `goto` を `TARGET_RANGE` で断る（ss はそれを天井として扱う）。**ss の `camera_height_offset_m` が hve の新しい寸法に追従していない。**3 システムで決めること（fk のユーザーに上げた）。直ったら fk が知らせ、R1 を流し直す。
2. **dg の CPU が 1 コアの 21〜26%**（目安 15% を超えた）。`/tf` が 86 Hz 届き、使っていない TF を Python で受け続けていたため。**TF は `/measure/status` が 3 s 来ない間だけ受けるように直した**（`ros.py`）。直したあとの数字は R1 の流し直しで測る。
3. **起動のたびに型を C++ でビルドしていた**（数分 1 コアを埋める。th と同じ PC なので `DG-P2` に反する）。ビルドの結果を volume `dg_msgs_ws` に残し、型のソースのハッシュが同じならビルドしない・ビルドするときは `nice 19`・1 並列にした（`scripts/run.sh`）。初回 276 s、2 回目 3 s。**th の型が変わったら（th が `git pull` したら）次の起動で 1 回ビルドが走る。**th が動いている間の再起動は避ける。

## 13. th の sim（試験場内の流れ）の結果（2026-12-10）

th の sim 修正（th マージ `a1038d66`。確かめた main は `41504ec3`）が届いたので、th の知らせどおりに起こした。th の main を別の worktree（`../th-sim-dg`）に出し、`onsite_sim_flow.py` を domain 80 で流した。dg はそこへ `docker compose run -e ROS_DOMAIN_ID=80` で繋いだ。th の代役が登録する盤は 1 本だけ（`panel_1`＝「盤 1」）。

| 確かめたこと | 結果 |
| --- | --- |
| 当日の流れ（`--skip-prep`） | **2 回とも完走**した（終了コード 0）。モードの列は IDLE → AT_HOME → PANEL_NAV/NAV → ALIGN → AT_PANEL → HOME_NAV → AT_HOME |
| `/stage` | 地図は会場ができていくのが見え、待機場所と「盤 1」の輪が出た。走行中は題「盤 1 へ向かっています」で、台車の札に目的地「盤 1」と残りの距離（2.03 → 0.31 m）が出た。着くと機体の印が輪に入った。帰りは「待機場所へ戻っています」。測定の工程は「盤へ向かう」→「盤の前に着く」→「待機場所へ戻る」の順に済んだ |
| dg の負荷 | 1 コアの 6〜8%・95 MiB（読むだけ。地図・位置・状態・ピン） |

1. **1 回目は BLOCKED で止まった。**th の像の tf2 が 0.25.23 で、この版は controller_server が固まる（th が 2026-10-14 に確定済みで、0.25.24 で直っている）。負荷が高いと踏みやすい（このときの load は 8〜9、スワップは使い切っていた）。th の指示で、コンテナを起こすたびに tf2 を 0.25.24 へ上げてから launch するようにした。その後 th が像を作り直した（`d5eae4d32669`。tf2 0.25.24。2026-12-10）ので、この手順はもう要らない。固まった launch は SIGINT でも抜けなかったので、自分で起こしたコンテナを止めて起こし直した。
2. **th を起こし直した直後に、前のモード（PANEL_NAV/BLOCKED）が数秒「盤 1 へ向かっています」と出た。**新しい th から位置が先に届いて th が「新しい」に戻り、途切れる前の値がそのまま使われたため（`DG-P3` に反する）。**途切れる前に受けた区分は、同じ相手から新しく届くまで判定に使わない**ようにした（`hub.py`。試験 `test_values_from_before_outage_wait_for_new_ones`）。値そのものは消さない。
3. **見えなかったもの。**
   - 盤の前（AT_PANEL）: 代役はすぐ待機場所へ戻すので 1 s もなく、題は切り替わらない。
   - 試験準備（PREP）: 監視を始める前に終わっていた。
   - 道がふさがって待つ BLOCKED: 題は「盤 1 へ向かっています」のまま。デザインに言い方の行が無い。人が前に立ったとき何と出すかは、デザインに尋ねる候補。
   - 盤の前で人が hve を動かすところと、お立会の測定（fk）: th の sim には無い。

## 14. R2（th の実機・止めたまま）の結果（2026-12-10）

th のユーザーが実機の bringup（`lidar_source:=network`・`use_stub:=false`・`enable_route_slam:=true`）を起こした状態で、`./start.sh real`（`dg_robot`・domain 10）で繋いだ。`th_robot` には触っていない。機体は非常停止のまま（走らせていない）。

| 確かめたこと | 結果 |
| --- | --- |
| 届いたもの | th: 地図（214×159・0.05 m）・位置・状態・ピン（待機場所・`panel_1`＝「盤 1」）。fk・ss・hve・お立会の流れは起こしていないので「接続待ち」のまま（`DG-P3`） |
| 読むだけ（`ros2 node info /dg_collector`） | 購読 14 本。発行は `/parameter_events`・`/rosout`（rclpy が自動で作るもの）だけ。サービスのクライアントは 0。**`Action Clients` に `/ss/locate/panels` が出る**が、これは `_action/feedback` のトピックを購読しているのを ros2 cli が名前から推し量って出しているだけで、ゴール・取り消し・結果のサービスのクライアントは無い |
| th の周期（`ros2 topic hz`・30 s、dg の前 → 後） | `/system/state` 9.98 → 10.01・`/scan` 10.03 → 10.03・`/map` 0.50 → 0.50・`/safety/limiter_status` 20.02 → 20.04・`/odometry/filtered` 11.3 → 10.6 |
| dg の負荷 | 1 コアの 6〜12 %・約 60 MiB |

1. **前を測ったときは ss のデモ（`ss_locator.demo2`。CPU 2 コア強）も動いていて load 37、後は止まっていて load 7〜8。**条件がそろっていないので、`/odometry/filtered` の 6 % の差を dg のせいとは言えない（EKF の出力は esp32 の受信に引きずられて揺れる）。走らせる R3 で、同じ条件で前と後を 3 分ずつ測り直す。`controller_server` の警告は数えていない（th の launch の出力は端末にあり、読めない）。
2. **th の `ESTOP` を「人が操作して走らせています」と出していた（直した）。**th は `mode: ESTOP`・`estop_ui`／`estop_hw` とも false・`estop_from_ui: false`・`speed_limit: stop`（重大フォルトで止めた）だった。dg はボタンの印だけを非常停止と見ており、`ESTOP` の間は `prev_mode`（`MANUAL`）で場面を決めていた。`estop_from_ui` を読み、ボタン起因なら「非常停止中」、それ以外は「安全のため止まっています」にした（[DetailedDesign.md](DetailedDesign.md) §4 の 2・3）。
3. **8092 が別の dg（偽の情報源）に使われていると `dg_robot` は起きずに再起動を繰り返す。**繋ぐ前に偽の情報源を止める（`./start.sh real` は使っている側を示し、止めて上書きするか聞く。`-f` で聞かずに止める。2026-12-12）。

## 15. hve・fk に繋ぐ（2026-12-11）

| 相手 | 結果 |
| --- | --- |
| 昇降部 | `./start.sh real` が `hve-lift.local` → 192.168.5.142 を引いて繋いだ（`connected ws://192.168.5.142/ws/module`）。昇降部の `modules` に `dg` が載った（並びは `fk-arm`・`dg`）。高さ 0 mm・下端・持ち主なしが出た |
| カメラモジュール | 昇降部に繋がっていなかった（`modules` に `hve-cam` が無い）ので場所が分からず、状態も映像も「接続待ち」。繋がれば `modules` の IP から自動で繋ぐ（§1.1）。**実物ではまだ確かめていない** |
| fk | `fk_robot` が動いていなかったので未接続。読み口は fk の今のコード（`e579b90`）と合うことを確かめた: `/fk/auto/state`・`/results`・`/layout` は `auto_runner.py` が出す。`GET /api/witness` は `{"view": WitnessView, "defaults"}`（`witness_web.py`）で、段の名前は dg の表（`scene.py` の `WITNESS_SCENES`）にそろっている。fk を起こせば `config/dg.json` のまま繋がる |
