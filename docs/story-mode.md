# ストーリーモード（フォーク `tanayuu4809-collab/FGA`）引き継ぎメモ

本家 FGA（`Fate-Grand-Automata/FGA`）の `52367e5` から作ったブランチ `story-mode` に、メインストーリーを放置で進める「ストーリーモード」を足している。目標は、メインストーリーを完全放置で完走すること。

## ブランチとリリース

| 名前 | 中身 |
|---|---|
| `story-mode` ブランチ | 開発用。プッシュすると Actions（`.github/workflows/story-mode.yml`）が APK をビルドし、リリース `story-mode-<run>-<attempt>` と `story-mode-latest` を更新する |
| `story-stable` ブランチ | 安定版の昇格用。`story-mode` でビルド済みのコミットをここにプッシュすると、そのビルドの APK がリリース `story-mode-stable` にコピーされる |
| `story-mode-latest` リリース | 最新ビルドの `FGA-STORY-MODE.apk` と `version.txt`（ビルド番号） |
| `story-mode-stable` リリース | 安定版の `FGA-STORY-MODE.apk` と `version.txt` |

安定版に上げる手順（例：ビルド済みの `story-mode` の先頭を上げる）:

```bash
git push origin story-mode:story-stable
```

このクラウド環境からは、タグのプッシュと GitHub API での書き込みが許可されていない。そのため、昇格はブランチで行う。

- ビルドの `versionName` は `story-mode-<run>`。アプリ内の更新ボタンは、この番号と `version.txt` を比べて新しいかを判断する。
- 本家の CI は `master` へのプッシュでしか動かないので、APK は上のワークフローで作っている。
- APK は debug ビルドで、アプリ ID は `io.github.fate_grand_automata.test`、署名はリポジトリの `fgadebug.keystore`。

## 機能と場所

ストーリーモードの処理は、ほぼすべて `scripts/.../entrypoints/AutoBattle.kt` にある。名前が `story` で始まるものを見ればよい。

- **マップ**：`storyMap()`。NEXT を、2 つのテンプレート（`story_next.png`、`story_next_small.png`）を 0.44〜1.08 倍の 17 段階の大きさで探す。見つけたら、NEXT の文字の高さの 3.8 倍下にある拠点を押す。前回見つかった大きさの前後だけを試し、全部の大きさを試すのは 3 秒に 1 回まで。見つからない状態が 20 秒続いたら止まる（`StoryNextNotFound`）。
- **クエストの選択**：`menu()` で `storyQuestPickClick` を押す。クエスト名の行の位置。もとの `menuSelectQuestClick` は報酬アイコンに当たるので使わない。
- **開始の確認**：`awaitStoryQuestStart()`。「すばやく開始」がオンなら、0.3 秒ごとに開始・AP 回復・ポッド・持ち物いっぱいを見る。オフなら、もとの `afterSelectingQuest()` の 2.5 秒待ちを使う。クエストを選んでから 8 秒は、マップの処理をしない。
- **パーティ画面**：`handleStoryPartyDialogs()`、`pressStoryPartyButton()`。自動編成の確認なら「自動編成する」、お知らせ（編成条件・編成制限・攻略のヒント）なら「閉じる」、そのあと右下の「決定」→「バトル開始」の順に押す。バトル開始の 12 秒以内に「閉じる」のお知らせが出たら「編成条件を満たしていません」とみなし、下のバーの「自動編成」を押す（1 クエスト 3 回まで）。
- **知らない画面**：`recoverFromUnknownStoryScreen()`。どの判定にも当てはまらない状態が 8 秒続いたら、閉じる／OK を押す。どちらもなければ画面中央を押す。戦闘中はしない。
- **その他**：ストーリースキップは常にオン。連続出撃のダイアログは閉じる。
- **設定（その他の設定 → 戦闘）**：ストーリーモード、画面を読み取る間隔（0.5〜5 秒、初期値 1 秒）、すばやく開始。起動画面の右列の一番上にも、ストーリーモードのチェックがある。
- **デバッグ**：ストーリーモードとデバッグモードが両方オンのときだけ、何を判定してどこを押したかを `Story: ...` のトーストで出す（`storyTrace()`）。

ストーリーモード以外の変更:

- サポート選択画面の「オススメ」タブがあるレイアウトへの対応。`SupportScreen.kt` と `SupportScreenLocations.locateCompact`。
- ホーム画面の「GitHubから更新」と「安定版だけに更新する」。`util/GithubUpdater.kt`、`ui/more/GithubUpdate.kt`。

