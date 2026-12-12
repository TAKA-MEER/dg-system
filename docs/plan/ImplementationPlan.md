# 実装計画

**何を・どの順番で作るか。**進捗はこのファイルの「状態」列を更新して共有する。
何を作るかは [デザイン仕様書](spec/Spec-design.md)（見た目の正本）・[プログラム仕様書](spec/Spec.md)（作りの正本）と [詳細設計書](detailed/DetailedDesign.md)。ここは**順番と進み具合**だけ。

---

## 1. 今どこにいるか

**最終同期: 2026-12-10**（th の実機に R2〔止めたまま〕で繋いだ）。

| | 状態 |
| --- | --- |
| 仕様書 | 2026-12-03 にデザイン仕様書とプログラム仕様書に分けた（`DG-D10`）。決定 `DG-D1`〜`DG-D10`。原則 `DG-P1`〜`DG-P5` は**案**（[Spec-open.md](spec/Spec-open.md) `DG-O1`） |
| 詳細設計書 | 初版（2026-12-02）。**実機との接続の設計 [DetailedDesign-real.md](detailed/DetailedDesign-real.md) を 2026-12-09 に足した（案。ユーザー確認待ち）** |
| 実装 | **偽の情報源で 3 つの表示まで通る。**実機に繋ぐための読み方（行き先・面・hve のカメラ・fk のお立会）を作った（2026-12-09）。実機・sim の th／fk／ss／hve にはまだ繋いでいない |

### 状態の書き方（証拠の水準。th-system と同じ）

**「完了」と書かない。**

| 表記 | 意味 |
| --- | --- |
| **実機確認済み** | 実機（または fk の sim）に繋いで、表示で見た |
| **自動試験あり** | `dg_ws/tests` に試験があり通る |
| **実装あり・未検証** | コードはあるが、試験も実機確認も無い |
| **未着手** | — |

## 2. 進め方

th-system [ImplementationPlan.md](../../../th-system/docs/plan/ImplementationPlan.md) §2 に揃える（文書の役割分担・受け入れ検査・git 運用）。
試験は `dg_ws` で `python -m pytest`（Windows の venv でもコンテナでも回る。ROS 2 の型は偽のメッセージで縛る）。

**直近の目標（2026-12-09 `DG-D16`）: お立会試験を模した実演での観客向けの画面。**`WP-WIT-*` を先に進める。

## 4. 作業パケット

