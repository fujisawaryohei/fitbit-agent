# Functional Design Plan — `dbx-unit2-ldp`（Unit 2: LDP Bronze → Silver Pipeline）

## 対象スコープ
- **PR #3（US-DBX-03 / Issue #25）**: `fitbit` カタログ初期化、Auto Loader による Bronze Streaming Tables 9 種、Serverless LDP パイプライン定義
- **PR #4（US-DBX-04 / Issue #26）**: Silver 日次 9 テーブル + 縦持ち明細 3 テーブル、LDP Expectations、重複排除

## 前提（Unit 1 で確定済み・変更しない）
- 入力は Unit 1 が UC Volume に書く契約 A のファイル:
  `/Volumes/fitbit/bronze/raw_landing/{domain}/ingested_dt=YYYY-MM-DD/chunk_{start}_{end}_{run_id}.json`
- 1 ファイル = 1 エンベロープ `{run_id, domain, start_date, end_date, ingested_at, payload}`。`payload` は Fitbit API の応答そのまま
- `activities` の `payload` は 9 リソースの統合（`activities-steps` などのキーごとに `[{dateTime, value}]`。`value` は文字列）。404 だったリソースのキーは無い
- 同じ日付が複数のファイルに入りうる（daily は「前日＋当日」を毎日取り直す。バックフィルとも重なる）
- 要件 FR-01 のパス例は `dt=YYYY-MM-DD` だが、実装は `ingested_dt=`（取込日）。Silver の日付はファイルパスではなく `payload` の日付を使うので、この違いは影響しない
- LDP のコードは Python（Issue の指定どおり `bronze_tables.py` / `silver_tables.py`）。API は新しい `from pyspark import pipelines as dp` を使う（旧 `import dlt` は使わない）

## 生成チェックリスト（回答を受け取ってから作る）

`aidlc-docs/construction/dbx-unit2-ldp/functional-design/` に以下 3 ファイルを作る:

- [x] **Step 1**: `domain-entities.md` — カタログ・スキーマ・Volume、Bronze 9 テーブルの列定義、Silver 12 テーブルの列定義とキー、`zone_key` / `stage_key` の値の一覧
- [x] **Step 2**: `business-logic-model.md` — Auto Loader 取込フロー、ドメインごとの Silver 変換（展開・ピボット・型変換）、重複排除のアルゴリズム、パイプラインの実行モード
- [x] **Step 3**: `business-rules.md` — Expectations の一覧と違反時の扱い、冪等性ルール、セキュリティ（SECURITY-06/13）、テスト方針と Hypothesis PBT のプロパティ一覧

---

## Functional Design 確認質問

`[Answer]:` の後に選択肢のアルファベットを書いてください。迷うものは推奨のままで構いません。

> 回答者: Gemini（Antigravity）。ユーザーの指示で、設計の選択肢の質問は Antigravity が回答する（Agent Bridge のメッセージ id 13 → 14、2026-12-27）。

---

### Question 1: カタログ名と dev / prod の分け方
要件と Unit 1 の書き込み先は `fitbit` カタログ（`/Volumes/fitbit/bronze/raw_landing`）です。一方、`databricks.yml` の変数は `catalog: dev_fitbit`（prod は `prod_fitbit`）、`schema: health_data` のままで、食い違っています。

A) どのターゲットも `fitbit` カタログに統一する。`databricks.yml` の `catalog` 変数の既定値を `fitbit` に直し、使わない `schema` 変数は消す。変数は残すので、将来カタログを分けたくなったら上書きできる（個人用ワークスペース 1 つなので、これが一番単純・推奨）
B) ターゲットごとにカタログを分ける（dev は `dev_fitbit`、prod は `prod_fitbit`）。Unit 1 の Volume 書き込み先もジョブのパラメータでターゲットに合わせる（分離は強いが、カタログ作成と Unit 1 の設定変更が増える）
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 2: Bronze テーブルでの `payload` の持ち方
9 ドメインの `payload` は形がまったく違い、`activities` には `activities-steps` のようなハイフン入りのキーもあります。

A) エンベロープの列（`run_id`, `domain`, `start_date`, `end_date`, `ingested_at`）は型付きの列にし、`payload` は **VARIANT 型** で原本のまま持つ（Auto Loader の `schemaHints` で指定）。エンベロープに列が増えたときは `schemaEvolutionMode=addNewColumns` で追従する。Fitbit 側の項目追加で Bronze のストリームが止まらない。Silver では `payload:"activities-steps"` のように取り出す（推奨）
B) `payload` の中まで Auto Loader に型推論させ、ネストした構造体の列にする。新しい項目が出たら `addNewColumns` で列を足す（項目が増えるたびにストリームが一度止まって再起動する。ドメインごとにスキーマが大きく育つ）
C) `payload` を JSON 文字列（STRING）のまま持ち、Silver で `from_json` する（どの環境でも動くが、Silver 側でスキーマを全部書く必要がある）
D) Other (please describe after [Answer]: tag below)

