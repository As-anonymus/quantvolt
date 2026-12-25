"use client";
import { Opp, Position, useTerminal } from "@/lib/api";
import { inr, num, signed } from "@/lib/format";
import { Empty } from "./ui";

export const drawdown = (eq: { ts: number; equity: number }[], start: number) => { let top = start; return eq.map((e) => { top = Math.max(top, e.equity); return { ts: e.ts, equity: e.equity - top }; }); };

const TINTS = ["#f79a1c", "#c97b1b", "#e3bd8b", "#93612a", "#b8a48e", "#5e4a38"];

/** Share of a whole. Five named slices at most, the rest folded into "Other", every value in the list beside it. */
export function Donut({ rows, fmt, centre, idle = 0 }: { rows: [string, number][]; fmt: (v: number) => string; centre: string; idle?: number }) {
  const sorted = rows.filter((r) => r[1] > 0).sort((a, b) => b[1] - a[1]), rest = sorted.slice(5).reduce((s, r) => s + r[1], 0);
  const named: [string, number][] = rest > 0 ? [...sorted.slice(0, 5), [`Other (${sorted.length - 5})`, rest]] : sorted;
  const parts: [string, number][] = idle > 0 ? [...named, ["Not in use", idle]] : named, tint = (i: number) => (idle > 0 && i === parts.length - 1 ? "#352e2a" : TINTS[i]), total = parts.reduce((s, r) => s + r[1], 0);
  if (!total) return <Empty>Nothing to show for this candle.</Empty>;
  const R = 40, C = 2 * Math.PI * R; let at = 0;
  return (
    <div className="flex h-full flex-wrap items-center justify-center gap-x-6 gap-y-3">
      <svg viewBox="0 0 120 120" className="w-44 shrink-0" role="img" aria-label={`${centre} by sector. Largest: ${parts[0][0]}, ${num((parts[0][1] / total) * 100, 0)}%`}>
        {parts.map(([k, v], i) => { const f = v / total, off = at; at += f; return <circle key={k} cx="60" cy="60" r={R} fill="none" stroke={tint(i)} strokeWidth="24" strokeDasharray={`${Math.max(0.5, f * C - (parts.length > 1 ? 1.5 : 0))} ${C}`} strokeDashoffset={-off * C} transform="rotate(-90 60 60)"><title>{`${k}: ${fmt(v)}, ${num(f * 100, 0)}%`}</title></circle>; })}
        <text x="60" y="58" textAnchor="middle" fill="var(--color-text)" fontSize="10" fontWeight="600">{fmt(total)}</text><text x="60" y="69" textAnchor="middle" fill="var(--color-dim)" fontSize="6.5">{centre}</text>
      </svg>
      <ul className="min-w-44 flex-1 space-y-1">{parts.map(([k, v], i) => <li key={k} className="flex items-center gap-2"><span className="h-2.5 w-2.5 shrink-0 rounded-[2px]" style={{ background: tint(i) }} /><span className="min-w-0 flex-1 truncate text-dim" title={k}>{k}</span><span>{fmt(v)}</span><span className="w-9 text-right text-dim">{num((v / total) * 100, 0)}%</span></li>)}</ul>
    </div>
  );
}

/** How closed trades add up to today's result: each bar starts where the last one ended. */
export function Waterfall({ trades }: { trades: { id: number; symbol: string; net: number }[] }) {
  const shown = trades.slice(-9), before = trades.slice(0, -9).reduce((s, t) => s + t.net, 0), total = trades.reduce((s, t) => s + t.net, 0);
  let run = 0;
  const bars = [...(before ? [{ k: `Earlier (${trades.length - 9})`, v: before }] : []), ...shown.map((t) => ({ k: t.symbol, v: t.net }))].map((b) => { const from = run; run += b.v; return { ...b, from, to: run }; });
  const all = [...bars, { k: "Net today", v: total, from: 0, to: total }], lo = Math.min(0, ...all.map((b) => Math.min(b.from, b.to))), hi = Math.max(0, ...all.map((b) => Math.max(b.from, b.to))), p = (v: number) => ((v - lo) / (hi - lo || 1)) * 100;
  return <Bars rows={all.map((b, i) => ({ k: b.k, v: b.v, text: signed(b.v, 0, "₹"), left: p(Math.min(b.from, b.to)), width: Math.abs(p(b.to) - p(b.from)), strong: i === all.length - 1 }))} zero={p(0)} />;
}

