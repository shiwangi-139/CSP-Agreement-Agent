"""
Web server: dashboard, API, and the CSP upload portal.

Background jobs are NOT started here; they run in `python -m app.worker`,
so running several uvicorn workers can't duplicate them.
"""
import logging
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .auth import require_admin, warn_if_open
from .db import engine
from .logging_config import configure_logging
from .scheduler import get_scheduler_status
from .api import agent, csp, agreements, documents, ingest, review, campaigns, dashboard, hub, login, portal, voice
from .api import terminals as terminals_api
from .api import sbi_portal as sbi_portal_api
from .api import sbi_otp as sbi_otp_api

configure_logging()
logger = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent / "web"

import os
# The interactive API docs list every endpoint: off unless asked for (API_DOCS=on),
# because the app is reachable from the internet through Nginx.
_docs = os.getenv("API_DOCS", "off").strip().lower() in ("1", "on", "true", "yes")
app = FastAPI(title="Eko Anupaalan", docs_url="/docs" if _docs else None,
              redoc_url="/redoc" if _docs else None, openapi_url="/openapi.json" if _docs else None)
warn_if_open()

admin = [Depends(require_admin)]


@app.middleware("http")
async def record_dashboard_actions(request, call_next):
    """Who opened or did what on the dashboard (app/audit.py)."""
    response = await call_next(request)
    if request.url.path.startswith("/api/hub/"):
        from starlette.concurrency import run_in_threadpool
        from .audit import record
        await run_in_threadpool(record, request, response.status_code)
    return response

# Public: the CSP upload portal (token-protected) and health checks.
app.include_router(portal.router, tags=["portal"])
# SBI OTP relay receiver from mobile app (token-protected)
app.include_router(sbi_otp_api.router, tags=["sbi-otp"])
# The WhatsApp agent's own API (X-Agent-Key).
app.include_router(agent.router, prefix="/api/agent", tags=["whatsapp-agent"])
# The outside AI voice-calling partner's pull API (X-Voice-Key; off until enabled).
app.include_router(voice.router, prefix="/api/voice", tags=["ai-voice-calling"])
# Its call-END callback (X-Voice-Dispatch-Key; off until enabled). Our agent sends.
app.include_router(voice.dispatch_router, prefix="/api/voice", tags=["ai-voice-calling"])
# Dashboard login (email + password -> session cookie).
app.include_router(login.router, tags=["login"])
# Everything else needs a logged-in user (or X-API-Key from the server itself).
app.include_router(hub.router, prefix="/api/hub", tags=["dashboard"])
app.include_router(terminals_api.router, prefix="/api/hub", tags=["agent2-terminals"])
app.include_router(sbi_portal_api.router, prefix="/api/hub", tags=["agent3-sbi-upload"])
app.include_router(dashboard.router, tags=["legacy-dashboard"], dependencies=admin)
app.include_router(csp.router, prefix="/api/csp", tags=["csp"], dependencies=admin)
app.include_router(agreements.router, prefix="/api/agreements", tags=["agreements"], dependencies=admin)
app.include_router(documents.router, prefix="/api/documents", tags=["documents"], dependencies=admin)
app.include_router(ingest.router, prefix="/api/ingest", tags=["ingest"], dependencies=admin)
app.include_router(review.router, prefix="/api/review", tags=["review"], dependencies=admin)
app.include_router(campaigns.router, prefix="/api/campaigns", tags=["campaigns"], dependencies=admin)

app.mount("/static", StaticFiles(directory=str(WEB / "static")), name="static")


@app.get("/", include_in_schema=False)
@app.get("/dashboard", include_in_schema=False)
def dashboard_page():
    # The page holds no data; it shows the login form and calls api/hub/*.
    return FileResponse(WEB / "dashboard.html", media_type="text/html")


@app.get("/api/scheduler/status", dependencies=admin)
def scheduler_telemetry():
    return get_scheduler_status()


@app.get("/health")
def health_check():
    return {"status": "alive"}


@app.get("/ready")
def ready_check():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        logger.exception("readiness_db_check_failed")
        raise HTTPException(status_code=503, detail={"database": "unavailable"})
    return {"status": "ready", "checks": {"database": "ok"}}
