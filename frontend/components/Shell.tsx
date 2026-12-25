"use client";
import { useCallback, useEffect, useState } from "react";
import { api, StateCtx, useData, useStateFeed } from "@/lib/api";
import { dmy, hm, num, signed, tone, words } from "@/lib/format";
import { Button, Problem } from "./ui";
import { SessionBar } from "./SessionBar";
import { Dashboard } from "@/views/Dashboard";
import { Markets } from "@/views/Markets";
import { Scanner } from "@/views/Scanner";
import { Chart } from "@/views/Chart";
import { Portfolio } from "@/views/Portfolio";
import { Lab } from "@/views/Lab";
import { Risk } from "@/views/Risk";
import { Assistant } from "@/views/Assistant";
import { Settings } from "@/views/Settings";

const VIEWS = { dashboard: ["Dashboard", Dashboard], markets: ["Markets", Markets], scanner: ["Scanner", Scanner], chart: ["Chart", Chart], portfolio: ["Portfolio", Portfolio], lab: ["Strategy lab", Lab], risk: ["Risk", Risk], assistant: ["Assistant", Assistant], settings: ["Settings", Settings] } as const;
type View = keyof typeof VIEWS;
const ENV = {
  ANALYSIS: { bar: "bg-dim", text: "text-dim", name: "Analysis only", note: "No trades are placed" },
  PAPER: { bar: "bg-paper", text: "text-paper", name: "Paper trading", note: "Live prices, simulated money" },
  DELAYED: { bar: "bg-warn", text: "text-warn", name: "Delayed paper trading", note: "Prices 1–2 min old, simulated money" },
  REPLAY: { bar: "bg-replay", text: "text-replay", name: "Replay", note: "Past session, simulated money" },
};
const DATA: Record<string, [string, string]> = { LIVE: ["bg-up", "Live prices"], DELAYED: ["bg-warn", "Delayed prices"], STALE: ["bg-down", "Stale prices"], UNAVAILABLE: ["bg-down", "No prices"], CLOSED: ["bg-dim", "Market closed"], REPLAY: ["bg-replay", "Historical prices"] };

