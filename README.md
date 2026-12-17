# SEED 0.5.0 ｜入出力例を使った自動修復
Python 3.12で確認。追加パッケージ不要。展開先で実行する。下記は新規の lab.db を使う。--db を省くと ~/.seed/library.db がプロジェクトを横断する個人用データベースになる。全コマンドはJSONで応答する。

## テストから1か所の修正を探す

新しい repair.db で次を実行する。faulty.seed は袋数の切り上げ式に +1 と書いてしまい、30個を10個ずつ詰めると4袋と答える。

    python library.py --db repair.db add faulty.seed boxes
    python library.py --db repair.db repair boxes --file packs.json
    python library.py --db repair.db repair boxes --file packs.json --check check_boxes.json --apply-as fixed
    python library.py --db repair.db run fixed 30 10
    python library.py --db repair.db run boxes 30 10

3例で14案を探索すると、加算を減算に替える1案が残る。別の6例も通れば fixed を新規登録する。修正版は3、原版は4を返す。書き換えるのは保存用グラフのコピーだけで、元ファイルや既存の呼び出し側は変更しない。

- --file または --cases は find と同じ書式。重複排除後の0始まりの入力番号が failures の case に対応する。edit.path は graph.f0.nodes を起点とする配列添字の列。
- 対象はルート関数内の算術演算子同士、比較演算子同士、整数定数のいずれか1か所。定数候補は0、1、現在値±1のうち非負の別値。依存先や制御構造の書き換えは行わない。
- ok は要求の処理結果。status が passing なら原版が合格、no_match は候補なし、ambiguous は複数、candidate は一意の候補、registered は新規保存済み。incomplete は探索上限や実行上限に到達、rejected は追加検証失敗。candidates は探索例を通った案なので status も確認する。
- --apply-as には未使用の名前と、探索入力と重ならない --check が必要。追加例は候補の絞り込みには使わない。例が不足したままの過適合や未検証入力での不具合までは防げない。
- --limit は試す変更数（既定128）、--budget は1回の実行ノード数（既定10000）。総時間やメモリの制限ではない。信頼できる小規模な入力を使用する。

## 共通の式を見つけて再利用する

以下は空の learn.db で再現できる。価格・余り・出荷数の三つの関数を登録し、共通の袋数計算を抽出する。

    python library.py --db learn.db add examples.seed price
    python library.py --db learn.db add examples.seed spare
    python library.py --db learn.db add examples.seed shipments
    python library.py --db learn.db find --file packs.json
    python library.py --db learn.db learn
    python library.py --db learn.db learn --apply
    python library.py --db learn.db find --file packs.json
    python library.py --db learn.db exec order.seed order 37 --use boxes=seed_auto_88f6a2caa83be470@1

最初の検索は0件。learn は候補、生成した関数、抽出元の版・ノード・引数順、検証数をJSONで返す。--apply を付けると検証済みの候補を一括登録し、同名で異なる内容があれば全体を取り消す。再実行では existing を返す。元のプログラムは変更しない。2回目の検索は1件で、最後の別用途の見積もりは2000円になる。

### 抽出条件と制約

- 最新版の各ルート関数のみを調べ、同じIDの別名は一度だけ数える。自動登録用の seed_auto_ で始まる名前は抽出元から除外する。--minimum 3 で最低3個の異なるIDを要求できる。既定は2。
- 整数を想定した +、-、*、//、% の演算が2個以上あり、変数が1〜3種類の部分式を対象とする。変数を出現順に正規化し、定数・引数の再登場・演算順を保持する。出現する関数の集合が同じなら、より大きな式に含まれる小さな式は省く。
- 引数名を戻した木を元の式と照合し、各変数に -2、0、1、2、7、10、21 を入れた全組合せで値または例外の一致を調べる。全入力で例外になる候補は登録しない。入力の型や業務上の有効範囲は推定しない。呼び出し側で除数や単位などを確認する。
- 抽出元のプログラム全体の正しさ、未知の入力に対する仕様適合、開発コストの削減は保証しない。制御構造の抽象化、抽出元の自動置換、常時監視は対象外。

## 名前を知らない命令を探す

新しい search.db で次の例を試せる。packs.json に「21個を10個ずつなら3袋、30個なら3袋、31個なら4袋」という入出力例を収録した。

    python library.py --db search.db add demo.seed packs
    python library.py --db search.db add demo.seed prime
    python library.py --db search.db find --file packs.json

