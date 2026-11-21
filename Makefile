.PHONY: check-env install backend-dev frontend-dev test

check-env:
	bash scripts/check_env.sh

install:
	./.venv/Scripts/python.exe -m pip install -r backend/requirements.txt

backend-dev:
	$(MAKE) -C backend dev

frontend-dev:
	$(MAKE) -C frontend dev

test:
	$(MAKE) -C backend test
