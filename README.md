# SEED ｜ AIによる開発と部品の再利用

利用者がコードを書かずに、AIが過去の成果を活用してアプリを開発・変更できるかを研究しています。正しさ、必要な人間の介入、成功1件あたりの総トークンを評価します。

**[SEED 2.0 研究計画](ROADMAP.md)** · [研究18 見積もりアプリの比較計画](research/18/README.md) · [研究17までの直近の結果](research/17/README.md)

SEED 2.0 は研究の第2期です。現在のツールは信頼済みのローカル計算を対象とし、LLMへの自動接続やアプリ全体の自律開発は未実装です。

## SEED 2.0 α2 ｜ 個人用の知識単位（KU）の保存と検索

既存の型付き関数を特定の版に固定し、意味・適用範囲・出所・テストと一緒に保存できます。型・適用範囲・意味で候補を探し、必要な情報だけを表示できます。[10万件までの検索実験](research/19/README.md) · [暫定仕様](docs/seed-2.md) · [袋数計算で試す](docs/knowledge.md)

## 現行ツール ｜ 個人向け v1.0 リリース候補

Python 3.12で確認。追加パッケージ不要。展開先で実行する。下記は新規の lab.db を使う。--db を省くと ~/.seed/library.db がプロジェクトを横断する個人用データベースになる。全コマンドはJSONで応答する。

## 仕様を渡して、検証済みの候補を保存する

利用者は下のジョブのように入出力例を指定する。コードの書き換えは不要。

```sh
python library.py --db job.db add materials.seed bags
python workflow.py examples/pack-job.json --db job.db --brief
# 返った plan 値全体を <plan-id> に入れる:
python workflow.py examples/pack-job.json --db job.db --approve '<plan-id>' --brief
python library.py --db job.db run pack_count 31 10
```

最後は4を返す。実運用では例とは別に与えた `checks` が通り、候補・入力例・追加検証例・登録名に結び付いた `plan` を確認してから保存する。

- `seed-job-1` の必須項目は schema、name、examples、checks。任意の use で探索対象を限定できる（`name@version` または完全な内容IDを推奨）。repair を指定すると、その関数に対する1か所の修復を先に試せる。limits で calls（最大5）、search（最大20,000）、edits（最大128）、steps（1回の実行で最大100,000）を指定できる。
- `candidate` では候補と plan を返すだけ。登録名と内容が同じなら繰り返し登録でき、内容が違えば拒否する。承認時には同じ仕様・候補を再確認する。
- 同点は `ambiguous`。検索・合成では選んだ内容IDを select に指定して再試行できる。修復の同点は例を増やして解消する。追加チェックは候補選択のためには使わない。
- 上限に達したら `incomplete`、検証失敗は `rejected`、探索範囲に解がなければ `need_implementation`。どれも自動登録しない。新規コードをモデルに自動生成させたり、外部サービスにデータを送ったりしない。
- `--brief` を省くと各段階の詳細も返す。例の一致は未知の入力での正しさを保証しない。時間・メモリの隔離は提供しないので、ローカルで信頼した小さな入力だけを扱う。

AIの短い返答を別のJSONファイルに置く場合は `--instruction` を使う。たとえば `python workflow.py examples/pack-job.json --db job.db --brief --instruction examples/pack-instruction.json`。指示は use、repair、または use と select だけを含められる。ジョブ本体で指定した検証例・登録名は変更できない。指示ファイルを使うと、対象の演算を限定して合成時の重複候補を減らす。従来のジョブで同じ動作を有効にする場合は `"canonical_mul": true` を指定する。

### 大きなライブラリで、型を手掛かりに絞る

```sh
python library.py --db typed.db add materials.seed bags
python library.py --db typed.db add materials.seed cost
python library.py --db typed.db add materials.seed tax
python workflow.py examples/typed-materials-job.json --db typed.db
```

`types` は inputs（引数の業務型）、output（結果の業務型）、functions（固定版の参照→ `[[引数の型...], "戻り値の型"]`）を指定する。型は明示したラベルの完全一致。例えば「個数」「袋数」「金額」は実行時に整数でも、探索では別の型として扱える。型の一致だけで計算の正しさを保証せず、今までと同じく独立チェックと承認を要求する。型の指定はこのジョブの探索制約で、保存先の関数に型宣言を書き加えない。

未記載の命令は型付き探索に含めない。版番号か内容IDを指定し、カタログ最大2,000件、ジョブ全体64 KiB、プランニング最大100,000組、従来と同じく最大8引数・5呼び出し。上限に達した場合は登録しない。[1,000命令の計測と失敗例](research/05/README.md)を参照。

### 型をライブラリに登録して再利用する

```sh
python library.py --db typed.db add materials.seed bags --signature '[["Quantity","PackSize"],"Packs"]'
python library.py --db typed.db add materials.seed cost --signature '[["Packs","UnitYen"],"NetYen"]'
python library.py --db typed.db add materials.seed tax --signature '[["NetYen"],"GrossYen"]'
python workflow.py examples/registered-materials-job.json --db typed.db --brief
```

