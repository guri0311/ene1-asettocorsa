# Ene-1 KV-40 の 3D モデル

チームのカウル（SolidWorks の part8-3、2018 年。STEP に書き出したもの）から作った、Assetto Corsa 用の 3D モデル。色は実車の写真に合わせた（上は青・下は黒・白い帯と赤い線・ゼッケン 16）。

![preview](preview.png)

| ファイル | 中身 |
|---|---|
| `ene1_kv40.kn5` | AC の 3D モデル（カウル・キャノピー・横の窓・前輪のタイヤハウス・タイヤ 3 本）。`tools/install_car.py` がこれを入れる |
| `collider.kn5` | AC の当たり判定（車体の形を 170 点・336 枚の三角形で大まかになぞった閉じたメッシュ）。`tools/install_car.py` が `ene1_kv40.kn5` といっしょに入れる |
| `ene1_kv40.blend` | Blender のファイル（絵も中に入っている） |
| `src/` | 作り直すスクリプト（STEP → メッシュ → kn5 → Blender） |

## 大きさと位置

- 車体: 全長 2.682m・幅 0.520m・高さ 0.465m。地面から底まで 31mm（チーム）
- 前輪の中心は車体の先端から 1.000m（チーム）。ホイールベース 1.08m、前のトレッド 0.40m、タイヤ外径 0.348m
- 原点は重心の真下の地面（`car.ini` の `GRAPHICS_OFFSET` と合う）。前輪 Z=+0.282・後輪 Z=-0.798（`CG_LOCATION` 0.7389 から）
- 座標は +X 左・+Y 上・+Z 前、単位 m。後ろの 1 輪は `WHEEL_LR` に付けて真ん中に置いた
- 窓・キャノピー・帯の位置は写真から見積もった

## 当たり判定（`collider.kn5`）

`src/collider.py` が `ene1_kv40.kn5` の車体（カウルとキャノピー）を前後に 14 か所で輪切りにし、切り口の外まわりを 12 点でなぞって輪をつないだもの。左右対称で、へこみや穴はない。

- 位置は重心（地面から 0.17m）から測る（AC は `car.ini` の `GRAPHICS_OFFSET` を当たり判定には使わない）
- 地面から 0.10m より下は入れない（AC の車の当たり判定も地面より上にある。車体の底が地面とこするのは `data/colliders.ini` の箱で見る。箱の上は 0.111m なので、すき間はない）
- 作りは AC の車にもともと入っている `collider.kn5`（2026-12-04 にチームの PC で読んで比べた）に合わせた: 絵（テクスチャ）なし、マテリアルは 1 つでシェーダーは `GL`（値も絵もなし）、節は「空の節 → 空の節 → メッシュ」の 3 段
- 前（2026-12-02）に作った箱の当たり判定は AC が落ちた。そのときは絵とマテリアルの値（`ksPerPixel`）があり、メッシュが根のすぐ下にあった。どれが原因かは分かっていないので、上のように全部合わせた。それでも落ちるときは `-DonorCollider` / `--donor-collider` を付けて入れると、借りる車の当たり判定に戻る

## AC に入れるときに借りるもの

影・ドライバー・音は、今までどおり借りる車からコピーする。

借りた車のドライバーは座った姿勢で屋根から出るので、入れるスクリプトが `driver_base_pos.knh` のドライバー全体（`DRIVER:DRIVER`）を 3m 下げて地面の下に沈める。`driver3d.ini` を消してドライバーなしにすると、AC が `DriverModel::setVisible` で落ちる。

## 作り直すとき

`src/` のスクリプトで作る（Python 3。OpenCascade の `cadquery-ocp`、`numpy`、`Pillow`、`matplotlib`、Blender の `bpy` を使う）。

1. `step_mesh.py カウル.STEP cowl_mm.npz` — STEP を三角形にする（型を作るための 16mm の穴はふさぐ）
2. `build.py` — 車の位置に置き、窓・キャノピー・タイヤハウスの穴をあけ、絵を描き、タイヤを作る
3. `export_kn5.py` — kn5 を書く（形式は AcTools の Kn5Writer と同じ version 5）
4. `blend.py` — kn5 を Blender に読み込んで `.blend` と FBX を書き、確かめの絵を描く
5. `collider.py` — `ene1_kv40.kn5` から当たり判定（`collider.kn5`）を作る（`numpy` だけ。STEP は要らない）。最後に `tools/build_car.py` の `BOTTOM_BOXES`（`colliders.ini` の箱）に使う車体の底の幅を表で出す
