# Security Test Instructions — `databricks-vscode-env`

Security Baseline Extension（SECURITY-01, 06, 09, 10, 11, 12, 13, 15）の準拠をローカルで検証する手順。

## 1. 依存パッケージの脆弱性スキャン（SECURITY-10）
```bash
uv run pip-audit
```
- **Expected**: 既知の重大脆弱性が検出されないこと（検出された場合はパッチ済みバージョンへ更新し `uv.lock` を再生成）

## 2. 機密情報・キャッシュ除外の検証（SECURITY-11 / SECURITY-12）
```bash
# .gitignore の適用確認（除外されるべきファイルが ignored になること）
git check-ignore -v .databricks/test .databrickscfg .env .venv/test .vscode/local.json

# 共有設定ファイルが除外されないこと（何も出力されず終了コード 1 が正常）
git check-ignore -v .vscode/extensions.json .vscode/settings.json
```

## 3. ハードコードされた認証情報・非暗号化 URL の不在確認（SECURITY-01 / SECURITY-09 / SECURITY-12）
```bash
# 変更・追加ファイル内に http://（非暗号化）やトークン（dapi...）が含まれていないことを確認
git diff --cached | grep -E "dapi[a-zA-Z0-9]{20,}|http://" || echo "OK: No hardcoded tokens or insecure HTTP URLs found"
```

## 4. DABs デフォルトターゲット（Fail-Safe）確認（SECURITY-06 / SECURITY-15）
- `databricks.yml` で `targets.dev.default: true`（`mode: development`）であり、`prod` がデフォルトでないことを確認する
- `databricks.yml` の `sync.exclude` に `.env*`, `agent/`, `backend/`, `frontend/`, `aidlc-docs/` が含まれていることを確認する

## 5. 公式パブリッシャ検証（SECURITY-13）
- `.vscode/extensions.json` 内の全拡張 ID が公式パブリッシャ（`databricks.`, `ms-python.`, `ms-toolsai.`, `charliermarsh.`, `oxc.`）のみであることを確認する
