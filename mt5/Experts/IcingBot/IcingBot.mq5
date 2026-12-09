//+------------------------------------------------------------------+
//|                                                     IcingBot.mq5 |
//|                        IcingBot automated trading system (DEMO)   |
//+------------------------------------------------------------------+
#property copyright "IcingBot"
#property version   "1.00"
#property strict

#include <Trade/Trade.mqh>
#include <Trade/PositionInfo.mqh>
#include <Trade/SymbolInfo.mqh>

input string InpBackendUrl            = "http://127.0.0.1:8000"; // Backend base URL
input string InpEaToken               = "ea-local-token-change-me"; // EA auth token (must match backend)
input int    InpHeartbeatSeconds      = 5;      // Heartbeat/poll interval seconds
input int    InpMagicNumber           = 20261208; // Magic number (can be overridden by backend config)
input bool   InpAllowTrading          = false;  // Local safety switch (must also be armed by backend)
input double InpFallbackRiskPct       = 0.25;   // Fallback risk % if backend config unavailable
input double InpFallbackMaxDailyLossPct = 2.0;  // Fallback max daily loss %
input int    InpFallbackMaxConsecLosses = 3;    // Fallback max consecutive losses
input int    InpFallbackMaxPositions  = 1;      // Fallback max open positions
input double InpFallbackSpreadMaxPoints = 20.0; // Fallback max spread points
input int    InpFallbackCooldownSeconds = 60;   // Fallback cooldown seconds
input double InpTargetNetProfitUsd    = 0.70;   // Target net profit objective (configurable)
input bool   InpVerboseLogs           = true;   // Verbose logging

CTrade      trade;
CSymbolInfo sym;
CPositionInfo posInfo;

int hEmaFast = INVALID_HANDLE;
int hEmaSlow = INVALID_HANDLE;
int hRsi     = INVALID_HANDLE;
int hAtr     = INVALID_HANDLE;
int hEmaFastHTF = INVALID_HANDLE;
int hEmaSlowHTF = INVALID_HANDLE;

struct StrategyCfg {
   string name; string symbol; string timeframe; bool enabled;
   int ema_fast; int ema_slow; int rsi_period; double rsi_buy_min; double rsi_sell_max;
   int atr_period; double atr_min_points; double atr_max_points; double spread_max_points;
   double stop_atr_mult; double tp_atr_mult; double min_stop_points;
   long magic_number; int deviation_points; double max_slippage_points;
   bool use_htf_confirmation; string htf_timeframe; bool allow_buy; bool allow_sell; int cooldown_seconds;
};
struct RiskCfg {
   double risk_per_trade_pct; double max_daily_loss_pct; int max_consecutive_losses;
   int max_open_positions; int max_positions_per_symbol; double max_spread_points; double max_slippage_points;
   int cooldown_seconds; double target_net_profit_usd; double estimated_commission_per_lot_usd;
   double min_free_margin_usd; bool use_equity_for_risk; bool close_on_opposite_signal;
};

StrategyCfg g_strat;
RiskCfg g_risk;

bool g_backendOk=false, g_armed=false, g_emergencyStop=false;
string g_tradingState="DISCONNECTED";
datetime g_lastHeartbeat=0, g_lastTradeCloseTime=0, g_lastSignalBarTime=0;
string g_lastSignalDirection="";
int g_consecLosses=0;
double g_dayStartEquity=0; int g_dayStartYmd=0;
string g_lastError="";

struct KnownPos { ulong ticket; string symbol; string side; double volume; double entry_price; double sl; double tp; datetime opened_at; };
KnownPos g_known[]; int g_knownCount=0;

void ApplyDefaults(); void EnsureIndicators(); void ReleaseIndicators(); bool RefreshSymbol();
void OnHeartbeatTimer(); bool SendHeartbeatAndGetCommands(); bool PostJson(const string path,const string json,string &response);
string BuildHeartbeatJson(); void ProcessCommands(const string response); bool AckCommand(long cmdId,const string status,const string message);
void ParseConfigFromResponse(const string response); void EvaluateAndTrade(); bool CanTradeNow(string &reason);
bool GetSignal(string &direction,string &reason,double &emaFast,double &emaSlow,double &rsi,double &atr);
bool GetIndicatorValues(double &emaFast,double &emaSlow,double &rsi,double &atr);
double CalcLotSize(const string direction,double slDistancePrice,string &reason);
bool ExecuteTrade(const string direction,double emaFast,double emaSlow,double rsi,double atr,string &reason);
void ManageOpenPositions(); void SyncPositionsToBackend();
void SendEvent(const string eventType,const string severity,const string message,const string payloadJson="{}");
void SendSignal(const string direction,const string status,const string reason,double emaFast,double emaSlow,double rsi,double atr);
void SendOrderEvent(const string clientOrderId,ulong ticket,ulong positionTicket,const string symbol,const string side,double volume,double reqPrice,double fillPrice,double sl,double tp,const string status,long retcode,const string retcodeName,const string comment,const string rejectionReason);
string JsonEscape(const string s); string DoubleToJson(double v); string IntToJson(long v); string BoolToJson(bool v); string NowIso();
double SpreadPoints(); bool IsNewBar(); double NormalizeVolume(double vol); int StopsLevelPoints();
void ResetDailyStatsIfNeeded(); double CurrentDailyLossPct(); int CountOurPositions(); bool HasPositionOnSymbol(const string symbol);
string TradeRetcodeName(uint retcode);
bool JsonGetString(const string json,const string key,string &value); bool JsonGetDouble(const string json,const string key,double &value);
bool JsonGetBool(const string json,const string key,bool &value); bool JsonGetLong(const string json,const string key,long &value);
string ExtractObject(const string json,const string key); string ExtractArray(const string json,const string key);
int KnownFind(ulong ticket); void KnownAdd(const KnownPos &p); void KnownRemoveAt(int idx);
void ReportClosedPosition(const KnownPos &p); string DealReasonToString(long reason);
ENUM_TIMEFRAMES StringToTimeframe(const string tf);

int OnInit()
{
   ApplyDefaults();
   if(!RefreshSymbol()) return INIT_FAILED;
   trade.SetExpertMagicNumber((ulong)g_strat.magic_number);
   trade.SetDeviationInPoints(g_strat.deviation_points);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetAsyncMode(false);
   EnsureIndicators();
   ResetDailyStatsIfNeeded();
   EventSetTimer(MathMax(2, InpHeartbeatSeconds));
   Print("IcingBot EA initialized. DEMO-first. LocalAllowTrading=", InpAllowTrading, " Backend=", InpBackendUrl);
   SendEvent("EA_INIT","INFO","EA initialized", StringFormat("{\"symbol\":\"%s\",\"tf\":\"%s\"}", JsonEscape(_Symbol), JsonEscape(EnumToString((ENUM_TIMEFRAMES)_Period))));
   OnHeartbeatTimer();
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason)
{
   EventKillTimer();
   ReleaseIndicators();
   SendEvent("EA_DEINIT","INFO","EA deinitialized", StringFormat("{\"reason\":%d}", reason));
}
void OnTick()
{
   if(!RefreshSymbol()) return;
   ResetDailyStatsIfNeeded();
   ManageOpenPositions();
   static datetime lastEval=0;
   datetime now=TimeCurrent();
   if(now==lastEval) return;
   lastEval=now;
   EvaluateAndTrade();
}
void OnTimer() { OnHeartbeatTimer(); }

