# Databricks Unit 2（LDP Bronze / Silver）設計判断・用語解説メモ

Unit 2（`dbx-unit2-ldp`: LDP Bronze → Silver パイプライン）の Functional Design で確定した設計方針（Q1〜Q8）と、関連する Databricks / データ基盤の重要用語・概念をまとめたリファレンスです。

---

## 1. Unity Catalog の 3 階層と DABs `dev` モードの注意点（Q1・Q4）

- **Unity Catalog の 3 階層**:
  Databricks のデータ資産は `カタログ . スキーマ . テーブル（または Volume）` で管理します。
  - 本プロジェクト: 単一カタログ `fitbit` 配下に `bronze` / `silver` / `gold` の 3 スキーマと、生 JSON 着地用の UC Volume（`/Volumes/fitbit/bronze/raw_landing`）を配置します。
- **なぜ Catalog / Schema / Volume を `setup_catalog.sql` で作るのか？**:
  - Databricks Asset Bundles（DABs）の `mode: development` では、複数人開発での衝突を防ぐため、DABs 管理下のスキーマ名に **`dev_<ユーザー名>_` のようなプレフィックスが自動付与** されます。
  - Volume まで DABs 管理にすると、パスが `/Volumes/fitbit/dev_<user>_bronze/...` に変わり、Unit 1（Ingestion）の固定出力パスとズレてしまいます。
  - そのため、土台となる Catalog / Schema / Volume の作成だけは、何度流しても安全な **`CREATE ... IF NOT EXISTS` SQL（`setup_catalog.sql`）** を初回 1 回実行する運用とします。

---

## 2. `VARIANT` 型と `_rescued_data`（半構造化 JSON の扱い）（Q2・Q8）

- **`VARIANT` 型とは？**:
  - Databricks（DBR 15.3+ / Serverless）で使える、**「JSON などの半構造化データをそのまま格納でき、かつ高速に項目を取り出せる専用データ型」** です。
  - 文字列（`STRING`）として JSON を保存するより検索・解析が高速で、逆に厳密な構造体（`STRUCT`）でスキーマ固定するより項目追加・構造変化に強いのが特長です。
- **なぜ Bronze の `payload` を `VARIANT` にするのか？**:
  - Fitbit の 9 ドメインは JSON の構造がバラバラで、`activities-steps` のようなハイフン付きキーや、SpO2 期間取得のように **トップレベルが JSON 配列 `[...]`** で返るエンドポイント（Q8）も混在します。
  - エンベロープの外枠 5 列（`run_id`, `domain`, `start_date`, `end_date`, `ingested_at`）だけを型付きの列にし、中身の `payload` を `VARIANT` にしておくことで、**Fitbit 側で将来項目が増えても Bronze ストリームが一切止まらず**、オブジェクト・配列のどちらでも原本のまま取り込めます。
  - Silver 側では `payload:['activities-steps']`（角かっこ＋単一引用符）や配列展開で必要な項目だけ型安全に取り出します。
- **`_rescued_data`（救済列）とは？**:
  - Auto Loader が想定外の型や壊れたデータを受け取った際、エラーで落とさずに退避してくれる安全ネット用の列です（データロスト防止）。

### 補足：エンベロープ・Bronze の `payload`・`VARIANT` 型の内部構造
- **エンベロープ（Envelope = 封筒）とは？**:
  - Fitbit API から返ってきた生データ（手紙）をそのまま保存すると、「いつ取得したか」「どの期間か」「どのジョブ実行か」が分からなくなります。
  - そこで **「宛名・消印が書かれた封筒（`run_id` / `domain` / `start_date` / `end_date` / `ingested_at` の 5 項目）」の中に「Fitbit の生 JSON（手紙 = `payload`）」を入れて保存するパターン** をエンベロープと呼びます。
- **Bronze の `payload` 列とは？**:
  - Auto Loader が上記 JSON を読み込むと、**1 ファイル = 1 行** になり、封筒の 5 項目は独立した型付きの列に、**`"payload"` の中身だけが丸ごと 1 列（`payload` 列）に格納**されます。
- **`VARIANT` 型が保存される実態のデータ構造**:
  - SQL で見ると普通の JSON に見えますが、Delta Lake（Parquet）上の実態はただのテキスト文字列ではなく、**`metadata`（キー名を ID 化した辞書バイナリ）と `value`（型タグ + オフセット表 + バイナリ値）の 2 本のバイナリ列**で保存されます。
  - 毎回 JSON 文字列を先頭からパースし直す必要がなく、目的のキー（例：`payload:['activities-steps']`）へ直接ジャンプできるため高速で、さらに Databricks の **Variant Shredding** 最適化によりよく使うキーは自動で列指向化されます。

---

## 3. データ来歴（Lineage）と 2 つのタイムスタンプ（Q3）

Bronze テーブルでは、**「API から取得した時刻」と「Bronze へ取り込んだ時刻」**、さらに **元ファイル情報** を分けて保持します（`SECURITY-13` 監査証跡）。

| 列名 | 意味 | 主な用途 |
|---|---|---|
| `ingested_at` | Unit 1 が **Fitbit API から取得した時刻**（契約 A エンベロープ由来） | Silver 層での「最新勝ち重複排除」の主基準 |
| `bronze_loaded_at` | Auto Loader が **Bronze テーブルへ取り込んだ時刻** | パイプライン遅延の監視・監査 |
| `source_file` | 読み込み元の JSON ファイルパス（`_metadata.file_path`） | 行単位のデータ来歴追跡・重複時タイブレーク |
| `source_file_modified_at` | 元 JSON ファイルの更新時刻（`_metadata.file_modification_time`） | 同時刻 `ingested_at` の場合の決定論的タイブレーク |

