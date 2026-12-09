# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## このリポジトリは何か

**配電盤上部を確認するロボットのいまの動作を、発表会の観客・お立会試験のお客様に見せるシステム**（2026-12-02 ユーザー決定）。
見た目の正本は [Spec-design.md](docs/plan/spec/Spec-design.md)（デザイン担当）、作りの正本は [Spec.md](docs/plan/spec/Spec.md)（ソフトウェア担当）（`DG-D10`）。ここにはコードを書くときに外せない要点だけ置く。

- **1 つの情報収集系（`dg_ws/dg`）と複数の表示（`dg_ws/web`）**（`DG-D1`）。表示を足すときはページを足すだけで、収集系の形を変えない。
- **開発の進み具合を見せるものではない**（`DG-D2`）。見せるのはロボットの動作。
- **読むだけ**（`DG-P1`）。th／fk／ss の ROS 2 にパブリッシャ・サービス・アクションのクライアントを作らない。
  hve の昇降部へは `hello`（`role: observe`）以外を送らない。表示から `/ws` に来たものは捨てる。**ロボットを動かせる道を 1 本も作らない。**
- **邪魔をしない**（`DG-P2`）。th と同じ PC（GPU なし）で動く。重いもの（地図・映像・点群）は間引く。
- **欠けても成り立つ**（`DG-P3`）。4 システムのどれかが無くても起動し、無い部分は「接続待ち」と出す。古い値を新しく見せない。
- **観客・お客様向けの文言は `dg_ws/dg/scene.py` の表 1 か所**（`DG-P4`）。表示側に文言を持たない。文言の正は [Spec-design.md](docs/plan/spec/Spec-design.md) §2.1・§3.6・§5。
- **見た目（配置・色・動き・言葉）をコードの都合で変えない。**作れないときは [Spec-open.md](docs/plan/spec/Spec-open.md) に書いてデザインに返す。
- th-system の旧い観客画面（`?view=audience`）は**無いものとして扱う**（`DG-D5`）。引き継がない・参考にもしない。
- 関連システムの名前・型は**写しの正ではない**。正は相手の文書とコード（[DetailedDesign.md](docs/plan/detailed/DetailedDesign.md) §2 に出典）。
- 残りは未定（[Spec-open.md](docs/plan/spec/Spec-open.md)）。**推測で埋めない。**

開発体制は th-system に揃える（文書の役割分担・受け入れ検査・git 運用。th-system の `CLAUDE.md`・`ImplementationPlan.md` §2 が手本）。

## 作業開始前のルール

**実装作業に入る前に必ず `git status` を確認し、作業前から存在する未コミットの変更がないか調べること。**

- 未コミットの変更があれば、着手前にユーザーへ提示して扱いを確認する。勝手にコミットも破棄もしない。
- コミット時は自分が変更したファイルだけをステージする。`git add -A` / `git add .` は使わない。

## コミットと push（毎回必ず。2026-12-03 ユーザー決定）

**デザイン担当 AI・ソフトウェア担当 AI のどちらも、作業のまとまりを終えるたびに必ずコミットし、`origin`（https://github.com/TAKA-MEER/dg-system）へ push する。**ユーザーの指示を待たない。応答を返す前に済ませる。

- 2 つの AI が同じ `main` に push する。**push の前に `git pull --rebase` で相手の変更を取り込む。**
  衝突したら相手の変更を消さない（`--force`・`reset --hard` を使わない）。解けなければ止めてユーザーに伝える。
- push できなかった（ネットワーク・認証）ときは、コミットまでで止め、push していないことをユーザーにはっきり伝える。
- コミットの文は th-system に揃える（`feat:`・`fix:`・`docs:` などの頭と日本語の要約）。
- 秘密（`.env`・認証情報）はコミットしない。

## 担当ごとの持ち場（2026-12-03 ユーザー決定 `DG-D10`）

衝突を避けるため、**自分の持ち場のファイルだけを書き換える。**相手の持ち場を直したいときは [Spec-open.md](docs/plan/spec/Spec-open.md) に担当つきで書いて返す。

| 担当 | 持ち場 | 書かないこと |
| --- | --- | --- |
| **デザイン担当 AI**（モックアップを作る） | `docs/plan/spec/Spec-design.md`・`docs/plan/spec/mockup/`・`Spec-open.md` の担当「デザイン」の行 | プログラムの語（データの出どころ・通信・ファイル名）。実機への接続。`dg_ws/` の中 |
| **ソフトウェア担当 AI**（実機との接続と本物の表示） | `docs/plan/spec/Spec.md`・`docs/plan/detailed/`・`docs/plan/ImplementationPlan.md`・`dg_ws/`・`Spec-open.md` の担当「プログラム」の行 | 見た目（配置・色・動き・言葉）の変更。作れないときは見た目を変えずデザインに返す |

**デザイン担当 AI は、機体（寸法・昇降・カメラ・腕・操作画面）を [Spec-design.md](docs/plan/spec/Spec-design.md) §7 の参照先で確かめる。**覚えや推測で描かない。

## 方針変更時のルール

**完成形の正本は `docs/plan/spec/` である。**ユーザーから方針変更の指示があったら、コードより先に spec を直す。見た目の話は `Spec-design.md`、作りの話は `Spec.md` に書き分ける（`Spec-design.md` にはプログラムの語〔区分・通信・ファイル〕を書かない）。
spec に書くのは挙動の水準だけ。ファイル名・通信の形は `docs/plan/detailed/`。

## 他のシステムに触れるとき

- **他のリポジトリ（`../th-system` など）を書き換えない。**頼みごとは [ImplementationPlan.md](docs/plan/ImplementationPlan.md) §6 に「申し送り」として書き、ユーザーに渡す。
- **`th_robot`・`fk_robot` コンテナはユーザーが実機作業中のことがある。**触らない。
- **th の実機が動いている間に ROS 2 の試験を回すと、同じ `ROS_DOMAIN_ID` で混線する**（th-system 2026-09-23）。試験・sim は 80 で回す（2026-12-09 th のユーザー決定。77 は th のエージェント、78 は fk の sim、79 は th の実装管理担当の検証）。
- 同じ PC の別コンテナから th を購読するには UDP だけの FastDDS のプロファイルが要る（`docker-compose.yml` で渡している）。

## コマンド

```bash
cd dg_ws
../.venv/Scripts/python -m pytest      # 試験（Windows。Linux は ../.venv/bin/python）
../.venv/Scripts/python -m dg --fake   # 偽の情報源で起こす（http://localhost:8092/）
../.venv/Scripts/python -m dg --fake --scenario witness   # お立会試験を模した実演の筋書き（DG-D16）
docker compose up --build              # 実機（th と同じ PC）
```
