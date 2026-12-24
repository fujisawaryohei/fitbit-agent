# .faceted — Faceted Prompting で管理する AI エージェント設定の原本

Claude Code と Antigravity が使う skill・サブエージェントのプロンプトは、すべてここが原本。
`.claude/skills/` と `.claude/agents/` は `make prompts` で生成するので、**手で直さない**。

> 長いプロンプトが問題なのは「長いこと」ではなく「関心が混ざること」。
> 役割・ルール・知識・手順・出力仕様を facet ごとに部品化し、composition で組み合わせる。

参考: [Faceted Prompting の基本構造と実装方法](https://zenn.dev/nrs/articles/88f158aca0505b)、ツール: [faceted-prompting](https://www.npmjs.com/package/faceted-prompting)（`npm install -g faceted-prompting` で `facet` コマンドが入る）

## 生成の流れ

```
facets/*      ─┐
               ├─ compositions/<名前>.yaml ─ templates/<名前>/ ─→ make prompts ─→ .claude/skills/<名前>/SKILL.md
               │   （どの facet を使うか）   （frontmatter と見出し）                  .claude/agents/<名前>.md
               │
               └─ Claude Code は .claude/ を直接読む。Antigravity は .agents/skills.json 経由で .claude/skills を読む
```

`make prompts` は composition ごとに `facet compose --composition <名前> --output .claude --overwrite` を実行する。
template の中のファイル配置が、そのまま `.claude/` の下の配置になる（例: `templates/coding-backend/skills/coding-backend/SKILL.md`）。

## ディレクトリ

| 場所 | 中身 |
|---|---|
| `facets/persona/` | どう振る舞うか（backend-dev, issue-planner など） |
| `facets/policies/` | 何を守るか（immutability, testing, no-commit-without-permission など） |
| `facets/knowledge/` | 何を知っているか（project-backend, project-frontend など） |
| `facets/instructions/` | 何をするか（feature-development, issue-create など） |
| `facets/output-contracts/` | どんな形式で返すか（issue, pull-request, plan など） |
| `compositions/*.yaml` | 用途ごとに facet を組み合わせる。`agent-` で始まるものはサブエージェント、それ以外は skill |
| `templates/<composition 名>/` | 出力するファイルの外枠。ツール固有の frontmatter（skill の `name` / `description`、サブエージェントの `tools` / `model`）と、`{{facet:persona}}` などのトークンを置く |

## よくある作業

- **プロンプトの中身を直す**: 該当する facet を直して `make prompts`。その facet を使う skill・サブエージェントすべてに反映される。
- **skill の description（起動条件）を直す**: `templates/<名前>/skills/<名前>/SKILL.md` の frontmatter を直して `make prompts`。
- **skill・サブエージェントを足す**: `compositions/` に yaml を、`templates/` に外枠を足して `make prompts`。
  Claude Code 専用（サブエージェントを呼ぶなど）の skill は、`.agents/skills.json` の `exclude` に足して Antigravity から外す。

## Antigravity から外している skill

`feature-team` と `issue-create` は Claude Code のサブエージェント（`.claude/agents/`）を呼ぶ前提なので、
`.agents/skills.json` の `exclude` で Antigravity の読み込み対象から外している。
