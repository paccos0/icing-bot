from __future__ import annotations
from fastapi import APIRouter, Depends, Header, HTTPException, WebSocket, WebSocketDisconnect, Query
from sqlalchemy.orm import Session
from sqlalchemy import select, desc
from typing import Optional
from datetime import datetime, timezone, timedelta

from app.db.session import get_db
from app.core.config import settings
from app.schemas.common import (
    StrategyConfigIn, StrategyConfigOut, RiskConfigIn, RiskConfigOut,
    ArmRequest, DisarmRequest, EmergencyStopRequest, AccountSnapshotIn, SignalIn,
    ExecutionEventIn, OrderEventIn, DealEventIn, PositionsSyncIn, CommandAckIn
)
from app.models.entities import (
    StrategyConfig, RiskConfig, AccountSnapshot, TradeSignal, OrderRecord, DealRecord,
    PositionRecord, ClosedTrade, ExecutionEvent, RuntimeLog, CommandQueue
)
from app.services import state as svc
from app.websocket.manager import manager

router = APIRouter()


def require_api_key(x_api_key: Optional[str] = Header(default=None)):
    if x_api_key != settings.api_token:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return True


def require_ea_token(x_ea_token: Optional[str] = Header(default=None)):
    if x_ea_token != settings.ea_token:
        raise HTTPException(status_code=401, detail="Invalid EA token")
    return True


@router.get("/health")
def health(db: Session = Depends(get_db)):
    svc.ensure_defaults(db)
    return {
        "status": "ok",
        "service": settings.app_name,
        "time_utc": datetime.now(timezone.utc).isoformat(),
        "db_path": settings.resolved_db_path,
    }


@router.get("/status")
def status(db: Session = Depends(get_db)):
    svc.ensure_defaults(db)
    trading_state = svc.compute_trading_state(db)
    svc.set_setting(db, "trading_state", trading_state)
    snap = svc.latest_account_snapshot(db)
    stats = svc.get_stats(db)
    return {
        "trading_state": trading_state,
        "armed": svc.get_setting(db, "armed", "false") == "true",
        "emergency_stop": svc.get_setting(db, "emergency_stop", "false") == "true",
        "ea_connected": svc.get_setting(db, "ea_connected", "false") == "true",
        "last_ea_heartbeat": svc.get_setting(db, "last_ea_heartbeat", ""),
        "account": account_to_dict(snap) if snap else None,
        "stats": stats,
    }


def account_to_dict(snap: Optional[AccountSnapshot]) -> Optional[dict]:
    if not snap:
        return None
    return {
        "broker": snap.broker,
        "account_login": snap.account_login,
        "account_name": snap.account_name,
        "account_server": snap.account_server,
        "currency": snap.currency,
        "leverage": snap.leverage,
        "trade_mode": snap.trade_mode,
        "balance": snap.balance,
        "equity": snap.equity,
        "margin": snap.margin,
        "free_margin": snap.free_margin,
        "margin_level": snap.margin_level,
        "floating_pl": snap.floating_pl,
        "terminal_connected": snap.terminal_connected,
        "ea_connected": snap.ea_connected,
        "trading_permitted": snap.trading_permitted,
        "symbol": snap.symbol,
        "timeframe": snap.timeframe,
        "bid": snap.bid,
        "ask": snap.ask,
        "spread_points": snap.spread_points,
        "last_heartbeat_at": snap.last_heartbeat_at.isoformat() if snap.last_heartbeat_at else None,
        "snapshot_at": snap.snapshot_at.isoformat() if snap.snapshot_at else None,
    }


@router.get("/config/strategy", response_model=StrategyConfigOut)
def get_strategy(db: Session = Depends(get_db)):
    svc.ensure_defaults(db)
    return svc.get_active_strategy(db)