export function Shell({ username, onSignOut }: { username: string; onSignOut: () => void }) {
  const { st, setSt, online } = useStateFeed(onSignOut);
  const [view, setView] = useState<View>("dashboard"), [symbol, setSymbol] = useState(""), [error, setError] = useState(""), [bell, setBell] = useState(false);

  useEffect(() => {
    const read = () => { const [v, s] = location.hash.slice(1).split("/"); if (v in VIEWS) setView(v as View); if (s) setSymbol(decodeURIComponent(s)); };
    read(); addEventListener("hashchange", read); return () => removeEventListener("hashchange", read);
  }, []);
  const go = useCallback((v: string, s?: string) => { location.hash = s ? `${v}/${encodeURIComponent(s)}` : v; }, []);
  const run = useCallback(async (fn: () => Promise<unknown>) => {
    setError("");
    try { const r = await fn(); if (r && typeof r === "object" && "env" in r) setSt(r as never); } catch (e) { setError((e as Error).message); }
  }, [setSt]);

  if (!st) return <main className="grid h-full place-items-center text-dim">Connecting to the terminal…</main>;
  const env = ENV[st.env], [dot, dataName] = online ? DATA[st.data.status] ?? DATA.UNAVAILABLE : ["bg-down", "Disconnected"], Body = VIEWS[view][1];
  const kill = () => run(() => api("/kill", "POST", { reason: "Stopped by user" }));

  return (
    <StateCtx.Provider value={{ st, run, go, symbol: symbol || (st.demo ? "ZEPHBANK" : "RELIANCE") }}>
      <div className="flex min-h-full flex-col lg:h-full">
        <div className={`h-1 shrink-0 ${env.bar}`} />
        <div className="flex shrink-0 flex-wrap items-center gap-x-5 border-b border-line bg-ink px-3 lg:flex-nowrap">
          <strong className="whitespace-nowrap py-2 text-[21px] leading-none text-act" style={{ fontStretch: "88%" }}>QuantVolt</strong>
          {st.demo && <span className="whitespace-nowrap rounded-sm border border-warn px-1.5 py-0.5 text-xs text-warn" title="Invented companies and prices. Nothing here is real market data.">Demo data</span>}
          <nav aria-label="Main" className="order-last -mx-3 flex w-[calc(100%+1.5rem)] overflow-x-auto border-t border-line px-1 lg:order-none lg:mx-0 lg:w-auto lg:border-0 lg:px-0">
            {(Object.keys(VIEWS) as View[]).map((k) => <a key={k} href={`#${k}`} aria-current={view === k ? "page" : undefined} className={`whitespace-nowrap border-b-2 px-2.5 py-2.5 text-[14px] ${view === k ? "border-act font-semibold text-act" : "border-transparent text-text/85 hover:text-act"}`}>{VIEWS[k][0]}</a>)}
          </nav>
          <button className="ml-auto whitespace-nowrap py-2 text-dim hover:text-text" onClick={() => api("/auth/logout", "POST").then(onSignOut)}>Sign out {username}</button>
        </div>
        <header className="flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-b border-line bg-panel px-3 py-2">
          <div><div className={`font-semibold leading-tight ${env.text}`}>{env.name}{st.replay && ` of ${dmy(st.replay.day)}`}</div><div className="text-xs text-dim">{env.note}</div></div>
          <div className="flex gap-5">{st.indices.map((i) => <div key={i.name}><div className="text-xs text-dim">{i.name}</div><div className="font-semibold">{num(i.price)} {i.name !== "INDIA VIX" && <span className={tone(i.chg)}>{signed(i.chg, 2, "%")}</span>}</div></div>)}</div>
          <div className="ml-auto flex items-center gap-3">
            <div className="text-right"><div className="flex items-center justify-end gap-1.5"><span className={`h-2 w-2 rounded-full ${dot}`} />{dataName}</div><div className="text-xs text-dim">{st.as_of ? `As of ${dmy(st.as_of)}, ${hm(st.as_of)}` : "Loading history"}</div></div>
            <Button onClick={() => setBell(!bell)} aria-expanded={bell}>Alerts{st.unread > 0 && <span className="ml-1.5 rounded-full bg-act px-1.5 text-xs font-semibold text-ink">{st.unread > 99 ? "99+" : st.unread}</span>}</Button>
            {st.killed ? <Button kind="danger" onClick={() => go("risk")}>Kill switch is on</Button> : <Button kind="danger" onClick={kill} title="Cancels pending orders and blocks all new trades at once">Stop trading</Button>}
          </div>
        </header>
        {bell && <Alerts onClose={() => setBell(false)} />}
        {(st.killed || st.halted) && <div role="alert" className="shrink-0 bg-down/20 px-3 py-1.5">{st.killed ? "Kill switch is on. No new trades will open until you resume trading on the Risk page. Open positions still follow their stops." : `Trading is halted for the day: ${st.halted!.toLowerCase()}.`}</div>}
          <main className="flex min-w-0 flex-1 flex-col gap-2 p-2 lg:overflow-y-auto">
            <SessionBar />
            <Problem>{error || (st.data.error && `Live prices stopped: ${st.data.error}`)}</Problem>
            {st.ready ? <Body /> : <Loading />}
          </main>
      </div>
    </StateCtx.Provider>
  );
}

function Loading() {
  return <div className="grid flex-1 place-items-center py-24 text-center text-dim"><p>Loading market history. The first run downloads about six months of candles and takes a few minutes.</p></div>;
}

type Note = { id: number; ts: number; title: string; body: string; level: string; env: string };
function Alerts({ onClose }: { onClose: () => void }) {
  const { data, error } = useData<Note[]>("/notifications");
  useEffect(() => { api("/notifications/read", "POST").catch(() => {}); }, []);
  const c: Record<string, string> = { good: "bg-up", bad: "bg-down", warn: "bg-warn", info: "bg-dim" };
  return (
    <div role="dialog" aria-label="Alerts" className="absolute right-2 top-26 z-50 max-h-[70vh] w-[min(26rem,calc(100vw-1rem))] overflow-auto rounded-sm border border-line bg-raised shadow-2xl">
      <div className="sticky top-0 flex items-center justify-between bg-raised px-3 py-1.5"><h2 className="font-semibold">Alerts</h2><Button kind="quiet" onClick={onClose}>Close</Button></div>
      <Problem>{error}</Problem>
      {data?.length === 0 && <p className="p-4 text-dim">Nothing yet. Signals, fills and risk warnings appear here.</p>}
      <ul>{data?.map((n) => <li key={n.id} className="flex gap-2 border-t border-line px-3 py-2"><span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${c[n.level]}`} /><div className="min-w-0"><div>{n.title}</div><div className="text-xs text-dim">{n.body}</div><div className="text-xs text-dim">{words(n.env)}, {hm(n.ts)}</div></div></li>)}</ul>
    </div>
  );
}