void ApplyDefaults()
{
   g_strat.name="Default Momentum Scalper"; g_strat.symbol=_Symbol; g_strat.timeframe=EnumToString((ENUM_TIMEFRAMES)_Period);
   g_strat.enabled=true; g_strat.ema_fast=9; g_strat.ema_slow=21; g_strat.rsi_period=14; g_strat.rsi_buy_min=52.0; g_strat.rsi_sell_max=48.0;
   g_strat.atr_period=14; g_strat.atr_min_points=0.0; g_strat.atr_max_points=999999; g_strat.spread_max_points=InpFallbackSpreadMaxPoints;
   g_strat.stop_atr_mult=1.5; g_strat.tp_atr_mult=1.0; g_strat.min_stop_points=50; g_strat.magic_number=InpMagicNumber;
   g_strat.deviation_points=20; g_strat.max_slippage_points=30; g_strat.use_htf_confirmation=false; g_strat.htf_timeframe="M5";
   g_strat.allow_buy=true; g_strat.allow_sell=true; g_strat.cooldown_seconds=InpFallbackCooldownSeconds;

   g_risk.risk_per_trade_pct=InpFallbackRiskPct; g_risk.max_daily_loss_pct=InpFallbackMaxDailyLossPct; g_risk.max_consecutive_losses=InpFallbackMaxConsecLosses;
   g_risk.max_open_positions=InpFallbackMaxPositions; g_risk.max_positions_per_symbol=1; g_risk.max_spread_points=InpFallbackSpreadMaxPoints;
   g_risk.max_slippage_points=30; g_risk.cooldown_seconds=InpFallbackCooldownSeconds; g_risk.target_net_profit_usd=InpTargetNetProfitUsd;
   g_risk.estimated_commission_per_lot_usd=0.0; g_risk.min_free_margin_usd=10.0; g_risk.use_equity_for_risk=true; g_risk.close_on_opposite_signal=false;
}
bool RefreshSymbol(){ if(!sym.Name(_Symbol)) return false; return sym.RefreshRates(); }

void EnsureIndicators()
{
   if(hEmaFast!=INVALID_HANDLE) IndicatorRelease(hEmaFast);
   if(hEmaSlow!=INVALID_HANDLE) IndicatorRelease(hEmaSlow);
   if(hRsi!=INVALID_HANDLE) IndicatorRelease(hRsi);
   if(hAtr!=INVALID_HANDLE) IndicatorRelease(hAtr);
   hEmaFast=iMA(_Symbol,_Period,MathMax(2,g_strat.ema_fast),0,MODE_EMA,PRICE_CLOSE);
   hEmaSlow=iMA(_Symbol,_Period,MathMax(3,g_strat.ema_slow),0,MODE_EMA,PRICE_CLOSE);
   hRsi=iRSI(_Symbol,_Period,MathMax(2,g_strat.rsi_period),PRICE_CLOSE);
   hAtr=iATR(_Symbol,_Period,MathMax(2,g_strat.atr_period));
   if(g_strat.use_htf_confirmation)
   {
      ENUM_TIMEFRAMES htf=StringToTimeframe(g_strat.htf_timeframe);
      if(hEmaFastHTF!=INVALID_HANDLE) IndicatorRelease(hEmaFastHTF);
      if(hEmaSlowHTF!=INVALID_HANDLE) IndicatorRelease(hEmaSlowHTF);
      hEmaFastHTF=iMA(_Symbol,htf,MathMax(2,g_strat.ema_fast),0,MODE_EMA,PRICE_CLOSE);
      hEmaSlowHTF=iMA(_Symbol,htf,MathMax(3,g_strat.ema_slow),0,MODE_EMA,PRICE_CLOSE);
   }
}
void ReleaseIndicators()
{
   if(hEmaFast!=INVALID_HANDLE) IndicatorRelease(hEmaFast);
   if(hEmaSlow!=INVALID_HANDLE) IndicatorRelease(hEmaSlow);
   if(hRsi!=INVALID_HANDLE) IndicatorRelease(hRsi);
   if(hAtr!=INVALID_HANDLE) IndicatorRelease(hAtr);
   if(hEmaFastHTF!=INVALID_HANDLE) IndicatorRelease(hEmaFastHTF);
   if(hEmaSlowHTF!=INVALID_HANDLE) IndicatorRelease(hEmaSlowHTF);
   hEmaFast=hEmaSlow=hRsi=hAtr=hEmaFastHTF=hEmaSlowHTF=INVALID_HANDLE;
}
ENUM_TIMEFRAMES StringToTimeframe(const string tf)
{
   if(tf=="M1") return PERIOD_M1; if(tf=="M5") return PERIOD_M5; if(tf=="M15") return PERIOD_M15;
   if(tf=="M30") return PERIOD_M30; if(tf=="H1") return PERIOD_H1; if(tf=="H4") return PERIOD_H4; return PERIOD_M5;
}

// ---------------- JSON/HTTP helpers ----------------
string Url(const string path)
{
   string base = InpBackendUrl;
   while(StringLen(base)>0 && StringSubstr(base, StringLen(base)-1, 1)=="/") base = StringSubstr(base, 0, StringLen(base)-1);
   if(StringLen(path)>0 && StringSubstr(path,0,1)!="/") return base + "/" + path;
   return base + path;
}
bool PostJson(const string path, const string json, string &response)
{
   response="";
   char post[]; char result[]; string resultHeaders;
   int len = StringToCharArray(json, post, 0, WHOLE_ARRAY, CP_UTF8);
   if(len>0 && post[len-1]==0) ArrayResize(post, len-1);
   string headers = "Content-Type: application/json\r\nX-EA-Token: " + InpEaToken + "\r\n";
   ResetLastError();
   int status = WebRequest("POST", Url(path), headers, 5000, post, result, resultHeaders);
   if(status == -1)
   {
      int err = GetLastError();
      g_lastError = "WebRequest failed: " + IntegerToString(err) + " url=" + Url(path);
      if(InpVerboseLogs) Print(g_lastError, " (add URL to MT5 Options > Expert Advisors > Allow WebRequest)");
      return false;
   }
   response = CharArrayToString(result, 0, WHOLE_ARRAY, CP_UTF8);
   if(status < 200 || status >= 300)
   {
      g_lastError = "HTTP " + IntegerToString(status) + ": " + response;
      if(InpVerboseLogs) Print(g_lastError);
      return false;
   }
   return true;
}
string JsonEscape(const string s)
{
   string r=s;
   StringReplace(r,"\\","\\\\");
   StringReplace(r,"\"","\\\"");
   StringReplace(r,"\n","\\n");
   StringReplace(r,"\r","\\r");
   StringReplace(r,"\t","\\t");
   return r;
}
string DoubleToJson(double v)
{
   if(!MathIsValidNumber(v)) return "null";
   string s = DoubleToString(v, 8);
   int dot = StringFind(s, ".");
   if(dot >= 0)
   {
      int end = StringLen(s)-1;
      while(end>dot && StringSubstr(s,end,1)=="0") end--;
      if(end==dot) end--;
      s = StringSubstr(s,0,end+1);
   }
   if(s=="-0") s="0";
   return s;
}
string IntToJson(long v){ return IntegerToString(v); }
string BoolToJson(bool v){ return v ? "true":"false"; }
string NowIso()
{
   datetime t = TimeGMT();
   MqlDateTime dt; TimeToStruct(t, dt);
   return StringFormat("%04d-%02d-%02dT%02d:%02d:%02dZ", dt.year,dt.mon,dt.day,dt.hour,dt.min,dt.sec);
}
int JsonFindKey(const string json,const string key){ return StringFind(json, "\""+key+"\""); }
bool JsonGetString(const string json,const string key,string &value)
{
   int p=JsonFindKey(json,key); if(p<0) return false;
   int colon=StringFind(json,":",p); if(colon<0) return false;
   int i=colon+1; while(i<StringLen(json)){ ushort c=StringGetCharacter(json,i); if(c==' '||c=='\n'||c=='\r'||c=='\t'){i++; continue;} break; }
   if(i>=StringLen(json)) return false;
   if(StringGetCharacter(json,i)!='"'){ if(StringSubstr(json,i,4)=="null"){ value=""; return true;} return false; }
   i++; string out=""; bool esc=false;
   for(; i<StringLen(json); i++)
   {
      ushort c=StringGetCharacter(json,i);
      if(esc){ if(c=='n') out+="\n"; else if(c=='r') out+="\r"; else if(c=='t') out+="\t"; else out+=CharToString((uchar)c); esc=false; }
      else { if(c=='\\') esc=true; else if(c=='"'){ value=out; return true; } else out+=CharToString((uchar)c); }
   }
   return false;
}
bool JsonGetDouble(const string json,const string key,double &value)
{
   int p=JsonFindKey(json,key); if(p<0) return false;
   int colon=StringFind(json,":",p); if(colon<0) return false;
   int i=colon+1; while(i<StringLen(json)){ ushort c=StringGetCharacter(json,i); if(c==' '||c=='\n'||c=='\r'||c=='\t'){i++; continue;} break; }
   if(StringSubstr(json,i,4)=="null") return false;
   int start=i; while(i<StringLen(json)){ ushort c=StringGetCharacter(json,i); if((c>='0'&&c<='9')||c=='-'||c=='+'||c=='.'||c=='e'||c=='E') i++; else break; }
   if(i<=start) return false; value=StringToDouble(StringSubstr(json,start,i-start)); return true;
}
bool JsonGetLong(const string json,const string key,long &value){ double d=0; if(!JsonGetDouble(json,key,d)) return false; value=(long)MathRound(d); return true; }
bool JsonGetBool(const string json,const string key,bool &value)
{
   int p=JsonFindKey(json,key); if(p<0) return false;
   int colon=StringFind(json,":",p); if(colon<0) return false;
   int i=colon+1; while(i<StringLen(json)){ ushort c=StringGetCharacter(json,i); if(c==' '||c=='\n'||c=='\r'||c=='\t'){i++; continue;} break; }
   if(StringSubstr(json,i,4)=="true"){ value=true; return true; }
   if(StringSubstr(json,i,5)=="false"){ value=false; return true; }
   return false;
}
string ExtractObject(const string json,const string key)
{
   int p=JsonFindKey(json,key); if(p<0) return "";
   int colon=StringFind(json,":",p); if(colon<0) return "";
   int i=colon+1; while(i<StringLen(json) && StringGetCharacter(json,i)!='{') i++;
   if(i>=StringLen(json)) return "";
   int depth=0,start=i; bool inStr=false,esc=false;
   for(; i<StringLen(json); i++){ ushort c=StringGetCharacter(json,i);
      if(inStr){ if(esc) esc=false; else if(c=='\\') esc=true; else if(c=='"') inStr=false; continue; }
      if(c=='"'){ inStr=true; continue; }
      if(c=='{') depth++; else if(c=='}'){ depth--; if(depth==0) return StringSubstr(json,start,i-start+1); }
   }
   return "";
}
string ExtractArray(const string json,const string key)
{
   int p=JsonFindKey(json,key); if(p<0) return "";
   int colon=StringFind(json,":",p); if(colon<0) return "";
   int i=colon+1; while(i<StringLen(json) && StringGetCharacter(json,i)!='[') i++;
   if(i>=StringLen(json)) return "";
   int depth=0,start=i; bool inStr=false,esc=false;
   for(; i<StringLen(json); i++){ ushort c=StringGetCharacter(json,i);
      if(inStr){ if(esc) esc=false; else if(c=='\\') esc=true; else if(c=='"') inStr=false; continue; }
      if(c=='"'){ inStr=true; continue; }
      if(c=='[') depth++; else if(c==']'){ depth--; if(depth==0) return StringSubstr(json,start,i-start+1); }
   }
   return "";
}