| WP | 中身 | 状態 |
| --- | --- | --- |
| `WP-CORE-01` | Hub（いまの様子・鮮度・配る）・場面（`scene.py`）・字幕（`narrator.py`）・地図の画像化 | **自動試験あり** |
| `WP-FAKE-01` | 偽の情報源（自律測定 1 回分の筋書き。盤 3 面・一時停止・測れない盤を含む） | **自動試験あり** |
| `WP-SRV-01` | 配信（`/ws`・`/map.png`・`/camera.mjpg`・`/api/state`・ページ）。表示から来たものは捨てる | **自動試験あり** |
| `WP-VIEW-01` | 大画面の観客ビュー `/stage` | 偽の情報源で画面を確認（2026-12-02。1920×1080） |
| `WP-VIEW-02` | お立会の説明ビュー `/guide` | 同上（1180×820） |
| `WP-VIEW-03` | 字幕・実況テロップ `/caption`（`?bg=transparent`・`?lines=N`） | 同上（1280×360） |
| `WP-ROS-01` | ROS 2 の情報源（th・fk・ss の購読。`MeasureStatus` が無い間は TF から位置） | 変換は**自動試験あり**。**コンテナで確認済み**（2026-12-02。Windows の Docker・`ROS_DOMAIN_ID=79`。th・fk・ss の本物の型をビルドし、`ros2 topic pub` と TF で流して `/api/state`・`/map.png` に出た）。**本物の th・fk・ss には未接続** |
| `WP-LIFT-01` | hve 昇降部の情報源（`role: observe`） | `state` の読み取りは**自動試験あり**。接続は**未検証**。**hve との取り決めまで既定で切ってある**（spec `DG-O10`） |
| `WP-CAM-01` | カメラ映像の中継（見ている表示があるときだけ 1 本張る） | 切り出しは**自動試験あり**。中継は**未検証**（spec `DG-O11`） |
| `WP-REAL-01` | **読むだけを試験で縛る**（`tests/test_readonly.py`。[-real](detailed/DetailedDesign-real.md) §6） | **自動試験あり**（2026-12-09。`tests/test_readonly.py`） |
| `WP-REAL-02` | ROS 2 の読み方を今の相手に合わせる: `/system/state`・`/measure/status` を transient_local で、`AutoState` の新しい欄、`/onsite/pins`・`/ui/active_screen`・`/system/effect`・`/plan` を足す（[-real](detailed/DetailedDesign-real.md) §2.1〜§2.3） | 変換は**自動試験あり**（2026-12-09）。本物の相手には未接続 |
| `WP-REAL-03` | 行き先と残りの距離（[-real](detailed/DetailedDesign-real.md) §3） | **自動試験あり**（`tests/test_derive.py`）。`REPLAY` は未実装。`PANEL_NAV`・`AT_PANEL` は th の `/onsite/panel_goal`（th `c6a7f7ed`） |
| `WP-REAL-04` | いま開いている操作画面（[-real](detailed/DetailedDesign-real.md) §4） | **自動試験あり**（同上） |
| `WP-REAL-05` | hve: 昇降部の `state.modules`・`arm` の読み取り、カメラモジュールの状態（`hve_cam.py`。向き・持ち主・省電力）、カメラの IP を `modules` から引く（[-real](detailed/DetailedDesign-real.md) §2.4） | 読み取りは**自動試験あり**。**昇降部は実機に繋いだ**（2026-12-11。`./start.sh real` がホストで `hve-lift.local` を引いて渡す。[-real](detailed/DetailedDesign-real.md) §15）。カメラモジュールは昇降部に繋がっておらず未確認（hve 了承済み `DG-D14`） |
| `WP-REAL-06` | fk のお立会の流れ（`fk_witness.py`。GET だけ） | 読み取りは**自動試験あり**。接続は**未検証**（fk 了承済み。設定 `witness_url` で入れる）。2026-12-11 に fk の今のコードと形が合うことを確かめた。`fk_robot` を起こせば繋がる |
| `WP-REAL-07` | 偽の情報源を §2 の新しい区分に合わせる（表示が実機と同じ形を受けるように） | **自動試験あり**（偽の情報源が `effect_goal`・`route`・`screens`・`camera_pose` を出す） |
| `WP-WIT-01` | お立会の流れの場面（th の試験のモード・fk のお立会の流れ・人がカメラで見る）を場面の決め方に足す。文言はデザイン仕様書 §2.1 の後半の表（案） | **自動試験あり**（2026-12-09。`tests/test_scene.py`・`test_hub_fake.py`）。偽の情報源に実演の筋書き（`--scenario witness`。盤へ → 盤の前 → fk のお立会の流れ → 人がカメラで見る → 待機場所へ）を足した。盤は th の盤の並びで「盤 N」と呼ぶ。2026-12-09 デザイン 6269f58 に合わせ、お立会の流れを 4 つに言い分け・試験準備のやり直し・人が腕を動かす・区切り（`stage`）を足した。筋書きは spec §1.1 の実演の流れの順 |
| `WP-WIT-02` | th の実機の PC で繋ぐ（R2。機体は無い。th_robot の ROS 2 を読むだけ）・負荷を測る | **th の sim で確認済み**（2026-12-10。domain 80。[-real](detailed/DetailedDesign-real.md) §13）: 当日の流れ（盤 1 へ → 盤の前 → 待機場所へ）が `/stage` に出た。dg は 1 コアの 6〜8%。th を起こし直した直後に前のモードが出る件は直した。**R2（実機・止めたまま）は 2026-12-10 に通した**（[-real](detailed/DetailedDesign-real.md) §14。地図・位置・ピン・状態が出た。読むだけを `ros2 node info` で確認。dg は 1 コアの 6〜12 %。th の ESTOP を「人が操作して走らせています」と出していたのを直した）。**R3（走らせる）はこれから**。盤の前で人が hve を動かすところ・お立会の測定は th の sim に無いので、偽の筋書き（`--scenario witness`）でだけ確かめてある |
| `WP-REAL-08` | 繋ぐ順番 R1〜R5 と負荷の測定（[-real](detailed/DetailedDesign-real.md) §7・§8） | **R1 は途中まで**（2026-12-09。5 つの相手から届く・場面と面・読むだけを sim で確認。sim の ss が配置図を作れず GOAL 以降は未確認。[-real](detailed/DetailedDesign-real.md) §12） |