/** Average move per sector, around zero. */
export function SectorMoves({ rows }: { rows: { sector: string; chg: number }[] }) {
  const pick = rows.length > 10 ? [...rows.slice(0, 5), ...rows.slice(-5)] : rows, m = Math.max(0.1, ...pick.map((r) => Math.abs(r.chg)));
  return <Bars rows={pick.map((r) => ({ k: r.sector, v: r.chg, text: signed(r.chg, 2, "%"), left: r.chg >= 0 ? 50 : 50 - (Math.abs(r.chg) / m) * 50, width: (Math.abs(r.chg) / m) * 50 }))} zero={50} />;
}
const Bars = ({ rows, zero }: { rows: { k: string; v: number; text: string; left: number; width: number; strong?: boolean }[]; zero: number }) => (
  <ul className="space-y-1.5">{rows.map((b, i) => <li key={i} className={`grid grid-cols-[9rem_1fr_4rem] items-center gap-2 ${b.strong ? "border-t border-line pt-1.5 font-semibold" : ""}`}><span className={`truncate ${b.strong ? "" : "text-dim"}`} title={b.k}>{b.k}</span><span className="relative h-4"><span className="absolute inset-y-[-3px] w-px bg-line" style={{ left: `${zero}%` }} /><span className={`absolute inset-y-0 rounded-[2px] ${b.v >= 0 ? "bg-up" : "bg-down"}`} style={{ left: `${b.left}%`, width: `max(2px, ${b.width}%)` }} /></span><span className="text-right">{b.text}</span></li>)}</ul>
);

/** Every stock as one cell, grouped by sector, coloured by today's move. */
export function HeatMap({ opps }: { opps: Opp[] }) {
  const { go } = useTerminal();
  const many = opps.length > 120;  // names no longer fit, so they move to the tooltip
  const cells = [...opps].sort((a, b) => a.sector.localeCompare(b.sector) || b.chg - a.chg);
  return (
    <div>
      <div className={`grid gap-0.5 ${many ? "grid-cols-[repeat(auto-fill,minmax(1.55rem,1fr))]" : "grid-cols-[repeat(auto-fill,minmax(2.5rem,1fr))]"}`}>{cells.map((o) => <button key={o.symbol} onClick={() => go("chart", o.symbol)} title={`${o.symbol}, ${o.sector}: ${signed(o.chg, 2, "%")}`} aria-label={`${o.symbol} ${signed(o.chg, 2, "%")}`} className={`overflow-hidden rounded-[2px] leading-none hover:outline hover:outline-act ${many ? "h-[1.15rem] text-[8px]" : "h-7 px-0.5 text-[9px]"}`} style={{ background: `color-mix(in oklab, var(--color-${o.chg >= 0 ? "up" : "down"}) ${Math.round(Math.min(1, Math.abs(o.chg) / 3) * 70)}%, #2a2624)` }}>{!many && <span className="block truncate pb-0.5">{o.symbol}</span>}<span className="block">{signed(o.chg, 1)}</span></button>)}</div>
      <div className="mt-2 flex items-center justify-between text-xs text-dim"><span>{many ? "Change in %, grouped by sector. Point at a cell for its name." : "Grouped by sector. Select a stock for its chart."}</span><span className="flex items-center gap-1.5">−3%<span className="h-2 w-24 rounded-[2px]" style={{ background: "linear-gradient(90deg in oklab, color-mix(in oklab, var(--color-down) 70%, #2a2624), #2a2624, color-mix(in oklab, var(--color-up) 70%, #2a2624))" }} />+3%</span></div>
    </div>
  );
}

export function Allocation({ positions, opps, free }: { positions: Position[]; opps: Opp[]; free: number }) {
  const sum = (rows: [string, number][]) => Object.entries(rows.reduce<Record<string, number>>((m, [k, v]) => ({ ...m, [k]: (m[k] ?? 0) + v }), {}));
  return positions.length ? <Donut centre="allocated capital" fmt={(v) => inr(v)} rows={sum(positions.map((p) => [p.sector, p.qty * p.last]))} idle={Math.max(0, free)} />
    : <Donut centre="turnover" fmt={(v) => `₹${num(v, 0)} cr`} rows={sum(opps.map((o) => [o.sector, o.turnover_cr]))} />;
}
