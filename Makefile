.PHONY: check-env install backend-dev frontend-dev test start stop status restart

start:
	bash scripts/start_studio.sh

stop:
	bash scripts/start_studio.sh stop

status:
	bash scripts/start_studio.sh status

restart:
	bash scripts/start_studio.sh restart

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