// ---------------- Backend comms ----------------
string BuildHeartbeatJson()
{
   long tm = AccountInfoInteger(ACCOUNT_TRADE_MODE);
   string tradeMode = "UNKNOWN";
   if(tm==ACCOUNT_TRADE_MODE_DEMO) tradeMode="DEMO"; else if(tm==ACCOUNT_TRADE_MODE_REAL) tradeMode="REAL"; else if(tm==ACCOUNT_TRADE_MODE_CONTEST) tradeMode="CONTEST";
   double bal=AccountInfoDouble(ACCOUNT_BALANCE), eq=AccountInfoDouble(ACCOUNT_EQUITY), margin=AccountInfoDouble(ACCOUNT_MARGIN);
   double freeMargin=AccountInfoDouble(ACCOUNT_MARGIN_FREE), marginLevel=AccountInfoDouble(ACCOUNT_MARGIN_LEVEL), floating=eq-bal;
   string json="{";
   json += "\"broker\":\""+JsonEscape(AccountInfoString(ACCOUNT_COMPANY))+"\",";
   json += "\"account_login\":\""+JsonEscape((string)AccountInfoInteger(ACCOUNT_LOGIN))+"\",";
   json += "\"account_name\":\""+JsonEscape(AccountInfoString(ACCOUNT_NAME))+"\",";
   json += "\"account_server\":\""+JsonEscape(AccountInfoString(ACCOUNT_SERVER))+"\",";
   json += "\"currency\":\""+JsonEscape(AccountInfoString(ACCOUNT_CURRENCY))+"\",";
   json += "\"leverage\":"+IntToJson(AccountInfoInteger(ACCOUNT_LEVERAGE))+",";
   json += "\"trade_mode\":\""+tradeMode+"\",";
   json += "\"balance\":"+DoubleToJson(bal)+",";
   json += "\"equity\":"+DoubleToJson(eq)+",";
   json += "\"margin\":"+DoubleToJson(margin)+",";
   json += "\"free_margin\":"+DoubleToJson(freeMargin)+",";
   json += "\"margin_level\":"+DoubleToJson(marginLevel)+",";
   json += "\"floating_pl\":"+DoubleToJson(floating)+",";
   json += "\"terminal_connected\":"+BoolToJson((bool)TerminalInfoInteger(TERMINAL_CONNECTED))+",";
   json += "\"ea_connected\":true,";
   json += "\"trading_permitted\":"+BoolToJson((bool)AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) && (bool)TerminalInfoInteger(TERMINAL_TRADE_ALLOWED))+",";
   json += "\"symbol\":\""+JsonEscape(_Symbol)+"\",";
   json += "\"timeframe\":\""+JsonEscape(EnumToString((ENUM_TIMEFRAMES)_Period))+"\",";
   json += "\"bid\":"+DoubleToJson(SymbolInfoDouble(_Symbol,SYMBOL_BID))+",";
   json += "\"ask\":"+DoubleToJson(SymbolInfoDouble(_Symbol,SYMBOL_ASK))+",";
   json += "\"spread_points\":"+DoubleToJson(SpreadPoints())+"}";
   return json;
}

bool SendHeartbeatAndGetCommands()
{
   string response;
   if(!PostJson("/api/ea/heartbeat", BuildHeartbeatJson(), response)) { g_backendOk=false; return false; }
   g_backendOk=true;
   bool armed=false, estop=false; string ts="";
   if(JsonGetBool(response,"armed",armed)) g_armed=armed;
   if(JsonGetBool(response,"emergency_stop",estop)) g_emergencyStop=estop;
   if(JsonGetString(response,"trading_state",ts) && ts!="") g_tradingState=ts;
   ParseConfigFromResponse(response);
   ProcessCommands(response);
   return true;
}