ジョブの `types` は inputs と output だけでよい。functions を省くと、各命令の最新版に保存されている型を検索に使う。型のない最新版は対象外で、旧版へ勝手に戻らない。use で型付きの名前や明示版だけに絞れる。修復元も型を保存した名前または明示版を指定する。従来どおり functions を明示して、ジョブ限定の型を使うこともできる。

- 既存命令への追記は `python library.py --db typed.db signature bags@1 --set '[["Quantity","PackSize"],"Packs"]'`。確認は `signature bags@1`。一度保存した型は同じ版では上書きしない。コードを更新した新しい版には、必要なら型を改めて付ける。
- 型は内容IDではなく「名前＋版」に保存する。同じコードでも、別名なら別の業務上の型を持てる。型付きジョブを承認して登録した関数の型も、次のジョブで再利用できる。
- 自動取得した版・型は承認IDに反映される。検索対象が変わったら、候補を確認し直す。固定版だけを使う場合は use に指定する。
- 名前・版を指定して export/import すると型も移せる。内容IDだけの export には型を付けない。型情報付きバンドルの整合性確認は、発行者の認証ではない。

[1,000命令での再計測](research/08/README.md)では、型カタログを事前登録するとジョブのJSONが40,002から321バイトになった。初回の型付けや、業務上の意味の確認は別途必要。

### 型が同じ候補を、例の値から絞る

型カタログ付きのジョブで `"value_join": true` を指定できる。3段のデータフローが「整数の中間値を返す関数 → 中間値と元の引数を掛けて固定値を足す → 小計に正の整数で割った商と固定値を足す」の形に限られると確認できたら、期待値から小計を厳密に逆算する。すべての例でつながる組み合わせだけを通常どおり実行し、追加チェックと承認を要求する。関数名は判定に使わない。形が違う場合は同じ型付き探索へ戻る。詳しくは[同型1,000命令の再試験](research/06/README.md)。

一部の命令だけに逆算を適用するには `"value_join": true` と `"partial_join": true` を両方指定する。同じ3段の型構造で、逆算できない中間関数は実行して値を求め、逆算できる末尾との組み合わせも照合する。末尾の式が整数上で必ず増えると証明できれば有限範囲を二分探索し、証明できなければ順方向で調べる。上限に達したら、途中で一致した候補があっても暫定候補であり、登録できない。[混在試験と計測](research/07/README.md)を参照。

[レーザー加工見積もりの実例](examples/quote/README.md) · [開発計画と残る検証](ROADMAP.md)

## 入出力例から税込材料費の関数を作る

空の synth.db に、袋数の切り上げ、金額の乗算、税額の加算という3関数を登録する。例題では税率を10%に固定し、合計額にかかる税の1円未満を切り捨てる。入力は必要な個数、1袋の容量、袋単価の順。容量は正、数量と単価は非負の整数とする。

    python library.py --db synth.db add materials.seed bags
    python library.py --db synth.db add materials.seed cost
    python library.py --db synth.db add materials.seed tax
    python library.py --db synth.db synth --file materials.json

探索用の4例から4,725式を調べ、3回の呼び出しで一致する候補が2件残る。掛け算の引数順だけが異なる。cost の引数を数量、単価の順にした tax(cost(bags(p0,p1),p2)) のIDを指定して別の4例で検証し、保存する。

    python library.py --db synth.db synth --file materials.json --check check_materials.json --select sha256:9983a22e8dbbcdc69b07dfedf6f0f820ad14cadcff3c634b757f1a965bac049a --apply-as price
    python library.py --db synth.db run price 46 9 145

46個なら6袋、税抜870円、税込957円。個人DBで候補を限定するには --use bags@1 --use cost@1 --use tax@1 を両方の synth コマンドに付ける。保存した関数は依存先を含み、export/import で別DBに移せる。

### 合成範囲と判定

- 指定がなければ各名の最新版を対象に同じIDをまとめる。登録済み関数の引数は最大8個。入力変数と関数呼び出しから式を作る。引数の並べ替え、再利用、未使用を許す。定数は引数なしの関数として登録できる。
- --calls は式中の総呼び出し数の上限（既定3、1〜5）。登録済み関数内部の呼び出しは数えない。最初に一致した呼び出し数の全候補までを調べる。さらに長い式は比較しない。
- --limit は試す式数（既定20000）、--budget は式と入力例の組ごとのノード数（既定10000）。例に対する実行エラーは不一致として扱い、探索や実行の上限で判定できない場合は incomplete で保存を止める。候補数は急増するため小さな信頼済みライブラリ向け。時間やメモリ全体の上限はない。
- status が no_match なら範囲内に一致なし、ambiguous なら複数、candidate なら一意または選択済み。--select は今回の最少呼び出し候補の完全なIDに限る。--apply-as は未使用の名前と重複しない入力の --check が必要。追加検証で不一致なら rejected、登録成功なら registered。例だけで未確認入力の正しさは保証できない。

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
    python -m unittest discover

後者は一時DBを作り、独立プロセスで再利用、版固定、循環呼び出し、重複、移植、不整合の検出などを確認する。

## 開発管理

