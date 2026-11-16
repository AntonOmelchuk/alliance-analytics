# Alliance Analytics

FastAPI backend for alliance dashboards, Iron Gates analytics, Discord auth, OCR respawn parsing, and Web Push alerts.

## Run

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Configure secrets in `.env` (see `Settings` in `app/core/config.py`). Firebase credentials default to `firebase-credentials.json`.

## Layout

- `app/main.py` — FastAPI application, CORS, scheduler
- `app/api/routers/` — HTTP endpoints
- `app/schemas/` — Pydantic request/response models
- `app/services/` — domain logic and sheet/Firebase processors
- `app/core/` — config, logging, Firebase bootstrap, shared helpers
- `main.py` — ASGI entrypoint (`gunicorn main:app`)
