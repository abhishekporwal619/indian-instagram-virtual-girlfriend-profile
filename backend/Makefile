.PHONY: install dev test db-init seed check-env

VENV := ../.venv/Scripts/python.exe
PY := $(if $(wildcard $(VENV)),$(VENV),python)

install:
	$(PY) -m pip install -r requirements.txt

db-init:
	$(PY) -c "from app.db import init_db, session_scope; from app.main import seed_personas; init_db(); seed_personas(); print('db ready')"

dev:
	$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

worker:
	$(PY) -c "from app.db import init_db; from app.worker import worker; init_db(); worker.start(); print('worker started')"

test:
	$(PY) -m pytest tests -q

check-env:
	bash ../scripts/check_env.sh
