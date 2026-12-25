"use client";
import { useMemo, useState } from "react";
import { Opp, useData, useTerminal } from "@/lib/api";
import { hm, num, signed, tone } from "@/lib/format";
import { Empty, Field, Panel, Side } from "@/components/ui";
import { OppCard } from "@/components/OppCard";

type Key = "score" | "chg" | "rvol" | "rs" | "rsi" | "symbol" | "turnover_cr";
export function Scanner() {
  const { st } = useTerminal();
  const { data, error } = useData<Opp[]>("/opportunities", st.as_of, st.strategies.length);
  const [f, setF] = useState({ q: "", sector: "", strategy: "", bias: "", tag: "", price: "", liquid: true }), [sort, setSort] = useState<[Key, number]>(["score", -1]), [pick, setPick] = useState("");
  const uniq = (g: (o: Opp) => string[]) => [...new Set((data ?? []).flatMap(g))].sort();
  const rows = useMemo(() => (data ?? []).filter((o) => (!f.q || o.symbol.includes(f.q.toUpperCase())) && (!f.sector || o.sector === f.sector) && (!f.strategy || o.strategy_title === f.strategy) && (!f.bias || (f.bias === "signal" ? o.action !== "NO TRADE" : o.bias === f.bias)) && (!f.tag || o.tags.includes(f.tag)) && (!f.liquid || o.liquid) && (!f.price || (() => { const [a, b] = f.price.split("-").map(Number); return o.price >= a && o.price < b; })()))
    .sort((a, b) => { const x = a[sort[0]] ?? -1e9, y = b[sort[0]] ?? -1e9; return Number(b.action !== "NO TRADE") - Number(a.action !== "NO TRADE") || (sort[0] === "score" ? Number(b.allowed) - Number(a.allowed) : 0) || (x < y ? -1 : x > y ? 1 : 0) * sort[1]; }), [data, f, sort]);
  const sel = rows.find((o) => o.symbol === pick) ?? rows[0];
  const S = ({ k, all, opts }: { k: "sector" | "strategy" | "bias" | "tag" | "price"; all: string; opts: [string, string][] }) => <select aria-label={all} className="field !w-auto max-w-44" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}><option value="">{all}</option>{opts.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>;
  const H = ({ k, children, n = true }: { k: Key; children: string; n?: boolean }) => <th className={n ? "n" : ""} aria-sort={sort[0] === k ? (sort[1] > 0 ? "ascending" : "descending") : undefined}><button className="hover:text-text" onClick={() => setSort([k, sort[0] === k ? -sort[1] : -1])}>{children}{sort[0] === k && (sort[1] > 0 ? " ↑" : " ↓")}</button></th>;
  return (
    <div className="grid grid-cols-1 min-h-0 flex-1 gap-2 xl:grid-cols-[1fr_22rem]">
      <Panel flush className="xl:min-h-0" title={<span>Scanner <span className="font-normal text-dim">{rows.length} of {data?.length ?? 0} stocks</span></span>} aside={data?.[0] && `Candle closed ${hm(data[0].ts + 300)}`}>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-2">
          <input aria-label="Find a stock" placeholder="Find a stock" className="field !w-32" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <S k="bias" all="Any direction" opts={[["signal", "Active signals"], ["LONG", "Long bias"], ["SHORT", "Short bias"]]} />
          <S k="tag" all="Any condition" opts={uniq((o) => o.tags).map((t) => [t, t])} /><S k="sector" all="All sectors" opts={uniq((o) => [o.sector]).map((t) => [t, t])} />
          <S k="strategy" all="All strategies" opts={uniq((o) => [o.strategy_title]).map((t) => [t, t])} /><S k="price" all="Any price" opts={[["0-500", "Under ₹500"], ["500-2000", "₹500–2,000"], ["2000-5000", "₹2,000–5,000"], ["5000-9999999", "Over ₹5,000"]]} />
          <label className="flex items-center gap-1.5"><input type="checkbox" checked={f.liquid} onChange={(e) => setF({ ...f, liquid: e.target.checked })} />Liquid only</label>
        </div>
        {error && <Empty>{error}</Empty>}
        <table className="grid-table"><thead><tr><H k="symbol" n={false}>Stock</H><th>Signal</th><th>Strategy</th><H k="score">Strength</H><th className="n">Price</th><H k="chg">Change</H><H k="rs">vs NIFTY</H><H k="rvol">Day volume</H><H k="rsi">RSI</H><th>Trend</th><th className="n">Stop</th><th className="n">Target</th><th className="n">Net R:R</th><th>Conditions</th></tr></thead>
          <tbody>{rows.map((o) => <tr key={o.symbol} onClick={() => setPick(o.symbol)} className={`cursor-pointer hover:bg-raised ${sel?.symbol === o.symbol ? "bg-raised" : ""}`}>
            <td><button className="font-semibold">{o.symbol}</button></td><td>{o.action === "NO TRADE" ? <span className="text-dim">{o.allowed ? "No trade" : "Off in regime"}</span> : <Side side={o.action} />}</td><td>{o.strategy_title}</td><td className="n">{num(o.score)}</td><td className="n">{num(o.price)}</td><td className={`n ${tone(o.chg)}`}>{signed(o.chg, 2, "%")}</td><td className={`n ${tone(o.rs)}`}>{signed(o.rs)}</td><td className="n">{num(o.rvol, 1)}x</td><td className="n">{num(o.rsi, 0)}</td><td>{{ UP: "▲ Up", DOWN: "▼ Down", MIXED: "Mixed" }[o.trend]}</td><td className="n">{num(o.stop)}</td><td className="n">{num(o.target)}</td><td className="n">{num(o.net_rr)}</td><td className="text-dim">{o.tags.join(", ")}</td></tr>)}</tbody></table>
        {data && !rows.length && <Empty>No stock matches these filters.</Empty>}
      </Panel>
      {sel && <aside className="space-y-2"><OppCard o={sel} />
        <Panel title="What feeds the confluence score"><div className="space-y-2.5">{Object.entries(sel.parts).map(([k, v]) => <div key={k}><div className="mb-1 flex justify-between"><span className="capitalize text-dim">{k}</span><span>{signed(v)}</span></div><div className="relative h-1.5 rounded-full bg-raised"><span className="absolute inset-y-0 left-1/2 w-px bg-dim" /><span className={`absolute inset-y-0 rounded-full ${v >= 0 ? "bg-up" : "bg-down"}`} style={v >= 0 ? { left: "50%", width: `${v * 50}%` } : { right: "50%", width: `${-v * 50}%` }} /></div></div>)}</div></Panel>
        <p className="px-1 text-xs text-dim">Strength is a rule-based reading, not a probability of profit. Expected holding time is up to {sel.hold_min} minutes.</p></aside>}
    </div>
  );
}
