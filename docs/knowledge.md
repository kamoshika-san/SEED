# α1 ｜ Knowledge Unit を保存して使う

KUは、登録済みの関数の特定の版と、その使い道・検証例をまとめる。Python標準ライブラリと既存のSQLite DBを使う。対象は信頼済みのローカルなSEED関数。任意のPythonコードを取り込む機能や隔離実行はない。

## 袋数の例

リポジトリ直下で、新しい ku-demo.db を使用する。

    python library.py --db ku-demo.db add materials.seed bags --signature '[["Quantity","PackSize"],"Packs"]'
    python knowledge.py --db ku-demo.db put examples/bags-ku.json
    python knowledge.py --db ku-demo.db show packs@1
    python knowledge.py --db ku-demo.db run packs@1 '[21,10]'
    python knowledge.py --db ku-demo.db check packs@1
    python knowledge.py --db ku-demo.db evidence packs@1
    python knowledge.py --db ku-demo.db history packs

1袋10個で必要数21個なら value は3。入力は[KU定義](../examples/bags-ku.json)を参照。最初のコマンドはデモ用の関数を登録する。既存の型付き関数を使う場合はその固定版を指定し、関数を登録し直す必要はない。--db の既定は ~/.seed/library.db。

| 操作 | 結果 |
|---|---|
| put FILE | 定義を検査し、初期テストがすべて通った場合だけ保存する。同じ定義なら元の版を返し、最新版を巻き戻さない |
| show REF | 定義、内容ID、版、検査と実行の件数・成功件数・所要時間合計（ns） |
| run REF JSON | 引数配列を渡して実行。成否と所要時間を記録する |
| check REF | 初期テストを再実行。--tests FILE を付けると別のテスト配列を実行する |
| evidence REF | 初期テストと追加検査の入力・期待値・合格数・失敗内容を時系列で返す |
| history NAME | 指定名のKUの版、ID、作成時刻を返す |

REF はKU名（最新）、名前@版、KUの内容IDのいずれか。関数とKUの名前空間と版番号は独立している。再現性が必要な場合は版またはIDを固定する。CLIはJSONを返し、実行・検査に失敗した場合は終了コード2。

## 保存の規則

- seed-ku-1 で name、implementation、meaning、scope、provenance、tests を必須とする。implementation は既存の型付き関数の 名前@版 に限る。contract は任意の説明文。scope は適用範囲の記述でありアクセス制御は行わない。contract は研究16のジョブ検査とは独立した説明欄で、自動執行しない。
- 型は登録関数の業務型を引き継ぐ。引数の個数を検査する。業務上の単位や入力値の正しさは呼び出し側の責任。依存先は埋め込まれた各関数のスナップショットからハッシュを算出する。組み込み演算は対象外。
- 名前・初期テストの順序・出所を含めた定義と固定実装情報を正規化したJSONからSHA-256を計算する。テストは [[引数配列,期待値], ...] の1〜64件。入力の重複を認めず、真偽値と整数を区別する。1回の実行予算は10,000ステップ。
- 最初の利用時に ku_units、ku_versions、ku_events を追加する。既存の objects、versions、signatures は参照のみ。KU登録はトランザクション内で行う。旧版の自動変換や削除は行わない。保存はテストに合格した記録で、workflow の承認や形式的な証明を意味しない。
- 追加テスト例は [[[21,10],3],[[0,1],0]]。1件でも失敗すると当該KUの状態は review_required になり、以後この版のKU経由の実行を停止する。後日の合格で過去の失敗を取り消さない。誤った期待値を含め、原因を確認し、修正した実装や検査例で新版を作る。元のライブラリの直接実行や他のKUは変更しない。
- 通常実行の成功は実行器が値を返したことだけを表す。通常実行の入力・戻り値は履歴に残さない。明示的な検証の入力・期待値・失敗時の出力は個人DBに保存される。機密値を含むDBは公開しない。

## Python から利用する

    import json
    from pathlib import Path
    from contextlib import closing
    from knowledge import Knowledge

    with closing(Knowledge('ku-demo.db')) as store:
        spec = json.loads(Path('examples/bags-ku.json').read_text())
        ku = store.put(spec)
        report = store.check(ku['id'], [[[31, 10], 4]])
        assert report['status'] == 'tested'
        assert store.invoke(ku['id'], [21, 10])['value'] == 3
