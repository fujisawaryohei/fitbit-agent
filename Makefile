.PHONY: server frontend ngrok lint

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
