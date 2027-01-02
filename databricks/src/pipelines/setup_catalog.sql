-- Fitbit データ基盤の Unity Catalog 初期化（BR-U2-01）
--
-- 初回に 1 回だけ手で流す（SQL エディタ、または `databricks` CLI）。何度流しても結果は変わらない。
-- スキーマと Volume は DABs では管理しない。development モードでスキーマ名に `dev_<ユーザー名>_` が
-- 付き、Unit 1 の書き込み先 `/Volumes/fitbit/bronze/raw_landing` とずれるため。
-- 権限の付与（GRANT）は Unit 4 の grants.sql で行う。

CREATE CATALOG IF NOT EXISTS fitbit
  COMMENT 'Fitbit 身体データの Medallion 基盤（bronze / silver / gold）';

CREATE SCHEMA IF NOT EXISTS fitbit.bronze
  COMMENT 'Fitbit API の Raw JSON（原本・追記のみ）と着地用 Volume';

CREATE SCHEMA IF NOT EXISTS fitbit.silver
  COMMENT 'LDP で正規化・品質検証・重複排除した Silver テーブル';

CREATE SCHEMA IF NOT EXISTS fitbit.gold
  COMMENT 'dbt で構築するスタースキーマ（Dimension / Fact）';

CREATE VOLUME IF NOT EXISTS fitbit.bronze.raw_landing
  COMMENT 'Unit 1（Ingest Job）が Raw JSON エンベロープを書き込む着地点';
