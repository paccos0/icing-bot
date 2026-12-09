from __future__ import annotations
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.routes import router
from app.db.session import engine, SessionLocal, Base
from app.services import state as svc
from app.models import entities  # noqa: F401

app = FastAPI(title=settings.app_name, version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        svc.ensure_defaults(db)
        svc.log_event(db, "INFO", "BACKEND", "startup", "Backend started")
        # mark disconnected until heartbeat arrives
        svc.set_setting(db, "ea_connected", "false")
        svc.set_setting(db, "trading_state", svc.compute_trading_state(db))
    finally:
        db.close()

app.include_router(router, prefix="/api")
