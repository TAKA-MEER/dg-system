# dg-system

配電盤上部を確認するロボットの**いまの動作を、その場の人に見せる**システム。
見せる相手は**ロボット発表会の観客**と**お立会試験のお客様**。

**1 つの情報収集系と、複数の表示方法からなる。**情報収集系が th・hve・fk・ss の 4 システムを**読むだけ**で読み、
「いまの様子」1 つにまとめて、各表示へ配る。

| 表示 | パス | 使う場面 |
| --- | --- | --- |
| 大画面の観客ビュー | `/stage` | 発表会。プロジェクタ・大型ディスプレイ |
| お立会の説明ビュー | `/guide` | お立会試験。お客様の手元の端末 |
| 字幕・実況テロップ | `/caption` | 単独で、または配信ソフトに重ねる（`?bg=transparent&lines=2`） |

| 知りたいこと | 見る文書 |
| --- | --- |
| 何がどう見えるか（デザイン担当） | [docs/plan/spec/Spec-design.md](docs/plan/spec/Spec-design.md)（見た目の正本）・モックアップ [docs/plan/spec/mockup/](docs/plan/spec/mockup/) |
| どう作るか・どう振る舞うべきか（ソフトウェア担当） | [docs/plan/spec/Spec.md](docs/plan/spec/Spec.md)（作りの正本） |
| 何が決まっていないか | [docs/plan/spec/Spec-open.md](docs/plan/spec/Spec-open.md) |
| どう実装するか | [docs/plan/detailed/DetailedDesign.md](docs/plan/detailed/DetailedDesign.md) |
| 実装の順番・進み具合 | [docs/plan/ImplementationPlan.md](docs/plan/ImplementationPlan.md) |
| 作業のしかた | [CLAUDE.md](CLAUDE.md) |

## 動かす

いちばん簡単なのはリポジトリ直下の `start.sh`（初回は `.venv` を自動で作る。起動後にブラウザを開く）。

```bash
./start.sh            # 機材なし（偽の情報源）→ http://localhost:8092/
./start.sh witness    # お立会試験を模した筋書き
./start.sh real       # 実機（コンテナ dg_robot を裏で起こす）。./start.sh logs・./start.sh stop
./start.sh test       # 試験
```

以下は手で起こすときの手順。

### 機材なし（偽の情報源。開発・リハーサル）

```bash
cd dg_ws
python -m venv ../.venv && ../.venv/Scripts/python -m pip install -r requirements-dev.txt   # Linux は ../.venv/bin/python
../.venv/Scripts/python -m dg --fake            # http://localhost:8092/
../.venv/Scripts/python -m pytest               # 試験
```

自律測定 1 回分（盤を探す → 盤 3 面を見つける → 2 面を測る・一時停止 → 1 面は測れない → 終わり）を約 100 秒で繰り返す。

### 実機（th-system と同じ PC）

```bash
cd dg_ws
docker compose up --build        # コンテナ dg_robot。th・fk・ss の型をマウントして起動時にビルドする
```

設定は `dg_ws/config/dg.json`（項目は [詳細設計 §8](docs/plan/detailed/DetailedDesign.md)）。
**hve の昇降部（`hve_lift_url`）とカメラ（`camera_url`）は、hve-system との取り決めが済むまで空にしてある**（spec `DG-O10`・`DG-O11`）。

関連リポジトリ（同じ `TM/` 配下）:

| リポジトリ | dg が読むもの |
| --- | --- |
| `../th-system` | 走行: モード・非常停止・異常・自己位置・地図（ROS 2） |
| `../hve-system` | 昇降の高さ・動き（昇降部の WS を `role: observe` で）・カメラの映像（MJPEG） |
| `../fk-system` | 測定: 段・向かっている盤・配置図・盤ごとの結果（ROS 2） |
| `../ss-system` | 画像認識: 探している・計算している（ROS 2） |