@router.put("/config/strategy", response_model=StrategyConfigOut)
def put_strategy(payload: StrategyConfigIn, db: Session = Depends(get_db), _: bool = Depends(require_api_key)):
    svc.ensure_defaults(db)
    if payload.ema_fast >= payload.ema_slow:
        raise HTTPException(status_code=400, detail="ema_fast must be less than ema_slow")
    if payload.rsi_sell_max >= payload.rsi_buy_min:
        # allow but warn? better enforce sensible separation
        pass
    if payload.atr_min_points > payload.atr_max_points:
        raise HTTPException(status_code=400, detail="atr_min_points must be <= atr_max_points")
    s = svc.update_strategy(db, payload)
    svc.log_event(db, "INFO", "BACKEND", "config", "Strategy configuration updated", {"strategy_id": s.id, "version": s.version})
    cmd = svc.enqueue_command(db, "UPDATE_CONFIG", {"type": "strategy"})
    _ = cmd
    try:
        import anyio
        anyio.from_thread.run(manager.broadcast, {"type": "config_updated", "scope": "strategy"})  # type: ignore
    except Exception:
        pass
    return s


@router.get("/config/risk", response_model=RiskConfigOut)
def get_risk(db: Session = Depends(get_db)):
    svc.ensure_defaults(db)
    return svc.get_active_risk(db)


@router.put("/config/risk", response_model=RiskConfigOut)
def put_risk(payload: RiskConfigIn, db: Session = Depends(get_db), _: bool = Depends(require_api_key)):
    svc.ensure_defaults(db)
    r = svc.update_risk(db, payload)
    svc.log_event(db, "INFO", "BACKEND", "config", "Risk configuration updated", {"risk_id": r.id, "version": r.version})
    svc.enqueue_command(db, "UPDATE_CONFIG", {"type": "risk"})
    return r


def _can_arm(db: Session, confirm_demo: bool) -> tuple[bool, str]:
    snap = svc.latest_account_snapshot(db)
    if not snap:
        return False, "No EA account snapshot received yet"
    if svc.get_setting(db, "ea_connected", "false") != "true":
        return False, "EA is not connected"
    # heartbeat freshness
    last_hb = svc.get_setting(db, "last_ea_heartbeat", "")
    if not last_hb:
        return False, "No EA heartbeat received"
    try:
        ts = datetime.fromisoformat(last_hb)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - ts) > timedelta(seconds=45):
            return False, "EA heartbeat is stale"
    except Exception:
        return False, "Invalid EA heartbeat timestamp"
    if (snap.trade_mode or "").upper() != "DEMO":
        return False, "Arming blocked: connected account is not DEMO"
    if not confirm_demo:
        return False, "Explicit demo confirmation required"
    strat = svc.get_active_strategy(db)
    risk = svc.get_active_risk(db)
    if not strat.enabled:
        return False, "Strategy is disabled"
    if risk.risk_per_trade_pct <= 0:
        return False, "Invalid risk settings"
    return True, "OK"


@router.post("/control/arm")
async def arm(payload: ArmRequest, db: Session = Depends(get_db), _: bool = Depends(require_api_key)):
    svc.ensure_defaults(db)
    if svc.get_setting(db, "emergency_stop", "false") == "true":
        raise HTTPException(status_code=409, detail="Emergency stop is active. Clear emergency stop before arming.")
    ok, reason = _can_arm(db, payload.confirm_demo)
    if not ok:
        svc.log_event(db, "WARN", "BACKEND", "control", f"Arm rejected: {reason}")
        raise HTTPException(status_code=400, detail=reason)
    svc.set_setting(db, "armed", "true")
    svc.set_setting(db, "trading_state", svc.compute_trading_state(db))
    cmd = svc.enqueue_command(db, "ARM", {"reason": payload.reason, "confirm_demo": payload.confirm_demo})
    svc.log_event(db, "INFO", "BACKEND", "control", "Trading armed (DEMO)", {"command_id": cmd.id})
    await manager.broadcast({"type": "state", "data": status(db)})
    return {"ok": True, "message": "Armed (DEMO). EA will apply on next heartbeat.", "command_id": cmd.id}


