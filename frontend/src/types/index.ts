export type TradingState = 'DISCONNECTED'|'CONNECTED'|'DEMO_READY'|'DISARMED'|'ARMED'|'EMERGENCY_STOP'|'ERROR';

export interface AccountSnapshot {
  broker?: string; account_login?: string; account_name?: string; account_server?: string;
  currency?: string; leverage?: number; trade_mode?: string;
  balance?: number; equity?: number; margin?: number; free_margin?: number; margin_level?: number;
  floating_pl?: number; terminal_connected?: boolean; ea_connected?: boolean; trading_permitted?: boolean;
  symbol?: string; timeframe?: string; bid?: number; ask?: number; spread_points?: number;
  last_heartbeat_at?: string; snapshot_at?: string;
}
export interface Stats {
  today_trades: number; today_wins: number; today_losses: number; today_realized_pl: number;
  consecutive_losses: number; daily_loss_pct_realized: number | null;
  total_closed_trades: number; total_net_profit: number;
}
export interface StatusResponse {
  trading_state: TradingState; armed: boolean; emergency_stop: boolean; ea_connected: boolean;
  last_ea_heartbeat: string; account: AccountSnapshot | null; stats: Stats;
}
export interface StrategyConfig {
  id:number; name:string; symbol:string; timeframe:string; enabled:boolean;
  ema_fast:number; ema_slow:number; rsi_period:number; rsi_buy_min:number; rsi_sell_max:number;
  atr_period:number; atr_min_points:number; atr_max_points:number; spread_max_points:number;
  stop_atr_mult:number; tp_atr_mult:number; min_stop_points:number; magic_number:number;
  deviation_points:number; max_slippage_points:number; use_htf_confirmation:boolean;
  htf_timeframe:string; allow_buy:boolean; allow_sell:boolean; cooldown_seconds:number;
  is_active:boolean; version:number; created_at:string; updated_at:string;
}
export interface RiskConfig {
  id:number; risk_per_trade_pct:number; max_daily_loss_pct:number; max_consecutive_losses:number;
  max_open_positions:number; max_positions_per_symbol:number; max_spread_points:number; max_slippage_points:number;
  cooldown_seconds:number; target_net_profit_usd:number; estimated_commission_per_lot_usd:number;
  min_free_margin_usd:number; use_equity_for_risk:boolean; close_on_opposite_signal:boolean;
  is_active:boolean; version:number; created_at:string; updated_at:string;
}
export interface PositionRow {
  position_ticket:number; symbol:string; side:'BUY'|'SELL'; volume:number; entry_price:number;
  current_price?:number; sl?:number; tp?:number; floating_pl?:number; swap?:number; commission?:number;
  magic_number?:number; status:string; opened_at?:string; last_seen_at?:string;
}
export interface ClosedTrade {
  id:number; position_ticket?:number; symbol:string; side:string; volume:number;
  entry_price?:number; exit_price?:number; sl?:number; tp?:number; profit?:number; commission?:number;
  swap?:number; fee?:number; net_profit?:number; opened_at?:string; closed_at?:string; close_reason?:string; magic_number?:number;
}
export interface OrderRow {
  id:number; client_order_id?:string; ticket?:number; position_ticket?:number; symbol:string; side:string; volume:number;
  requested_price?:number; filled_price?:number; sl?:number; tp?:number; status:string; retcode?:number; retcode_name?:string;
  broker_comment?:string; rejection_reason?:string; created_at?:string;
}
export interface ExecutionEventRow { id:number; ts?:string; event_type:string; severity:string; source:string; symbol?:string; message:string; payload?:any; }
export interface LogRow { id:number; ts?:string; level:string; source:string; category:string; message:string; payload?:any; }
