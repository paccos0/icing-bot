import os
from fastapi.testclient import TestClient

# Use isolated DB for tests
os.environ["ICINGBOT_DB_PATH"] = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "test_icingbot.db"))
os.environ["ICINGBOT_API_TOKEN"] = "test-api-token"
os.environ["ICINGBOT_EA_TOKEN"] = "test-ea-token"

# reload settings-dependent modules for test isolation
from app.core import config as config_module  # noqa: E402
config_module.settings = config_module.Settings()

from app.db import session as session_module  # noqa: E402
session_module.rebind_engine()

from app.main import app  # noqa: E402
from app.db.session import Base, engine

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)

client = TestClient(app)
API_HEADERS = {"X-API-Key": "test-api-token"}
EA_HEADERS = {"X-EA-Token": "test-ea-token"}


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_strategy_config_roundtrip():
    r = client.get("/api/config/strategy")
    assert r.status_code == 200
    data = r.json()
    r2 = client.put("/api/config/strategy", json={
        "name": data["name"], "symbol": data["symbol"], "timeframe": data["timeframe"], "enabled": True,
        "ema_fast": 8, "ema_slow": 21, "rsi_period": 14, "rsi_buy_min": 52, "rsi_sell_max": 48,
        "atr_period": 14, "atr_min_points": 0.00005, "atr_max_points": 0.005, "spread_max_points": 20,
        "stop_atr_mult": 1.5, "tp_atr_mult": 1.0, "min_stop_points": 50, "magic_number": 20261208,
        "deviation_points": 20, "max_slippage_points": 30, "use_htf_confirmation": False,
        "htf_timeframe": "M5", "allow_buy": True, "allow_sell": True, "cooldown_seconds": 60
    }, headers=API_HEADERS)
    assert r2.status_code == 200
    assert r2.json()["ema_fast"] == 8


def test_risk_config_roundtrip():
    r = client.put("/api/config/risk", json={
        "risk_per_trade_pct": 0.25, "max_daily_loss_pct": 2.0, "max_consecutive_losses": 3,
        "max_open_positions": 1, "max_positions_per_symbol": 1, "max_spread_points": 20.0,
        "max_slippage_points": 30.0, "cooldown_seconds": 60, "target_net_profit_usd": 0.7,
        "estimated_commission_per_lot_usd": 0.0, "min_free_margin_usd": 10.0,
        "use_equity_for_risk": True, "close_on_opposite_signal": False
    }, headers=API_HEADERS)
    assert r.status_code == 200
    assert r.json()["risk_per_trade_pct"] == 0.25


def test_arm_requires_demo_and_heartbeat():
    # no heartbeat yet
    r = client.post("/api/control/arm", json={"confirm_demo": True}, headers=API_HEADERS)
    assert r.status_code == 400
    # send heartbeat as demo
    hb = client.post("/api/ea/heartbeat", json={
        "broker": "TestBroker", "account_login": "123", "account_name": "Demo", "account_server": "Demo-Server",
        "currency": "USD", "leverage": 100, "trade_mode": "DEMO", "balance": 10000, "equity": 10000,
        "margin": 0, "free_margin": 10000, "margin_level": 0, "floating_pl": 0, "terminal_connected": True,
        "ea_connected": True, "trading_permitted": True, "symbol": "EURUSD", "timeframe": "M1",
        "bid": 1.1, "ask": 1.1001, "spread_points": 10
    }, headers=EA_HEADERS)
    assert hb.status_code == 200
    assert hb.json()["trading_state"] in ("DEMO_READY", "DISARMED")

    r2 = client.post("/api/control/arm", json={"confirm_demo": True}, headers=API_HEADERS)
    assert r2.status_code == 200
    st = client.get("/api/status")
    assert st.json()["armed"] is True
    assert st.json()["trading_state"] == "ARMED"


def test_emergency_stop_blocks_new_entries():
    r = client.post("/api/control/emergency-stop", json={"reason": "test", "close_positions": False}, headers=API_HEADERS)
    assert r.status_code == 200
    st = client.get("/api/status")
    assert st.json()["emergency_stop"] is True
    assert st.json()["armed"] is False
    assert st.json()["trading_state"] == "EMERGENCY_STOP"
    # cannot arm while emergency stop
    r2 = client.post("/api/control/arm", json={"confirm_demo": True}, headers=API_HEADERS)
    assert r2.status_code == 409


def test_ea_event_and_signal_persistence():
    # clear emergency stop to allow normal status
    client.post("/api/control/clear-emergency-stop", headers=API_HEADERS)
    ev = client.post("/api/ea/events", json={
        "event_key": "evt-1", "event_type": "ORDER_SUBMITTED", "severity": "INFO", "source": "EA",
        "symbol": "EURUSD", "message": "Order submitted"
    }, headers=EA_HEADERS)
    assert ev.status_code == 200
    # duplicate should be deduped
    ev2 = client.post("/api/ea/events", json={
        "event_key": "evt-1", "event_type": "ORDER_SUBMITTED", "severity": "INFO", "source": "EA",
        "symbol": "EURUSD", "message": "Order submitted"
    }, headers=EA_HEADERS)
    assert ev2.status_code == 200
    assert ev2.json()["created"] is False

    sig = client.post("/api/ea/signals", json={
        "symbol": "EURUSD", "timeframe": "M1", "direction": "BUY", "status": "REJECTED",
        "reason": "Spread too high", "ema_fast": 1.1, "ema_slow": 1.099, "rsi": 55, "atr": 0.0002, "spread_points": 30
    }, headers=EA_HEADERS)
    assert sig.status_code == 200

    events = client.get("/api/events")
    assert any(e["message"] == "Order submitted" for e in events.json()["items"])


def test_positions_sync_and_closed_trade():
    sync = client.post("/api/ea/positions/sync", json={
        "positions": [{
            "position_ticket": 1001, "symbol": "EURUSD", "side": "BUY", "volume": 0.01,
            "entry_price": 1.1000, "current_price": 1.1005, "sl": 1.0990, "tp": 1.1010,
            "floating_pl": 0.5, "magic_number": 20261208
        }]
    }, headers=EA_HEADERS)
    assert sync.status_code == 200
    pos = client.get("/api/positions")
    assert len(pos.json()["items"]) == 1

    closed = client.post("/api/ea/closed-trades", json={
        "position_ticket": 1001, "symbol": "EURUSD", "side": "BUY", "volume": 0.01,
        "entry_price": 1.1000, "exit_price": 1.1010, "profit": 1.0, "commission": -0.2,
        "swap": 0, "fee": 0, "net_profit": 0.8, "close_reason": "TP"
    }, headers=EA_HEADERS)
    assert closed.status_code == 200
    pos2 = client.get("/api/positions")
    assert len(pos2.json()["items"]) == 0
    trades = client.get("/api/trades")
    assert trades.json()["items"][0]["net_profit"] == 0.8
