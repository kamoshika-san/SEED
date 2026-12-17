# SEED 0.3.0 ｜入出力例による命令検索
Python 3.12で確認。追加パッケージ不要。展開先で実行する。下記は新規の lab.db を使う。--db を省くと ~/.seed/library.db がプロジェクトを横断する個人用データベースになる。全コマンドはJSONで応答する。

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
依存関数をまとめて保存するため、別の命令との間で依存部分の保存容量が重複し得る。依存先の更新は再登録時に反映する。署名、世界共有、意味検索、自動抽象化は未実装。実行制限は core.md を参照。

## 回帰テスト
    python test.py
    python -m unittest test_library test_find

後者は一時DBを作り、独立プロセスで再利用、版固定、循環呼び出し、重複、移植、不整合の検出などを確認する。

## 開発管理

main で開発し、リリース時に vX.Y.Z タグを付ける。v0.1.0 と v0.2.0 は配布済みZIPの内容から履歴を復元した。個人用DBは管理対象外。試作時の比較実験は [research/01](research/01/README.md) に収録した。実験に限り tiktoken が必要。

次の v0.4 では重複する処理の抽出を扱う。
