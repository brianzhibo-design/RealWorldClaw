.PHONY: gate dev test lint deploy-web

gate:
	python3 -B scripts/agent_pr_gate.py --base origin/main --run

dev:
	cd frontend && npm run dev

test:
	cd frontend && npm test

lint:
	cd frontend && npm run lint

deploy-web:
	cd frontend && vercel --prod
