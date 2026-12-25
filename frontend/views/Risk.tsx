"use client";
import { useEffect, useState } from "react";
import { api, useData, useTerminal } from "@/lib/api";
import { hm, inr, num, words } from "@/lib/format";
import { Button, Empty, Field, Meter, NumberInput, Panel, Problem, Side, Toggle } from "@/components/ui";

type Limits = Record<string, number | string | boolean>;
type Signal = { id: number; ts: number; symbol: string; strategy: string; side: string; score: number; decision: string; reasons: string[]; plan: { qty: number; max_risk: number }; risk_checks: { name: string; ok: boolean; detail: string }[] };
const GROUPS: [string, [string, string][]][] = [
  ["Capital", [["capital", "Allocated capital (₹)"], ["max_alloc_per_trade_pct", "Most in one trade (%)"], ["max_stock_exposure_pct", "Most in one stock (%)"], ["max_sector_exposure_pct", "Most in one sector (%)"], ["max_daily_deploy_pct", "Most traded in a day (% of capital)"]]],
  ["Losses", [["max_risk_per_trade_pct", "Most to lose per trade (%)"], ["max_daily_loss_pct", "Stop for the day after losing (%)"], ["max_daily_drawdown_pct", "Stop after falling from the day's high (%)"], ["max_consecutive_losses", "Stop after losses in a row"]]],
  ["Trades", [["max_open_positions", "Open positions"], ["max_trades_per_day", "Trades a day"], ["cooldown_min", "Wait before re-entering a stock (minutes)"], ["min_net_rr", "Lowest reward per ₹1 risked, after charges"], ["min_turnover_5m", "Lowest turnover per 5 minutes (₹)"], ["max_participation_pct", "Largest share of a candle's volume (%)"]]],
  ["Hours", [["entry_start", "First entry"], ["entry_end", "Last entry"], ["square_off", "Close everything by"]]],
];

