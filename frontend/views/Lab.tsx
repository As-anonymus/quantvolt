"use client";
import { useEffect, useState } from "react";
import { api, Metrics, useData, useTerminal } from "@/lib/api";
import { dhm, dmy, exitWhy, inr, num, signed, tone, words } from "@/lib/format";
import { drawdown } from "@/components/charts";
import { Builder, Spec } from "@/components/Builder";
import { Button, Empty, Field, LineChart, NumberInput, Panel, pct, Problem, Stat, Toggle } from "@/components/ui";

type Strat = { name: string; title: string; summary: string; enabled: boolean; params: Record<string, number>; defaults: Record<string, number>; regimes: { long: string[]; short: string[] }; spec: Spec | null };
type Row = { id: number; created_at: number; status: string; request: { sessions: number; from: string; to: string; strategies: string[]; capital: number; slippage_bps: number }; metrics?: Metrics };
type Detail = { id: number; status: string; request: { rules?: Record<string, string>; titles?: Record<string, string>; strategies: Record<string, object>; from: string; to: string; sessions: number; limits: { capital: number } }; result: { error?: string; metrics: Metrics; in_sample: Metrics; out_sample: Metrics; split_ts: number; by_strategy: Record<string, Metrics>; by_regime: Record<string, { trades: number; net: number }>; exits: Record<string, number>; signals: number; rejected_by: Record<string, number>; benchmark_pct: number; equity: { ts: number; equity: number }[] } };
const NAMES: Record<string, string> = { stop_atr: "Stop distance (ATR)", reward_risk: "Target (multiple of risk)", trail_atr: "Trailing stop (ATR, 0 is off)", max_hold_min: "Longest hold (minutes)", min_score: "Minimum strength", rsi_max: "RSI ceiling", adx_min: "Minimum ADX", adx_max: "Maximum ADX", max_vwap_atr: "Furthest from VWAP (ATR)", vol_min: "Minimum volume (x normal)", pad_atr: "Break distance (ATR)", close_strength: "Close strength (0 to 1)", range_atr_max: "Tightest range (ATR)", z_min: "Stretch (standard deviations)", rsi_low: "RSI oversold level", spike_min: "Volume spike (x normal)", rvol_min: "Day volume (x normal)", min_agree: "Parts that must agree", w_momentum: "Weight: momentum", w_trend: "Weight: trend", w_volume: "Weight: volume", w_breakout: "Weight: breakout", w_regime: "Weight: regime", gap_min: "Smallest opening gap (%)", until_min: "Latest entry (minutes after midnight)", squeeze_max: "Band width (x usual)", rs_min: "Lead over NIFTY (%)", early_min: "First half-hour move (%)", day_min: "Move so far today (%)" };

