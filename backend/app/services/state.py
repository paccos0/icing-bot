from __future__ import annotations
from sqlalchemy.orm import Session
from sqlalchemy import select, desc, func
from datetime import datetime, timezone, timedelta
from typing import Optional, Any
from app.models.entities import (
    AppSetting, StrategyConfig, RiskConfig, StrategyVersion, AccountSnapshot,
    TradeSignal, OrderRecord, DealRecord, PositionRecord, ClosedTrade,
    ExecutionEvent, RuntimeLog, CommandQueue
)
from app.schemas.common import StrategyConfigIn, RiskConfigIn

DEFAULT_STATE = {
    "trading_state": "DISARMED",  # DISCONNECTED/CONNECTED/DEMO_READY/DISARMED/ARMED/EMERGENCY_STOP/ERROR
    "emergency_stop": "false",
    "armed": "false",
    "last_ea_heartbeat": "",
    "ea_connected": "false",
}

def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

def ensure_defaults(db: Session) -> None:
    # settings
    for k, v in DEFAULT_STATE.items():
        if not db.get(AppSetting, k):
            db.add(AppSetting(key=k, value=v))
    # strategy
    strat = db.execute(select(StrategyConfig).where(StrategyConfig.is_active == True).order_by(desc(StrategyConfig.id)).limit(1)).scalars().first()
    if not strat:
        strat = StrategyConfig()
        db.add(strat)
        db.flush()
        db.add(StrategyVersion(config_type="strategy", config_id=strat.id, version=strat.version, payload_json=strategy_to_dict(strat)))
    # risk
    risk = db.execute(select(RiskConfig).where(RiskConfig.is_active == True).order_by(desc(RiskConfig.id)).limit(1)).scalars().first()
    if not risk:
        risk = RiskConfig()
        db.add(risk)
        db.flush()
        db.add(RiskConfigVersionShim(config_type="risk", config_id=risk.id, version=risk.version, payload_json=risk_to_dict(risk)))
    db.commit()


def RiskConfigVersionShim(**kwargs):
    return StrategyVersion(**kwargs)


def get_setting(db: Session, key: str, default: Optional[str] = None) -> Optional[str]:
    row = db.get(AppSetting, key)
    return row.value if row else default

def set_setting(db: Session, key: str, value: str) -> None:
    row = db.get(AppSetting, key)
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=key, value=value))
    db.commit()


def get_active_strategy(db: Session) -> StrategyConfig:
    s = db.execute(select(StrategyConfig).where(StrategyConfig.is_active == True).order_by(desc(StrategyConfig.id)).limit(1)).scalars().first()
    if not s:
        ensure_defaults(db)
        s = db.execute(select(StrategyConfig).where(StrategyConfig.is_active == True).order_by(desc(StrategyConfig.id))).scalar_one()
    return s


def get_active_risk(db: Session) -> RiskConfig:
    r = db.execute(select(RiskConfig).where(RiskConfig.is_active == True).order_by(desc(RiskConfig.id)).limit(1)).scalars().first()
    if not r:
        ensure_defaults(db)
        r = db.execute(select(RiskConfig).where(RiskConfig.is_active == True).order_by(desc(RiskConfig.id))).scalar_one()
    return r


def _jsonable(v: Any):
    if isinstance(v, datetime):
        # store as UTC ISO string
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc).isoformat()
    return v


def strategy_to_dict(s: StrategyConfig) -> dict[str, Any]:
    return {c.name: _jsonable(getattr(s, c.name)) for c in s.__table__.columns}


def risk_to_dict(r: RiskConfig) -> dict[str, Any]:
    return {c.name: _jsonable(getattr(r, c.name)) for c in r.__table__.columns}


def update_strategy(db: Session, data: StrategyConfigIn) -> StrategyConfig:
    s = get_active_strategy(db)
    for k, v in data.model_dump().items():
        setattr(s, k, v)
    s.version = (s.version or 1) + 1
    db.flush()
    db.add(StrategyVersion(config_type="strategy", config_id=s.id, version=s.version, payload_json=strategy_to_dict(s)))
    db.commit()
    db.refresh(s)
    return s


