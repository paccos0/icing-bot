import { useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, Bot, ChartCandlestick, History, Logs, Play, RefreshCw, Settings, Shield, Square, Wifi, WifiOff } from 'lucide-react'
import { api } from './lib/api'
import type { StatusResponse, StrategyConfig, RiskConfig, PositionRow, ClosedTrade, OrderRow, ExecutionEventRow, LogRow } from './types'

type Page = 'overview'|'strategy'|'risk'|'positions'|'history'|'logs';

function fmt(v: number | undefined | null, d=2) { return v === undefined || v === null || Number.isNaN(v) ? '—' : v.toFixed(d); }
function fmtTime(s?: string) { if (!s) return '—'; try { return new Date(s).toLocaleString(); } catch { return s; } }

const nav: {id:Page; label:string; icon:any}[] = [
  {id:'overview', label:'Overview', icon:Activity},
  {id:'strategy', label:'Strategy', icon:ChartCandlestick},
  {id:'risk', label:'Risk', icon:Shield},
  {id:'positions', label:'Positions', icon:Bot},
  {id:'history', label:'History', icon:History},
  {id:'logs', label:'Logs', icon:Logs},
];

function Badge({state}:{state?:string}) {
  const s = state || 'DISCONNECTED';
  const map: Record<string,string> = {
    DISCONNECTED:'bg-slate-700 text-slate-200', CONNECTED:'bg-blue-700 text-blue-100', DEMO_READY:'bg-cyan-700 text-cyan-100',
    DISARMED:'bg-amber-700 text-amber-100', ARMED:'bg-emerald-700 text-emerald-100', EMERGENCY_STOP:'bg-rose-700 text-rose-100', ERROR:'bg-red-700 text-red-100'
  };
  return <span className={`px-2 py-1 rounded-md text-xs font-semibold ${map[s] || 'bg-slate-700'}`}>{s}</span>;
}

function Stat({label, value, sub}:{label:string; value:any; sub?:string}) {
  return <div className="card p-4">
    <div className="text-xs text-slate-400">{label}</div>
    <div className="text-2xl font-semibold mt-1">{value}</div>
    {sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}
  </div>;
}