@router.post("/control/disarm")
async def disarm(payload: DisarmRequest, db: Session = Depends(get_db), _: bool = Depends(require_api_key)):
    svc.ensure_defaults(db)
    svc.set_setting(db, "armed", "false")
    svc.set_setting(db, "trading_state", svc.compute_trading_state(db))
    cmd = svc.enqueue_command(db, "DISARM", {"reason": payload.reason})
    svc.log_event(db, "INFO", "BACKEND", "control", "Trading disarmed", {"command_id": cmd.id})
    await manager.broadcast({"type": "state", "data": status(db)})
    return {"ok": True, "message": "Disarmed. EA will stop new entries.", "command_id": cmd.id}


@router.post("/control/emergency-stop")
async def emergency_stop(payload: EmergencyStopRequest, db: Session = Depends(get_db), _: bool = Depends(require_api_key)):
    svc.ensure_defaults(db)
    svc.set_setting(db, "emergency_stop", "true")
    svc.set_setting(db, "armed", "false")
    svc.set_setting(db, "trading_state", "EMERGENCY_STOP")
    cmd = svc.enqueue_command(db, "EMERGENCY_STOP", {"reason": payload.reason, "close_positions": payload.close_positions})
    svc.record_execution_event(db, event_key=f"emergency-stop-{cmd.id}", event_type="EMERGENCY_STOP", severity="WARN", source="BACKEND",
                               symbol=None, message="Emergency stop activated", payload={"command_id": cmd.id, "close_positions": payload.close_positions})
    svc.log_event(db, "WARN", "BACKEND", "control", "Emergency stop activated", {"command_id": cmd.id, "close_positions": payload.close_positions})
    if payload.close_positions:
        # separate explicit action; enqueue close command too
        svc.enqueue_command(db, "CLOSE_ALL", {"reason": payload.reason or "Emergency stop close-all"})
    await manager.broadcast({"type": "state", "data": status(db)})
    return {"ok": True, "message": "Emergency stop activated. New entries blocked.", "command_id": cmd.id}


@router.post("/control/clear-emergency-stop")
async def clear_emergency_stop(db: Session = Depends(get_db), _: bool = Depends(require_api_key)):
    svc.ensure_defaults(db)
    svc.set_setting(db, "emergency_stop", "false")
    svc.set_setting(db, "trading_state", svc.compute_trading_state(db))
    svc.log_event(db, "INFO", "BACKEND", "control", "Emergency stop cleared (still disarmed)")
    await manager.broadcast({"type": "state", "data": status(db)})
    return {"ok": True, "message": "Emergency stop cleared. System remains disarmed."}


@router.get("/positions")
def positions(db: Session = Depends(get_db)):
    rows = svc.list_open_positions(db)
    return {"items": [position_to_dict(r) for r in rows]}


def position_to_dict(r: PositionRecord) -> dict:
    return {
        "position_ticket": r.position_ticket,
        "symbol": r.symbol,
        "side": r.side,
        "volume": r.volume,
        "entry_price": r.entry_price,
        "current_price": r.current_price,
        "sl": r.sl,
        "tp": r.tp,
        "floating_pl": r.floating_pl,
        "swap": r.swap,
        "commission": r.commission,
        "magic_number": r.magic_number,
        "status": r.status,
        "opened_at": r.opened_at.isoformat() if r.opened_at else None,
        "last_seen_at": r.last_seen_at.isoformat() if r.last_seen_at else None,
    }