def update_risk(db: Session, data: RiskConfigIn) -> RiskConfig:
    r = get_active_risk(db)
    for k, v in data.model_dump().items():
        setattr(r, k, v)
    r.version = (r.version or 1) + 1
    db.flush()
    db.add(StrategyVersion(config_type="risk", config_id=r.id, version=r.version, payload_json=risk_to_dict(r)))
    db.commit()
    db.refresh(r)
    return r


def log_event(db: Session, level: str, source: str, category: str, message: str, payload: Optional[dict] = None) -> RuntimeLog:
    row = RuntimeLog(level=level.upper(), source=source.upper(), category=category, message=message, payload_json=payload)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def record_execution_event(db: Session, *, event_key: Optional[str], event_type: str, severity: str, source: str,
                          symbol: Optional[str], message: str, payload: Optional[dict] = None, ts: Optional[datetime] = None) -> tuple[ExecutionEvent, bool]:
    if event_key:
        existing = db.execute(select(ExecutionEvent).where(ExecutionEvent.event_key == event_key)).scalar_one_or_none()
        if existing:
            return existing, False
    row = ExecutionEvent(event_key=event_key, event_type=event_type, severity=severity, source=source,
                         symbol=symbol, message=message, payload_json=payload)
    if ts:
        row.ts = ts
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        if event_key:
            existing = db.execute(select(ExecutionEvent).where(ExecutionEvent.event_key == event_key)).scalar_one_or_none()
            if existing:
                return existing, False
        raise
    db.refresh(row)
    return row, True


def latest_account_snapshot(db: Session) -> Optional[AccountSnapshot]:
    return db.execute(
        select(AccountSnapshot).order_by(desc(AccountSnapshot.snapshot_at), desc(AccountSnapshot.id)).limit(1)
    ).scalars().first()


def upsert_account_snapshot(db: Session, data: dict) -> AccountSnapshot:
    snap = AccountSnapshot(**data)
    db.add(snap)
    # keep table bounded-ish is not required now; snapshots are useful
    db.commit()
    db.refresh(snap)
    return snap


def list_open_positions(db: Session) -> list[PositionRecord]:
    return list(db.execute(select(PositionRecord).where(PositionRecord.status == "OPEN").order_by(desc(PositionRecord.last_seen_at))).scalars().all())


def sync_positions(db: Session, positions: list[dict]) -> dict:
    seen_tickets = set()
    now = utcnow_naive()
    opened = 0
    updated = 0
    closed = 0
    for p in positions:
        ticket = int(p["position_ticket"])
        seen_tickets.add(ticket)
        row = db.execute(select(PositionRecord).where(PositionRecord.position_ticket == ticket)).scalar_one_or_none()
        if row is None:
            row = PositionRecord(
                position_ticket=ticket,
                symbol=p["symbol"],
                side=p["side"],
                volume=p["volume"],
                entry_price=p["entry_price"],
                current_price=p.get("current_price"),
                sl=p.get("sl"),
                tp=p.get("tp"),
                floating_pl=p.get("floating_pl"),
                swap=p.get("swap"),
                commission=p.get("commission"),
                magic_number=p.get("magic_number"),
                status="OPEN",
                opened_at=p.get("opened_at") or now,
                last_seen_at=now,
                raw_json=p,
            )
            db.add(row)
            opened += 1
        else:
            row.current_price = p.get("current_price")
            row.sl = p.get("sl")
            row.tp = p.get("tp")
            row.floating_pl = p.get("floating_pl")
            row.swap = p.get("swap")
            row.commission = p.get("commission")
            row.volume = p.get("volume", row.volume)
            row.status = "OPEN"
            row.last_seen_at = now
            row.raw_json = p
            updated += 1
    # close missing
    existing_open = db.execute(select(PositionRecord).where(PositionRecord.status == "OPEN")).scalars().all()
    for row in existing_open:
        if row.position_ticket not in seen_tickets:
            row.status = "CLOSED"
            row.closed_at = now
            row.last_seen_at = now
            if not row.close_reason:
                row.close_reason = "CLOSED_OR_NOT_SEEN_IN_EA_SYNC"
            closed += 1
    db.commit()
    return {"opened": opened, "updated": updated, "closed": closed, "open_count": len(seen_tickets)}


