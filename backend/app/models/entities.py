from __future__ import annotations
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, Text, ForeignKey, UniqueConstraint, Index, JSON
)
from sqlalchemy.sql import func
from app.db.session import Base

def utcnow():
    # stored as UTC; SQLite stores as text/datetime
    return func.current_timestamp()

class AppSetting(Base):
    __tablename__ = "app_settings"
    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), nullable=False)

class StrategyConfig(Base):
    __tablename__ = "strategy_configs"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, default="Default Momentum Scalper")
    symbol = Column(String(32), nullable=False, default="EURUSD")
    timeframe = Column(String(10), nullable=False, default="M1")  # M1,M5,M15
    enabled = Column(Boolean, nullable=False, default=True)
    ema_fast = Column(Integer, nullable=False, default=9)
    ema_slow = Column(Integer, nullable=False, default=21)
    rsi_period = Column(Integer, nullable=False, default=14)
    rsi_buy_min = Column(Float, nullable=False, default=52.0)
    rsi_sell_max = Column(Float, nullable=False, default=48.0)
    atr_period = Column(Integer, nullable=False, default=14)
    atr_min_points = Column(Float, nullable=False, default=0.00005)  # symbol-price units; EA also interprets per symbol
    atr_max_points = Column(Float, nullable=False, default=0.005)
    spread_max_points = Column(Float, nullable=False, default=20.0)  # points
    stop_atr_mult = Column(Float, nullable=False, default=1.5)
    tp_atr_mult = Column(Float, nullable=False, default=1.0)
    min_stop_points = Column(Float, nullable=False, default=50.0)
    magic_number = Column(Integer, nullable=False, default=20261208)
    deviation_points = Column(Integer, nullable=False, default=20)
    max_slippage_points = Column(Float, nullable=False, default=30.0)
    use_htf_confirmation = Column(Boolean, nullable=False, default=False)
    htf_timeframe = Column(String(10), nullable=False, default="M5")
    allow_buy = Column(Boolean, nullable=False, default=True)
    allow_sell = Column(Boolean, nullable=False, default=True)
    cooldown_seconds = Column(Integer, nullable=False, default=60)
    is_active = Column(Boolean, nullable=False, default=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    updated_at = Column(DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), nullable=False)

class RiskConfig(Base):
    __tablename__ = "risk_configs"
    id = Column(Integer, primary_key=True)
    risk_per_trade_pct = Column(Float, nullable=False, default=0.25)
    max_daily_loss_pct = Column(Float, nullable=False, default=2.0)
    max_consecutive_losses = Column(Integer, nullable=False, default=3)
    max_open_positions = Column(Integer, nullable=False, default=1)
    max_positions_per_symbol = Column(Integer, nullable=False, default=1)
    max_spread_points = Column(Float, nullable=False, default=20.0)
    max_slippage_points = Column(Float, nullable=False, default=30.0)
    cooldown_seconds = Column(Integer, nullable=False, default=60)
    target_net_profit_usd = Column(Float, nullable=False, default=0.70)
    estimated_commission_per_lot_usd = Column(Float, nullable=False, default=0.0)
    min_free_margin_usd = Column(Float, nullable=False, default=10.0)
    use_equity_for_risk = Column(Boolean, nullable=False, default=True)
    close_on_opposite_signal = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    updated_at = Column(DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), nullable=False)

class StrategyVersion(Base):
    __tablename__ = "strategy_versions"
    id = Column(Integer, primary_key=True)
    config_type = Column(String(50), nullable=False)  # strategy/risk
    config_id = Column(Integer, nullable=False)
    version = Column(Integer, nullable=False)
    payload_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    __table_args__ = (UniqueConstraint("config_type", "config_id", "version", name="uq_strategy_versions"),)

class TradingSession(Base):
    __tablename__ = "trading_sessions"
    id = Column(Integer, primary_key=True)
    started_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    ended_at = Column(DateTime, nullable=True)
    mode = Column(String(20), nullable=False, default="DEMO")
    status = Column(String(30), nullable=False, default="ACTIVE")
    account_login = Column(String(64), nullable=True)
    account_server = Column(String(128), nullable=True)
    notes = Column(Text, nullable=True)