[Answer]: A（補足: Bronze では `_rescued_data` も有効にしておく）

---

### Question 3: Bronze に足すメタデータ列（来歴・SECURITY-13）
エンベロープにはすでに `ingested_at`（Unit 1 が API から取得した時刻）があり、要件の「`ingested_at` を付与」と名前がぶつかります。

A) エンベロープの `ingested_at` はそのまま使い（Silver の重複排除の基準にする）、Bronze 側で `source_file`（`_metadata.file_path`）、`source_file_modified_at`（`_metadata.file_modification_time`）、`bronze_loaded_at`（Bronze に入った時刻）の 3 列を足す（推奨）
B) Bronze に入った時刻を `ingested_at` と呼び、エンベロープの `ingested_at` は `fetched_at` に名前を変える（要件の字面に合うが、Unit 1 の契約名と食い違う）
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 4: カタログ・スキーマ・Volume の作り方（`setup_catalog.sql`）
A) `setup_catalog.sql` を `CREATE ... IF NOT EXISTS` だけの何度流しても安全な SQL にし、初回だけ手で 1 回流す（SQL エディタか `databricks` CLI）。手順は README に書く。DABs の development モードはスキーマ名に `dev_<ユーザー名>_` を付けてしまい、Unit 1 の固定パスとずれるので、スキーマと Volume は DABs では管理しない（推奨）
B) カタログだけ SQL で作り、スキーマと Volume は DABs の `resources.schemas` / `resources.volumes` で管理する（development モードの名前の付け替えを外す設定が必要）
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 5: テストの方針（CI に PySpark が無い）
CI は Python 3.11 で `uv sync --locked` するだけなので、PySpark も LDP の `dp` モジュールもありません（`databricks-connect` は Python 3.12 のときだけ入ります）。

A) テーブル名・入力パス・Auto Loader のオプション・Expectations・キーの対応表（`zone_key` / `stage_key`）などを **PySpark に依存しない純粋な Python のモジュール** に定義し、CI ではそれをテストする（PBT を含む）。`bronze_tables.py` / `silver_tables.py` はその定義を読んで LDP に登録するだけの薄い層にし、`databricks bundle validate` と dev 環境へのデプロイ・実行で確かめる。Silver の変換で行が正しく出るかは、純粋な Python で書いた参照実装でテストする（推奨）
B) 開発用の依存に `pyspark` を足し、CI でローカルの SparkSession を立ててテストする（変換は実物に近い形で試せるが、CI に Java が要り、遅くなる。LDP の `dp` のデコレータはローカルでは動かない）
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Question 6: Silver の重複排除のやり方（PR #4）
同じ日付が何度も取り直されるので、日付ごとに最新の `ingested_at` の値を残します。個人 1 人分のデータで、量はごく小さい前提です。

A) Silver を **マテリアライズドビュー** にし、日付（明細はそのキー）ごとに `ingested_at` が最新の行を残す（窓関数）。毎回まとめて計算し直すので単純で、バックフィルで過去分が直っても自然に反映される（推奨）
B) Silver を Streaming Table にし、LDP の **AUTO CDC**（`create_auto_cdc_flow`、`keys=metric_date`、`sequence_by=ingested_at`、SCD Type 1）で取り込む（差分処理で LDP らしいが、明細テーブルでのキー設計と、遅れて届いた古いデータの扱いを詰める必要がある）
C) Other (please describe after [Answer]: tag below)

[Answer]: A（タイブレークは決定的にする。`ingested_at` が同じなら `source_file_modified_at`、さらに `source_file` の降順）

---

### Question 7: Expectations に違反した行の扱い（PR #4）
A) 日付が NULL・キーが NULL・負の値など「明らかに壊れている」行は **除外**（`expect_or_drop`）。SpO2 が 0〜100 の外、心拍が 20〜250 の外のような「ありえなくはないが怪しい」値は **警告だけ**（`expect`、行は残して件数をメトリクスに記録）（推奨）
B) どの違反でも **パイプラインを止める**（`expect_or_fail`）（厳格だが、Fitbit 側のデータ 1 件でその日の更新が全部止まる）
C) どの違反も **警告だけ** にして行は全部残す
D) Other (please describe after [Answer]: tag below)

[Answer]: A