def get_stats(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    day_start = datetime(now.year, now.month, now.day)
    today_closed = db.execute(select(ClosedTrade).where(ClosedTrade.closed_at >= day_start)).scalars().all()
    wins = [t for t in today_closed if (t.net_profit or 0) > 0]
    losses = [t for t in today_closed if (t.net_profit or 0) < 0]
    realized_today = sum((t.net_profit or 0) for t in today_closed)

    # consecutive losses overall by most recent close
    recent = db.execute(select(ClosedTrade).order_by(desc(ClosedTrade.closed_at), desc(ClosedTrade.id)).limit(20)).scalars().all()
    consec = 0
    for t in recent:
        if (t.net_profit or 0) < 0:
            consec += 1
        else:
            break

    # daily loss based on realized today (conservative/simple). EA also enforces equity-based.
    # We expose realized loss percent relative to latest balance snapshot if available.
    snap = latest_account_snapshot(db)
    balance = (snap.balance if snap and snap.balance else None)
    daily_loss_pct = None
    if balance and balance > 0:
        # loss only
        loss = -realized_today if realized_today < 0 else 0
        daily_loss_pct = (loss / balance) * 100.0

    total_closed = db.execute(select(func.count(ClosedTrade.id))).scalar() or 0
    total_net = db.execute(select(func.coalesce(func.sum(ClosedTrade.net_profit), 0.0))).scalar() or 0.0
    return {
        "today_trades": len(today_closed),
        "today_wins": len(wins),
        "today_losses": len(losses),
        "today_realized_pl": realized_today,
        "consecutive_losses": consec,
        "daily_loss_pct_realized": daily_loss_pct,
        "total_closed_trades": total_closed,
        "total_net_profit": total_net,
    }


def enqueue_command(db: Session, command: str, payload: Optional[dict] = None) -> CommandQueue:
    row = CommandQueue(command=command, payload_json=payload, status="PENDING")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def pending_commands(db: Session, limit: int = 20) -> list[CommandQueue]:
    return list(db.execute(select(CommandQueue).where(CommandQueue.status == "PENDING").order_by(CommandQueue.id).limit(limit)).scalars().all())


def ack_command(db: Session, command_id: int, status: str, message: Optional[str]) -> Optional[CommandQueue]:
    row = db.get(CommandQueue, command_id)
    if not row:
        return None
    row.status = status
    row.acked_at = utcnow_naive()
    row.result_message = message
    db.commit()
    db.refresh(row)
    return row


def compute_trading_state(db: Session) -> str:
    emergency = get_setting(db, "emergency_stop", "false") == "true"
    if emergency:
        return "EMERGENCY_STOP"
    armed = get_setting(db, "armed", "false") == "true"
    ea_connected = get_setting(db, "ea_connected", "false") == "true"
    last_hb = get_setting(db, "last_ea_heartbeat", "")
    hb_ok = False
    if last_hb:
        try:
            ts = datetime.fromisoformat(last_hb)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            hb_ok = (datetime.now(timezone.utc) - ts) <= timedelta(seconds=45)
        except Exception:
            hb_ok = False
    if not (ea_connected and hb_ok):
        return "DISCONNECTED"
    snap = latest_account_snapshot(db)
    if snap and (snap.trade_mode or "").upper() == "DEMO":
        base = "DEMO_READY"
    else:
        base = "CONNECTED"
    return "ARMED" if armed else "DISARMED" if base in ("DEMO_READY", "CONNECTED") else base