export default function App() {
  const [page, setPage] = useState<Page>('overview');
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [strategy, setStrategy] = useState<StrategyConfig | null>(null);
  const [risk, setRisk] = useState<RiskConfig | null>(null);
  const [positions, setPositions] = useState<PositionRow[]>([]);
  const [trades, setTrades] = useState<ClosedTrade[]>([]);
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [events, setEvents] = useState<ExecutionEventRow[]>([]);
  const [logs, setLogs] = useState<LogRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [wsOk, setWsOk] = useState(false);

  async function loadAll() {
    try {
      setError(null);
      const [st, str, rk, pos, tr, ord, ev, lg] = await Promise.all([
        api.status(), api.strategy(), api.risk(), api.positions(), api.trades(), api.orders(), api.events(), api.logs()
      ]);
      setStatus(st); setStrategy(str); setRisk(rk); setPositions(pos.items||[]); setTrades(tr.items||[]); setOrders(ord.items||[]); setEvents(ev.items||[]); setLogs(lg.items||[]);
    } catch (e:any) {
      setError(e.message || String(e));
    } finally { setLoading(false); }
  }

  useEffect(() => { loadAll(); const t = setInterval(loadAll, 5000); return () => clearInterval(t); }, []);

  useEffect(() => {
    const wsUrl = api.base.replace('http','ws') + `/api/ws?token=${encodeURIComponent(api.apiKey)}`;
    let ws: WebSocket | null = null; let closed = false; let retry = 0;
    const connect = () => {
      ws = new WebSocket(wsUrl);
      ws.onopen = () => { setWsOk(true); retry = 0; };
      ws.onclose = () => { setWsOk(false); if (!closed) setTimeout(connect, Math.min(5000, 1000 + retry*500)); retry++; };
      ws.onerror = () => { setWsOk(false); };
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'state') setStatus(msg.data);
          if (msg.type === 'positions') setPositions(msg.data.items || []);
          if (msg.type === 'closed_trade') loadAll();
          if (msg.type === 'execution_event' || msg.type === 'signal' || msg.type === 'order') {
            // lightweight refresh for lists
            api.events().then(r=>setEvents(r.items||[])).catch(()=>{});
            api.logs().then(r=>setLogs(r.items||[])).catch(()=>{});
            api.orders().then(r=>setOrders(r.items||[])).catch(()=>{});
          }
        } catch {}
      };
    };
    connect();
    return () => { closed = true; ws?.close(); };
  }, []);

  async function doAction(name:string, fn:()=>Promise<any>) {
    setBusy(name); setError(null);
    try { await fn(); await loadAll(); } catch(e:any) { setError(e.message||String(e)); } finally { setBusy(null); }
  }

  const account = status?.account;
  const connLabel = account?.ea_connected && status?.ea_connected ? 'EA Connected' : 'EA Disconnected';

  return <div className="min-h-screen">
    <div className="border-b border-slate-800 bg-slate-950/80 backdrop-blur sticky top-0 z-10">
      <div className="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-emerald-600/20 border border-emerald-500/40 flex items-center justify-center"><Bot className="text-emerald-400" size={20}/></div>
          <div>
            <div className="font-semibold leading-tight">IcingBot</div>
            <div className="text-xs text-slate-400">MT5 demo-first automated directional trading</div>
          </div>
        </div>
        <div className="flex items-center gap-3 text-sm">
          <div className="flex items-center gap-2 text-slate-300">{wsOk ? <Wifi size={16} className="text-emerald-400"/> : <WifiOff size={16} className="text-amber-400"/>}{wsOk ? 'Live updates' : 'Polling only'}</div>
          <div className="flex items-center gap-2 text-slate-300"><span className={`w-2 h-2 rounded-full ${status?.ea_connected ? 'bg-emerald-400':'bg-rose-400'}`}></span>{connLabel}</div>
          <Badge state={status?.trading_state} />
          <button className="btn btn-muted" onClick={()=>loadAll()} disabled={!!busy}><RefreshCw size={16} className={busy? 'animate-spin':''}/>Refresh</button>
        </div>
      </div>
    </div>

    <div className="max-w-7xl mx-auto px-4 py-6 grid grid-cols-1 lg:grid-cols-[220px_1fr] gap-6">
      <aside className="card p-3 h-fit lg:sticky lg:top-20">
        <nav className="space-y-1">
          {nav.map(n => { const Icon=n.icon; const active=page===n.id; return <button key={n.id} onClick={()=>setPage(n.id)} className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm ${active?'bg-emerald-600/20 text-emerald-300 border border-emerald-700/40':'text-slate-300 hover:bg-slate-800'}`}><Icon size={16}/>{n.label}</button>; })}
        </nav>
        <div className="mt-4 pt-4 border-t border-slate-800 space-y-2">
          <button className="btn btn-primary w-full justify-center" disabled={!!busy || status?.emergency_stop} onClick={()=>doAction('arm', ()=>api.arm(true))}><Play size={16}/>Arm (DEMO)</button>
          <button className="btn btn-muted w-full justify-center" disabled={!!busy} onClick={()=>doAction('disarm', ()=>api.disarm())}><Square size={16}/>Disarm</button>
          <button className="btn btn-danger w-full justify-center" disabled={!!busy} onClick={()=>{ if(confirm('Activate emergency stop? This blocks new entries immediately.')) doAction('estop', ()=>api.emergencyStop(false)); }}><AlertTriangle size={16}/>Emergency Stop</button>
          {status?.emergency_stop && <button className="btn btn-muted w-full justify-center" disabled={!!busy} onClick={()=>doAction('clear', ()=>api.clearEmergency())}>Clear Emergency Stop</button>}
          <p className="text-[11px] text-slate-500 leading-relaxed">Arming requires a connected EA, fresh heartbeat, verified DEMO account, and explicit confirmation. Emergency stop blocks new entries; EA continues protective management of existing positions.</p>
        </div>
      </aside>

      <main className="space-y-4">
        {error && <div className="card border-rose-800 bg-rose-950/30 p-3 text-rose-200 text-sm">Error: {error}</div>}
        {loading && <div className="card p-6 text-slate-300">Loading dashboard...</div>}
        {!loading && page==='overview' && <Overview status={status} positions={positions} />}
        {!loading && page==='strategy' && strategy && <StrategyPage strategy={strategy} onSaved={(s)=>setStrategy(s)} busy={busy} setBusy={setBusy} setError={setError} reload={loadAll} />}
        {!loading && page==='risk' && risk && <RiskPage risk={risk} onSaved={(r)=>setRisk(r)} busy={busy} setBusy={setBusy} setError={setError} reload={loadAll} />}
        {!loading && page==='positions' && <PositionsPage positions={positions} />}
        {!loading && page==='history' && <HistoryPage trades={trades} orders={orders} />}
        {!loading && page==='logs' && <LogsPage events={events} logs={logs} />}
      </main>
    </div>
  </div>;
}

function Overview({status, positions}:{status:StatusResponse|null; positions:PositionRow[]}) {
  const a = status?.account;
  const st = status?.stats;
  return <div className="space-y-4">
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
      <Stat label="Balance" value={a?.balance!=null ? `${fmt(a.balance)} ${a.currency||''}` : 'Unavailable'} sub={a?.broker || 'No EA snapshot'} />
      <Stat label="Equity" value={a?.equity!=null ? `${fmt(a.equity)} ${a.currency||''}` : 'Unavailable'} sub={`Floating P/L: ${a?.floating_pl!=null ? fmt(a.floating_pl) : '—'}`} />
      <Stat label="Free Margin" value={a?.free_margin!=null ? `${fmt(a.free_margin)} ${a.currency||''}` : 'Unavailable'} sub={`Margin: ${a?.margin!=null?fmt(a.margin):'—'}`} />
      <Stat label="Today's Realized P/L" value={st ? fmt(st.today_realized_pl) : '—'} sub={st ? `${st.today_wins}W / ${st.today_losses}L / ${st.today_trades} trades` : ''} />
    </div>
    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
      <div className="card p-4">
        <div className="font-medium mb-3">Connection / Account</div>
        <dl className="space-y-2 text-sm">
          <Row k="Broker" v={a?.broker} /><Row k="Server" v={a?.account_server} /><Row k="Login" v={a?.account_login} />
          <Row k="Mode" v={a?.trade_mode} /><Row k="Leverage" v={a?.leverage ? `1:${a.leverage}`: undefined} />
          <Row k="Terminal" v={a?.terminal_connected ? 'Connected':'Unavailable'} /><Row k="Trading permitted" v={a?.trading_permitted ? 'Yes':'No/Unknown'} />
          <Row k="Last heartbeat" v={fmtTime(status?.last_ea_heartbeat)} />
        </dl>
      </div>
      <div className="card p-4">
        <div className="font-medium mb-3">Market / Symbol</div>
        <dl className="space-y-2 text-sm">
          <Row k="Symbol" v={a?.symbol} /><Row k="Timeframe" v={a?.timeframe} />
          <Row k="Bid" v={a?.bid!=null?String(a.bid):undefined} /><Row k="Ask" v={a?.ask!=null?String(a.ask):undefined} />
          <Row k="Spread (points)" v={a?.spread_points!=null?fmt(a.spread_points,1):undefined} />
          <Row k="Snapshot" v={fmtTime(a?.snapshot_at)} />
        </dl>
      </div>
      <div className="card p-4">
        <div className="font-medium mb-3">Runtime / Risk</div>
        <dl className="space-y-2 text-sm">
          <Row k="State" v={status?.trading_state} /><Row k="Armed" v={status?.armed ? 'Yes':'No'} />
          <Row k="Emergency stop" v={status?.emergency_stop ? 'ACTIVE':'Off'} />
          <Row k="Consecutive losses" v={st!=null?String(st.consecutive_losses):undefined} />
          <Row k="Daily loss (realized)" v={st?.daily_loss_pct_realized!=null?`${fmt(st.daily_loss_pct_realized,2)}%`:'—'} />
          <Row k="Total net profit" v={st!=null?fmt(st.total_net_profit):undefined} />
        </dl>
      </div>
    </div>
    <div className="card p-4">
      <div className="font-medium mb-3">Open Positions</div>
      {positions.length===0 ? <div className="text-sm text-slate-400">No open positions reported by EA.</div> : <PositionsTable positions={positions} compact />}
    </div>
  </div>;
}
function Row({k,v}:{k:string; v:any}) { return <div className="flex justify-between gap-4"><dt className="text-slate-400">{k}</dt><dd className="text-slate-100 text-right break-all">{v ?? '—'}</dd></div>; }

function StrategyPage({strategy, onSaved, busy, setBusy, setError, reload}:{strategy:StrategyConfig; onSaved:(s:StrategyConfig)=>void; busy:string|null; setBusy:(s:string|null)=>void; setError:(s:string|null)=>void; reload:()=>Promise<void>;}) {
  const [form, setForm] = useState<StrategyConfig>(strategy);
  useEffect(()=>setForm(strategy), [strategy]);
  const set = (k:keyof StrategyConfig, v:any) => setForm(f=>({...f,[k]:v}));
  async function save() {
    setBusy('saveStrategy'); setError(null);
    try {
      const payload = {...form};
      // numeric coercion
      const nums = ['ema_fast','ema_slow','rsi_period','rsi_buy_min','rsi_sell_max','atr_period','atr_min_points','atr_max_points','spread_max_points','stop_atr_mult','tp_atr_mult','min_stop_points','magic_number','deviation_points','max_slippage_points','cooldown_seconds'];
      nums.forEach(n=> (payload as any)[n] = Number((payload as any)[n]));
      const saved = await api.saveStrategy(payload);
      onSaved(saved); await reload();
    } catch(e:any) { setError(e.message||String(e)); } finally { setBusy(null); }
  }
  return <div className="space-y-4">
    <div className="card p-4">
      <div className="flex items-center justify-between mb-4"><div><div className="font-medium">Strategy Configuration</div><div className="text-xs text-slate-400">Configurable directional momentum scalping (EMA/RSI/ATR/spread filters). Saved to SQLite and sent to EA on next heartbeat.</div></div><button className="btn btn-primary" onClick={save} disabled={!!busy}><Settings size={16}/>Save Strategy</button></div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Field label="Name"><input className="input" value={form.name} onChange={e=>set('name',e.target.value)} /></Field>
        <Field label="Symbol"><input className="input" value={form.symbol} onChange={e=>set('symbol',e.target.value.toUpperCase())} /></Field>
        <Field label="Timeframe"><select className="input" value={form.timeframe} onChange={e=>set('timeframe',e.target.value)}>{['M1','M5','M15','M30','H1'].map(t=><option key={t}>{t}</option>)}</select></Field>
        <Field label="EMA Fast"><input className="input" type="number" value={form.ema_fast} onChange={e=>set('ema_fast',e.target.value)} /></Field>
        <Field label="EMA Slow"><input className="input" type="number" value={form.ema_slow} onChange={e=>set('ema_slow',e.target.value)} /></Field>
        <Field label="RSI Period"><input className="input" type="number" value={form.rsi_period} onChange={e=>set('rsi_period',e.target.value)} /></Field>
        <Field label="RSI Buy Min"><input className="input" type="number" step="0.1" value={form.rsi_buy_min} onChange={e=>set('rsi_buy_min',e.target.value)} /></Field>
        <Field label="RSI Sell Max"><input className="input" type="number" step="0.1" value={form.rsi_sell_max} onChange={e=>set('rsi_sell_max',e.target.value)} /></Field>
        <Field label="ATR Period"><input className="input" type="number" value={form.atr_period} onChange={e=>set('atr_period',e.target.value)} /></Field>
        <Field label="ATR Min (price units)"><input className="input" type="number" step="0.00001" value={form.atr_min_points} onChange={e=>set('atr_min_points',e.target.value)} /></Field>
        <Field label="ATR Max (price units)"><input className="input" type="number" step="0.00001" value={form.atr_max_points} onChange={e=>set('atr_max_points',e.target.value)} /></Field>
        <Field label="Max Spread (points)"><input className="input" type="number" step="0.1" value={form.spread_max_points} onChange={e=>set('spread_max_points',e.target.value)} /></Field>
        <Field label="Stop ATR Multiplier"><input className="input" type="number" step="0.1" value={form.stop_atr_mult} onChange={e=>set('stop_atr_mult',e.target.value)} /></Field>
        <Field label="TP ATR Multiplier"><input className="input" type="number" step="0.1" value={form.tp_atr_mult} onChange={e=>set('tp_atr_mult',e.target.value)} /></Field>
        <Field label="Min Stop (points)"><input className="input" type="number" step="1" value={form.min_stop_points} onChange={e=>set('min_stop_points',e.target.value)} /></Field>
        <Field label="Deviation (points)"><input className="input" type="number" value={form.deviation_points} onChange={e=>set('deviation_points',e.target.value)} /></Field>
        <Field label="Max Slippage (points)"><input className="input" type="number" step="0.1" value={form.max_slippage_points} onChange={e=>set('max_slippage_points',e.target.value)} /></Field>
        <Field label="Magic Number"><input className="input" type="number" value={form.magic_number} onChange={e=>set('magic_number',e.target.value)} /></Field>
        <Field label="Cooldown (seconds)"><input className="input" type="number" value={form.cooldown_seconds} onChange={e=>set('cooldown_seconds',e.target.value)} /></Field>
        <Field label="HTF Confirmation"><label className="flex items-center gap-2 text-sm mt-2"><input type="checkbox" checked={form.use_htf_confirmation} onChange={e=>set('use_htf_confirmation',e.target.checked)} />Use higher timeframe EMA bias</label></Field>
        <Field label="HTF Timeframe"><select className="input" value={form.htf_timeframe} onChange={e=>set('htf_timeframe',e.target.value)}>{['M5','M15','M30','H1','H4'].map(t=><option key={t}>{t}</option>)}</select></Field>
      </div>
      <div className="mt-4 flex flex-wrap gap-4 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={form.enabled} onChange={e=>set('enabled',e.target.checked)} />Strategy enabled</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={form.allow_buy} onChange={e=>set('allow_buy',e.target.checked)} />Allow BUY</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={form.allow_sell} onChange={e=>set('allow_sell',e.target.checked)} />Allow SELL</label>
      </div>
    </div>
    <div className="card p-4 text-sm text-slate-300">
      <div className="font-medium mb-2">Signal logic (EA-enforced)</div>
      <ul className="list-disc pl-5 space-y-1 text-slate-400">
        <li>BUY: fast EMA &gt; slow EMA, RSI &gt;= buy threshold, bullish candle confirmation, spread/ATR filters pass, cooldown/risk limits pass.</li>
        <li>SELL: fast EMA &lt; slow EMA, RSI &lt;= sell threshold, bearish candle confirmation, spread/ATR filters pass.</li>
        <li>No trade: weak momentum, EMA/RSi conflict, excessive spread, abnormal ATR, risk limit hit, or duplicate signal.</li>
        <li>EA uses native MT5 indicator handles and evaluates on new bars/ticks with entry de-duplication.</li>
      </ul>
    </div>
  </div>;
}

function RiskPage({risk, onSaved, busy, setBusy, setError, reload}:{risk:RiskConfig; onSaved:(r:RiskConfig)=>void; busy:string|null; setBusy:(s:string|null)=>void; setError:(s:string|null)=>void; reload:()=>Promise<void>;}) {
  const [form, setForm] = useState<RiskConfig>(risk);
  useEffect(()=>setForm(risk), [risk]);
  const set = (k:keyof RiskConfig, v:any) => setForm(f=>({...f,[k]:v}));
  async function save() {
    setBusy('saveRisk'); setError(null);
    try {
      const payload:any = {...form};
      ['risk_per_trade_pct','max_daily_loss_pct','max_consecutive_losses','max_open_positions','max_positions_per_symbol','max_spread_points','max_slippage_points','cooldown_seconds','target_net_profit_usd','estimated_commission_per_lot_usd','min_free_margin_usd'].forEach(n=> payload[n]=Number(payload[n]));
      const saved = await api.saveRisk(payload); onSaved(saved); await reload();
    } catch(e:any) { setError(e.message||String(e)); } finally { setBusy(null); }
  }
  return <div className="card p-4">
    <div className="flex items-center justify-between mb-4"><div><div className="font-medium">Risk Management</div><div className="text-xs text-slate-400">EA-enforced limits. The EA remains final authority for execution and immediate risk.</div></div><button className="btn btn-primary" onClick={save} disabled={!!busy}><Shield size={16}/>Save Risk</button></div>
    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
      <Num label="Risk per trade (%)" value={form.risk_per_trade_pct} onChange={v=>set('risk_per_trade_pct',v)} step="0.01" />
      <Num label="Max daily loss (%)" value={form.max_daily_loss_pct} onChange={v=>set('max_daily_loss_pct',v)} step="0.1" />
      <Num label="Max consecutive losses" value={form.max_consecutive_losses} onChange={v=>set('max_consecutive_losses',v)} />
      <Num label="Max open positions" value={form.max_open_positions} onChange={v=>set('max_open_positions',v)} />
      <Num label="Max positions per symbol" value={form.max_positions_per_symbol} onChange={v=>set('max_positions_per_symbol',v)} />
      <Num label="Max spread (points)" value={form.max_spread_points} onChange={v=>set('max_spread_points',v)} step="0.1" />
      <Num label="Max slippage (points)" value={form.max_slippage_points} onChange={v=>set('max_slippage_points',v)} step="0.1" />
      <Num label="Cooldown (seconds)" value={form.cooldown_seconds} onChange={v=>set('cooldown_seconds',v)} />
      <Num label="Target net profit (USD)" value={form.target_net_profit_usd} onChange={v=>set('target_net_profit_usd',v)} step="0.01" />
      <Num label="Est. commission/lot (USD)" value={form.estimated_commission_per_lot_usd} onChange={v=>set('estimated_commission_per_lot_usd',v)} step="0.01" />
      <Num label="Min free margin (USD)" value={form.min_free_margin_usd} onChange={v=>set('min_free_margin_usd',v)} step="0.01" />
    </div>
    <div className="mt-4 flex flex-wrap gap-4 text-sm">
      <label className="flex items-center gap-2"><input type="checkbox" checked={form.use_equity_for_risk} onChange={e=>set('use_equity_for_risk',e.target.checked)} />Use equity (not balance) for risk sizing</label>
      <label className="flex items-center gap-2"><input type="checkbox" checked={form.close_on_opposite_signal} onChange={e=>set('close_on_opposite_signal',e.target.checked)} />Allow opposite-signal managed exits (default off)</label>
    </div>
    <div className="mt-4 text-xs text-slate-400 space-y-1">
      <p>Safety defaults: demo-only first integration, DISARMED by default, no martingale/grid/averaging down. EA rejects trades when min lot exceeds risk budget.</p>
      <p>Profit target is a configurable objective, not a guarantee. Floating P/L is never shown as realized profit.</p>
    </div>
  </div>;
}

function PositionsPage({positions}:{positions:PositionRow[]}) {
  return <div className="card p-4">
    <div className="font-medium mb-3">Open Positions (actual EA/broker-reported)</div>
    {positions.length===0 ? <div className="text-sm text-slate-400">No open positions.</div> : <PositionsTable positions={positions} />}
  </div>;
}
function PositionsTable({positions, compact}:{positions:PositionRow[]; compact?:boolean}) {
  return <div className="overflow-auto"><table className="w-full text-sm">
    <thead className="text-slate-400 text-xs"><tr className="border-b border-slate-800">
      <th className="text-left py-2 pr-3">Ticket</th><th className="text-left py-2 pr-3">Symbol</th><th className="text-left py-2 pr-3">Side</th><th className="text-right py-2 pr-3">Vol</th>
      <th className="text-right py-2 pr-3">Entry</th><th className="text-right py-2 pr-3">Current</th><th className="text-right py-2 pr-3">SL</th><th className="text-right py-2 pr-3">TP</th><th className="text-right py-2 pr-3">Floating P/L</th>{!compact && <th className="text-left py-2">Opened</th>}
    </tr></thead>
    <tbody>
      {positions.map(p=> <tr key={p.position_ticket} className="border-b border-slate-900">
        <td className="py-2 pr-3">{p.position_ticket}</td><td className="py-2 pr-3">{p.symbol}</td>
        <td className={`py-2 pr-3 font-medium ${p.side==='BUY'?'text-emerald-400':'text-rose-400'}`}>{p.side}</td>
        <td className="py-2 pr-3 text-right">{fmt(p.volume,2)}</td><td className="py-2 pr-3 text-right">{p.entry_price}</td>
        <td className="py-2 pr-3 text-right">{p.current_price ?? '—'}</td><td className="py-2 pr-3 text-right">{p.sl ?? '—'}</td><td className="py-2 pr-3 text-right">{p.tp ?? '—'}</td>
        <td className={`py-2 pr-3 text-right ${(p.floating_pl||0)>=0?'text-emerald-400':'text-rose-400'}`}>{p.floating_pl!=null?fmt(p.floating_pl):'—'}</td>
        {!compact && <td className="py-2">{fmtTime(p.opened_at)}</td>}
      </tr>)}
    </tbody>
  </table></div>;
}

function HistoryPage({trades, orders}:{trades:ClosedTrade[]; orders:OrderRow[]}) {
  return <div className="space-y-4">
    <div className="card p-4">
      <div className="font-medium mb-3">Closed Trades (actual)</div>
      {trades.length===0 ? <div className="text-sm text-slate-400">No closed trades recorded.</div> :
      <div className="overflow-auto"><table className="w-full text-sm"><thead className="text-slate-400 text-xs"><tr className="border-b border-slate-800">
        <th className="text-left py-2 pr-2">Time</th><th className="text-left py-2 pr-2">Symbol</th><th>Side</th><th className="text-right">Vol</th><th className="text-right">Entry</th><th className="text-right">Exit</th><th className="text-right">Net P/L</th><th className="text-left pl-2">Reason</th>
      </tr></thead><tbody>
        {trades.map(t=> <tr key={t.id} className="border-b border-slate-900"><td className="py-2 pr-2">{fmtTime(t.closed_at)}</td><td>{t.symbol}</td><td className={t.side==='BUY'?'text-emerald-400':'text-rose-400'}>{t.side}</td><td className="text-right">{fmt(t.volume,2)}</td><td className="text-right">{t.entry_price ?? '—'}</td><td className="text-right">{t.exit_price ?? '—'}</td><td className={`text-right ${(t.net_profit||0)>=0?'text-emerald-400':'text-rose-400'}`}>{t.net_profit!=null?fmt(t.net_profit):'—'}</td><td className="pl-2 text-slate-400">{t.close_reason||'—'}</td></tr>)}
      </tbody></table></div>}
    </div>
    <div className="card p-4">
      <div className="font-medium mb-3">Order / Execution Records</div>
      {orders.length===0 ? <div className="text-sm text-slate-400">No orders recorded.</div> :
      <div className="overflow-auto"><table className="w-full text-sm"><thead className="text-slate-400 text-xs"><tr className="border-b border-slate-800">
        <th className="text-left py-2 pr-2">Time</th><th>Symbol</th><th>Side</th><th className="text-right">Vol</th><th>Status</th><th className="text-right">Retcode</th><th className="text-left pl-2">Reason/Comment</th>
      </tr></thead><tbody>
        {orders.map(o=> <tr key={o.id} className="border-b border-slate-900"><td className="py-2 pr-2">{fmtTime(o.created_at)}</td><td>{o.symbol}</td><td className={o.side==='BUY'?'text-emerald-400':'text-rose-400'}>{o.side}</td><td className="text-right">{fmt(o.volume,2)}</td><td>{o.status}</td><td className="text-right">{o.retcode ?? '—'}</td><td className="pl-2 text-slate-400">{o.rejection_reason || o.broker_comment || '—'}</td></tr>)}
      </tbody></table></div>}
    </div>
  </div>;
}

function LogsPage({events, logs}:{events:ExecutionEventRow[]; logs:LogRow[]}) {
  return <div className="space-y-4">
    <div className="card p-4">
      <div className="font-medium mb-3">Execution Events</div>
      {events.length===0 ? <div className="text-sm text-slate-400">No execution events yet.</div> :
      <div className="overflow-auto max-h-[360px]"><table className="w-full text-sm"><thead className="text-slate-400 text-xs sticky top-0 bg-slate-900"><tr className="border-b border-slate-800">
        <th className="text-left py-2 pr-2">Time</th><th>Severity</th><th>Type</th><th>Source</th><th className="text-left pl-2">Message</th>
      </tr></thead><tbody>
        {events.map(e=> <tr key={e.id} className="border-b border-slate-900 align-top"><td className="py-2 pr-2 whitespace-nowrap">{fmtTime(e.ts)}</td><td className={e.severity==='ERROR'?'text-rose-400':e.severity==='WARN'?'text-amber-300':'text-slate-300'}>{e.severity}</td><td className="whitespace-nowrap">{e.event_type}</td><td>{e.source}</td><td className="pl-2 text-slate-300">{e.message}</td></tr>)}
      </tbody></table></div>}
    </div>
    <div className="card p-4">
      <div className="font-medium mb-3">Runtime Logs</div>
      {logs.length===0 ? <div className="text-sm text-slate-400">No logs yet.</div> :
      <div className="overflow-auto max-h-[360px]"><table className="w-full text-sm"><thead className="text-slate-400 text-xs sticky top-0 bg-slate-900"><tr className="border-b border-slate-800">
        <th className="text-left py-2 pr-2">Time</th><th>Level</th><th>Source</th><th>Category</th><th className="text-left pl-2">Message</th>
      </tr></thead><tbody>
        {logs.map(l=> <tr key={l.id} className="border-b border-slate-900 align-top"><td className="py-2 pr-2 whitespace-nowrap">{fmtTime(l.ts)}</td><td className={l.level==='ERROR'?'text-rose-400':l.level==='WARN'?'text-amber-300':'text-slate-300'}>{l.level}</td><td>{l.source}</td><td>{l.category}</td><td className="pl-2 text-slate-300">{l.message}</td></tr>)}
      </tbody></table></div>}
    </div>
  </div>;
}

function Field({label, children}:{label:string; children:any}) { return <label className="block"><span className="label">{label}</span>{children}</label>; }
function Num({label, value, onChange, step}:{label:string; value:number; onChange:(v:any)=>void; step?:string}) {
  return <Field label={label}><input className="input" type="number" step={step||'1'} value={value} onChange={e=>onChange(e.target.value)} /></Field>;
}
