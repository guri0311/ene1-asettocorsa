# AGENTS.md — このリポジトリで作業する AI エージェントへ

Claude Code・Antigravity など、どのエージェントもまずこれと [README.md](README.md) を読む。

## このリポジトリ

Ene-1 KV-40 の車を Assetto Corsa（AC）で走らせる car mod（物理データと、チームの 3D モデルを物理データに合わせる道具 `tools/build_model.py`。3D モデルそのものは入れない）。車とレースの値は [guri0311/ene1](https://github.com/guri0311/ene1) の鈴鹿シミュ（`tools/suzuka_sim/suzuka-sim.js`）が元で、向こうの `docs/HANDOVER.md` に前提と出どころがある。

## ユーザー（チーム）とのやりとり

- 返事は必ず日本語。むずかしい言葉や略語を避け、やさしい言葉で、結論から書く
- 車・部品・規則についての事実は、チームに確かめてから決める。分からない値は「見積もり」と書き、README の「答えを待っている質問」に足す
- 作業が終わったら、何をしたか・何を確かめたか（テストの結果）・残っていることを短く伝える

## 変えるときの決まり

- `content/cars/` の ini・lut は手で直さない。`tools/build_car.py` の `PARAM_TABLE` を変えて `python3 tools/build_car.py` で作り直す（CI の `build_car.py --check` が、手で直したものを見つける）
- 値には出どころ（チーム・資料・写真・見積もり）を付ける。README の「値と出どころ」の表も直す
- 鈴鹿シミュと同じ値・式を変えたら、ene1 リポジトリの鈴鹿シミュも合わせる（`tools/ene1model.py` は向こうを書き直したもの）
- 書き出す ini は ASCII だけ、`KEY=VALUE`（空白なし）、コメントは行の頭の `;`。値の後ろにコメントを書かない、行に `[` を書かない（AC の読み取りでおかしくなる）
- AC に入れるスクリプトは 2 つある: `tools/install_car.py`（Python 版）と `tools/install_car.ps1`（PowerShell 版。Windows で Python なしで動かす。`install_windows.bat` から呼ぶ）。片方を変えたらもう片方も同じ動きにする。`tools/test_install.py` が両方を同じ確認で確かめる（`--installer powershell` / `--installer pwsh`）
- `install_car.ps1` は UTF-8（BOM 付き）で保存し、Windows PowerShell 5.1 で動く書き方にする（三項演算子・`??`・`&&` を使わない、`Join-Path` は 2 つずつ）。書き出すファイルは BOM なし。`install_windows.bat` は ASCII だけ（cmd が日本語を読み違えるので）
- 変えたら `python3 tools/build_car.py --check`、`python3 tools/check_car.py`、`python3 tools/test_install.py`、`python3 tools/test_model.py` を回す。テストを飛ばしたり消したりして通さない。CI は Ubuntu と Windows の両方で回る
- 結果（1 周のタイムなど）が変わったら、README の表も直す
- 物理データのうち、ホイールベース・トレッド・重さの配分・重心の高さ・タイヤの大きさを変えたら、チームの 3D モデル（`model/` の kn5）も `tools/build_model.py` で作り直すように、README とユーザーへの返事で伝える（タイヤの位置と大きさ、当たり判定が変わるので）

## リポジトリに入れてはいけないもの

- AC やほかの MOD の車のファイル（`.kn5`、`.bank`、`.knh`、`.ksanim`、`data.acd`、借りた車のスキン）。配ってはいけない。`tools/install_car.py` は自分の PC の中でだけコピーする（`.gitignore` 済み）
- 大会の規則書の PDF、車の写真、チーム名・ドライバー名・メールアドレスなどの個人の情報
- チームの 3D モデル（Blender・FBX・kn5。`model/`・`*.blend`・`*.fbx` は .gitignore 済み）。公開のリポジトリなので、チームがよいと言うまで入れない。モデルのファイル名（車の愛称など）も書かない

## マージ

- 「マージして」と言われたら: PR を作る → CI（check）が ✅ になるのを待つ → マージする。言われていないのに PR を作ったりマージしたりしない
- コミットのメッセージは日本語 1 行で「〜する」「〜を追加」の形
