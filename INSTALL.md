# はじめての人のための入れ方（Assetto Corsa を持っていない人向け）

Assetto Corsa（AC。「アセコル」）を持っていない・入れたことがない人が、Windows のパソコンで **Ene-1 KV-40 で鈴鹿を 1 周走る**ところまでの手順。上から順にやれば終わるように書いた。すでに AC と Content Manager が入っている人は [6. 鈴鹿のコースを入れる](#6-鈴鹿のコースを入れる) から読めばよい。

かかる時間の目安: 1〜2 時間（ほとんどはダウンロードの待ち時間）。かかるお金: AC の代金だけ（ほかは無料）。

> 値段・要件・ソフトの版は 2026-12-05 に調べたもの。変わることがあるので、買う前にそれぞれのページで確かめてほしい。

## 全体の流れ

| 順番 | すること | お金 |
|---|---|---|
| 1 | パソコンが足りているか確かめる | — |
| 2 | Steam を入れる | 無料 |
| 3 | Steam で Assetto Corsa を買って入れ、1 回起動する | 2,050 円（ふつうの版で足りる） |
| 4 | Content Manager（CM）を入れる | 無料（Lite 版） |
| 5 | Custom Shaders Patch（CSP）を CM から入れる | 無料 |
| 6 | 鈴鹿のコース MOD `rt_suzuka` を入れる | 無料 |
| 7 | Ene-1 KV-40 を入れる（`install_windows.bat` をダブルクリック） | 無料 |
| 8 | 走る | — |

**6 のコースを先に入れてから 7 をやる**。7 のスクリプトは、入っている `rt_suzuka` から「バックストレートを大会資料に合わせたレイアウト」を作るので、コースがないとそのレイアウトができない（車はふつうに入る。あとでコースを入れたら、7 をもう一度やればよい）。

---

## 1. パソコンが足りているか確かめる

Steam のストアのページに書いてある要件（2026-12 時点）:

| | いちばん低い要件 | おすすめ |
|---|---|---|
| OS | Windows 10 以降（Steam が Windows 10 より前を 2024 年からサポートしていない） | Windows 10 / 11 |
| CPU | Intel Core 2 Duo 2.4GHz など | 4 コア以上 |
| メモリ | 2GB | 6GB 以上 |
| グラフィック | DirectX 10.1 クラス（GeForce GT 460 など） | DirectX 11 クラス（GeForce GTX 970 など） |
| ディスクの空き | 15GB | 30GB（鈴鹿のコースと CSP で、さらに数 GB） |

- 10 年くらい前のゲーム用ではないノートパソコンでも、画質を下げれば走れることが多い
- Mac では動かない（Windows が要る）。Ubuntu で動かす方法は [README の Ubuntu（Proton）](README.md#ubuntuproton)
- ハンドルコントローラーはなくてよい。キーボードでも、ゲームパッド（Xbox のコントローラーなど）でも走れる

## 2. Steam を入れる

1. [Steam のページ](https://store.steampowered.com/about/)で「Steam をインストール」を押し、`SteamSetup.exe` を動かす
2. 入れ終わったら Steam を開き、アカウントを作る（メールアドレスが要る）か、持っていればログインする

## 3. Assetto Corsa を買って入れる

1. Steam の「ストア」で **Assetto Corsa** を探す（[ストアのページ](https://store.steampowered.com/app/244210/Assetto_Corsa/)）
2. 買う。**ふつうの版（2,050 円）で足りる**。Ultimate Edition（ふつうは 8,555 円。2026-12-05 はセールで 5,988 円）は追加の車とコースが入った版で、Ene-1 には要らない
   - 似た名前の「Assetto Corsa **Competizione**」「Assetto Corsa **EVO**」は別のゲームで、この MOD は入らない。**「Assetto Corsa」だけのもの**を買う
3. 「ライブラリ」→ Assetto Corsa →「インストール」。入れる場所は **変えずにそのまま**がおすすめ（`C:\Program Files (x86)\Steam\steamapps\common\assettocorsa`。あとのスクリプトがここを自動で見つける）
4. 入れ終わったら、**1 回だけ Steam から「プレイ」で起動**して、メニューが出たら閉じる。これで `ドキュメント\Assetto Corsa` のフォルダ（設定が入る所）ができる

> ドキュメントのフォルダが OneDrive の中にあると、AC が設定を見つけられずに落ちることがある。そのときは [README の「Windows で AC がうまく動かないとき」](README.md#windows-で-ac-がうまく動かないとき)

## 4. Content Manager（CM）を入れる

CM は AC を起動するための、使いやすい別のランチャー（無料）。MOD のコースや車を選ぶのも、設定もこれでやる。

1. [acstuff.club/app](https://acstuff.club/app/) で **Download** を押して zip を取ってくる（無料の **Lite 版** で足りる。寄付するとキーがもらえて機能が増えるが、要らない）
2. zip を右クリック →「すべて展開」。出てきた `Content Manager.exe` を、分かりやすい所（例: `C:\ContentManager\`）に置く
   - `C:\Program Files` の中や、AC のフォルダの中には置かない（書き込めずにうまく動かないことがある）
3. `Content Manager.exe` をダブルクリック
   - 「Windows によって PC が保護されました」と出たら「詳細情報」→「実行」
   - 最初に AC のフォルダを聞かれる。`C:\Program Files (x86)\Steam\steamapps\common\assettocorsa` が入っていればそのまま「OK」
   - Steam のアカウントを聞かれたら、自分のものを選ぶ
4. CM が足りないもの（.NET、Visual C++ など）を入れるよう言ったら、そのとおりに入れる
5. （おすすめ）CM の **Settings** → **Content Manager** → **Plugins** で **7-Zip** を入れる。6 のコースの `.7z` を CM にドラッグ＆ドロップで入れられるようになる

## 5. Custom Shaders Patch（CSP）を入れる

CSP は AC を広げるパッチ（無料）。Ene-1 では、**車をゴールラインの上から走り出させるアプリ（ene1_start）が CSP で動く**。CSP がなくても走れるが、ふつうのピットの位置から出ることになる。

1. CM の **Settings** → **Custom Shaders Patch** を開く
2. 版の一覧が出るので、**「recommended（おすすめ）」の印が付いた版**を選んで「Install」（2026-12-05 時点では、おすすめが 0.2.11、いちばん新しいのが 0.3.1。[acstuff.club/patch](https://acstuff.club/patch/)）
   - 「Preview」は Patreon（寄付）で先に配られる版。要らない
3. 入れ終わったら CM を閉じて開き直す。**Settings** → **Custom Shaders Patch** → **General Patch Settings** のいちばん上のチェック（パッチを使う）が入っていることを確かめる

## 6. 鈴鹿のコースを入れる

AC に最初から入っているコースに鈴鹿はないので、無料のコース MOD を入れる。チームで使っているのは **Reboot Team の `rt_suzuka`**（CM での名前は「Suzuka International Racing Course」）。

1. [AC MODS の Suzuka のページ](https://acmods.net/tracks/suzuka/)の Download から `rt_suzuka.7z` を取ってくる（ダウンロードは MediaFire という別のサイトに飛ぶ。広告の「Download」ボタンが多いので、ファイル名 `rt_suzuka.7z` が書いてあるボタンを押す。`.exe` が落ちてきたら開かずに消す）
2. 入れ方はどちらか:
   - **CM に入れる**: CM の画面に `rt_suzuka.7z` をドラッグ＆ドロップ → 上に出る「Install」を押す（4-5 の 7-Zip のプラグインが要る）
   - **手で入れる**: [7-Zip](https://www.7-zip.org/)（無料）で展開し、中の **`rt_suzuka` フォルダ**を `C:\Program Files (x86)\Steam\steamapps\common\assettocorsa\content\tracks\` にコピーする
3. `assettocorsa\content\tracks\rt_suzuka\` の中に `ui` や `.kn5` のファイルがあれば OK（`rt_suzuka\rt_suzuka\...` と 2 重になっていたら、内側のフォルダを `tracks` の下に移す）

> コースのファイルは Reboot Team のもので、このリポジトリやチームの zip には入れていない（配ってはいけないので）。だから各自でダウンロードする。

## 7. Ene-1 KV-40 を入れる

### 7-1. ファイルを取ってくる

どちらか:

- **チームから配られた zip**（例: `ene1_kv40_all_20261204.zip`）をもらう。**おすすめ**
- この GitHub のページ（[guri0311/ene1-asettocorsa](https://github.com/guri0311/ene1-asettocorsa)）で、緑の **Code** → **Download ZIP**

### 7-2. 展開する

1. zip を右クリック → **プロパティ** → 下の「**許可する**」にチェック → OK（あとで「PC が保護されました」が出にくくなる）
2. zip を右クリック →「**すべて展開**」

### 7-3. `install_windows.bat` をダブルクリック

1. 展開したフォルダの中の **`install_windows.bat`** をダブルクリックする（黒い画面が出る）
   - 「Windows によって PC が保護されました」→「詳細情報」→「実行」
2. `Assetto Corsa: C:\...\assettocorsa` と出る（自動で見つける）。見つからないと場所を聞かれるので、Steam で Assetto Corsa を右クリック → **管理** → **ローカルファイルを閲覧** で開くフォルダの場所を入れる
3. 「借りる車のフォルダ名を入れてください」と聞かれたら、**何も入れずに Enter**（AC に最初から入っている Abarth 500 から、音・当たり判定・ドライバーを借りる。3D モデルはチームのカウルから作ったものを使う）
4. 「**入れました: ene1_kv40**」と出たら、何かキーを押して閉じる

これ 1 回で、次が全部入る:

- 車 **Ene-1 KV-40**（`assettocorsa\content\cars\ene1_kv40`）
- 可変界磁の段・電流・mAh を出してログを取る Python アプリ（ene1_kv40）
- 車をゴールラインの上に移す CSP のアプリ（ene1_start）
- 6 で `rt_suzuka` を入れていれば、バックストレートの高さを大会資料に合わせたレイアウト「**Japan GP (Ene-1 back straight)**」（もとの Japan GP は変えない。2026-12-04 版の zip から）

うまくいかないとき:

- コピーで「**アクセスが拒否されました**」→ `install_windows.bat` を右クリック →「**管理者として実行**」
- 「注意: コース rt_suzuka がないので…」→ 6 ができていない。コースを入れてから、もう一度 `install_windows.bat` をダブルクリック
- 「注意: … 差分を作ったときのものと違う (コースの版が違う) ので…」→ ダウンロードした `rt_suzuka` の版がチームのもの（v1.1）と違う。Back straight のレイアウトは作られないが、ふつうの「Japan GP」では走れる

## 8. 走る

### 8-1. 走る前の設定（最初の 1 回だけ）

CM の **Settings** → **Assetto Corsa** で:

1. **Controls**（操作）: 使うもの（Keyboard / ゲームパッド / ハンドル）を選ぶ。**Gear up（シフトアップ）・Gear down（シフトダウン）** のキーを確かめておく。ERS（上りで 12A にする）を使うなら「**KERS**」にもキーを割り当てる
   - ノートパソコンで「どの車でもずっと後ろを向く」なら、Controls の **ADDITIONAL** で「視線(左側)・視線(右側)・視線(背後)」に使っていないキー（例: Z・X・B）を割り当てる（[理由](README.md#windows-で-ac-がうまく動かないとき)）
2. **Apps**（Python apps）: 「**ene1_kv40**」にチェックを入れる
3. **Video**: 重いときは解像度や画質（World detail・影など）を下げる

### 8-2. 走り出す

1. CM の **Drive** → **Practice**（練習）か **Quick Race**（相手 0 台、1 周）
2. **Car**: 「Ene-1 KV-40」を選ぶ
3. **Track**: 「Suzuka International Racing Course」を選び、レイアウトは「**Japan GP (Ene-1 back straight)**」（なければ「Japan GP」）
4. **Conditions**（天気）で **気温を 20°C** にする（タイヤの温まり方をそろえるため）
5. **Go!** を押す。読み込みのあと、CSP が入っていれば車がゴールラインの少し手前に移る
6. **走り出す前にシフトアップを 1 回押して 1 速に入れる**（はじめはニュートラル）。アクセルで走り出す
   - **1 速 = 電池 24V、2 速 = 48V**。いちばん速いのは、**約 52km/h で 2 速に上げ、約 47km/h より遅くなったら 1 速に戻す**
   - 画面の右のアプリのバーから「ene1_kv40」を開くと、ギア・界磁の段・電流・mAh、ゴールラインからの周の時間（`goal lap`）が出る。**1 周の時間はこのアプリの `goal lap` を見る**（AC 自身の周の時間は、計測ラインがゴールラインの約 300m 手前にあるので合わない）
   - ログは `assettocorsa\apps\python\ene1_kv40\logs\` に CSV でたまる（Excel で開ける）
7. 終わるときは Esc →「Exit」

## 消すとき・入れ直すとき

- 新しい版の zip をもらったら、展開して `install_windows.bat` をダブルクリックするだけ（上書きして入れ直す。取ったログは消さない）
- Ene-1 の車とアプリを消すときは、展開したフォルダで、エクスプローラーのアドレス欄に `cmd` と入れて Enter → `install_windows.bat -Remove`

## 困ったとき

| 起きたこと | どうする |
|---|---|
| CM の一覧に「Ene-1 KV-40」が出ない | CM を閉じて開き直す。`assettocorsa\content\cars\ene1_kv40` があるか確かめる。なければ 7 をやり直す |
| 走り出すとすぐ落ちる（「Car's sound might be broken」と出る） | 本当の理由は `ドキュメント\Assetto Corsa\logs\log.txt` のいちばん下。[README の表](README.md#windows-で-ac-がうまく動かないとき)を見る |
| 車がゴールラインに移らない | CSP が入っていない・使う設定になっていない（5 を見る） |
| アクセルを踏んでも動かない | ニュートラルのまま。シフトアップを 1 回押す |
| 「ene1_kv40」のアプリが出ない | 8-1 の 2 のチェック。入れ直したあとは AC を起動し直す |
| とても重い・カクカクする | CM の Settings → Assetto Corsa → Video で画質を下げる。CSP の Settings で重い効果（雨・反射など）を切る |

ほかのこと（車の値の出どころ、ERS、ゴールラインの位置の変え方など）は [README.md](README.md) にある。