main で開発し、リリース時に vX.Y.Z タグを付ける。v0.1.0 と v0.2.0 は配布済みZIPの内容から履歴を復元した。個人用DBは管理対象外。試作時の比較実験は [research/01](research/01/README.md) に収録した。実験に限り tiktoken が必要。

[比較検証02](research/02/README.md) では短い実装とJSONの往復を計数した。モデルによる総開発効率の改善は未確認。

## Pythonから先にローカル探索を試す

既存の seed-job-1 と登録済みのライブラリを使う。標準ライブラリのみで動作する例。

    from library import Library, build, snapshot
    from local_first import resolve

    lib = Library(':memory:')
    lib.save('double', snapshot(build('def double(x): return x*2'), 'double'))
    job = dict(schema='seed-job-1', name='twice', examples=[[[3],6]], checks=[[[7],14]])
    report, fn = resolve(lib, job, backend='python')
    assert report['route'] == 'local' and fn(9) == 18
    lib.db.close()

既定の backend='seed' はSEEDの実行器を使う。'python' は再帰のない単一returnの式だけをPythonの関数へ変換する。ループや分岐のある候補なら unsupported として止まる。変換後の呼び出しにはSEEDの実行予算は適用されない。

候補がない場合だけ route='request' に名前と公開例を返す。任意の fallback を指定すると、この要求を引数に1回呼び出し、返されたPython関数を例と追加チェックで検証する。呼び出し側が用意する信頼済みの関数に限る。コールバック自身の例外は呼び出し側で扱う。未信頼のモデル出力を直接実行しないこと。通信や自動登録は行わない。曖昧、探索未完了、検証失敗なら関数を返さず停止する。候補の採用は従来の承認フローで行う。例への一致だけで未知入力の正しさは保証できない。

[研究10の比較結果と反例](research/10/README.md)

## 研究11 ｜ 登録前に、答えが分かれる入力を尋ねる

    python library.py --db days.db add examples/days.seed days
    python workflow.py examples/days-job.json --db days.db --brief

新しいDBでは、24時間単位の日数計算で status が need_example になり、25時間に対する候補 1 と 2 が返る。この時点では承認IDを発行しない。仕様に沿った答えを examples に追加し、同じジョブを再実行する。候補のどちらも誤りなら、正しい値を指定する。

任意の boundary は各引数の整数範囲を両端込みで指定する。既定は検査なし。詳しくは[対象と限界、再現試験](research/11/README.md)を参照。

## 研究12 ｜ 候補を効率よく絞る質問を選ぶ

整数範囲を指定したジョブに `"question_policy": "information"` を追加すると、公開例に一致する登録関数が複数ある場合に、回答から得られる情報量が大きい入力を尋ねる。省略時は従来の方式を使う。

    from library import Library, build, snapshot
    from workflow import develop

    lib = Library(':memory:')
    for t in range(1, 9):
        lib.save(f't{t}', snapshot(build(f'def f(x): return x >= {t}'), 'f'))
    job = dict(schema='seed-job-1', name='eligible', boundary=[[0, 9]],
               question_policy='information', examples=[[[0], False], [[8], True]],
               checks=[[[9], True]])
    result = develop(lib, job)
    assert result['status'] == 'need_example'
    assert result['question']['args'] == [4]
    lib.db.close()

例えば仕様上 4 が対象外なら、`[[4], false]` を JSON の examples に追加して再実行する。残るしきい値は 5〜8 の4候補。[比較実験と探索の上限](research/12/README.md)

## 研究13 ｜ 3条件のAI比較

[独立した6回の回答と再現手順](research/13/README.md)。4課題を2回ずつ試し、計算結果は全条件で8件正解。入出力本文は Python 単体625、Python＋関数740、SEED 653トークン。内部推論を含む実使用量は未測定。

## 研究14 ｜ 未解決の課題に合わせて依頼文を絞る

[共通フィルターの使い方と比較結果](research/14/README.md)。研究13の4課題で関数の提示を絞り、独立したAIで再実施した。Python＋関数と SEED はともに8件合格。依頼・返信本文の合計は724対573トークン。実使用量での検証は残る。

## 研究15 ｜ 登録関数の増加と誤採用

[7課題・4段階の試験](research/15/README.md)で、1,000関数のうち13関数だけを残しても自律解決は同じ5件だった。来店ポイントの上限を見落とし、AI回答を含む最終合格は6件。上限を超える例を1件加えた追加試験では7件合格した。

## 研究16 ｜ 仕様違反を検出し、反例を次の探索に使う

[来店ポイントの例と再現手順](research/16/README.md)。任意の contract に定型仕様を指定すると、31回で93点を返す候補を上限90点の違反として棄却する。明示的に反例を保存すると、再探索では31回を検査例に加え、既存部品で解けない場合は上限付きの式を生成する。関数の登録には別途承認が必要。

## 研究17 ｜ 失敗した位置を別の課題の検査に使う

[来店ポイントから5課題への転用試験](research/17/README.md)。検査1回で見つけた誤候補は記録の有無にかかわらず15件中5件。記録を使うと規則の適用漏れを先に発見できたが、適用側を先に試す固定ルールと同じ成績だった。既存の承認手順は変更していない。
