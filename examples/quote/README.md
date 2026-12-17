# レーザー加工見積もりの実例

リポジトリのルートから `python examples/quote/quote.py examples/quote/sample.json`。JSONの数字は説明用の仮定で、実際の料金設定ではない。ネット送信も保存も行わない。

| 入力 | 意味 |
| --- | --- |
| quantity / units_per_pack / pack_yen | 必要個数 / 1袋の入数 / 袋単価（円） |
| machine_minutes / machine_hour_yen | 加工時間（分） / 機械時間単価（円） |
| hand_minutes / hand_hour_yen | 手作業時間（分） / 作業時間単価（円） |
| overhead_yen | その他の原価（円） |
| margin_bps / tax_bps | 売上総利益率 / 税率。100 = 1%、2500 = 25% |

機械・手作業の費用は独立に円単位で切り上げ、税抜見積もりは原価 ÷ (1 − 利益率) を切り上げ、税額は切り捨てる。価格と利益率は税抜基準。見積もりの合計額は税込。サンプルでは原価2,750円、税抜3,667円、税込4,033円。税務判断や取引先への提示は行わない。

Pythonは入出力・入力検査を担当する。計算は `quote.seed` が担当し、`materials.seed` から袋数と材料金額の関数を取り込む。仕様からの部品の再利用はルートREADMEのJSONジョブ例を参照。