## 6. 次にやること

| # | 作業 | 状態 |
| --- | --- | --- |
| 1 | **R1 の流し直し**: fk から「ss と hve の寸法のずれが直った」と知らせが来たら、sim を起こして自律測定を最後まで流し、行き先・残りの距離・盤の結果・dg の CPU（TF を止めたあと）を確かめる | **待ち**（2026-12-09 fk のユーザーの判断。ss の値が直るまで流さない。hve の下端がまた変わるかもしれないので ss へ知らせるのは後にする。値を変えた ss の写しでは回さない。直ったら fk が知らせる） |
| 2 | hve-system へ申し送り（昇降部・カメラモジュールへ `observe` で 1 本ずつ・映像の中継） | **了承**（2026-12-09。hve `703479f`。`DG-D14`） |
| 2a | **th-system へ申し送り**: 試験の「盤へ」（`PANEL_NAV`）で選んだピンの ID を、状態として外に出してほしい（いまはサービスの要求で受けるだけ。dg は `/plan` の終点から推し量っている。spec `DG-O16`） | **済み**（th main `c6a7f7ed`。`/onsite/panel_goal`）。dg は読む形を作った（`b094acb` ほか）。実物は R2・R3 で確かめる |
| 2b | **fk-system へ申し送り**: dg がお立会の仮の流れの `GET /api/witness` を 0.5 s ごとに読んでよいか（`DG-O22`）。`AutoState.goal_*`（案）を入れる予定があるか。腕の角度を外に出す予定があるか（`DG-O24`） | **返事あり**（2026-12-09。witness の GET は可。goal・腕の角度を出す計画は無い。[-real](detailed/DetailedDesign-real.md) §11） |
| 2c | **hve-system へ申し送り**: カメラの画面のスティック（`look`）で人が動かしている間も、`/ws/module` の `state` の `owner`・`owner_operator` を `ui`・`human` にしてほしい（いまは `hold` だけが持ち主を立てる。dg は向きの変化から推し量っている。[-real](detailed/DetailedDesign-real.md) §2.4） | **未送付**（2026-12-12。ユーザーに渡す） |
| 3 | **ユーザーに確かめる**: [Spec-open.md](spec/Spec-open.md) の `DG-O1`（原則）・`DG-O3`（言い方）・`DG-O6`（見せない情報）。とくに場面の文言は観客・お客様の前に出るので、実物の言い回しを決めてもらう | 未着手 |
| 4 | 実機で th と同じ PC の CPU を測る（dg を起こす前と後で th の認識・計画の周期が落ちないか。spec `DG-P2`） | **R2 で 30 s ずつ測った**（[-real](detailed/DetailedDesign-real.md) §14。周期はほぼ同じだが、前後で ss のデモの有無が違い条件がそろっていない）。R3 で同じ条件で 3 分ずつ測り直す |
| 5 | お立会試験中の測定（盤前で「測定」1 点）の場面。いまの場面の表は自律測定の段（fk `AutoState.phase`）に寄っている。お立会の測定で fk が何を出すかを fk の文書で確かめ、場面を足す | 未着手 |
| 6 | 発表会の前のリハーサル用に、偽の情報源の筋書きの速さ・止め所を変えられるようにする（spec `DG-O4` の答え次第） | 未着手 |
| 7 | **実演発表ビューをデザイン仕様書 §3 に合わせて作り直す**（ソフトウェア担当。プログラム仕様書 §4.2）。見た目はデザイン担当がモックアップ [spec/mockup/stage.html](spec/mockup/stage.html) で詰め、決まってから `/stage` を作り直す。開いている画面の知り方（`DG-O12`）・カメラの向きの読み取り（`DG-O15`。hve への申し送りを #2 にまとめる）・th の行き先（`DG-O16`）が先に要る | **2026-12-09 第 2 案（`DG-D17`）で作り直した**（`dg_ws/web/stage.html`。モックアップ `stage2.html` の写しを `/ws` で動かす。偽の実演の筋書きで、区切りの入れ替わり・工程のカード・札をブラウザで確かめた）。作れない見た目は `DG-O28` でデザインへ返し、答え（79c3ff7）を写した。実機の値（th の地図・hve の映像）ではまだ見ていない |
