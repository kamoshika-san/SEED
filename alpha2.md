# SEED 2.0 α2 検索試作

kamoshika-san/SEED の α1 ルートに3ファイルを展開。標準ライブラリのみ。既存の docs/knowledge.md の袋数例を登録後に実行する。

    python -m unittest test_knowledge test_ku_search
    python ku_search.py --db ku-demo.db '[["Quantity","PackSize"],"Packs"]'
    python ku_search.py --db ku-demo.db '[["Quantity","PackSize"],"Packs"]' --scope 'レーザー加工見積もり・同一素材の袋買い' --ref packs@1 --level 2

型は順序込み、用途は文字列の完全一致。--dep に組み込み依存関数の内容IDを繰り返し指定するとすべてを含む候補を返す。既定は名前順に各最新版のみ、最大10件（--limit 1〜100）。--ref は版やKUの内容IDを指定できる。要確認の最新版から旧版への自動切替はしない。--include-review で検査失敗を含む候補も調査できる。tested は記録済み検査の成功のみを意味する。採用や実行は行わない。

--level 0 は空配列、1 は参照・ID・型・検査状態、2 は意味・用途・契約・依存、3 は実装グラフと初期テスト、4 は出所・集計・検査履歴までを累積表示。履歴に個人情報を含む場合がある。信頼済みローカルDB用。表示量の制御でありアクセス制御ではない。内部でα1の _read と _summary を使用し全候補を順次検査する。大規模性能・総トークン節減は未測定。