void ParseConfigFromResponse(const string response)
{
   string strat=ExtractObject(response,"strategy");
   string risk=ExtractObject(response,"risk");
   if(strat!="")
   {
      string s; double d=0; long l=0; bool b=false;
      if(JsonGetString(strat,"name",s)) g_strat.name=s;
      if(JsonGetBool(strat,"enabled",b)) g_strat.enabled=b;
      if(JsonGetLong(strat,"ema_fast",l)) g_strat.ema_fast=(int)l;
      if(JsonGetLong(strat,"ema_slow",l)) g_strat.ema_slow=(int)l;
      if(JsonGetLong(strat,"rsi_period",l)) g_strat.rsi_period=(int)l;
      if(JsonGetDouble(strat,"rsi_buy_min",d)) g_strat.rsi_buy_min=d;
      if(JsonGetDouble(strat,"rsi_sell_max",d)) g_strat.rsi_sell_max=d;
      if(JsonGetLong(strat,"atr_period",l)) g_strat.atr_period=(int)l;
      if(JsonGetDouble(strat,"atr_min_points",d)) g_strat.atr_min_points=d;
      if(JsonGetDouble(strat,"atr_max_points",d)) g_strat.atr_max_points=d;
      if(JsonGetDouble(strat,"spread_max_points",d)) g_strat.spread_max_points=d;
      if(JsonGetDouble(strat,"stop_atr_mult",d)) g_strat.stop_atr_mult=d;
      if(JsonGetDouble(strat,"tp_atr_mult",d)) g_strat.tp_atr_mult=d;
      if(JsonGetDouble(strat,"min_stop_points",d)) g_strat.min_stop_points=d;
      if(JsonGetLong(strat,"magic_number",l)) g_strat.magic_number=l;
      if(JsonGetLong(strat,"deviation_points",l)) g_strat.deviation_points=(int)l;
      if(JsonGetDouble(strat,"max_slippage_points",d)) g_strat.max_slippage_points=d;
      if(JsonGetBool(strat,"use_htf_confirmation",b)) g_strat.use_htf_confirmation=b;
      if(JsonGetString(strat,"htf_timeframe",s) && s!="") g_strat.htf_timeframe=s;
      if(JsonGetBool(strat,"allow_buy",b)) g_strat.allow_buy=b;
      if(JsonGetBool(strat,"allow_sell",b)) g_strat.allow_sell=b;
      if(JsonGetLong(strat,"cooldown_seconds",l)) g_strat.cooldown_seconds=(int)l;
   }
   if(risk!="")
   {
      double d=0; long l=0; bool b=false;
      if(JsonGetDouble(risk,"risk_per_trade_pct",d)) g_risk.risk_per_trade_pct=d;
      if(JsonGetDouble(risk,"max_daily_loss_pct",d)) g_risk.max_daily_loss_pct=d;
      if(JsonGetLong(risk,"max_consecutive_losses",l)) g_risk.max_consecutive_losses=(int)l;
      if(JsonGetLong(risk,"max_open_positions",l)) g_risk.max_open_positions=(int)l;
      if(JsonGetLong(risk,"max_positions_per_symbol",l)) g_risk.max_positions_per_symbol=(int)l;
      if(JsonGetDouble(risk,"max_spread_points",d)) g_risk.max_spread_points=d;
      if(JsonGetDouble(risk,"max_slippage_points",d)) g_risk.max_slippage_points=d;
      if(JsonGetLong(risk,"cooldown_seconds",l)) g_risk.cooldown_seconds=(int)l;
      if(JsonGetDouble(risk,"target_net_profit_usd",d)) g_risk.target_net_profit_usd=d;
      if(JsonGetDouble(risk,"estimated_commission_per_lot_usd",d)) g_risk.estimated_commission_per_lot_usd=d;
      if(JsonGetDouble(risk,"min_free_margin_usd",d)) g_risk.min_free_margin_usd=d;
      if(JsonGetBool(risk,"use_equity_for_risk",b)) g_risk.use_equity_for_risk=b;
      if(JsonGetBool(risk,"close_on_opposite_signal",b)) g_risk.close_on_opposite_signal=b;
   }
   trade.SetExpertMagicNumber((ulong)g_strat.magic_number);
   trade.SetDeviationInPoints(g_strat.deviation_points);
}

void ProcessCommands(const string response)
{
   string cmds=ExtractArray(response,"commands");
   if(cmds=="" || cmds=="[]") return;
   int i=0;
   while(i<StringLen(cmds))
   {
      int start=StringFind(cmds,"{",i); if(start<0) break;
      int depth=0; bool inStr=false,esc=false; int end=start;
      for(int j=start;j<StringLen(cmds);j++){ ushort c=StringGetCharacter(cmds,j);
         if(inStr){ if(esc) esc=false; else if(c=='\\') esc=true; else if(c=='"') inStr=false; continue; }
         if(c=='"'){inStr=true; continue;} if(c=='{') depth++; else if(c=='}'){ depth--; if(depth==0){ end=j; break; } }
      }
      string obj=StringSubstr(cmds,start,end-start+1);
      long cmdId=0; string cmd=""; JsonGetLong(obj,"id",cmdId); JsonGetString(obj,"command",cmd);
      string msg="ok"; bool ok=true;
      if(cmd=="ARM"){ g_armed=true; g_emergencyStop=false; g_tradingState="ARMED"; msg="EA armed"; SendEvent("COMMAND_ARM","INFO","EA armed by backend command"); }
      else if(cmd=="DISARM"){ g_armed=false; msg="EA disarmed"; SendEvent("COMMAND_DISARM","INFO","EA disarmed by backend command"); }
      else if(cmd=="EMERGENCY_STOP"){ g_emergencyStop=true; g_armed=false; g_tradingState="EMERGENCY_STOP"; msg="EA emergency stop activated"; SendEvent("COMMAND_EMERGENCY_STOP","WARN","Emergency stop activated by backend command"); }
      else if(cmd=="UPDATE_CONFIG"){ msg="Config refreshed from heartbeat"; SendEvent("COMMAND_UPDATE_CONFIG","INFO","Config refresh requested"); }
      else if(cmd=="CLOSE_ALL"){ msg="Close-all received (manual/confirmed action not auto-executed)"; SendEvent("COMMAND_CLOSE_ALL","WARN","Close-all command received; not auto-executed for safety"); }
      else { ok=false; msg="Unknown command"; }
      if(cmdId>0) AckCommand(cmdId, ok?"ACKED":"FAILED", msg);
      i=end+1;
   }
}

bool AckCommand(long cmdId,const string status,const string message)
{
   string payload = StringFormat("{\"command_id\":%I64d,\"status\":\"%s\",\"message\":\"%s\"}", cmdId, JsonEscape(status), JsonEscape(message));
   string resp; return PostJson("/api/ea/commands/ack", payload, resp);
}

void SendEvent(const string eventType,const string severity,const string message,const string payloadJson="{}")
{
   string json="{";
   json += "\"event_key\":\"ea-"+JsonEscape(eventType)+"-"+IntegerToString((long)TimeCurrent())+"-"+IntegerToString(MathRand())+"\",";
   json += "\"event_type\":\""+JsonEscape(eventType)+"\",";
   json += "\"severity\":\""+JsonEscape(severity)+"\",";
   json += "\"source\":\"EA\",";
   json += "\"symbol\":\""+JsonEscape(_Symbol)+"\",";
   json += "\"message\":\""+JsonEscape(message)+"\",";
   json += "\"payload\":"+payloadJson+"}";
   string resp; PostJson("/api/ea/events", json, resp);
}

void SendSignal(const string direction,const string status,const string reason,double emaFast,double emaSlow,double rsi,double atr)
{
   string json="{";
   json += "\"symbol\":\""+JsonEscape(_Symbol)+"\",";
   json += "\"timeframe\":\""+JsonEscape(EnumToString((ENUM_TIMEFRAMES)_Period))+"\",";
   json += "\"direction\":\""+JsonEscape(direction)+"\",";
   json += "\"status\":\""+JsonEscape(status)+"\",";
   json += "\"reason\":\""+JsonEscape(reason)+"\",";
   json += "\"ema_fast\":"+DoubleToJson(emaFast)+",";
   json += "\"ema_slow\":"+DoubleToJson(emaSlow)+",";
   json += "\"rsi\":"+DoubleToJson(rsi)+",";
   json += "\"atr\":"+DoubleToJson(atr)+",";
   json += "\"spread_points\":"+DoubleToJson(SpreadPoints())+",";
   json += "\"bid\":"+DoubleToJson(SymbolInfoDouble(_Symbol,SYMBOL_BID))+",";
   json += "\"ask\":"+DoubleToJson(SymbolInfoDouble(_Symbol,SYMBOL_ASK))+"}";
   string resp; PostJson("/api/ea/signals", json, resp);
}

void SendOrderEvent(const string clientOrderId,ulong ticket,ulong positionTicket,const string symbol,const string side,double volume,double reqPrice,double fillPrice,double sl,double tp,const string status,long retcode,const string retcodeName,const string comment,const string rejectionReason)
{
   string json="{";
   json += "\"client_order_id\":\""+JsonEscape(clientOrderId)+"\",";
   if(ticket>0) json += "\"ticket\":"+IntToJson((long)ticket)+","; else json += "\"ticket\":null,";
   if(positionTicket>0) json += "\"position_ticket\":"+IntToJson((long)positionTicket)+","; else json += "\"position_ticket\":null,";
   json += "\"symbol\":\""+JsonEscape(symbol)+"\",";
   json += "\"side\":\""+JsonEscape(side)+"\",";
   json += "\"volume\":"+DoubleToJson(volume)+",";
   json += "\"requested_price\":"+DoubleToJson(reqPrice)+",";
   json += "\"filled_price\":"+DoubleToJson(fillPrice)+",";
   json += "\"sl\":"+DoubleToJson(sl)+",";
   json += "\"tp\":"+DoubleToJson(tp)+",";
   json += "\"status\":\""+JsonEscape(status)+"\",";
   json += "\"retcode\":"+IntToJson(retcode)+",";
   json += "\"retcode_name\":\""+JsonEscape(retcodeName)+"\",";
   json += "\"broker_comment\":\""+JsonEscape(comment)+"\",";
   json += "\"rejection_reason\":\""+JsonEscape(rejectionReason)+"\",";
   json += "\"magic_number\":"+IntToJson(g_strat.magic_number)+"}";
   string resp; PostJson("/api/ea/orders", json, resp);
}

