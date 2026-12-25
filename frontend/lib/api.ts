"use client";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

export type Position = { symbol: string; sector: string; strategy: string; side: "LONG" | "SHORT"; qty: number; entry: number; last: number; stop: number; target: number; pnl: number; pnl_pct: number; entry_ts: number; exit_by: number; exiting: boolean };
export type Regime = { label: string; score: number | null; above_vwap: number | null; advancing: number | null; vol_ratio: number | null };
export type State = {
  demo: boolean; universe: string;
  env: "ANALYSIS" | "PAPER" | "DELAYED" | "REPLAY"; mode: string; killed: boolean; kill_reason: string; halted: string | null; market_status: string;
  as_of: number | null; ready: boolean; data: { status: string; has_token: boolean; error: string | null }; regime: Regime | null;
  indices: { name: string; price: number; chg: number }[];
  account: Record<"allocated" | "equity" | "available" | "realised" | "unrealised" | "costs" | "trades" | "drawdown" | "day_loss" | "loss_limit" | "drawdown_limit" | "orders_today" | "order_limit" | "losing_streak" | "streak_limit" | "exposure" | "open_risk", number> & { win_rate: number | null };
  positions: Position[]; pending: { symbol: string; side: string; qty: number; limit: number; expires_ts: number }[];
  replay: { day: string; speed: number; paused: boolean; step: number; steps: number; done: boolean } | null;
  run_id: number | null; ingest: { running: boolean; done: number; total: number; error: string | null }; unread: number; strategies: string[];
};
export type Opp = {
  symbol: string; sector: string; price: number; chg: number; volume: number; turnover_cr: number; rvol: number | null; vol_ratio: number | null; rsi: number | null; adx: number | null;
  rs: number | null; trend: "UP" | "DOWN" | "MIXED"; action: "BUY" | "SELL" | "NO TRADE"; bias: "LONG" | "SHORT"; allowed: boolean; strategy: string; strategy_title: string; score: number;
  entry_lo: number; entry_hi: number; stop: number; target: number; reward_risk: number; net_rr: number; hold_min: number; ts: number; tags: string[]; reasons: string[]; parts: Record<string, number>; liquid: boolean;
};
export type Metrics = Record<"trades" | "sessions" | "net" | "return_pct" | "gross" | "costs" | "max_drawdown_pct" | "max_consecutive_losses" | "max_consecutive_wins", number> & Record<"win_rate" | "profit_factor" | "expectancy" | "avg_win" | "avg_loss" | "payoff" | "sharpe" | "sortino" | "avg_hold_min", number | null>;

export async function api<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch("/api" + path, { method, headers: { "X-QT": "1", ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
  } catch { throw new Error("The server is not answering"); }
  const data = await r.json().catch(() => null);
  if (!r.ok) {
    const d = data?.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => (x.msg.startsWith("Value error, ") ? x.msg.slice(13) : `${x.loc?.at(-1)}: ${x.msg}`)).join(". ") : d ?? `Request failed (${r.status})`);
  }
  return data as T;
}

export const StateCtx = createContext<{ st: State; run: (fn: () => Promise<unknown>) => Promise<void>; go: (view: string, symbol?: string) => void; symbol: string }>(null!);
export const useTerminal = () => useContext(StateCtx);

/** Terminal state over WebSocket. `online` turns false the moment the connection drops, so old numbers are never shown as current. */
export function useStateFeed(onSignedOut: () => void) {
  const [st, setSt] = useState<State | null>(null);
  const [online, setOnline] = useState(true);
  const out = useRef(onSignedOut);
  out.current = onSignedOut;
  useEffect(() => {
    let sock: WebSocket, stop = false, timer: ReturnType<typeof setTimeout>;
    const open = () => {
      const host = location.port === "3000" ? `${location.hostname}:8000` : location.host;
      sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${host}/ws`);
      sock.onmessage = (e) => { setSt(JSON.parse(e.data)); setOnline(true); };
      sock.onclose = () => {
        if (stop) return;
        setOnline(false);
        fetch("/api/state").then((r) => { if (r.status === 401) out.current(); }).catch(() => {});
        timer = setTimeout(open, 1500);
      };
    };
    open();
    return () => { stop = true; clearTimeout(timer); sock.close(); };
  }, []);
  return { st, setSt, online };
}

/** Fetch a read model and refresh it when any key changes. Keeps the last good data on error, and reports the error. */
export function useData<T>(path: string | null, ...keys: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const seq = useRef(0), busy = useRef(false), again = useRef(false);
  const load = useCallback(async () => {
    if (!path) return;
    if (busy.current) { again.current = true; return; }
    busy.current = true;
    const n = ++seq.current;
    try { const d = await api<T>(path); if (n === seq.current) { setData(d); setError(""); } }
    catch (e) { if (n === seq.current) setError((e as Error).message); }
    busy.current = false;
    if (again.current) { again.current = false; load(); }
  }, [path]);
  useEffect(() => { setData(null); busy.current = false; seq.current++; }, [path]);
  useEffect(() => { load(); }, [load, ...keys]);
  return { data, error, reload: load };
}