export function Lab() {
  const { st, run } = useTerminal();
  const { data: strats, reload } = useData<Strat[]>("/strategies");
  const { data: tests, reload: reloadTests } = useData<Row[]>("/backtests");
  const [sel, setSel] = useState("confluence"), [draft, setDraft] = useState<Record<string, Record<string, number>>>({}), [chosen, setChosen] = useState<string[]>(["confluence"]);
  const [sessions, setSessions] = useState(60), [slip, setSlip] = useState(3), [capital, setCapital] = useState(st.account.allocated), [open, setOpen] = useState<number | null>(null);
  const [building, setBuilding] = useState<Strat | "new" | null>(null);
  const running = tests?.some((t) => t.status === "RUNNING");
  useEffect(() => { if (!running) return; const t = setInterval(reloadTests, 1000); return () => clearInterval(t); }, [running, reloadTests]);
  const s = strats?.find((x) => x.name === sel), params = s ? draft[sel] ?? s.params : {};
  const save = (x: Strat, enabled: boolean, p: Record<string, number>) => run(async () => { await api(`/strategies/${x.name}`, "PUT", { enabled, params: p }); await reload(); });
  const test = async (strategies: Record<string, object>) => { const r = await api<{ id: number }>("/backtests", "POST", { strategies, sessions, capital, slippage_bps: slip }); setOpen(r.id); await reloadTests(); };
  const start = () => run(() => test(Object.fromEntries(chosen.map((n) => [n, draft[n] ?? strats!.find((x) => x.name === n)!.params]))));
  const forget = (name: string) => setDraft((d) => Object.fromEntries(Object.entries(d).filter(([k]) => k !== name)));
  const saved = async (name: string, andTest: boolean) => { forget(name); await reload(); setSel(name); setChosen([name]); setBuilding(null); if (andTest) await test({ [name]: {} }); };
  const remove = (x: Strat) => { if (confirm(`Delete "${x.title}"? Its past trades and backtests are kept.`)) run(async () => { await api(`/strategies/${x.name}`, "DELETE"); setSel("confluence"); setChosen(chosen.filter((n) => n !== x.name)); forget(x.name); await reload(); }); };
  const shown = open ?? tests?.[0]?.id, status = tests?.find((t) => t.id === shown)?.status;
  return (
    <>
      {building && <Builder key={building === "new" ? "new" : building.name} edit={building === "new" ? undefined : { name: building.name, enabled: building.enabled, spec: { ...building.spec!, exits: building.params } }} busy={!!running} onClose={() => setBuilding(null)} onSaved={saved} />}
      <div className="grid grid-cols-1 gap-2 xl:grid-cols-[1fr_24rem]">
        <Panel title="Strategies" aside={<span className="flex flex-wrap items-center gap-3">The switch turns a strategy on for replay and paper trading{building !== "new" && <Button kind="main" onClick={() => setBuilding("new")}>Create strategy</Button>}</span>} flush>
          <table className="grid-table"><thead><tr><th>On</th><th>Strategy</th><th>What it looks for</th><th>Backtest</th></tr></thead><tbody>{strats?.map((x) => <tr key={x.name} className={sel === x.name ? "bg-raised" : ""}><td><Toggle on={x.enabled} label={`Turn ${x.title} on or off`} onChange={(v) => save(x, v, x.params)} /></td><td><button className="font-semibold hover:underline" onClick={() => setSel(x.name)}>{x.title}</button>{x.spec && <span className="ml-2 text-xs text-act">Yours</span>}</td><td className="!whitespace-normal text-dim">{x.summary}</td><td><input type="checkbox" aria-label={`Include ${x.title} in the backtest`} checked={chosen.includes(x.name)} onChange={(e) => setChosen(e.target.checked ? [...chosen, x.name] : chosen.filter((n) => n !== x.name))} /></td></tr>)}</tbody></table>
        </Panel>
        {s && <Panel title={`${s.title} settings`} aside={`Allowed in: ${[...new Set([...s.regimes.long, ...s.regimes.short])].map((r) => words(r).toLowerCase()).join(", ")}`}>
          <div className="grid grid-cols-2 gap-x-3 gap-y-2">{Object.keys(s.defaults).map((k) => <Field key={k} label={NAMES[k] ?? words(k)}>{(id) => <NumberInput id={id} value={params[k]} onChange={(v) => setDraft({ ...draft, [sel]: { ...params, [k]: v } })} />}</Field>)}</div>
          <div className="mt-3 flex gap-2"><Button kind="main" disabled={!draft[sel]} onClick={() => save(s, s.enabled, params)}>Save settings</Button><Button onClick={() => setDraft({ ...draft, [sel]: s.defaults })}>Reset to defaults</Button></div>
          {s.spec && <div className="mt-3 flex gap-2 border-t border-line pt-3"><Button onClick={() => { setBuilding(s); scrollTo({ top: 0, behavior: "smooth" }); }}>Edit conditions</Button><Button kind="danger" onClick={() => remove(s)}>Delete</Button></div>}
        </Panel>}
      </div>
      <Panel title="Run a backtest">
        <div className="flex flex-wrap items-end gap-3">
          <div className="w-32"><Field label="Sessions">{(id) => <NumberInput id={id} value={sessions} onChange={setSessions} step="1" />}</Field></div>
          <div className="w-36"><Field label="Capital (₹)">{(id) => <NumberInput id={id} value={capital} onChange={setCapital} />}</Field></div>
          <div className="w-40"><Field label="Slippage (0.01% steps)">{(id) => <NumberInput id={id} value={slip} onChange={setSlip} />}</Field></div>
          <Button kind="main" disabled={!chosen.length || running} onClick={start}>{running ? "Running…" : `Test ${chosen.length} ${chosen.length === 1 ? "strategy" : "strategies"}`}</Button>
          <p className="max-w-xl flex-1 text-xs text-dim">Uses your risk limits, Groww&apos;s charges and next-candle fills. The stock list is {st.universe} as it stands today, so results are slightly flattered by survivorship. Changing settings until a test looks good usually fits noise.</p>
        </div>
      </Panel>
      {shown && <Report key={`${shown}${status}`} id={shown} />}
      <div className="grid grid-cols-1 gap-2 xl:grid-cols-2">
        <Panel title="Past backtests" flush>{tests?.length ? <table className="grid-table"><thead><tr><th>Run</th><th>Strategies</th><th className="n">Sessions</th><th className="n">Trades</th><th className="n">Net</th><th className="n">Profit factor</th></tr></thead><tbody>{tests.map((t) => <tr key={t.id} className={t.id === shown ? "bg-raised" : ""}><td><button className="hover:underline" onClick={() => setOpen(t.id)}>{dhm(t.created_at)}</button></td><td className="!whitespace-normal">{t.request.strategies.map(words).join(", ")}</td><td className="n">{t.request.sessions}</td><td className="n">{t.metrics?.trades ?? words(t.status)}</td><td className={`n ${tone(t.metrics?.net)}`}>{signed(t.metrics?.net, 0, "₹")}</td><td className="n">{num(t.metrics?.profit_factor)}</td></tr>)}</tbody></table> : <Empty>No backtests yet.</Empty>}</Panel>
        <Compare refresh={status} />
      </div>
    </>
  );
}