// ---------------- Trading helpers ----------------
double SpreadPoints()
{
   double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK);
   double bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
   double point=SymbolInfoDouble(_Symbol,SYMBOL_POINT);
   if(point<=0) return 999999;
   return (ask-bid)/point;
}
int StopsLevelPoints()
{
   long stops=(long)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL);
   long freeze=(long)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_FREEZE_LEVEL);
   long v=stops; if(freeze>v) v=freeze; return (int)v;
}
void ResetDailyStatsIfNeeded()
{
   MqlDateTime now; TimeToStruct(TimeCurrent(), now);
   int ymd = now.year*10000 + now.mon*100 + now.day;
   if(ymd != g_dayStartYmd)
   {
      g_dayStartYmd = ymd;
      g_dayStartEquity = AccountInfoDouble(ACCOUNT_EQUITY);
      g_consecLosses = 0;
      SendEvent("DAILY_RESET","INFO","Daily EA stats reset", StringFormat("{\"day_start_equity\":%s}", DoubleToJson(g_dayStartEquity)));
   }
   if(g_dayStartEquity <= 0) g_dayStartEquity = AccountInfoDouble(ACCOUNT_EQUITY);
}
double CurrentDailyLossPct()
{
   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   if(g_dayStartEquity <= 0) return 0.0;
   double loss = g_dayStartEquity - eq;
   if(loss <= 0) return 0.0;
   return (loss / g_dayStartEquity) * 100.0;
}
int CountOurPositions()
{
   int count=0;
   for(int i=PositionsTotal()-1;i>=0;i--)
   {
      if(!posInfo.SelectByIndex(i)) continue;
      if(posInfo.Magic() != g_strat.magic_number) continue;
      count++;
   }
   return count;
}
bool HasPositionOnSymbol(const string symbol)
{
   for(int i=PositionsTotal()-1;i>=0;i--)
   {
      if(!posInfo.SelectByIndex(i)) continue;
      if(posInfo.Magic() != g_strat.magic_number) continue;
      if(posInfo.Symbol() == symbol) return true;
   }
   return false;
}
bool IsNewBar()
{
   static datetime lastBar=0;
   datetime cur=iTime(_Symbol,_Period,0);
   if(cur!=lastBar){ lastBar=cur; return true; }
   return false;
}
double NormalizeVolume(double vol)
{
   double minVol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
   double maxVol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX);
   double step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
   if(step<=0) step=0.01;
   double v=MathFloor(vol/step)*step;
   if(v<minVol) v=0.0; // caller will decide; don't force up
   if(v>maxVol) v=maxVol;
   int digits=(int)MathMax(0, MathRound(-MathLog10(step)));
   return NormalizeDouble(v, digits);
}
string TradeRetcodeName(uint retcode) { return IntegerToString((int)retcode); }

int KnownFind(ulong ticket){ for(int i=0;i<g_knownCount;i++) if(g_known[i].ticket==ticket) return i; return -1; }
void KnownAdd(const KnownPos &p){ if(KnownFind(p.ticket)>=0) return; ArrayResize(g_known,g_knownCount+1); g_known[g_knownCount]=p; g_knownCount++; }
void KnownRemoveAt(int idx){ if(idx<0||idx>=g_knownCount) return; for(int i=idx;i<g_knownCount-1;i++) g_known[i]=g_known[i+1]; g_knownCount--; ArrayResize(g_known,g_knownCount); }

void OnHeartbeatTimer()
{
   ResetDailyStatsIfNeeded();
   RefreshSymbol();
   bool ok = SendHeartbeatAndGetCommands();
   g_backendOk = ok;
   if(ok) g_lastHeartbeat = TimeCurrent();
   SyncPositionsToBackend();
}

bool CanTradeNow(string &reason)
{
   if(!InpAllowTrading){ reason="Local EA input InpAllowTrading is false"; return false; }
   if(!g_backendOk){ reason="Backend not connected (heartbeat failed)"; return false; }
   if(g_emergencyStop){ reason="Emergency stop active"; return false; }
   if(!g_armed){ reason="Trading not armed by backend"; return false; }
   if(g_tradingState=="EMERGENCY_STOP"){ reason="Trading state is EMERGENCY_STOP"; return false; }
   if(!g_strat.enabled){ reason="Strategy disabled"; return false; }
   if(!TerminalInfoInteger(TERMINAL_CONNECTED)){ reason="Terminal not connected"; return false; }
   if(!AccountInfoInteger(ACCOUNT_TRADE_ALLOWED)){ reason="Account trading not allowed"; return false; }
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED)){ reason="Terminal AutoTrading not allowed"; return false; }
   if(AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO){ reason="Safety block: account is not DEMO"; return false; }

   double spread=SpreadPoints();
   double maxSpread=g_risk.max_spread_points;
   if(g_strat.spread_max_points>0 && g_strat.spread_max_points<maxSpread) maxSpread=g_strat.spread_max_points;
   if(maxSpread>0 && spread>maxSpread){ reason="Spread too high: "+DoubleToString(spread,1)+" > "+DoubleToString(maxSpread,1); return false; }

   double dailyLossPct=CurrentDailyLossPct();
   if(dailyLossPct >= g_risk.max_daily_loss_pct){ reason="Daily loss limit reached: "+DoubleToString(dailyLossPct,2)+"%"; return false; }
   if(g_consecLosses >= g_risk.max_consecutive_losses){ reason="Max consecutive losses reached: "+IntegerToString(g_consecLosses); return false; }
   if(CountOurPositions() >= g_risk.max_open_positions){ reason="Max open positions reached"; return false; }
   if(HasPositionOnSymbol(_Symbol) && g_risk.max_positions_per_symbol <= 1){ reason="Position already open for symbol"; return false; }

   int cooldown=g_risk.cooldown_seconds; if(g_strat.cooldown_seconds>cooldown) cooldown=g_strat.cooldown_seconds;
   if(g_lastTradeCloseTime>0 && (TimeCurrent()-g_lastTradeCloseTime) < cooldown){ reason="Cooldown active"; return false; }

   double freeMargin=AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   if(freeMargin < g_risk.min_free_margin_usd){ reason="Free margin too low"; return false; }
   reason="OK"; return true;
}

bool CopyBuffer1(int handle,int buffer,int index,double &value)
{
   double arr[]; ArraySetAsSeries(arr,true);
   if(CopyBuffer(handle,buffer,index,1,arr)!=1) return false;
   value=arr[0]; return true;
}
bool GetIndicatorValues(double &emaFast,double &emaSlow,double &rsi,double &atr)
{
   if(hEmaFast==INVALID_HANDLE || hEmaSlow==INVALID_HANDLE || hRsi==INVALID_HANDLE || hAtr==INVALID_HANDLE) EnsureIndicators();
   if(!CopyBuffer1(hEmaFast,0,1,emaFast)) return false;
   if(!CopyBuffer1(hEmaSlow,0,1,emaSlow)) return false;
   if(!CopyBuffer1(hRsi,0,1,rsi)) return false;
   if(!CopyBuffer1(hAtr,0,0,atr)) return false;
   return true;
}

