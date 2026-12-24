.PHONY: server frontend ngrok lint prompts

server:
	FRONTEND_URL=$(or $(FRONTEND_URL),http://localhost:3000) uv run uvicorn server:app --reload --port 8000

frontend:
	cd frontend && npm run dev

ngrok:
	ngrok http 3000

# Claude Code の Hooks と同じ 3 つのリンターを手元で一括実行する
lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy .
	cd frontend && npx oxlint

# .faceted/ の composition から .claude/skills と .claude/agents を生成し直す。
# 原本は .faceted/ だけ。生成物は手で直さず、facet か template を直してからこれを実行する。
# Antigravity は .agents/skills.json 経由で同じ .claude/skills を読む。
prompts:
	@for f in .faceted/compositions/*.yaml; do \
		facet compose --composition "$$(basename "$$f" .yaml)" --output .claude --overwrite || exit 1; \
	done
