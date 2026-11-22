.PHONY: install dev test db-init seed check-env

VENV := ../.venv/Scripts/python.exe
PY := $(if $(wildcard $(VENV)),$(VENV),python)

install:
	$(PY) -m pip install -r requirements.txt

db-init:
	$(PY) -c "from app.db import init_db, session_scope; from app.main import seed_personas; init_db(); seed_personas(); print('db ready')"

dev:
	# NOTE: no --reload. Module-level worker = Worker() would restart on every file change,
	# losing all in-memory jobs (see worker.py docstring). Use --reload only in dev
	# environments where job persistence is not required.
	$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000

worker:
	$(PY) -c "from app.db import init_db; from app.worker import worker; init_db(); worker.start(); print('worker started')"

test:
	$(PY) -m pytest tests -q

check-env:
	bash ../scripts/check_env.sh