bool GetSignal(string &direction,string &reason,double &emaFast,double &emaSlow,double &rsi,double &atr)
{
   direction="NONE"; reason="No signal";
   if(!GetIndicatorValues(emaFast,emaSlow,rsi,atr)){ reason="Indicator values unavailable"; return false; }
   if(g_strat.atr_min_points>0 && atr < g_strat.atr_min_points){ reason="ATR too low for strategy"; return false; }
   if(g_strat.atr_max_points>0 && atr > g_strat.atr_max_points){ reason="ATR too high (abnormal volatility)"; return false; }

   double close1=iClose(_Symbol,_Period,1);
   double open1=iOpen(_Symbol,_Period,1);
   double close2=iClose(_Symbol,_Period,2);
   bool bullBias = emaFast > emaSlow;
   bool bearBias = emaFast < emaSlow;
   bool bullCandle = close1 > open1;
   bool bearCandle = close1 < open1;

   bool htfBull=true, htfBear=true;
   if(g_strat.use_htf_confirmation && hEmaFastHTF!=INVALID_HANDLE && hEmaSlowHTF!=INVALID_HANDLE)
   {
      double hf=0, hs=0;
      if(CopyBuffer1(hEmaFastHTF,0,0,hf) && CopyBuffer1(hEmaSlowHTF,0,0,hs)) { htfBull = hf>hs; htfBear = hf<hs; }
   }

   bool buy = g_strat.allow_buy && bullBias && htfBull && rsi >= g_strat.rsi_buy_min && bullCandle && close1 >= close2;
   bool sell= g_strat.allow_sell && bearBias && htfBear && rsi <= g_strat.rsi_sell_max && bearCandle && close1 <= close2;
   if(buy && sell){ reason="Conflicting signals"; return false; }
   if(buy){ direction="BUY"; reason="Bullish EMA/RSI/candle confirmation"; return true; }
   if(sell){ direction="SELL"; reason="Bearish EMA/RSI/candle confirmation"; return true; }

   if(!bullBias && !bearBias) reason="EMA flat/no clear bias";
   else if(bullBias && !g_strat.allow_buy) reason="Bullish bias but BUY disabled";
   else if(bearBias && !g_strat.allow_sell) reason="Bearish bias but SELL disabled";
   else if(bullBias && rsi < g_strat.rsi_buy_min) reason="Bullish bias but RSI not confirmed";
   else if(bearBias && rsi > g_strat.rsi_sell_max) reason="Bearish bias but RSI not confirmed";
   else if(bullBias && !bullCandle) reason="Bullish bias but no bullish candle confirmation";
   else if(bearBias && !bearCandle) reason="Bearish bias but no bearish candle confirmation";
   else if(bullBias && !htfBull) reason="Bullish bias blocked by HTF filter";
   else if(bearBias && !htfBear) reason="Bearish bias blocked by HTF filter";
   else reason="No valid setup";
   return false;
}

// ---------------- Sizing / execution / management ----------------
double CalcLotSize(const string direction,double slDistancePrice,string &reason)
{
   reason="";
   if(slDistancePrice<=0){ reason="Invalid stop distance"; return 0.0; }
   double equity = g_risk.use_equity_for_risk ? AccountInfoDouble(ACCOUNT_EQUITY) : AccountInfoDouble(ACCOUNT_BALANCE);
   double riskPct = g_risk.risk_per_trade_pct;
   if(riskPct<=0){ reason="Risk percent invalid"; return 0.0; }
   double riskMoney = equity * (riskPct/100.0);
   if(riskMoney<=0){ reason="Risk money <= 0"; return 0.0; }

   double entry = (direction=="BUY") ? SymbolInfoDouble(_Symbol,SYMBOL_ASK) : SymbolInfoDouble(_Symbol,SYMBOL_BID);
   double sl = (direction=="BUY") ? (entry - slDistancePrice) : (entry + slDistancePrice);
   ENUM_ORDER_TYPE type = (direction=="BUY") ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double profitAtSl=0.0;
   if(!OrderCalcProfit(type,_Symbol,1.0,entry,sl,profitAtSl)) { reason="OrderCalcProfit failed: "+IntegerToString(GetLastError()); return 0.0; }
   double lossPerLot=MathAbs(profitAtSl);
   if(lossPerLot<=0){ reason="Could not compute loss per lot"; return 0.0; }

   double vol = riskMoney / lossPerLot;
   double normalized = NormalizeVolume(vol);

   double minVol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
   double maxVol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX);
   double step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP); if(step<=0) step=0.01;
   if(normalized < minVol)
   {
      // check if min lot exceeds risk budget - reject, never silently increase
      double minLoss=0.0;
      if(!OrderCalcProfit(type,_Symbol,minVol,entry,sl,minLoss)) { reason="OrderCalcProfit(min lot) failed"; return 0.0; }
      double minLossAbs=MathAbs(minLoss) + (g_risk.estimated_commission_per_lot_usd*minVol);
      reason="Calculated volume "+DoubleToString(vol,4)+" below broker min "+DoubleToString(minVol,2)+"; min-lot risk "+DoubleToString(minLossAbs,2)+" exceeds budget "+DoubleToString(riskMoney,2);
      return 0.0;
   }
   if(normalized > maxVol) normalized=maxVol;

   // margin check
   double marginNeeded=0.0;
   if(!OrderCalcMargin(type,_Symbol,normalized,entry,marginNeeded)) { reason="OrderCalcMargin failed"; return 0.0; }
   double freeMargin=AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   while(normalized>=minVol && marginNeeded > (freeMargin - g_risk.min_free_margin_usd))
   {
      normalized = NormalizeDouble(normalized-step, 2);
      if(normalized < minVol){ reason="Insufficient free margin for minimum volume"; return 0.0; }
      if(!OrderCalcMargin(type,_Symbol,normalized,entry,marginNeeded)) { reason="OrderCalcMargin failed"; return 0.0; }
   }

   // final risk sanity
   double finalLoss=0.0;
   if(!OrderCalcProfit(type,_Symbol,normalized,entry,sl,finalLoss)) { reason="OrderCalcProfit(final) failed"; return 0.0; }
   double finalLossAbs=MathAbs(finalLoss) + (g_risk.estimated_commission_per_lot_usd*normalized);
   if(finalLossAbs > riskMoney*1.25 && normalized > minVol)
   {
      // reduce one step
      normalized = NormalizeDouble(normalized-step,2);
   }
   if(normalized < minVol){ reason="Volume below min after risk adjustment"; return 0.0; }
   return normalized;
}