class AccountSnapshot(Base):
    __tablename__ = "account_snapshots"
    id = Column(Integer, primary_key=True)
    source = Column(String(20), nullable=False, default="EA")
    broker = Column(String(128), nullable=True)
    account_login = Column(String(64), nullable=True)
    account_name = Column(String(128), nullable=True)
    account_server = Column(String(128), nullable=True)
    currency = Column(String(16), nullable=True)
    leverage = Column(Integer, nullable=True)
    trade_mode = Column(String(32), nullable=True)  # DEMO/REAL/CONTEST/UNKNOWN
    balance = Column(Float, nullable=True)
    equity = Column(Float, nullable=True)
    margin = Column(Float, nullable=True)
    free_margin = Column(Float, nullable=True)
    margin_level = Column(Float, nullable=True)
    floating_pl = Column(Float, nullable=True)
    terminal_connected = Column(Boolean, nullable=False, default=False)
    ea_connected = Column(Boolean, nullable=False, default=False)
    trading_permitted = Column(Boolean, nullable=False, default=False)
    symbol = Column(String(32), nullable=True)
    timeframe = Column(String(10), nullable=True)
    bid = Column(Float, nullable=True)
    ask = Column(Float, nullable=True)
    spread_points = Column(Float, nullable=True)
    last_heartbeat_at = Column(DateTime, nullable=True)
    snapshot_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    raw_json = Column(JSON, nullable=True)
    __table_args__ = (Index("ix_account_snapshots_snapshot_at", "snapshot_at"),)

class TradeSignal(Base):
    __tablename__ = "trade_signals"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    symbol = Column(String(32), nullable=False)
    timeframe = Column(String(10), nullable=False)
    direction = Column(String(10), nullable=False)  # BUY/SELL/NONE
    status = Column(String(30), nullable=False)  # DETECTED/REJECTED/ACCEPTED
    reason = Column(Text, nullable=True)
    ema_fast = Column(Float, nullable=True)
    ema_slow = Column(Float, nullable=True)
    rsi = Column(Float, nullable=True)
    atr = Column(Float, nullable=True)
    spread_points = Column(Float, nullable=True)
    bid = Column(Float, nullable=True)
    ask = Column(Float, nullable=True)
    payload_json = Column(JSON, nullable=True)
    __table_args__ = (Index("ix_trade_signals_ts", "ts"), Index("ix_trade_signals_symbol_ts", "symbol", "ts"))

