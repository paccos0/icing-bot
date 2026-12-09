from __future__ import annotations
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import desc, select
from datetime import datetime, timezone
from app.db.session import get_db
from app.models.entities import RuntimeLog, ExecutionEvent, ClosedTrade
from app.services import state as svc

router = APIRouter()

@router.get("/metrics/summary")
def metrics_summary(db: Session = Depends(get_db)):
    return {"ok": True, "stats": svc.get_stats(db), "state": svc.compute_trading_state(db)}
