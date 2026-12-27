# Universal Notice server

FastAPI + SQLite + WebSocket backend for 万能通知 (Universal Notice).

## Run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

Environment variables: see `docs/02-架构与接口契约.md` §7.

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