検索結果の matches に含まれる refs の packs@1 または id の完全な値を --use に渡す。次は登録されていない別の入力で、4袋×500円の2000円を確認する例。

    python library.py --db search.db exec order.seed order 37 --use boxes=packs@1

インラインの例（bash）でも検索できる。

    python library.py --db search.db find --cases '[[[21,10],3],[[30,10],3],[[31,10],4]]'

- 形式は [引数の配列, 期待値] の配列。整数、真偽値、リストを区別する。引数がリスト1個の例は [[[[1,2,3]],6]]。入力が同じで期待値が違う例は拒否する。
- 通常は各名の最新版を対象にする。--history で旧版も検索する。同一IDの別名は1候補にまとめる。別DBに移すときは版番号が異なる場合があるのでIDを使う。
- 引数の個数を確認し、不一致になった時点でその候補を除外する。候補の実行エラーは errors に記録し、残りの探索を続ける。case は重複を除いた例の0始まりの番号。complete が false のときは未判定の候補がある。ok は検索要求自体の成否。
- 全例に一致した候補をすべて返す。例だけでは一般的な正しさを保証できない。自動で採用、登録、更新することはない。
- ローカルの信頼できる命令に限る。全件走査で、--budget は1候補の1例ごとの実行ノード数（既定100000）。総時間・メモリの上限はない。大量の命令に対する性能は未測定。

## 登録から再利用まで
    python library.py --db lab.db add demo.seed packs
    python library.py --db lab.db run packs@1 21 10
    python library.py --db lab.db add order.seed order --use boxes=packs@1
    python library.py --db lab.db run order 21

21個を10個入りで切り上げ、3袋×500円で1500円。order.seed 内には袋数の計算式がない。boxes は今回のローカル名で、登録時に依存先もまとめて固定する。

## 予備を1袋追加する変更
    python library.py --db lab.db add reserve.seed packs
    python library.py --db lab.db run order 21
    python library.py --db lab.db exec order.seed order 21 --use boxes=packs@2
    python library.py --db lab.db add order.seed order --use boxes=packs@2
    python library.py --db lab.db run order@1 21
    python library.py --db lab.db run order 21
    python library.py --db lab.db list pack

最初の order は1500円。exec は登録せずに2000円を確認できる。再登録後は order@1 が1500円、order が2000円。list は名前の部分一致で履歴を返す。版なしは最新を参照する。sha256: で始まる完全なIDも使える。登録名は --as で変更できる。

## 別環境への移動
    python library.py --db lab.db export order@1 order-v1.json
    python library.py --db other.db import order-v1.json estimate
    python library.py --db other.db run estimate 21

既存の出力ファイルは上書きしない。IDは内容の整合性確認用で、発行者の認証機能はない。信頼できるデータだけを扱うこと。外部への自動送信はない。

## 仕様と制約
SQLiteに命令本体と名前別の版履歴を分離して保存。seed-cfg-1 形式の正規化JSONをUTF-8でSHA-256にかける。関数名は到達順の f0, f1 等に変え、行番号は0にするため保存版の診断は関数とノードを参照する。コメントや整形、関数名だけの変更は同一ID。引数名とローカル変数名は保持。意味的な同値判定は行わない。最新版と同じ内容の再登録は版を増やさない。旧版に戻す再登録は履歴を追加する。
依存関数をまとめて保存するため、別の命令との間で依存部分の保存容量が重複し得る。依存先の更新は再登録時に反映する。署名、世界共有、自然言語検索は未実装。実行制限は core.md を参照。

## 回帰テスト
    python test.py
    python -m unittest test_library test_find test_learn test_repair

後者は一時DBを作り、独立プロセスで再利用、版固定、循環呼び出し、重複、移植、不整合の検出などを確認する。

## 開発管理

main で開発し、リリース時に vX.Y.Z タグを付ける。v0.1.0 と v0.2.0 は配布済みZIPの内容から履歴を復元した。個人用DBは管理対象外。試作時の比較実験は [research/01](research/01/README.md) に収録した。実験に限り tiktoken が必要。

次の v0.6 では既存命令を組み合わせるプログラム合成を扱う。