const ROWS: [string, (m: Metrics) => React.ReactNode][] = [["Trades", (m) => m.trades], ["Net result", (m) => <span className={tone(m.net)}>{signed(m.net, 0, "₹")}</span>], ["Before charges", (m) => signed(m.gross, 0, "₹")], ["Charges", (m) => inr(m.costs)], ["Win rate", (m) => pct(m.win_rate)], ["Profit factor", (m) => num(m.profit_factor)], ["Average per trade", (m) => signed(m.expectancy, 0, "₹")], ["Average win", (m) => inr(m.avg_win)], ["Average loss", (m) => inr(m.avg_loss)], ["Sharpe ratio", (m) => num(m.sharpe)], ["Sortino ratio", (m) => num(m.sortino)], ["Largest drawdown", (m) => pct(m.max_drawdown_pct)], ["Most losses in a row", (m) => m.max_consecutive_losses]];

function Report({ id }: { id: number }) {
  const { data: d, error } = useData<Detail>(`/backtests/${id}`);
  if (!d || d.status === "RUNNING") return <Panel title="Backtest report"><Empty>{error || "Running the backtest…"}</Empty></Panel>;
  if (d.status === "FAILED") return <Problem>The backtest failed: {d.result.error}</Problem>;
  const r = d.result, m = r.metrics, name = (k: string) => d.request.titles?.[k] ?? words(k);
  const verdict = m.trades < 30 ? `Only ${m.trades} trades, which is too few to draw a conclusion.` : m.net <= 0 ? (m.gross > 0 ? "Profitable before charges, but charges turned it into a loss. Not ready for real money." : "Lost money even before charges. Not ready for real money.") : (r.out_sample.net ?? 0) <= 0 ? "Profitable overall, but it lost money in the later, held-back period. Treat it as unproven." : "Profitable in both periods. Confirm it with paper trading before trusting it.";
  return (
    <Panel title={`Backtest: ${Object.keys(d.request.strategies).map(name).join(", ")}`} aside={`${dmy(d.request.from)} to ${dmy(d.request.to)}, simulated`}>
      <p className="mb-3 text-[15px] font-semibold">{verdict}</p>
      {Object.entries(d.request.rules ?? {}).map(([k, v]) => <p key={k} className="mb-3 max-w-4xl text-dim"><span className="font-semibold text-text">{name(k)}:</span> {v}</p>)}
      <div className="-mx-3 mb-3 grid grid-cols-2 border-y border-line sm:grid-cols-4 lg:grid-cols-7">
        <Stat label="Net result" value={signed(m.net, 0, "₹")} className={tone(m.net)} sub={signed(m.return_pct, 1, "%")} /><Stat label="Before charges" value={signed(m.gross, 0, "₹")} sub="After slippage" /><Stat label="Charges" value={inr(m.costs)} sub={m.trades ? `${inr(m.costs / m.trades)} a trade` : ""} /><Stat label="Trades" value={m.trades} sub={`${num(r.signals, 0)} signals seen`} /><Stat label="Win rate" value={pct(m.win_rate)} /><Stat label="Largest drawdown" value={pct(m.max_drawdown_pct)} /><Stat label="NIFTY 50" value={signed(r.benchmark_pct, 1, "%")} sub="Same period, held" />
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1.3fr_1fr]">
        <div className="space-y-5"><LineChart label="Equity at each close" base={d.request.limits.capital} fmt={(v) => inr(v)} h={220} points={r.equity.map((e) => ({ x: dmy(e.ts), y: e.equity }))} />
          <LineChart label="Fall from the highest close so far" color="down" base={0} fmt={(v) => inr(v)} h={90} points={drawdown(r.equity, d.request.limits.capital).map((e) => ({ x: dmy(e.ts), y: e.equity }))} />
          <div className="overflow-x-auto"><table className="grid-table"><thead><tr><th>By strategy</th><th className="n">Trades</th><th className="n">Before charges</th><th className="n">Net</th><th className="n">Win rate</th><th className="n">Profit factor</th></tr></thead><tbody>{Object.entries(r.by_strategy).map(([k, x]) => <tr key={k}><td>{name(k)}</td><td className="n">{x.trades}</td><td className="n">{signed(x.gross, 0, "₹")}</td><td className={`n ${tone(x.net)}`}>{signed(x.net, 0, "₹")}</td><td className="n">{pct(x.win_rate)}</td><td className="n">{num(x.profit_factor)}</td></tr>)}</tbody></table></div>
          <div className="overflow-x-auto"><table className="grid-table"><thead><tr><th>By market regime</th><th className="n">Trades</th><th className="n">Net</th></tr></thead><tbody>{Object.entries(r.by_regime).map(([k, x]) => <tr key={k}><td>{words(k)}</td><td className="n">{x.trades}</td><td className={`n ${tone(x.net)}`}>{signed(x.net, 0, "₹")}</td></tr>)}</tbody></table></div></div>
        <div className="space-y-5"><div className="overflow-x-auto"><table className="grid-table"><thead><tr><th>Measure</th><th className="n">First 70%</th><th className="n">Last 30%</th><th className="n">All</th></tr></thead><tbody>{ROWS.map(([n, f]) => <tr key={n}><td className="text-dim">{n}</td><td className="n">{f(r.in_sample)}</td><td className="n">{f(r.out_sample)}</td><td className="n">{f(m)}</td></tr>)}</tbody></table></div>
          <div><h3 className="mb-1 font-semibold">Why signals were rejected</h3><p className="text-dim">{Object.entries(r.rejected_by).slice(0, 6).map(([k, v]) => `${k} (${num(v, 0)})`).join(", ") || "None"}</p></div>
          <div><h3 className="mb-1 font-semibold">How trades closed</h3><p className="text-dim">{Object.entries(r.exits).map(([k, v]) => `${exitWhy(k)} (${v})`).join(", ") || "None"}</p></div></div>
      </div>
      <p className="mt-4 text-xs text-dim">A backtest shows how rules would have behaved on past data. It does not show that they will make money.</p>
    </Panel>
  );
}

function Compare({ refresh }: { refresh?: string }) {
  const { st } = useTerminal();
  const { data } = useData<Record<string, Metrics | null>>("/performance", st.account.trades, st.env, refresh);
  const cols = ["BACKTEST", "REPLAY", "DELAYED", "PAPER", "LIVE"], HEAD: Record<string, string> = { DELAYED: "Delayed paper", PAPER: "Live paper", LIVE: "Real money" };
  return <Panel title="Results by environment" aside="Never mixed together" flush><table className="grid-table"><thead><tr><th>Measure</th>{cols.map((c) => <th key={c} className="n">{HEAD[c] ?? words(c)}</th>)}</tr></thead><tbody>{ROWS.map(([n, f]) => <tr key={n}><td className="text-dim">{n}</td>{cols.map((c) => <td key={c} className="n">{data?.[c] ? f(data[c]!) : <span className="text-dim">–</span>}</td>)}</tr>)}</tbody></table><p className="px-3 py-2 text-xs text-dim">The backtest column is your latest run. Delayed paper fills use older prices, so expect them to differ from live paper. Real money stays empty because live orders are not built.</p></Panel>;
}
