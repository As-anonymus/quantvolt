"use client";
import { Regime, useData, useTerminal } from "@/lib/api";
import { num, signed, tone, words } from "@/lib/format";
import { Empty, Panel, Spark } from "@/components/ui";

type Mover = { symbol: string; sector: string; price: number; chg: number; rvol: number; turnover_cr: number };
export type Market = { regime: Regime; indices: { name: string; price: number; chg: number; spark: number[] }[]; breadth: { advancing: number; declining: number; total: number }; sectors: { sector: string; chg: number; stocks: number }[]; gainers: Mover[]; losers: Mover[]; volume: Mover[] };
const SUITS: Record<string, string> = {
  STRONG_BULLISH: "Long momentum, trend and breakout trades are allowed. Mean reversion is off.", WEAK_BULLISH: "Long trend trades are allowed, on a weaker backdrop. Mean reversion is off.",
  STRONG_BEARISH: "Short momentum, trend and breakout trades are allowed. Mean reversion is off.", WEAK_BEARISH: "Short trend trades are allowed, on a weaker backdrop. Mean reversion is off.",
  SIDEWAYS: "Mean reversion, VWAP and confirmed breakouts are allowed. Momentum and trend are off.", HIGH_VOLATILITY: "Only confirmed breakouts are allowed.",
  LOW_VOLATILITY: "Only mean reversion is allowed.", UNCERTAIN: "Signals conflict or the session has just opened. No strategy may trade.",
};

export function Markets() {
  const { st } = useTerminal();
  const { data: m, error } = useData<Market>("/market", st.as_of);
  if (!m) return <Empty>{error || "Loading market data…"}</Empty>;
  const b = m.breadth, max = Math.max(1, ...m.sectors.map((s) => Math.abs(s.chg)));
  return (
    <>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-3">{m.indices.map((i) => <Panel key={i.name}><div className="flex items-end justify-between"><div><div className="text-dim">{i.name === "INDIA VIX" ? "India VIX (expected volatility)" : i.name}</div><div className="text-xl font-semibold">{num(i.price)}</div><div className={i.name === "INDIA VIX" ? "text-dim" : tone(i.chg)}>{signed(i.chg, 2, "%")}</div></div><Spark data={i.spark} w={150} h={44} /></div></Panel>)}</div>
      <div className="grid grid-cols-1 gap-2 xl:grid-cols-[22rem_1fr]">
        <div className="grid grid-cols-1 content-start gap-2">
          <Panel title="Regime"><p className="text-xl font-semibold">{words(m.regime.label)}</p><p className="mt-1 text-dim">{SUITS[m.regime.label]}</p>
            <dl className="mt-3 space-y-1">{[["Trend score (−1 to 1)", num(m.regime.score)], ["Stocks above VWAP", m.regime.above_vwap == null ? "–" : `${num(m.regime.above_vwap * 100, 0)}%`], ["Volatility against normal", m.regime.vol_ratio == null ? "–" : `${num(m.regime.vol_ratio)}x`]].map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-dim">{k}</dt><dd>{v}</dd></div>)}</dl></Panel>
          <Panel title="Breadth" aside={`${b.total} stocks`}><div className="flex h-2 gap-0.5" aria-hidden><div className="rounded-l-full bg-up" style={{ flex: b.advancing }} /><div className="rounded-r-full bg-down" style={{ flex: b.declining }} /></div><div className="mt-2 flex justify-between"><span>▲ {b.advancing} rising</span><span>▼ {b.declining} falling</span></div></Panel>
        </div>
        <Panel title="Sectors" aside={`Average move in ${st.universe}`}>
          <div className="grid grid-cols-2 gap-1 sm:grid-cols-3 2xl:grid-cols-5">{m.sectors.map((s) => <div key={s.sector} className="rounded-sm p-2.5" style={{ background: `color-mix(in oklab, var(--color-${s.chg >= 0 ? "up" : "down"}) ${Math.round((Math.abs(s.chg) / max) * 45)}%, var(--color-raised))` }}><div className="truncate" title={s.sector}>{s.sector}</div><div className="flex items-baseline justify-between"><span className="text-base font-semibold">{signed(s.chg, 2, "%")}</span><span className="text-xs">{s.stocks}</span></div></div>)}</div>
        </Panel>
      </div>
      <div className="grid grid-cols-1 gap-2 lg:grid-cols-3"><Movers title="Top gainers" rows={m.gainers} /><Movers title="Top losers" rows={m.losers} /><Movers title="Unusual volume" rows={m.volume} /></div>
    </>
  );
}
function Movers({ title, rows }: { title: string; rows: Mover[] }) {
  const { go } = useTerminal();
  return <Panel title={title} flush><table className="grid-table"><thead><tr><th>Stock</th><th className="n">Price</th><th className="n">Change</th><th className="n">Volume</th></tr></thead><tbody>{rows.map((r) => <tr key={r.symbol}><td><button className="font-semibold hover:underline" onClick={() => go("chart", r.symbol)}>{r.symbol}</button></td><td className="n">{num(r.price)}</td><td className={`n ${tone(r.chg)}`}>{signed(r.chg, 2, "%")}</td><td className="n">{num(r.rvol, 1)}x</td></tr>)}</tbody></table></Panel>;
}
