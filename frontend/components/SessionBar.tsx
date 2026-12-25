"use client";
import { useState } from "react";
import { api, useData, useTerminal } from "@/lib/api";
import { dmy, words } from "@/lib/format";
import { Button, Toggle } from "./ui";

export function SessionBar() {
  const { st, run } = useTerminal();
  const { data: days } = useData<string[]>("/replay/days", st.ready, st.ingest.running);
  const [day, setDay] = useState(""), [speed, setSpeed] = useState(2), [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<unknown>) => { setBusy(true); await run(fn); setBusy(false); };
  const r = st.replay;
  if (st.ingest.running) return <Bar>Updating market history: {st.ingest.done} of {st.ingest.total || "…"} downloads<Progress v={st.ingest.total ? st.ingest.done / st.ingest.total : 0} /></Bar>;
  if (r) return (
    <Bar>
      <span>{r.done ? "Replay finished" : r.paused ? "Replay paused" : "Replaying"}</span><Progress v={r.step / r.steps} color="bg-replay" />
      {!r.done && <Button disabled={busy} onClick={() => act(() => api("/replay", "PATCH", { paused: !r.paused }))}>{r.paused ? "Continue" : "Pause"}</Button>}
      <Speed value={r.speed} onChange={(v) => { setSpeed(v); act(() => api("/replay", "PATCH", { speed: v })); }} />
      <Button disabled={busy} onClick={() => act(() => api("/replay", "DELETE"))}>{r.done ? "Close replay" : "Stop replay"}</Button>
    </Bar>
  );
  const Mode = ({ mode, label, title, off = false }: { mode: string; label: string; title: string; off?: boolean }) => (
    <span className={`flex items-center gap-1.5 ${off ? "text-dim" : ""}`} title={title}><Toggle on={st.mode === mode} label={`${label} trading`} disabled={busy || off} onChange={(on) => act(() => api("/mode", "POST", { mode: on ? mode : "ANALYSIS" }))} />{label}</span>
  );
  return (
    <Bar>
      <span className="text-dim">Market: {words(st.market_status)}</span>
      <Mode mode="PAPER" label="Live paper" title={st.data.has_token ? "Simulated trades on live prices" : "Needs an Upstox Analytics Token in Settings"} off={!st.data.has_token} />
      <Mode mode="DELAYED" label="Delayed paper" title="Simulated trades on 1-minute candles that are 1 to 2 minutes old. No token needed." />
      {st.mode !== "ANALYSIS" && st.market_status !== "OPEN" && <span className="text-dim">Waiting for the market to open</span>}
      <span className="mx-1 h-5 border-l border-line" />
      <label className="text-dim" htmlFor="rday">Replay a session</label>
      <select id="rday" className="field !w-36" value={day || days?.[0] || ""} onChange={(e) => setDay(e.target.value)}>{days?.map((d) => <option key={d} value={d}>{dmy(d)}</option>)}</select>
      <Speed value={speed} onChange={setSpeed} />
      <Button kind="main" disabled={busy || !days?.length} title={["PAPER", "DELAYED"].includes(st.env) && st.run_id ? "Turn off paper trading first" : undefined} onClick={() => act(() => api("/replay", "POST", { day: day || days![0], speed }))}>Start replay</Button>
    </Bar>
  );
}
const Bar = ({ children }: { children: React.ReactNode }) => <div className="flex min-h-11 flex-wrap items-center gap-2 rounded-sm border border-line bg-panel px-3 py-1.5">{children}</div>;
const Progress = ({ v, color = "bg-act" }: { v: number; color?: string }) => <div className="h-1 min-w-24 flex-1 rounded-full bg-raised"><div className={`h-1 rounded-full ${color}`} style={{ width: `${v * 100}%` }} /></div>;
const Speed = ({ value, onChange }: { value: number; onChange: (v: number) => void }) => <select aria-label="Replay speed" className="field !w-32" value={value} onChange={(e) => onChange(+e.target.value)}>{[[1, "5 min per sec"], [2, "10 min per sec"], [5, "25 min per sec"], [20, "Fast"]].map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>;