@router.get("/trades")
def trades(limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(select(ClosedTrade).order_by(desc(ClosedTrade.closed_at), desc(ClosedTrade.id)).limit(limit)).scalars().all()
    return {"items": [closed_trade_to_dict(r) for r in rows]}


def closed_trade_to_dict(r: ClosedTrade) -> dict:
    return {
        "id": r.id,
        "position_ticket": r.position_ticket,
        "symbol": r.symbol,
        "side": r.side,
        "volume": r.volume,
        "entry_price": r.entry_price,
        "exit_price": r.exit_price,
        "sl": r.sl,
        "tp": r.tp,
        "profit": r.profit,
        "commission": r.commission,
        "swap": r.swap,
        "fee": r.fee,
        "net_profit": r.net_profit,
        "opened_at": r.opened_at.isoformat() if r.opened_at else None,
        "closed_at": r.closed_at.isoformat() if r.closed_at else None,
        "close_reason": r.close_reason,
        "magic_number": r.magic_number,
    }


@router.get("/orders")
def orders(limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(select(OrderRecord).order_by(desc(OrderRecord.created_at), desc(OrderRecord.id)).limit(limit)).scalars().all()
    return {"items": [{
        "id": r.id,
        "client_order_id": r.client_order_id,
        "ticket": r.ticket,
        "position_ticket": r.position_ticket,
        "symbol": r.symbol,
        "side": r.side,
        "volume": r.volume,
        "requested_price": r.requested_price,
        "filled_price": r.filled_price,
        "sl": r.sl,
        "tp": r.tp,
        "status": r.status,
        "retcode": r.retcode,
        "retcode_name": r.retcode_name,
        "broker_comment": r.broker_comment,
        "rejection_reason": r.rejection_reason,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


@router.get("/events")
def events(limit: int = Query(default=200, ge=1, le=1000), db: Session = Depends(get_db)):
    rows = db.execute(select(ExecutionEvent).order_by(desc(ExecutionEvent.ts), desc(ExecutionEvent.id)).limit(limit)).scalars().all()
    return {"items": [{
        "id": r.id,
        "ts": r.ts.isoformat() if r.ts else None,
        "event_type": r.event_type,
        "severity": r.severity,
        "source": r.source,
        "symbol": r.symbol,
        "message": r.message,
        "payload": r.payload_json,
    } for r in rows]}


@router.get("/logs")
def logs(limit: int = Query(default=200, ge=1, le=1000), db: Session = Depends(get_db)):
    rows = db.execute(select(RuntimeLog).order_by(desc(RuntimeLog.ts), desc(RuntimeLog.id)).limit(limit)).scalars().all()
    return {"items": [{
        "id": r.id,
        "ts": r.ts.isoformat() if r.ts else None,
        "level": r.level,
        "source": r.source,
        "category": r.category,
        "message": r.message,
        "payload": r.payload_json,
    } for r in rows]}


# ---------------- EA endpoints ----------------

@router.post("/ea/heartbeat")
async def ea_heartbeat(payload: AccountSnapshotIn, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    svc.ensure_defaults(db)
    now = datetime.now(timezone.utc)
    svc.set_setting(db, "last_ea_heartbeat", now.isoformat())
    svc.set_setting(db, "ea_connected", "true")
    snap = svc.upsert_account_snapshot(db, {
        "source": "EA",
        "broker": payload.broker,
        "account_login": payload.account_login,
        "account_name": payload.account_name,
        "account_server": payload.account_server,
        "currency": payload.currency,
        "leverage": payload.leverage,
        "trade_mode": payload.trade_mode,
        "balance": payload.balance,
        "equity": payload.equity,
        "margin": payload.margin,
        "free_margin": payload.free_margin,
        "margin_level": payload.margin_level,
        "floating_pl": payload.floating_pl,
        "terminal_connected": payload.terminal_connected,
        "ea_connected": payload.ea_connected,
        "trading_permitted": payload.trading_permitted,
        "symbol": payload.symbol,
        "timeframe": payload.timeframe,
        "bid": payload.bid,
        "ask": payload.ask,
        "spread_points": payload.spread_points,
        "last_heartbeat_at": now.replace(tzinfo=None),
        "raw_json": payload.raw or payload.model_dump(),
    })
    # if account is not demo and system is armed, force disarm
    if (payload.trade_mode or "").upper() != "DEMO" and svc.get_setting(db, "armed", "false") == "true":
        svc.set_setting(db, "armed", "false")
        svc.log_event(db, "WARN", "BACKEND", "safety", "Auto-disarmed because connected account is not DEMO")
        svc.record_execution_event(db, event_key=f"auto-disarm-nondemo-{payload.account_login}", event_type="SAFETY_DISARM", severity="WARN", source="BACKEND",
                                   symbol=payload.symbol, message="Auto-disarmed: non-demo account detected")

    trading_state = svc.compute_trading_state(db)
    svc.set_setting(db, "trading_state", trading_state)
    # respond with commands and config
    cmds = svc.pending_commands(db)
    strat = svc.get_active_strategy(db)
    risk = svc.get_active_risk(db)
    response = {
        "ok": True,
        "server_time_utc": now.isoformat(),
        "trading_state": trading_state,
        "armed": svc.get_setting(db, "armed", "false") == "true",
        "emergency_stop": svc.get_setting(db, "emergency_stop", "false") == "true",
        "strategy": svc.strategy_to_dict(strat),
        "risk": svc.risk_to_dict(risk),
        "commands": [{"id": c.id, "command": c.command, "payload": c.payload_json} for c in cmds],
    }
    await manager.broadcast({"type": "heartbeat", "data": {"account": account_to_dict(snap), "state": {"trading_state": trading_state, "armed": response["armed"], "emergency_stop": response["emergency_stop"]}}})
    await manager.broadcast({"type": "state", "data": status(db)})
    return response


@router.post("/ea/commands/ack")
async def ea_ack_command(payload: CommandAckIn, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    row = svc.ack_command(db, payload.command_id, payload.status, payload.message)
    if not row:
        raise HTTPException(status_code=404, detail="Command not found")
    svc.log_event(db, "INFO", "EA", "command", f"Command {row.command} {payload.status}", {"command_id": row.id, "message": payload.message})
    await manager.broadcast({"type": "command_ack", "data": {"id": row.id, "command": row.command, "status": row.status, "message": row.result_message}})
    return {"ok": True}


@router.post("/ea/events")
async def ea_event(payload: ExecutionEventIn, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    row, created = svc.record_execution_event(db, event_key=payload.event_key, event_type=payload.event_type, severity=payload.severity,
                                              source=payload.source, symbol=payload.symbol, message=payload.message,
                                              payload=payload.payload, ts=payload.ts)
    if created:
        svc.log_event(db, payload.severity, payload.source, "event", payload.message, {"event_type": payload.event_type, "symbol": payload.symbol})
        await manager.broadcast({"type": "execution_event", "data": {"id": row.id, "ts": row.ts.isoformat(), "event_type": row.event_type, "severity": row.severity, "source": row.source, "symbol": row.symbol, "message": row.message, "payload": row.payload_json}})
    return {"ok": True, "created": created, "id": row.id}


@router.post("/ea/signals")
async def ea_signal(payload: SignalIn, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    row = TradeSignal(
        symbol=payload.symbol, timeframe=payload.timeframe, direction=payload.direction, status=payload.status,
        reason=payload.reason, ema_fast=payload.ema_fast, ema_slow=payload.ema_slow, rsi=payload.rsi, atr=payload.atr,
        spread_points=payload.spread_points, bid=payload.bid, ask=payload.ask, payload_json=payload.payload
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    level = "INFO" if payload.status != "REJECTED" else "WARN"
    svc.log_event(db, level, "EA", "signal", f"Signal {payload.direction} {payload.status}: {payload.reason or ''}".strip(),
                  {"symbol": payload.symbol, "timeframe": payload.timeframe, "direction": payload.direction, "status": payload.status})
    await manager.broadcast({"type": "signal", "data": {"id": row.id, "ts": row.ts.isoformat(), **payload.model_dump()}})
    return {"ok": True, "id": row.id}


@router.post("/ea/orders")
async def ea_order(payload: OrderEventIn, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    # idempotent by client_order_id or event-like natural key
    existing = None
    if payload.client_order_id:
        existing = db.execute(select(OrderRecord).where(OrderRecord.client_order_id == payload.client_order_id)).scalar_one_or_none()
    if existing is None and payload.ticket:
        existing = db.execute(select(OrderRecord).where(OrderRecord.ticket == payload.ticket, OrderRecord.status == payload.status)).scalar_one_or_none()
    if existing:
        # update mutable fields
        existing.position_ticket = payload.position_ticket or existing.position_ticket
        existing.filled_price = payload.filled_price or existing.filled_price
        existing.status = payload.status or existing.status
        existing.retcode = payload.retcode if payload.retcode is not None else existing.retcode
        existing.retcode_name = payload.retcode_name or existing.retcode_name
        existing.broker_comment = payload.broker_comment or existing.broker_comment
        existing.rejection_reason = payload.rejection_reason or existing.rejection_reason
        db.commit()
        db.refresh(existing)
        row = existing
        created = False
    else:
        row = OrderRecord(
            client_order_id=payload.client_order_id, ticket=payload.ticket, position_ticket=payload.position_ticket,
            symbol=payload.symbol, side=payload.side, volume=payload.volume, requested_price=payload.requested_price,
            filled_price=payload.filled_price, sl=payload.sl, tp=payload.tp, status=payload.status,
            retcode=payload.retcode, retcode_name=payload.retcode_name, broker_comment=payload.broker_comment,
            rejection_reason=payload.rejection_reason, magic_number=payload.magic_number, signal_id=payload.signal_id
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        created = True

    # also execution event for important transitions
    evt_key = payload.event_key or (f"order-{payload.client_order_id}-{payload.status}" if payload.client_order_id else None)
    msg = f"Order {payload.side} {payload.symbol} {payload.status}"
    if payload.retcode is not None:
        msg += f" retcode={payload.retcode}"
    if payload.rejection_reason:
        msg += f" reason={payload.rejection_reason}"
    svc.record_execution_event(db, event_key=evt_key, event_type=f"ORDER_{payload.status.upper()}", severity="ERROR" if "REJECT" in payload.status.upper() or "FAIL" in payload.status.upper() else "INFO",
                               source="EA", symbol=payload.symbol, message=msg, payload=payload.model_dump())
    await manager.broadcast({"type": "order", "data": {"id": row.id, **payload.model_dump(), "created": created}})
    return {"ok": True, "id": row.id, "created": created}


@router.post("/ea/deals")
async def ea_deal(payload: DealEventIn, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    existing = db.execute(select(DealRecord).where(DealRecord.deal_ticket == payload.deal_ticket)).scalar_one_or_none()
    if existing:
        return {"ok": True, "id": existing.id, "created": False}
    row = DealRecord(
        deal_ticket=payload.deal_ticket, order_ticket=payload.order_ticket, position_ticket=payload.position_ticket,
        symbol=payload.symbol, side=payload.side, entry=payload.entry, volume=payload.volume, price=payload.price,
        profit=payload.profit, commission=payload.commission, swap=payload.swap, fee=payload.fee,
        magic_number=payload.magic_number, reason=payload.reason, comment=payload.comment, deal_time=payload.deal_time,
        raw_json=payload.raw or payload.model_dump()
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    svc.record_execution_event(db, event_key=f"deal-{payload.deal_ticket}", event_type="DEAL", severity="INFO", source="EA",
                               symbol=payload.symbol, message=f"Deal {payload.deal_ticket} {payload.entry or ''} {payload.side or ''} profit={payload.profit}",
                               payload=payload.model_dump())
    await manager.broadcast({"type": "deal", "data": {"id": row.id, **payload.model_dump()}})
    return {"ok": True, "id": row.id, "created": True}


@router.post("/ea/positions/sync")
async def ea_positions_sync(payload: PositionsSyncIn, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    result = svc.sync_positions(db, [p.model_dump() for p in payload.positions])
    # update floating pl snapshot on latest account? not necessary
    await manager.broadcast({"type": "positions", "data": {"items": [position_to_dict(p) for p in svc.list_open_positions(db)], "sync": result}})
    return {"ok": True, **result}


@router.post("/ea/closed-trades")
async def ea_closed_trade(payload: dict, db: Session = Depends(get_db), _: bool = Depends(require_ea_token)):
    # flexible payload from EA
    position_ticket = payload.get("position_ticket")
    if position_ticket is not None:
        existing = db.execute(select(ClosedTrade).where(ClosedTrade.position_ticket == int(position_ticket))).scalar_one_or_none()
        if existing:
            return {"ok": True, "id": existing.id, "created": False}
    row = ClosedTrade(
        position_ticket=position_ticket,
        symbol=payload.get("symbol", ""),
        side=payload.get("side", ""),
        volume=float(payload.get("volume") or 0),
        entry_price=payload.get("entry_price"),
        exit_price=payload.get("exit_price"),
        sl=payload.get("sl"),
        tp=payload.get("tp"),
        profit=payload.get("profit"),
        commission=payload.get("commission"),
        swap=payload.get("swap"),
        fee=payload.get("fee"),
        net_profit=payload.get("net_profit"),
        opened_at=_parse_dt(payload.get("opened_at")),
        closed_at=_parse_dt(payload.get("closed_at")),
        close_reason=payload.get("close_reason"),
        magic_number=payload.get("magic_number"),
        raw_json=payload,
    )
    db.add(row)
    # mark position closed if exists
    if position_ticket is not None:
        pos = db.execute(select(PositionRecord).where(PositionRecord.position_ticket == int(position_ticket))).scalar_one_or_none()
        if pos:
            pos.status = "CLOSED"
            pos.closed_at = row.closed_at or datetime.utcnow()
            pos.close_reason = row.close_reason or pos.close_reason
            pos.floating_pl = 0.0
    db.commit()
    db.refresh(row)
    svc.record_execution_event(db, event_key=f"closed-{position_ticket}" if position_ticket is not None else None,
                               event_type="POSITION_CLOSED", severity="INFO", source="EA", symbol=row.symbol,
                               message=f"Position closed {row.side} {row.symbol} net={row.net_profit}", payload=payload)
    await manager.broadcast({"type": "closed_trade", "data": closed_trade_to_dict(row)})
    await manager.broadcast({"type": "state", "data": status(db)})
    return {"ok": True, "id": row.id, "created": True}


def _parse_dt(v):
    if not v:
        return None
    if isinstance(v, datetime):
        return v
    try:
        s = str(v).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        # store naive UTC
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    # simple token check (optional for local dev but enforced when provided/expected)
    if token and token != settings.api_token:
        await websocket.close(code=4401)
        return
    await manager.connect(websocket)
    try:
        # send initial snapshot
        # Can't use Depends in websocket easily here; manual session
        from app.db.session import SessionLocal
        db = SessionLocal()
        try:
            svc.ensure_defaults(db)
            await websocket.send_json({"type": "hello", "data": {"service": settings.app_name, "time_utc": datetime.now(timezone.utc).isoformat()}})
            await websocket.send_json({"type": "state", "data": status(db)})
            await websocket.send_json({"type": "positions", "data": {"items": [position_to_dict(p) for p in svc.list_open_positions(db)]}})
        finally:
            db.close()
        while True:
            # keepalive / allow client pings
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    except Exception:
        await manager.disconnect(websocket)
