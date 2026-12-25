"use client";
import { useState } from "react";
import { Opp, useData, useTerminal } from "@/lib/api";
import { hm, inr, num, signed, tone, words } from "@/lib/format";
import { Allocation, drawdown, HeatMap, SectorMoves, Waterfall } from "@/components/charts";
import { Empty, LineChart, Meter, Panel, pct, Problem, Side, Stat, Tabs } from "@/components/ui";
import type { Market } from "./Markets";
import { ClosedTrades, Positions, Trade } from "./Portfolio";

type Curve = "equity" | "drawdown" | "nifty";
type List = "positions" | "signals" | "closed";

export function Dashboard() {
  const { st, go } = useTerminal(), a = st.account;
  const { data: opps, error } = useData<Opp[]>("/opportunities", st.as_of, st.strategies.length);
  const { data: eq } = useData<{ ts: number; equity: number }[]>("/equity", st.as_of, st.run_id);
  const { data: m } = useData<Market>("/market", st.as_of);
  const { data: trades } = useData<Trade[]>("/trades", st.account.trades, st.run_id);
  const [curve, setCurve] = useState<Curve | null>(null), [list, setList] = useState<List | null>(null);
  const active = opps?.filter((o) => o.action !== "NO TRADE") ?? [], signals = active.length ? active : (opps ?? []).slice(0, 8);
  const session = (eq?.length ?? 0) > 1, c = curve ?? (session ? "equity" : "nifty"), l = list ?? (st.positions.length ? "positions" : "signals");
  const nifty = m?.indices.find((i) => i.name === "NIFTY 50"), open = Math.floor(((st.as_of ?? 0) + 19800) / 86400) * 86400 - 19800 + 33300;
  const done = [...(trades ?? [])].reverse();
  return (
    <>
      <div className="grid grid-cols-2 divide-line rounded-sm border border-line bg-panel sm:grid-cols-4 xl:grid-cols-8 xl:divide-x">
        <Stat label="Allocated capital" value={inr(a.allocated)} sub="Simulated" />
        <Stat label="Available to trade" value={inr(a.available)} sub={`${inr(a.exposure)} in use`} />
        <Stat label="Realised today, net" value={signed(a.realised, 0, "₹")} className={tone(a.realised)} sub={`After ${inr(a.costs)} charges`} />
        <Stat label="Unrealised" value={signed(a.unrealised, 0, "₹")} className={tone(a.unrealised)} sub="Before charges" />
        <Stat label="Closed trades" value={a.trades} sub={`${st.positions.length} open, ${st.pending.length} pending`} />
        <Stat label="Win rate" value={pct(a.win_rate)} sub={a.trades < 30 ? "Too few trades to judge" : "This session"} />
        <Stat label="Drawdown today" value={inr(a.drawdown)} sub={`Limit ${inr(a.drawdown_limit)}`} />
        <Stat label="Algorithm" value={st.killed ? "Stopped" : st.halted ? "Halted" : st.env === "ANALYSIS" ? "Watching" : "Running"} sub={`${st.strategies.length} strategies on`} />
      </div>
      <Problem>{error}</Problem>
      <div className="grid grid-cols-1 gap-2 xl:grid-cols-[2fr_1fr]">
        <Panel title={{ equity: "Equity curve", drawdown: "Drawdown", nifty: "NIFTY 50 today" }[c]} aside={<Tabs<Curve> label="Curve" at={c} onChange={setCurve} tabs={[["equity", "Equity"], ["drawdown", "Drawdown"], ["nifty", "NIFTY 50"]]} />}>
          {c === "nifty" ? nifty ? <LineChart h={230} label="NIFTY 50, 5-minute closes. The dashed line is the previous close." base={nifty.price / (1 + nifty.chg / 100)} fmt={(v) => num(v)} points={nifty.spark.map((y, i) => ({ x: hm(open + i * 300), y }))} /> : <Empty>Loading…</Empty>
            : !session ? <Empty>This fills in during a replay or paper session.</Empty>
            : c === "equity" ? <LineChart h={230} label="Simulated equity. The dashed line is your starting capital." base={a.allocated} fmt={(v) => inr(v)} points={eq!.map((e) => ({ x: hm(e.ts), y: e.equity }))} />
            : <LineChart h={230} color="down" label="Fall from the session's highest equity" base={0} fmt={(v) => inr(v)} points={drawdown(eq!, a.allocated).map((e) => ({ x: hm(e.ts), y: e.equity }))} />}
        </Panel>
        <Panel title="Risk and regime" aside={<button className="hover:text-act" onClick={() => go("risk")}>Open risk</button>}>
          {st.regime && <div className="mb-4"><p className="text-xl font-semibold text-act">{words(st.regime.label)}</p><p className="mt-0.5 text-dim">{st.regime.above_vwap != null && `${num(st.regime.above_vwap * 100, 0)}% of stocks are above VWAP. `}{st.regime.vol_ratio != null && `Volatility is ${num(st.regime.vol_ratio, 1)}x normal.`}</p></div>}
          <div className="space-y-3.5">
            <Meter label="Daily loss" used={a.day_loss} limit={a.loss_limit} text={`${inr(a.day_loss)} of ${inr(a.loss_limit)}`} />
            <Meter label="Drawdown" used={a.drawdown} limit={a.drawdown_limit} text={`${inr(a.drawdown)} of ${inr(a.drawdown_limit)}`} />
            <Meter label="Trades" used={a.orders_today} limit={a.order_limit} text={`${a.orders_today} of ${a.order_limit}`} />
            <Meter label="Losses in a row" used={a.losing_streak} limit={a.streak_limit} text={`${a.losing_streak} of ${a.streak_limit}`} />
          </div>
        </Panel>
      </div>
      <div className="grid grid-cols-1 gap-2 lg:grid-cols-2 xl:grid-cols-3">
        {done.length ? <Panel title="Profit and loss waterfall" aside="Each closed trade, after charges"><Waterfall trades={done} /></Panel>
          : <Panel title="Sector moves" aside="Strongest and weakest">{m ? <SectorMoves rows={m.sectors} /> : <Empty>Loading…</Empty>}</Panel>}
        <Panel title={st.positions.length ? "Capital by sector" : "Turnover by sector"} aside={st.positions.length ? "Open positions" : "Latest 5-minute candle"}><Allocation positions={st.positions} opps={opps ?? []} free={a.allocated - a.exposure} /></Panel>
        <Panel title="Stock heat map" aside="Change today" className="lg:col-span-2 xl:col-span-1">{opps ? <HeatMap opps={opps} /> : <Empty>Loading…</Empty>}</Panel>
      </div>
      <Panel flush className="min-h-52 shrink-0" title={<Tabs<List> label="Trading activity" at={l} onChange={setList} tabs={[["positions", `Positions (${st.positions.length})`], ["signals", active.length ? `Signals (${active.length})` : "Closest to a signal"], ["closed", `Closed trades (${done.length})`]]} />} aside={<button className="hover:text-act" onClick={() => go(l === "signals" ? "scanner" : "portfolio")}>{l === "signals" ? "Open scanner" : "Open portfolio"}</button>}>
        {l === "positions" ? <Positions /> : l === "closed" ? <ClosedTrades trades={trades} /> : <>
          {opps && !active.length && <p className="px-3 pb-2 text-dim">No strategy has a trade on this candle. These are the strongest readings, not recommendations.</p>}
          <table className="grid-table"><thead><tr><th>Stock</th><th>Signal</th><th>Strategy</th><th className="n">Strength</th><th className="n">Price</th><th className="n">Change</th><th className="n">Stop</th><th className="n">Target</th><th className="n">Net R:R</th><th>Why</th></tr></thead>
            <tbody>{signals.map((o) => <tr key={o.symbol}><td><button className="font-semibold hover:text-act" onClick={() => go("chart", o.symbol)}>{o.symbol}</button></td><td>{o.action === "NO TRADE" ? <span className="text-dim">{o.allowed ? "No trade" : "Off in regime"}</span> : <Side side={o.action} />}</td><td>{o.strategy_title}</td><td className="n text-act">{num(o.score)}</td><td className="n">{num(o.price)}</td><td className={`n ${tone(o.chg)}`}>{signed(o.chg, 2, "%")}</td><td className="n">{num(o.stop)}</td><td className="n">{num(o.target)}</td><td className="n">{num(o.net_rr)}</td><td className="!whitespace-normal min-w-72 text-dim">{o.reasons.slice(0, 2).join(". ")}.</td></tr>)}</tbody></table></>}
      </Panel>
    </>
  );
}