---

## 4. PySpark 非依存の薄い層設計（CI テスト方針）（Q5）

- LDP の新しい Python API（`from pyspark import pipelines as dp`）は Databricks クラウド側で動かす前提のため、GitHub Actions（Python 3.11・Java なし）上では直接実行できません。
- そこで以下の 2 層に分離します：
  1. **純粋 Python モジュール（PySpark 非依存）**: テーブル名・入力パス・Auto Loader オプション・Expectations 定義・`zone_key` / `stage_key` マッピング・Silver 変換の参照実装を定義し、GitHub Actions CI でユニットテスト & **Hypothesis PBT** を高速実行する。
  2. **薄い LDP 登録層（`bronze_tables.py` / `silver_tables.py`）**: 上記定義を読み込んで `dp` に登録するだけにとどめ、`databricks bundle validate` と dev 環境デプロイで検証する。

---

## 5. バックフィル方針（Append-Only → 最新勝ち重複排除）と Materialized View vs AUTO CDC（Q6）

### なぜ「全消し全入れ（Bulk Update）」にしないのか？
- **上流（UC Volume / Bronze）は追記のみ（Append-Only）**: 既存ファイルを消さずに `chunk_{start}_{end}_{run_id}.json` として新規追加するため、途中失敗しても過去データが無傷で、部分穴埋め（「先週の 3 日分だけ」）も安全に行えます。
- **下流（Silver）で最新勝ち重複排除**: 一意キーごとに `ingested_at` が最新の 1 行だけを残すため、何回バックフィルしても重複行は発生しません。

### 承認済みの重複排除方式：日付単位のスナップショット最新採用（`BR-U2-06`〜`09`）
- 単純な `log_id` 単位の重複排除だと、Fitbit 側で後から削除した食事・体重記録が古いファイルから復活してしまいます。
- そのため、**日付ごと**（`activities` のみ部分 404 を考慮して **`(日付, リソース)` ごと**）に「その日付を取得期間に含む最新のエンベロープ」を `ingested_at DESC, source_file_modified_at DESC, source_file DESC` で 1 つ採用し、その日の行はそのエンベロープだけから取り出します。

### テーブル粒度ごとの主キー（Unit 2 承認済み設計）

| Silver テーブル種別 | 主キー（Grain） | 最新採用の単位 |
|---|---|---|
| 日次 8 テーブル（`silver_heart_rate_daily` / `silver_nutrition_daily` 等） | `metric_date` | 日付ごとの最新エンベロープ |
| `silver_activities_daily` | `metric_date` | `(日付, リソース)` ごとの最新エンベロープ（部分 404 保護） |
| `silver_body_weight` | `log_id` | 日付ごとの最新エンベロープ |
| `silver_heart_rate_zones`（縦持ち） | `(metric_date, zone_key)` | 日付ごとの最新エンベロープ |
| `silver_sleep_stages`（縦持ち） | `(log_id, stage_key)` | 日付ごとの最新エンベロープ |
| `silver_food_logs`（食事明細） | `log_id` | 日付ごとの最新エンベロープ |

### Materialized View（採用）vs Streaming Table + AUTO CDC
- **Materialized View（採用）**: 窓関数（`ROW_NUMBER() = 1`）のクエリ結果を物理テーブルとして自動最新化する仕組み。個人 1 人分のデータ（数年でも数千行）なら数秒で再計算でき、バックフィルや過去データ修正時にも最もシンプルかつ決定論的に整合します。
- **Streaming Table + AUTO CDC（旧 `APPLY CHANGES INTO`）**: 変更差分をストリーミングで自動 Upsert する機能。数億行規模の大規模データでは強力ですが、本プロジェクト規模では複雑さが勝るため不採用としました。

---

## 6. LDP Expectations（データ品質制約の 3 段階）（Q7）

LDP ではテーブル定義にそのままデータ品質ルール（Expectations）を宣言でき、違反データへの対応を 3 段階から選べます。

| デコレータ | 違反時の動き | 本プロジェクトでの使い分け |
|---|---|---|
| **`expect`**（警告のみ） | 行は残し、違反件数のみ Databricks UI のメトリクスへ記録 | SpO2 が `0〜100` 外、心拍が `20〜250` 外など「センサー異常値の可能性はあるが即削除は避けたい」値 |
| **`expect_or_drop`**（除外） | 壊れた行だけ落としてパイプラインは継続 | `metric_date IS NULL`、主キー NULL、歩数が負数など「明らかに構造破損している行」 |
| **`expect_or_fail`**（即停止） | 1 件でも違反があればパイプライン全体を停止 | 不採用（Fitbit 側の 1 件のノイズで毎日の更新全体が止まる事故を防ぐため） |

---

## 関連ドキュメント
- アーキテクチャ構成資料（Interactive Canvas HTML）: `aidlc-docs/inception/requirements/databricks-fitbit-platform-architecture.html`
- バックフィル & JSON 書込粒度図（Draw.io）: `aidlc-docs/inception/requirements/databricks-fitbit-backfill-flow.drawio`
- 要件定義書: `aidlc-docs/inception/requirements/databricks-fitbit-platform-requirements.md`
