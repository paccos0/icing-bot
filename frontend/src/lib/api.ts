const BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000';
const API_KEY = import.meta.env.VITE_API_KEY || 'dev-local-token-change-me';

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (!headers.has('Content-Type') && init.body) headers.set('Content-Type', 'application/json');
  if (init.method && init.method !== 'GET') headers.set('X-API-Key', API_KEY);
  // also allow key for PUT/POST; GET doesn't need
  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const j = await res.json(); msg = j.detail || JSON.stringify(j); } catch {}
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  base: BASE,
  apiKey: API_KEY,
  status: () => req<any>('/api/status'),
  strategy: () => req<any>('/api/config/strategy'),
  saveStrategy: (data: any) => req<any>('/api/config/strategy', { method: 'PUT', body: JSON.stringify(data) }),
  risk: () => req<any>('/api/config/risk'),
  saveRisk: (data: any) => req<any>('/api/config/risk', { method: 'PUT', body: JSON.stringify(data) }),
  arm: (confirm_demo: boolean) => req<any>('/api/control/arm', { method: 'POST', body: JSON.stringify({ confirm_demo }) }),
  disarm: () => req<any>('/api/control/disarm', { method: 'POST', body: JSON.stringify({}) }),
  emergencyStop: (close_positions=false) => req<any>('/api/control/emergency-stop', { method: 'POST', body: JSON.stringify({ reason: 'Dashboard emergency stop', close_positions }) }),
  clearEmergency: () => req<any>('/api/control/clear-emergency-stop', { method: 'POST', body: JSON.stringify({}) }),
  positions: () => req<any>('/api/positions'),
  trades: () => req<any>('/api/trades'),
  orders: () => req<any>('/api/orders'),
  events: () => req<any>('/api/events'),
  logs: () => req<any>('/api/logs'),
  health: () => req<any>('/api/health'),
};