export function Risk() {
  const { st, run } = useTerminal(), a = st.account;
  const { data: cfg, reload } = useData<{ limits: Limits }>("/settings");
  const { data: signals } = useData<Signal[]>("/signals?limit=100", st.as_of, st.run_id);
  const [d, setD] = useState<Limits | null>(null), [err, setErr] = useState(""), [saved, setSaved] = useState(false), [confirm, setConfirm] = useState(""), [open, setOpen] = useState<number | null>(null);
  useEffect(() => { if (cfg) setD(cfg.limits); }, [cfg]);
  const set = (k: string, v: number | string | boolean) => { setD({ ...d!, [k]: v }); setSaved(false); };
  const save = async () => { setErr(""); try { await api("/limits", "PUT", d); await reload(); setSaved(true); } catch (e) { setErr((e as Error).message); } };
  return (
    <>
      <div className="grid grid-cols-1 gap-2 xl:grid-cols-[1fr_22rem]">
        <Panel title="Used today"><div className="grid gap-x-8 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
          <Meter label="Daily loss" used={a.day_loss} limit={a.loss_limit} text={`${inr(a.day_loss)} of ${inr(a.loss_limit)}`} /><Meter label="Drawdown" used={a.drawdown} limit={a.drawdown_limit} text={`${inr(a.drawdown)} of ${inr(a.drawdown_limit)}`} /><Meter label="Capital in use" used={a.exposure} limit={a.allocated} text={`${inr(a.exposure)} of ${inr(a.allocated)}`} />
          <Meter label="Trades" used={a.orders_today} limit={a.order_limit} text={`${a.orders_today} of ${a.order_limit}`} /><Meter label="Losses in a row" used={a.losing_streak} limit={a.streak_limit} text={`${a.losing_streak} of ${a.streak_limit}`} /><Meter label="Lost if every stop is hit" used={a.open_risk} limit={a.loss_limit} text={inr(a.open_risk)} />
        </div></Panel>
        <Panel title="Kill switch">
          {st.killed ? <div className="space-y-2"><p>On: {st.kill_reason}. No new trades can open.</p><Field label="Type RESUME to allow trading again">{(id) => <input id={id} className="field" value={confirm} onChange={(e) => setConfirm(e.target.value)} />}</Field><Button kind="main" disabled={confirm !== "RESUME"} onClick={() => run(() => api("/resume", "POST", { confirm })).then(() => setConfirm(""))}>Resume trading</Button></div>
            : <div className="space-y-2"><p className="text-dim">Cancels pending orders and blocks every new trade. It stays on, even after a restart, until you turn it off.</p><Button kind="danger" onClick={() => run(() => api("/kill", "POST", { reason: "Stopped by user" }))}>Stop trading</Button></div>}
        </Panel>
      </div>
      <Panel title="Limits" aside="The risk engine enforces these on every trade. Strategies cannot override them.">
        {d && <div className="space-y-4"><div className="grid gap-x-6 gap-y-5 md:grid-cols-2 xl:grid-cols-4">{GROUPS.map(([g, fs]) => <fieldset key={g} className="space-y-2.5"><legend className="mb-2 font-semibold">{g}</legend>{fs.map(([k, l]) => <Field key={k} label={l}>{(id) => typeof d[k] === "string" ? <input id={id} type="time" className="field" value={d[k] as string} onChange={(e) => set(k, e.target.value)} /> : <NumberInput id={id} value={d[k] as number} onChange={(v) => set(k, v)} />}</Field>)}
          {g === "Hours" && <>{([["allow_short", "Allow short selling"], ["flatten_on_halt", "Close positions when a daily limit is hit"]] as const).map(([k, l]) => <div key={k} className="flex items-center justify-between gap-3 pt-1"><span>{l}</span><Toggle on={d[k] as boolean} label={l} onChange={(v) => set(k, v)} /></div>)}</>}</fieldset>)}</div>
          <Problem>{err}</Problem><div className="flex items-center gap-3"><Button kind="main" onClick={save}>Save limits</Button>{saved && <span role="status">Limits saved</span>}</div></div>}
      </Panel>
      <Panel title="Risk decisions this session" aside="Select a row to see every check" flush>
        {signals?.length ? <table className="grid-table"><thead><tr><th>Time</th><th>Stock</th><th>Side</th><th>Strategy</th><th className="n">Strength</th><th>Decision</th><th>Deciding check</th></tr></thead><tbody>{signals.map((s) => { const bad = s.risk_checks.filter((c) => !c.ok); return [
          <tr key={s.id} className="cursor-pointer hover:bg-raised" onClick={() => setOpen(open === s.id ? null : s.id)}><td><button aria-expanded={open === s.id}>{hm(s.ts)}</button></td><td className="font-semibold">{s.symbol}</td><td><Side side={s.side} /></td><td>{words(s.strategy)}</td><td className="n">{num(s.score)}</td><td>{s.decision === "APPROVED" ? "Approved" : "Rejected"}</td><td className="!whitespace-normal text-dim">{bad[0] ? `${bad[0].name}: ${bad[0].detail}${bad.length > 1 ? `, and ${bad.length - 1} more` : ""}` : `${s.plan.qty} shares, ${inr(s.plan.max_risk)} at risk`}</td></tr>,
          open === s.id && <tr key={`${s.id}d`}><td colSpan={7} className="!whitespace-normal bg-ink"><p className="mb-2">{s.reasons.join(". ")}.</p><ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2 xl:grid-cols-3">{s.risk_checks.map((c) => <li key={c.name}><span className={c.ok ? "text-up" : "text-down"}>{c.ok ? "✓" : "✕"}</span> {c.name} <span className="text-dim">{c.detail}</span></li>)}</ul></td></tr>]; })}</tbody></table> : <Empty>No signals have been checked in this session.</Empty>}
      </Panel>
    </>
  );
}