bool ExecuteTrade(const string direction,double emaFast,double emaSlow,double rsi,double atr,string &reason)
{
   reason="";
   if(!RefreshSymbol()){ reason="Symbol refresh failed"; return false; }
   double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK);
   double bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
   double point=SymbolInfoDouble(_Symbol,SYMBOL_POINT);
   int digits=(int)SymbolInfoInteger(_Symbol,SYMBOL_DIGITS);
   int stopsLevel=StopsLevelPoints();

   double slDist = atr * g_strat.stop_atr_mult;
   double minSlDist = g_strat.min_stop_points * point;
   if(slDist < minSlDist) slDist = minSlDist;
   double stopsDist = (stopsLevel + 5) * point;
   if(slDist < stopsDist) slDist = stopsDist;
   double tpDist = atr * g_strat.tp_atr_mult;
   if(tpDist < stopsDist) tpDist = stopsDist;

   string sizeReason="";
   double vol = CalcLotSize(direction, slDist, sizeReason);
   if(vol <= 0)
   {
      reason = "Position sizing rejected: " + sizeReason;
      SendSignal(direction,"REJECTED",reason,emaFast,emaSlow,rsi,atr);
      return false;
   }

   double entry = (direction=="BUY") ? ask : bid;
   double sl = (direction=="BUY") ? (entry - slDist) : (entry + slDist);
   double tp = (direction=="BUY") ? (entry + tpDist) : (entry - tpDist);
   sl = NormalizeDouble(sl,digits);
   tp = NormalizeDouble(tp,digits);

   // economic feasibility vs target net profit
   ENUM_ORDER_TYPE type = (direction=="BUY") ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double grossAtTp=0.0, spreadCost=0.0;
   double spreadPrice = MathAbs(ask-bid);
   bool okTp = OrderCalcProfit(type,_Symbol,vol,entry,tp,grossAtTp);
   bool okSp = OrderCalcProfit(type,_Symbol,vol,entry,(direction=="BUY"?entry-spreadPrice:entry+spreadPrice),spreadCost);
   if(okTp && okSp)
   {
      double estCommission = g_risk.estimated_commission_per_lot_usd * vol;
      double netEst = grossAtTp - MathAbs(spreadCost) - estCommission;
      if(g_risk.target_net_profit_usd > 0 && netEst < g_risk.target_net_profit_usd)
      {
         reason = "Target net profit unrealistic (est net "+DoubleToString(netEst,2)+" < target "+DoubleToString(g_risk.target_net_profit_usd,2)+")";
         SendSignal(direction,"REJECTED",reason,emaFast,emaSlow,rsi,atr);
         return false;
      }
   }

   double maxSlip = MathMax(g_risk.max_slippage_points, g_strat.max_slippage_points);
   string clientOrderId = "ea-"+IntegerToString((long)TimeCurrent())+"-"+IntegerToString(MathRand());
   SendOrderEvent(clientOrderId,0,0,_Symbol,direction,vol,entry,0,sl,tp,"SUBMITTED",0,"","", "");

   trade.SetExpertMagicNumber((ulong)g_strat.magic_number);
   trade.SetDeviationInPoints((int)MathRound(maxSlip));

   bool sent=false;
   if(direction=="BUY") sent = trade.Buy(vol,_Symbol,0.0,sl,tp,"IcingBot");
   else sent = trade.Sell(vol,_Symbol,0.0,sl,tp,"IcingBot");

   uint ret = trade.ResultRetcode();
   string retName = TradeRetcodeName(ret);
   string comment = trade.ResultComment();
   ulong deal = trade.ResultDeal();
   ulong order = trade.ResultOrder();
   double fillPrice = trade.ResultPrice();
   ulong posTicket = 0;
   if(deal>0 && HistoryDealSelect(deal)) posTicket = (ulong)HistoryDealGetInteger(deal, DEAL_POSITION_ID);

   bool success = sent && (ret==TRADE_RETCODE_DONE || ret==TRADE_RETCODE_DONE_PARTIAL || ret==TRADE_RETCODE_PLACED);
   if(success)
   {
      bool foundPos=false;
      if(posTicket>0 && PositionSelectByTicket(posTicket)) foundPos=true;
      if(!foundPos)
      {
         for(int i=PositionsTotal()-1;i>=0;i--)
         {
            if(posInfo.SelectByIndex(i) && posInfo.Symbol()==_Symbol && posInfo.Magic()==g_strat.magic_number)
            {
               // pick most recent matching
               posTicket = posInfo.Ticket();
               foundPos=true;
               break;
            }
         }
      }
      if(!foundPos)
      {
         success=false;
         reason="OrderSend reported success but no resulting position found (retcode="+IntegerToString((int)ret)+")";
      }
   }

   if(success)
   {
      SendOrderEvent(clientOrderId,order,posTicket,_Symbol,direction,vol,entry,fillPrice,sl,tp,"ACCEPTED",(long)ret,retName,comment,"");
      SendEvent("ORDER_FILLED","INFO","Order executed "+direction+" "+_Symbol+" vol="+DoubleToString(vol,2)+" ticket="+IntegerToString((long)posTicket),
         StringFormat("{\"retcode\":%d,\"price\":%s,\"sl\":%s,\"tp\":%s,\"pos\":%I64d}", (int)ret, DoubleToJson(fillPrice), DoubleToJson(sl), DoubleToJson(tp), posTicket));
      return true;
   }

   reason = "Order failed retcode="+IntegerToString((int)ret)+" ("+retName+") "+comment;
   SendOrderEvent(clientOrderId,order,posTicket,_Symbol,direction,vol,entry,fillPrice,sl,tp,"REJECTED",(long)ret,retName,comment,reason);
   SendEvent("ORDER_REJECTED","ERROR",reason, StringFormat("{\"retcode\":%d}", (int)ret));
   return false;
}

void ManageOpenPositions()
{
   for(int i=PositionsTotal()-1;i>=0;i--)
   {
      if(!posInfo.SelectByIndex(i)) continue;
      if(posInfo.Magic() != g_strat.magic_number) continue;
      if(posInfo.Symbol() != _Symbol) continue;
      if(!sym.RefreshRates()) continue;

      double point=SymbolInfoDouble(_Symbol,SYMBOL_POINT);
      int stops=StopsLevelPoints();
      double stopsDist=(stops+5)*point;
      double atr=0,ef=0,es=0,rs=0;
      if(!GetIndicatorValues(ef,es,rs,atr)) atr=100*point;
      if(atr<=0) atr=100*point;
      double trailDist = atr * 1.0; if(trailDist < stopsDist) trailDist = stopsDist;
      double beTrigger = atr * 0.8;

      if(posInfo.PositionType()==POSITION_TYPE_BUY)
      {
         double bid=SymbolInfoDouble(_Symbol,SYMBOL_BID);
         double entry=posInfo.PriceOpen(); double sl=posInfo.StopLoss(); double tp=posInfo.TakeProfit();
         double profitDist = bid-entry; double newSl=sl;
         if(profitDist >= beTrigger)
         {
            double be = entry + (2*point);
            if(be > newSl && (bid-be) >= stopsDist) newSl=be;
         }
         if(profitDist >= trailDist)
         {
            double tr = bid - trailDist;
            if(tr > newSl && (bid-tr) >= stopsDist) newSl=tr;
         }
         if(newSl > sl + point)
         {
            newSl = NormalizeDouble(newSl, (int)SymbolInfoInteger(_Symbol,SYMBOL_DIGITS));
            if(trade.PositionModify(posInfo.Ticket(), newSl, tp))
               SendEvent("POSITION_MODIFIED","INFO","Trailing/breakeven SL updated ticket="+IntegerToString((long)posInfo.Ticket()), StringFormat("{\"ticket\":%I64d,\"new_sl\":%s}", posInfo.Ticket(), DoubleToJson(newSl)));
         }
      }
      else if(posInfo.PositionType()==POSITION_TYPE_SELL)
      {
         double ask=SymbolInfoDouble(_Symbol,SYMBOL_ASK);
         double entry=posInfo.PriceOpen(); double sl=posInfo.StopLoss(); double tp=posInfo.TakeProfit();
         double profitDist = entry-ask; double newSl=sl;
         if(profitDist >= beTrigger)
         {
            double be = entry - (2*point);
            if((sl==0 || be < sl) && (be-ask) >= stopsDist && (newSl==0 || be < newSl)) newSl=be;
         }
         if(profitDist >= trailDist)
         {
            double tr = ask + trailDist;
            if((sl==0 || tr < sl) && (tr-ask) >= stopsDist && (newSl==0 || tr < newSl)) newSl=tr;
         }
         if(newSl > 0 && (sl==0 || newSl < sl - point))
         {
            newSl = NormalizeDouble(newSl, (int)SymbolInfoInteger(_Symbol,SYMBOL_DIGITS));
            if(trade.PositionModify(posInfo.Ticket(), newSl, tp))
               SendEvent("POSITION_MODIFIED","INFO","Trailing/breakeven SL updated ticket="+IntegerToString((long)posInfo.Ticket()), StringFormat("{\"ticket\":%I64d,\"new_sl\":%s}", posInfo.Ticket(), DoubleToJson(newSl)));
         }
      }
   }
}

