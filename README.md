# IcingBot

Automated directional trading system (MT5 demo-first).

## Stack
- Frontend: React + TypeScript + Vite + Tailwind CSS + Lucide React (pnpm)
- Backend: Python + FastAPI + Pydantic + SQLAlchemy + SQLite
- Trading engine: Native MQL5 Expert Advisor (MetaTrader 5)

## Project structure
- `frontend/` - dashboard UI
- `backend/` - FastAPI API, SQLite persistence, WebSocket updates
- `mt5/Experts/IcingBot/` - MQL5 Expert Advisor
- `data/` - SQLite database (created at runtime)
- `scripts/` - helper scripts
- `docs/` - notes

## Prerequisites
- Python 3.11+ (3.12 recommended)
- Node.js 20+ and pnpm
- MetaTrader 5 terminal (for demo integration)

## Backend setup
```powershell
cd E:\Projects\IcingBot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --app-dir backend
```

Backend URL: `http://127.0.0.1:8000`
API docs: `http://127.0.0.1:8000/docs`

## Frontend setup
```powershell
cd E:\Projects\IcingBot\frontend
pnpm install
pnpm dev
```

Dashboard URL: `http://127.0.0.1:5173`

## MQL5 EA
- Source: `mt5/Experts/IcingBot/IcingBot.mq5`
- Copy to your MT5 data folder: `MQL5/Experts/IcingBot/IcingBot.mq5`
- Compile in MetaEditor (F7) or via MetaEditor CLI.
- Attach to a DEMO chart (one symbol/timeframe). Ensure WebRequest allows `http://127.0.0.1:8000` in MT5 options.

## SQLite database
- Default location: `data/icingbot.db` (configurable via `ICINGBOT_DB_PATH`)

## Safety
- Default state: **DISARMED**.
- First integration is **DEMO ONLY**.
- Arming requires connected EA, verified demo account, valid strategy/risk settings, and explicit confirmation.
- Emergency stop blocks new entries immediately; EA continues protective management of existing positions.

## Tests
```powershell
cd E:\Projects\IcingBot
.\.venv\Scripts\Activate.ps1
python -m pytest backend/tests -q
```
