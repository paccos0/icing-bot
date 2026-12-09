from __future__ import annotations
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Any, Literal
from datetime import datetime

class StrategyConfigIn(BaseModel):
    name: str = "Default Momentum Scalper"
    symbol: str = Field(default="EURUSD", min_length=1, max_length=32)
    timeframe: Literal["M1","M5","M15","M30","H1"] = "M1"
    enabled: bool = True
    ema_fast: int = Field(default=9, ge=2, le=200)
    ema_slow: int = Field(default=21, ge=3, le=400)
    rsi_period: int = Field(default=14, ge=2, le=100)
    rsi_buy_min: float = Field(default=52.0, ge=0, le=100)
    rsi_sell_max: float = Field(default=48.0, ge=0, le=100)
    atr_period: int = Field(default=14, ge=2, le=200)
    atr_min_points: float = Field(default=0.00005, gt=0)
    atr_max_points: float = Field(default=0.005, gt=0)
    spread_max_points: float = Field(default=20.0, ge=0)
    stop_atr_mult: float = Field(default=1.5, gt=0)
    tp_atr_mult: float = Field(default=1.0, gt=0)
    min_stop_points: float = Field(default=50.0, ge=0)
    magic_number: int = Field(default=20261208, ge=1)
    deviation_points: int = Field(default=20, ge=0, le=500)
    max_slippage_points: float = Field(default=30.0, ge=0)
    use_htf_confirmation: bool = False
    htf_timeframe: Literal["M5","M15","M30","H1","H4"] = "M5"
    allow_buy: bool = True
    allow_sell: bool = True
    cooldown_seconds: int = Field(default=60, ge=0, le=3600)

class StrategyConfigOut(StrategyConfigIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    is_active: bool
    version: int
    created_at: datetime
    updated_at: datetime

class RiskConfigIn(BaseModel):
    risk_per_trade_pct: float = Field(default=0.25, gt=0, le=5)
    max_daily_loss_pct: float = Field(default=2.0, gt=0, le=20)
    max_consecutive_losses: int = Field(default=3, ge=1, le=20)
    max_open_positions: int = Field(default=1, ge=1, le=20)
    max_positions_per_symbol: int = Field(default=1, ge=1, le=20)
    max_spread_points: float = Field(default=20.0, ge=0)
    max_slippage_points: float = Field(default=30.0, ge=0)
    cooldown_seconds: int = Field(default=60, ge=0, le=3600)
    target_net_profit_usd: float = Field(default=0.70, ge=0)
    estimated_commission_per_lot_usd: float = Field(default=0.0, ge=0)
    min_free_margin_usd: float = Field(default=10.0, ge=0)
    use_equity_for_risk: bool = True
    close_on_opposite_signal: bool = False

class RiskConfigOut(RiskConfigIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    is_active: bool
    version: int
    created_at: datetime
    updated_at: datetime

class ArmRequest(BaseModel):
    confirm_demo: bool = False
    reason: Optional[str] = None

class DisarmRequest(BaseModel):
    reason: Optional[str] = None

class EmergencyStopRequest(BaseModel):
    reason: Optional[str] = None
    close_positions: bool = False  # separate confirmed action

class CommandAckIn(BaseModel):
    command_id: int
    status: Literal["ACKED","FAILED"]
    message: Optional[str] = None

class AccountSnapshotIn(BaseModel):
    broker: Optional[str] = None
    account_login: Optional[str] = None
    account_name: Optional[str] = None
    account_server: Optional[str] = None
    currency: Optional[str] = None
    leverage: Optional[int] = None
    trade_mode: Optional[str] = None  # DEMO/REAL/CONTEST/UNKNOWN
    balance: Optional[float] = None
    equity: Optional[float] = None
    margin: Optional[float] = None
    free_margin: Optional[float] = None
    margin_level: Optional[float] = None
    floating_pl: Optional[float] = None
    terminal_connected: bool = False
    ea_connected: bool = True
    trading_permitted: bool = False
    symbol: Optional[str] = None
    timeframe: Optional[str] = None
    bid: Optional[float] = None
    ask: Optional[float] = None
    spread_points: Optional[float] = None
    snapshot_at: Optional[datetime] = None
    raw: Optional[dict[str, Any]] = None

class PositionIn(BaseModel):
    position_ticket: int
    symbol: str
    side: Literal["BUY","SELL"]
    volume: float
    entry_price: float
    current_price: Optional[float] = None
    sl: Optional[float] = None
    tp: Optional[float] = None
    floating_pl: Optional[float] = None
    swap: Optional[float] = None
    commission: Optional[float] = None
    magic_number: Optional[int] = None
    opened_at: Optional[datetime] = None

class SignalIn(BaseModel):
    symbol: str
    timeframe: str
    direction: Literal["BUY","SELL","NONE"]
    status: Literal["DETECTED","REJECTED","ACCEPTED"]
    reason: Optional[str] = None
    ema_fast: Optional[float] = None
    ema_slow: Optional[float] = None
    rsi: Optional[float] = None
    atr: Optional[float] = None
    spread_points: Optional[float] = None
    bid: Optional[float] = None
    ask: Optional[float] = None
    payload: Optional[dict[str, Any]] = None

class ExecutionEventIn(BaseModel):
    event_key: Optional[str] = None
    event_type: str
    severity: Literal["INFO","WARN","ERROR"] = "INFO"
    source: str = "EA"
    symbol: Optional[str] = None
    message: str
    payload: Optional[dict[str, Any]] = None
    ts: Optional[datetime] = None

class OrderEventIn(BaseModel):
    event_key: Optional[str] = None
    client_order_id: Optional[str] = None
    ticket: Optional[int] = None
    position_ticket: Optional[int] = None
    symbol: str
    side: Literal["BUY","SELL"]
    volume: float
    requested_price: Optional[float] = None
    filled_price: Optional[float] = None
    sl: Optional[float] = None
    tp: Optional[float] = None
    status: str
    retcode: Optional[int] = None
    retcode_name: Optional[str] = None
    broker_comment: Optional[str] = None
    rejection_reason: Optional[str] = None
    magic_number: Optional[int] = None
    signal_id: Optional[int] = None
    ts: Optional[datetime] = None

class DealEventIn(BaseModel):
    deal_ticket: int
    order_ticket: Optional[int] = None
    position_ticket: Optional[int] = None
    symbol: str
    side: Optional[Literal["BUY","SELL"]] = None
    entry: Optional[str] = None
    volume: Optional[float] = None
    price: Optional[float] = None
    profit: Optional[float] = None
    commission: Optional[float] = None
    swap: Optional[float] = None
    fee: Optional[float] = None
    magic_number: Optional[int] = None
    reason: Optional[str] = None
    comment: Optional[str] = None
    deal_time: Optional[datetime] = None
    raw: Optional[dict[str, Any]] = None

class PositionsSyncIn(BaseModel):
    positions: list[PositionIn] = Field(default_factory=list)
    snapshot_time: Optional[datetime] = None
