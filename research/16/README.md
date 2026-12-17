# 研究16 ｜ 来店ポイントの上限を守る

[研究15](../15/README.md)の課題 F では、例がすべて30回以下だったため、上限を持たない3倍関数が検査を通った。今回は同じ課題文と例を使い、定型仕様を contract に渡した。

| 登録数 | 従来の誤答 | 初回の追加検査 | 反例保存後の再探索 |
|---:|---:|---|---:|
| 100 | 30/61 | 31回で93点を検出して棄却 | 0/61 |
| 1,000 | 30/61 | 31回で93点を検出して棄却 | 0/61 |

両条件でDBを閉じて開き直し、再探索後の関数を研究15の独立した参照計算と全入力で照合した。[結果](results.json)の runs は契約検査中の実行回数で、外部の全数照合を含まない。モデルは呼んでいない。新規のAI比較やトークン削減の測定は行っていない。

## 試す

リポジトリ直下で新しいローカルDBを使う。

    python library.py --db rewards.db add examples/triple.seed triple
    python workflow.py examples/points-job.json --db rewards.db --brief
    python workflow.py examples/points-job.json --db rewards.db --remember-failure
    python workflow.py examples/points-job.json --db rewards.db --brief

1. 初回は rejected。counterexample に入力31、正解90、実際93が入る。承認IDは発行しない。
2. --remember-failure は同じジョブで違反を再現してからローカルDBに記録する。外部の報告値は取り込まない。通常の探索は記録を書き込まない。
3. 次の探索で保存した入力を公開例に加える。3倍関数が外れ、既存の探索で解がない場合は min(90, x * 3) に相当する関数を生成する。candidate で停止する。登録する場合は同じジョブに --approve と新しい plan を渡す。記録と登録は別操作。

Python からは workflow.develop、points_contract.remember_failure、local_first.resolve の順でも試せる。既存の contract なしのジョブは従来通り動作する。

## 対応する仕様と検査

- [ジョブ例](../../examples/points-job.json)のように、引数1個の非負整数範囲と、次のどちらかの定型文を指定する。数字は半角で各9桁以内、付与率は正、上限は0以上。英語は先頭の関数名と (x) を省略できる。
  - 来店1回につき3ポイント付与。ただし最大90ポイント。
  - F(x) award 3 points per visit up to a total cap of 90.
- 文全体が一致しない場合や例・検査値が仕様と矛盾する場合はエラー。文中の数字だけを拾って推定しない。
- 上限を初めて超える回数、その直前ともう1つ前、範囲の両端を検査する。範囲外と重複を除き、未確認の入力を優先する。
- 生成した定型式と内容IDが同じ候補は、式の構造が既知なので上記の点だけを検査する。他の候補は範囲全体を検査し、最大256入力で完了できない場合や実行エラー時は incomplete で停止する。確率的な信頼度を推定する方式ではない。
- 反例の記録はジョブ名、付与率、上限、範囲、型情報を含む識別子と候補ID、入力からなる。再利用時の期待値は仕様から再計算する。既存の確認用入力は公開例へ移さない。公開例は合計32件まで。ジョブ間の一般化や自動共有は行わない。

## 再検証

    python -m unittest test_points_contract
    python research/16/measure.py | cmp - research/16/results.json
    python research/16/sweep.py

付与率6種類と上限10種類を組み合わせ、1回目から上限を超えて事前チェックで弾かれる2組を除いた58組を追加試験した。上限違反42組は全て最初の違反入力で棄却し、範囲内で正しい16組は全て通過した。必要な場合だけ反例を保存した後、加算による独立計算と計3,538入力で一致した。同じ定型仕様内での試験であり、任意の自然言語や別の業務規則には適用できない。