void SyncPositionsToBackend()
{
   string items="[";
   int count=0;
   ulong currentTickets[]; int curCount=0;

   for(int i=PositionsTotal()-1;i>=0;i--)
   {
      if(!posInfo.SelectByIndex(i)) continue;
      if(posInfo.Magic() != g_strat.magic_number) continue;
      ArrayResize(currentTickets, curCount+1); currentTickets[curCount]=posInfo.Ticket(); curCount++;
      if(count>0) items+=",";
      string side = (posInfo.PositionType()==POSITION_TYPE_BUY) ? "BUY":"SELL";
      items += "{";
      items += "\"position_ticket\":"+IntToJson((long)posInfo.Ticket())+",";
      items += "\"symbol\":\""+JsonEscape(posInfo.Symbol())+"\",";
      items += "\"side\":\""+side+"\",";
      items += "\"volume\":"+DoubleToJson(posInfo.Volume())+",";
      items += "\"entry_price\":"+DoubleToJson(posInfo.PriceOpen())+",";
      items += "\"current_price\":"+DoubleToJson(posInfo.PriceCurrent())+",";
      items += "\"sl\":"+DoubleToJson(posInfo.StopLoss())+",";
      items += "\"tp\":"+DoubleToJson(posInfo.TakeProfit())+",";
      items += "\"floating_pl\":"+DoubleToJson(posInfo.Profit()+posInfo.Swap()+posInfo.Commission())+",";
      items += "\"swap\":"+DoubleToJson(posInfo.Swap())+",";
      items += "\"commission\":"+DoubleToJson(posInfo.Commission())+",";
      items += "\"magic_number\":"+IntToJson((long)posInfo.Magic());
      items += "}";
      count++;

      if(KnownFind(posInfo.Ticket()) < 0)
      {
         KnownPos kp; kp.ticket=posInfo.Ticket(); kp.symbol=posInfo.Symbol(); kp.side=side; kp.volume=posInfo.Volume();
         kp.entry_price=posInfo.PriceOpen(); kp.sl=posInfo.StopLoss(); kp.tp=posInfo.TakeProfit(); kp.opened_at=(datetime)posInfo.Time();
         KnownAdd(kp);
         SendEvent("POSITION_OPENED","INFO","Position opened "+side+" "+kp.symbol+" ticket="+IntegerToString((long)kp.ticket),
            StringFormat("{\"ticket\":%I64d,\"volume\":%s,\"entry\":%s,\"sl\":%s,\"tp\":%s}", kp.ticket, DoubleToJson(kp.volume), DoubleToJson(kp.entry_price), DoubleToJson(kp.sl), DoubleToJson(kp.tp)));
      }
   }
   items += "]";

   for(int k=g_knownCount-1;k>=0;k--)
   {
      bool stillOpen=false;
      for(int j=0;j<curCount;j++) if(currentTickets[j]==g_known[k].ticket){ stillOpen=true; break; }
      if(!stillOpen)
      {
         ReportClosedPosition(g_known[k]);
         KnownRemoveAt(k);
      }
   }

   string json = "{\"positions\":"+items+",\"snapshot_time\":\""+NowIso()+"\"}";
   string resp; PostJson("/api/ea/positions/sync", json, resp);
}

string DealReasonToString(long reason)
{
   // Avoid EnumToString dependency on specific enum in some builds; map common values.
   switch((int)reason)
   {
      case 0: return "CLIENT";
      case 1: return "MOBILE";
      case 2: return "WEB";
      case 3: return "EXPERT";
      case 4: return "SL";
      case 5: return "TP";
      case 6: return "STOP_OUT";
      default: return IntegerToString((int)reason);
   }
}

void ReportClosedPosition(const KnownPos &p)
{
   datetime from = (p.opened_at>0 ? p.opened_at-3600 : TimeCurrent()-86400);
   datetime to = TimeCurrent()+3600;
   double profit=0, commission=0, swap=0, fee=0, exitPrice=0, entryPrice=p.entry_price, volume=p.volume;
   string closeReason="UNKNOWN";
   bool found=false;
   if(HistorySelect(from,to))
   {
      int deals=HistoryDealsTotal();
      for(int i=0;i<deals;i++)
      {
         ulong dealTicket=HistoryDealGetTicket(i);
         if(dealTicket==0) continue;
         if((ulong)HistoryDealGetInteger(dealTicket, DEAL_POSITION_ID) != p.ticket) continue;
         long entryType = HistoryDealGetInteger(dealTicket, DEAL_ENTRY);
         double dProfit=HistoryDealGetDouble(dealTicket, DEAL_PROFIT);
         double dComm=HistoryDealGetDouble(dealTicket, DEAL_COMMISSION);
         double dSwap=HistoryDealGetDouble(dealTicket, DEAL_SWAP);
         double dFee=HistoryDealGetDouble(dealTicket, DEAL_FEE);
         double dPrice=HistoryDealGetDouble(dealTicket, DEAL_PRICE);
         double dVol=HistoryDealGetDouble(dealTicket, DEAL_VOLUME);
         if(entryType==DEAL_ENTRY_IN){ entryPrice=dPrice; volume=dVol; }
         if(entryType==DEAL_ENTRY_OUT || entryType==DEAL_ENTRY_INOUT || entryType==DEAL_ENTRY_OUT_BY)
         {
            profit+=dProfit; commission+=dComm; swap+=dSwap; fee+=dFee; exitPrice=dPrice;
            closeReason = DealReasonToString(HistoryDealGetInteger(dealTicket, DEAL_REASON));
            found=true;
         }
      }
   }
   double net = profit + commission + swap + fee;
   if(found)
   {
      if(net < 0) g_consecLosses++; else if(net > 0) g_consecLosses=0;
      g_lastTradeCloseTime = TimeCurrent();
   }

   string json="{";
   json += "\"position_ticket\":"+IntToJson((long)p.ticket)+",";
   json += "\"symbol\":\""+JsonEscape(p.symbol)+"\",";
   json += "\"side\":\""+JsonEscape(p.side)+"\",";
   json += "\"volume\":"+DoubleToJson(volume)+",";
   json += "\"entry_price\":"+DoubleToJson(entryPrice)+",";
   json += "\"exit_price\":"+DoubleToJson(exitPrice)+",";
   json += "\"sl\":"+DoubleToJson(p.sl)+",";
   json += "\"tp\":"+DoubleToJson(p.tp)+",";
   json += "\"profit\":"+DoubleToJson(profit)+",";
   json += "\"commission\":"+DoubleToJson(commission)+",";
   json += "\"swap\":"+DoubleToJson(swap)+",";
   json += "\"fee\":"+DoubleToJson(fee)+",";
   json += "\"net_profit\":"+DoubleToJson(net)+",";
   MqlDateTime ot; TimeToStruct(p.opened_at, ot);
   json += "\"opened_at\":\""+StringFormat("%04d-%02d-%02dT%02d:%02d:%02dZ",ot.year,ot.mon,ot.day,ot.hour,ot.min,ot.sec)+"\",";
   json += "\"closed_at\":\""+NowIso()+"\",";
   json += "\"close_reason\":\""+JsonEscape(closeReason)+"\",";
   json += "\"magic_number\":"+IntToJson(g_strat.magic_number)+"}";
   string resp; PostJson("/api/ea/closed-trades", json, resp);
   SendEvent("POSITION_CLOSED","INFO","Position closed "+p.side+" "+p.symbol+" ticket="+IntegerToString((long)p.ticket)+" net="+DoubleToString(net,2),
      StringFormat("{\"ticket\":%I64d,\"net\":%s,\"reason\":\"%s\"}", p.ticket, DoubleToJson(net), JsonEscape(closeReason)));
}

void EvaluateAndTrade()
{
   if(!IsNewBar()) return;
   double emaFast=0,emaSlow=0,rsi=0,atr=0;
   string direction="", sigReason="";
   bool hasSignal = GetSignal(direction,sigReason,emaFast,emaSlow,rsi,atr);
   string tradeReason=""; bool canTrade = CanTradeNow(tradeReason);
   datetime barTime = iTime(_Symbol,_Period,0);

   if(hasSignal)
   {
      if(barTime==g_lastSignalBarTime && direction==g_lastSignalDirection) return;
      g_lastSignalBarTime=barTime; g_lastSignalDirection=direction;
      SendSignal(direction,"DETECTED",sigReason,emaFast,emaSlow,rsi,atr);
      if(!canTrade)
      {
         SendSignal(direction,"REJECTED","Signal detected but blocked: "+tradeReason,emaFast,emaSlow,rsi,atr);
         SendEvent("SIGNAL_REJECTED","WARN","Signal "+direction+" rejected: "+tradeReason);
         return;
      }
      string execReason="";
      bool ok = ExecuteTrade(direction,emaFast,emaSlow,rsi,atr,execReason);
      if(!ok)
      {
         if(execReason=="") execReason="Execution failed";
         SendEvent("EXECUTION_FAILED","ERROR",execReason);
      }
   }
   else
   {
      static datetime lastNoSignalBar=0;
      if(barTime != lastNoSignalBar)
      {
         lastNoSignalBar=barTime;
         if(sigReason!="No valid setup" && sigReason!="EMA flat/no clear bias")
            SendSignal("NONE","REJECTED",sigReason,emaFast,emaSlow,rsi,atr);
      }
   }
}