class OrderRecord(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    client_order_id = Column(String(64), nullable=True, unique=True)
    ticket = Column(Integer, nullable=True)
    position_ticket = Column(Integer, nullable=True)
    symbol = Column(String(32), nullable=False)
    side = Column(String(10), nullable=False)  # BUY/SELL
    volume = Column(Float, nullable=False)
    requested_price = Column(Float, nullable=True)
    filled_price = Column(Float, nullable=True)
    sl = Column(Float, nullable=True)
    tp = Column(Float, nullable=True)
    status = Column(String(30), nullable=False)  # SUBMITTED/ACCEPTED/REJECTED/CANCELLED/FILLED
    retcode = Column(Integer, nullable=True)
    retcode_name = Column(String(64), nullable=True)
    broker_comment = Column(Text, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    magic_number = Column(Integer, nullable=True)
    signal_id = Column(Integer, ForeignKey("trade_signals.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    updated_at = Column(DateTime, server_default=func.current_timestamp(), onupdate=func.current_timestamp(), nullable=False)
    __table_args__ = (Index("ix_orders_created_at", "created_at"), Index("ix_orders_ticket", "ticket"))

class DealRecord(Base):
    __tablename__ = "deals"
    id = Column(Integer, primary_key=True)
    deal_ticket = Column(Integer, nullable=False, unique=True)
    order_ticket = Column(Integer, nullable=True)
    position_ticket = Column(Integer, nullable=True)
    symbol = Column(String(32), nullable=False)
    side = Column(String(10), nullable=True)
    entry = Column(String(10), nullable=True)  # IN/OUT/INOUT
    volume = Column(Float, nullable=True)
    price = Column(Float, nullable=True)
    profit = Column(Float, nullable=True)
    commission = Column(Float, nullable=True)
    swap = Column(Float, nullable=True)
    fee = Column(Float, nullable=True)
    magic_number = Column(Integer, nullable=True)
    reason = Column(String(64), nullable=True)
    comment = Column(Text, nullable=True)
    deal_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    raw_json = Column(JSON, nullable=True)
    __table_args__ = (Index("ix_deals_deal_time", "deal_time"),)

class PositionRecord(Base):
    __tablename__ = "positions"
    id = Column(Integer, primary_key=True)
    position_ticket = Column(Integer, nullable=False, unique=True)
    symbol = Column(String(32), nullable=False)
    side = Column(String(10), nullable=False)
    volume = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=False)
    current_price = Column(Float, nullable=True)
    sl = Column(Float, nullable=True)
    tp = Column(Float, nullable=True)
    floating_pl = Column(Float, nullable=True)
    swap = Column(Float, nullable=True)
    commission = Column(Float, nullable=True)
    magic_number = Column(Integer, nullable=True)
    status = Column(String(20), nullable=False, default="OPEN")  # OPEN/CLOSED
    opened_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    last_seen_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    close_reason = Column(String(128), nullable=True)
    raw_json = Column(JSON, nullable=True)
    __table_args__ = (Index("ix_positions_status", "status"),)

class ClosedTrade(Base):
    __tablename__ = "closed_trades"
    id = Column(Integer, primary_key=True)
    position_ticket = Column(Integer, nullable=True, unique=True)
    symbol = Column(String(32), nullable=False)
    side = Column(String(10), nullable=False)
    volume = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=True)
    exit_price = Column(Float, nullable=True)
    sl = Column(Float, nullable=True)
    tp = Column(Float, nullable=True)
    profit = Column(Float, nullable=True)
    commission = Column(Float, nullable=True)
    swap = Column(Float, nullable=True)
    fee = Column(Float, nullable=True)
    net_profit = Column(Float, nullable=True)
    opened_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    close_reason = Column(String(128), nullable=True)
    magic_number = Column(Integer, nullable=True)
    signal_id = Column(Integer, ForeignKey("trade_signals.id"), nullable=True)
    raw_json = Column(JSON, nullable=True)
    __table_args__ = (Index("ix_closed_trades_closed_at", "closed_at"),)

class ExecutionEvent(Base):
    __tablename__ = "execution_events"
    id = Column(Integer, primary_key=True)
    event_key = Column(String(128), nullable=True, unique=True)  # for dedupe
    ts = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    event_type = Column(String(50), nullable=False)
    severity = Column(String(20), nullable=False, default="INFO")
    source = Column(String(20), nullable=False, default="SYSTEM")
    symbol = Column(String(32), nullable=True)
    message = Column(Text, nullable=False)
    payload_json = Column(JSON, nullable=True)
    __table_args__ = (Index("ix_execution_events_ts", "ts"), Index("ix_execution_events_type", "event_type"))

class RuntimeLog(Base):
    __tablename__ = "runtime_logs"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    level = Column(String(20), nullable=False, default="INFO")
    source = Column(String(30), nullable=False, default="BACKEND")
    category = Column(String(50), nullable=False, default="general")
    message = Column(Text, nullable=False)
    payload_json = Column(JSON, nullable=True)
    __table_args__ = (Index("ix_runtime_logs_ts", "ts"),)

class SystemEvent(Base):
    __tablename__ = "system_events"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    event_type = Column(String(50), nullable=False)
    message = Column(Text, nullable=False)
    payload_json = Column(JSON, nullable=True)

class CommandQueue(Base):
    __tablename__ = "command_queue"
    id = Column(Integer, primary_key=True)
    command = Column(String(50), nullable=False)  # ARM/DISARM/EMERGENCY_STOP/CLOSE_ALL/UPDATE_CONFIG/RELOAD
    payload_json = Column(JSON, nullable=True)
    status = Column(String(20), nullable=False, default="PENDING")  # PENDING/ACKED/FAILED
    created_at = Column(DateTime, server_default=func.current_timestamp(), nullable=False)
    acked_at = Column(DateTime, nullable=True)
    result_message = Column(Text, nullable=True)
    __table_args__ = (Index("ix_command_queue_status", "status"),)
