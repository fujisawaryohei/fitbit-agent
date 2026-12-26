# Requirements Clarification Questions — Claude Code ↔ Antigravity 共有ローカル MCP サーバー

このプロジェクト（`fitbit-agent`）に、Claude Code と Antigravity がインタラクティブにメッセージをやり取りするための **共有ローカル MCP サーバー** を作成するため、以下の質問にご回答ください。

各質問の `[Answer]:` タグの後に、該当する選択肢のアルファベット（A, B, C...）を記入してください。
選択肢に当てはまるものがない場合は、最後の「Other」を選び、`[Answer]:` の後に具体的な内容を記述してください。

---

## Question 1
MCP サーバーの起動・通信方式（Transport）はどれを希望しますか？
（※ Antigravity は **Stdio** と **Streamable HTTP** に対応しており、旧 SSE は非対応です）

A) Stdio + 共有 SQLite（WAL モード）方式 — 各エージェントが自動起動するローカルプロセスが共通の SQLite ファイル経由でリアルタイム通信する（常駐サーバーの手動起動不要・推奨）
B) Streamable HTTP ローカルサーバー起動方式 — `make mcp` 等でローカルサーバー（`http://127.0.0.1:8765/mcp`）を 1 つ起動し、Claude Code・Antigravity の両方から HTTP 接続する
C) 両方対応 — デフォルトは Stdio + SQLite で即利用でき、必要に応じて Streamable HTTP サーバー起動モードにも切り替えられる
D) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 2
MCP サーバーの実装言語・依存管理はどうしますか？

A) Python（公式 `mcp` SDK / FastMCP）— ルートの単一 `pyproject.toml` に統合し、既存の `uv` / `ruff` / `mypy` / `pytest` をそのまま活用する（推奨）
B) TypeScript / Node.js（`@modelcontextprotocol/sdk`）— 専用サブディレクトリに独立パッケージとして作成する
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 3
エージェント間のインタラクティブ通信で必要な機能（MCP ツール）はどの範囲にしますか？

A) 基本メッセージング + 返信待機（推奨）— `send_message`（宛先・スレッド指定送信）、`read_messages`（未読・履歴取得）、`wait_for_message`（相手からの返信をタイムアウト付きでブロッキング待機）
B) 上記 A + タスク調整機能 — `register_agent` / `list_agents`（稼働中エージェント確認）や `post_status`（作業中ファイル・ステータス共有による競合防止）も含める
C) 最小構成 — `send_message` と `read_messages` のみ（ブロッキング待機なし）
D) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 4
プロジェクト内の配置と MCP 登録設定ファイルの整備範囲はどうしますか？

A) `tools/agent_bridge/` に実装を配置し、Claude Code 用 `.mcp.json` + Antigravity 用プラグイン設定（`.agents/plugins/agent-bridge/`）+ グローバル登録ガイドをすべて整備する（推奨）
B) `tools/agent_bridge/` に実装と README のみ配置し、`.mcp.json` や Antigravity 側設定ファイルは手順を見て手動登録する
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Question 5: Security Extensions
この共有ローカル MCP サーバー作成において、Security Baseline 拡張ルールを適用しますか？

A) Yes — 適用可能なすべての SECURITY ルールをブロッキング制約として適用する（`127.0.0.1` 限定バインド・入力長/形式バリデーション・SQL パラメータ化・構造化ログ・秘匿情報除外など）
B) No — ローカル開発補助ツールのため SECURITY 拡張ルールはスキップする（基本的なローカル限定・安全な SQL 処理のみ実施）
C) Other (please describe after [Answer]: tag below)

[Answer]: A
