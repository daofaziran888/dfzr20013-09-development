.PHONY: install backend frontend check acceptance

install:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd frontend && npm ci

backend:
	cd backend && ./run.sh

frontend:
	cd frontend && npm run dev

# 王家候补落桌场景：进程内 58 项核对（无需起服务）
check:
	cd backend && .venv/bin/python tests/check_wang_flow.py

# 王家候补落桌场景：临时库起服务并跑 28 项 HTTP 端到端验收
acceptance:
	bash backend/tests/run_acceptance.sh