テンプレート画像の元にしたスクショは `docs/reference-images/Jp/{story-map,story-start,party,support}/` にある。どれも 960×540 のものを 720p に引き伸ばしている。

## 分割画面（SHARK 9）

その他の設定 → 詳細 →「ゲーム領域」の「分割画面（FGOのウィンドウに合わせる）」（`GameAreaMode.Split`）を選ぶと、この方式で動く。

- **前提**：縦向きの分割画面での FGO の描き方は、2 通りある。今の SHARK 9 では、FGO は横向きの全画面（1604×720）だと思って描いている（押しつぶし）。端末の設定によっては、ウィンドウに合わせて 16:9 で描く可能性もある（ウィンドウ）。押しつぶしの場合は、それを Android が分割したウィンドウに押し込むので、等倍で縮めた場合と比べて横 0.8 倍・縦 1.0 倍に縮む。ユーザーのスクショで、判定画像の縦横の倍率を別々に変えて確かめた。
- **描き方の判定**：実行を始めるたびに、MENU・Attack・リザルト・マスター EXP・連続出撃・ドロップの判定画像を、両方の描き方で探す。0.8 以上かつ 0.05 以上の差で合ったほうを使い、判断できないときは前回の結果を使う（`SplitScreen.calibrate`）。サポート選択の判定画像は、どちらの描き方でもほぼ同じ値になるので使わない。
- **方式**：FGA には、高さ 720・描き方に合わせた幅の、仮想の画面を見せる。
  - `util/SplitScreen.kt`：実行を始めたときに、FGO が描いている範囲を読み取る。SurfaceView の範囲を優先し、なければウィンドウの中身、ウィンドウの順に使う。仮想の画面の座標を実際の画面の座標に変換する。
  - `imaging/SplitScreenshotService.kt`：縦向きのまま実寸で画面を取り込み、FGO の範囲を切り出して、仮想の画面の大きさに引き伸ばす。
  - タップ（`AccessibilityGestures`）とデバッグの枠（`AndroidImpl.highlight`）も、`SplitScreen.toScreen` で変換する。
  - ゲーム領域は仮想の画面そのものにする（`CutoutManager`）。判定や座標は、本家の横長の画面用のものをそのまま使う。
- **リザルトの連打**：分割画面のときだけ、押す位置（`Locations.resultClick`）を上に 100px ずらしている。もとの位置だと、FGO のすぐ下にある分割の境目のバーにタップが取られる。
- **フォーカス**：分割画面でタップする前に、FGO のウィンドウにフォーカスがあるかを確かめる。なければ、FGO の上端の中央を 1 回押してから、本来のタップをする（`AccessibilityGestures.ensureFgoFocus`）。
- **ユーザー補助の権限**：FGO の範囲を読むために、`tapper_service.xml` に `canRetrieveWindowContent` などを足した。この変更のあとは、ユーザー補助を一度オフにしてオンに戻す必要がある。
- **ミニ UI**：本家は縦向きのときに隠すが、このフォークでは常に出す。縦向きで、ゲーム領域が分割画面以外のまま実行しようとすると、設定のしかたを表示して止まる。
- **調べ方**：ホーム画面の「ログを共有」で、直近 1000 行のログを送れる。

## 残っている課題

1. 章の切り替え：章クリア後の演出、ターミナルの NEXT、次の章に入ったあとの流れが未確認。
2. 右上の × で閉じるお知らせ（新機能の解放、ロンドン開放など）や、「次へ」で進むお知らせ（総力戦の説明など）：画像がまだないので未対応。
3. ミクトラン：NEXT が拠点に重なる画面（`map_next_6.png`）では、手前の拠点を押してしまう。右側の階層の切り替えも未対応。
4. NEXT が画面の外にあるマップ：マップを動かして探す処理がない。
5. 16:9 以外の画面：特にパーティ画面下のバーの「自動編成」の位置は、16:9 でしか確かめていない。
6. BlueStacks 向けの修正（`bluestacks-preparty-fix` などのブランチ）は、このブランチには入っていない。

## 確認のしかた

この環境では Google の Maven に届かないので、`app` はビルドできない。`libautomata` と `scripts` だけを別のプロジェクトとしてビルドし、`:scripts:test` を回してから、プッシュして Actions で APK をビルドしている。
