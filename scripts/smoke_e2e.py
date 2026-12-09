import json, os, time, sqlite3, threading
from fastapi.testclient import TestClient

# Use real project .env settings by running app in-process with TestClient for smoke
os.environ.setdefault('ICINGBOT_DB_PATH', os.path.abspath('data/icingbot.db'))
os.environ.setdefault('ICINGBOT_API_TOKEN','dev-local-token-change-me')
os.environ.setdefault('ICINGBOT_EA_TOKEN','ea-local-token-change-me')
from app.core import config as config_module
config_module.settings = config_module.Settings()
from app.db import session as session_module
session_module.rebind_engine()
from app.main import app
from app.db.session import Base, engine, SessionLocal
Base.metadata.create_all(bind=engine)
client = TestClient(app)
API={'X-API-Key':'dev-local-token-change-me'}
EA={'X-EA-Token':'ea-local-token-change-me'}

# health/status
print('health', client.get('/api/health').status_code)
print('status_before', client.get('/api/status').json()['trading_state'])

# heartbeat as DEMO
hb = client.post('/api/ea/heartbeat', json={
  'broker':'SmokeBroker','account_login':'999','account_name':'Demo User','account_server':'Demo-Server',
  'currency':'USD','leverage':100,'trade_mode':'DEMO','balance':10000,'equity':10005,'margin':10,'free_margin':9990,
  'margin_level':100000,'floating_pl':5,'terminal_connected':True,'ea_connected':True,'trading_permitted':True,
  'symbol':'EURUSD','timeframe':'M1','bid':1.1000,'ask':1.1002,'spread_points':20
}, headers=EA)
print('hb', hb.status_code, hb.json()['trading_state'])

# arm
arm = client.post('/api/control/arm', json={'confirm_demo':True}, headers=API)
print('arm', arm.status_code, arm.json().get('trading_state') or arm.json().get('message'))

# signal + order + position + close
print('signal', client.post('/api/ea/signals', json={'symbol':'EURUSD','timeframe':'M1','direction':'BUY','status':'DETECTED','reason':'Bullish EMA/RSI/candle confirmation','ema_fast':1.1002,'ema_slow':1.1000,'rsi':56,'atr':0.0003,'spread_points':20,'bid':1.1,'ask':1.1002}, headers=EA).status_code)
print('order', client.post('/api/ea/orders', json={'client_order_id':'smoke-1','ticket':111,'position_ticket':222,'symbol':'EURUSD','side':'BUY','volume':0.01,'requested_price':1.1002,'filled_price':1.1002,'sl':1.0992,'tp':1.1012,'status':'ACCEPTED','retcode':10009,'retcode_name':'10009','broker_comment':'ok','magic_number':20261208}, headers=EA).status_code)
print('sync', client.post('/api/ea/positions/sync', json={'positions':[{'position_ticket':222,'symbol':'EURUSD','side':'BUY','volume':0.01,'entry_price':1.1002,'current_price':1.1007,'sl':1.0992,'tp':1.1012,'floating_pl':0.5,'magic_number':20261208}]}, headers=EA).status_code)
print('close', client.post('/api/ea/closed-trades', json={'position_ticket':222,'symbol':'EURUSD','side':'BUY','volume':0.01,'entry_price':1.1002,'exit_price':1.1012,'profit':1.0,'commission':-0.2,'swap':0,'fee':0,'net_profit':0.8,'close_reason':'TP','magic_number':20261208}, headers=EA).status_code)

# verify DB
con = sqlite3.connect(os.path.abspath('data/icingbot.db'))
cur = con.cursor()
for t in ['account_snapshots','trade_signals','orders','positions','closed_trades','execution_events','runtime_logs','command_queue']:
    cur.execute(f'select count(*) from {t}')
    print(t, cur.fetchone()[0])
con.close()
