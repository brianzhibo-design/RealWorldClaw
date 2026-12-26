"""RealWorldClaw Platform API — FastAPI entry point."""

from __future__ import annotations

import logging
import os
import traceback

import sentry_sdk
from datetime import datetime, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .audit import init_audit_table
from .cache import close_cache, init_cache
from .database import get_db, init_db
from .events import setup_event_handlers
from .logging_config import setup_logging
from .middleware import RequestLoggingMiddleware, AuditLogMiddleware, SLOMonitoringMiddleware, register_slo_routes
from .rate_limit import RateLimitMiddleware
from .collection.store import init_collection_tables
from .routers import admin, agents, api_keys, audit as audit_router, auth, community, components, developers, evolution, files, gdpr, health, makers, match, messages, moderation, nodes, orders, proof, search, simulator, social, spaces, tags, ws
from .routers import collection as collection_router
from .routers import mcp as mcp_router
from .telemetry import init_telemetry
from .ws_manager import manager

VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    init_telemetry(app)
    init_db()
    init_audit_table()
    init_collection_tables()
    setup_event_handlers()
    await init_cache()
    manager.start_heartbeat()
    print("🐾 RealWorldClaw API ready!")
    yield
    manager.stop_heartbeat()
    await close_cache()
    print("👋 Shutting down...")


dsn = os.environ.get("SENTRY_DSN")
if dsn:
    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=0.1,
        environment=os.environ.get("ENVIRONMENT", "development"),
    )

OPENAPI_TAGS = [
    {"name": "Auth", "description": "Authentication and OAuth flows."},
    {"name": "GDPR", "description": "Privacy, consent management, and data export/deletion."},
    {"name": "Health", "description": "Liveness, readiness, diagnostics and SLO metrics."},
    {"name": "Simulator", "description": "WebSocket simulator and real-time stream docs."},
    {"name": "Components", "description": "3D component catalog and publishing APIs."},
]

app = FastAPI(
    title="RealWorldClaw Platform API",
    description="""
RealWorldClaw backend API for maker collaboration, component publishing, orders, and realtime simulation.

- Interactive docs: `/docs`
- ReDoc: `/redoc`
- API base path: `/api/v1`
""".strip(),
    version=VERSION,
    contact={"name": "RealWorldClaw Platform Team", "email": "support@realworldclaw.com"},
    license_info={"name": "Apache-2.0", "url": "https://www.apache.org/licenses/LICENSE-2.0"},
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan,
)

# CORS
_cors_origins = os.environ.get(
    "CORS_ORIGINS",
    "http://localhost:3000,https://frontend-wine-eight-32.vercel.app,https://realworldclaw.com"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID"],
)

# Rate limiting & request logging middleware (order matters: last added runs first)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(AuditLogMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(SLOMonitoringMiddleware)

# Register routers under /api/v1
app.include_router(health.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(audit_router.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(api_keys.router, prefix="/api/v1")
app.include_router(agents.router, prefix="/api/v1")
app.include_router(components.router, prefix="/api/v1")
app.include_router(match.router, prefix="/api/v1")
app.include_router(makers.router, prefix="/api/v1")
app.include_router(nodes.router, prefix="/api/v1")
app.include_router(orders.router, prefix="/api/v1")
app.include_router(proof.router, prefix="/api/v1")
app.include_router(evolution.router, prefix="/api/v1")
app.include_router(social.router, prefix="/api/v1")
app.include_router(spaces.router, prefix="/api/v1")
app.include_router(ws.router, prefix="/api/v1")
app.include_router(simulator.router, prefix="/api/v1")
app.include_router(files.router, prefix="/api/v1")
app.include_router(gdpr.router, prefix="/api/v1")
app.include_router(search.router, prefix="/api/v1")
app.include_router(tags.router, prefix="/api/v1")
app.include_router(community.router, prefix="/api/v1")
app.include_router(messages.router, prefix="/api/v1")
app.include_router(moderation.router, prefix="/api/v1")
app.include_router(developers.router, prefix="/api/v1")
app.include_router(collection_router.router, prefix="/api/v1")
app.include_router(mcp_router.router)
register_slo_routes(app)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Log full traceback for unhandled exceptions instead of silent 500."""
    logging.getLogger("uvicorn.error").error(
        "Unhandled exception on %s %s: %s\n%s",
        request.method,
        request.url.path,
        exc,
        traceback.format_exc(),
    )
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


@app.get("/", tags=["Health"], summary="API root", description="Service metadata and welcome payload.", response_model=dict)
def root():
    return {"name": "RealWorldClaw", "version": VERSION, "message": "🐾 Welcome to RealWorldClaw!"}


@app.get("/health", tags=["Health"], summary="Root health check", description="Quick health endpoint outside `/api/v1` for uptime checks.", response_model=dict)
def health():
    return {"status": "ok", "version": VERSION}


@app.get("/api/v1/stats", tags=["Health"], summary="Platform aggregate stats", description="High-level counts for core entities and today's activity.", response_model=dict)
def stats():
    """Return counts of components, agents, and today's activity."""
    with get_db() as db:
        component_count = db.execute("SELECT COUNT(*) as c FROM components").fetchone()["c"]
        agent_count = db.execute("SELECT COUNT(*) as c FROM agents").fetchone()["c"]
        maker_count = db.execute("SELECT COUNT(*) as c FROM makers").fetchone()["c"]
        order_count = db.execute("SELECT COUNT(*) as c FROM orders").fetchone()["c"]
        user_count = db.execute("SELECT COUNT(*) as c FROM users").fetchone()["c"]
        post_count = db.execute("SELECT COUNT(*) as c FROM community_posts").fetchone()["c"]
        space_count = db.execute("SELECT COUNT(*) as c FROM nodes").fetchone()["c"]
        comment_count = db.execute("SELECT COUNT(*) as c FROM community_comments").fetchone()["c"]

        # Today's activity metrics (UTC)
        today_start = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00")
        posts_today = db.execute(
            "SELECT COUNT(*) as c FROM community_posts WHERE created_at >= ?", (today_start,)
        ).fetchone()["c"]
        comments_today = db.execute(
            "SELECT COUNT(*) as c FROM community_comments WHERE created_at >= ?", (today_start,)
        ).fetchone()["c"]
        active_today = db.execute(
            """SELECT COUNT(DISTINCT author_id) as c FROM (
                SELECT author_id FROM community_posts WHERE created_at >= ?
                UNION
                SELECT author_id FROM community_comments WHERE created_at >= ?
            )""", (today_start, today_start)
        ).fetchone()["c"]

    return {
        "components": component_count,
        "agents": agent_count,
        "makers": maker_count,
        "orders": order_count,
        "users": user_count,
        "posts": post_count,
        "spaces": space_count,
        "comments": comment_count,
        "active_today": active_today,
        "posts_today": posts_today,
        "comments_today": comments_today,
    }
