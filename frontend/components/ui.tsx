"use client";
import { ReactNode, useId, useState } from "react";
import { num } from "@/lib/format";

export function Panel({ title, aside, children, className = "", flush = false }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={`flex min-w-0 flex-col rounded-sm border border-line bg-panel ${className}`}>
      {title && <header className="flex min-h-10 flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 pt-2 pb-1"><h2 className="text-[15px] font-semibold">{title}</h2>{aside && <div className="text-xs text-dim">{aside}</div>}</header>}
      <div className={`min-h-0 flex-1 ${flush ? "overflow-auto" : "overflow-x-auto p-3"}`}>{children}</div>
    </section>
  );
}

export function Button({ kind = "plain", className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "plain" | "main" | "danger" | "quiet" }) {
  const k = { plain: "border-line bg-raised hover:border-dim", main: "border-act bg-act text-ink font-semibold hover:brightness-110", danger: "border-down bg-down/15 text-text font-semibold hover:bg-down/30", quiet: "border-transparent text-dim hover:text-text" }[kind];
  return <button type="button" {...p} className={`h-8 whitespace-nowrap rounded-sm border px-3 transition-colors ${k} ${className}`} />;
}

export function Stat({ label, value, sub, className = "" }: { label: string; value: ReactNode; sub?: ReactNode; className?: string }) {
  return <div className="min-w-0 px-3 py-2.5"><div className="text-xs text-dim">{label}</div><div className={`truncate text-xl font-semibold leading-tight ${className}`}>{value}</div>{sub && <div className="truncate text-xs text-dim">{sub}</div>}</div>;
}

export function Side({ side }: { side: string }) {
  const up = side === "BUY" || side === "LONG";
  if (side === "NO TRADE") return <span className="text-dim">No trade</span>;
  return <span className={`font-semibold ${up ? "text-up" : "text-down"}`}>{up ? "▲" : "▼"} {{ BUY: "Buy", SELL: "Sell", LONG: "Long", SHORT: "Short" }[side]}</span>;
}

/** Usage against a limit. Turns amber at 70% and red at 100%, always with the figures beside it. */
export function Meter({ label, used, limit, text }: { label: string; used: number; limit: number; text: string }) {
  const f = limit > 0 ? Math.min(1, Math.max(0, used / limit)) : 0;
  return (
    <div role="meter" aria-label={label} aria-valuenow={Math.round(f * 100)} aria-valuemin={0} aria-valuemax={100} aria-valuetext={text}>
      <div className="mb-1 flex justify-between gap-2 text-xs"><span className="text-dim">{label}</span><span>{text}</span></div>
      <div className="h-1 rounded-full bg-raised"><div className={`h-1 rounded-full ${f >= 1 ? "bg-down" : f >= 0.7 ? "bg-warn" : "bg-act"}`} style={{ width: `${f * 100}%` }} /></div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) { return <p className="px-3 py-6 text-center text-dim">{children}</p>; }
export function Problem({ children }: { children: ReactNode }) { return children ? <p role="alert" className="border-l-2 border-down bg-down/10 px-3 py-2">{children}</p> : null; }

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return <div><label className="label" htmlFor={id}>{label}</label>{children(id)}{hint && <p className="mt-1 text-xs text-dim">{hint}</p>}</div>;
}

export function Spark({ data, w = 120, h = 28 }: { data: number[]; w?: number; h?: number }) {
  if (data.length < 2) return <svg width={w} height={h} aria-hidden />;
  const lo = Math.min(...data), hi = Math.max(...data), y = (v: number) => h - 2 - ((v - lo) / (hi - lo || 1)) * (h - 4);
  return <svg width={w} height={h} aria-hidden><polyline fill="none" stroke="var(--color-dim)" strokeWidth="1.5" points={data.map((v, i) => `${(i / 74) * w},${y(v)}`).join(" ")} /></svg>;
}

/** Single-series line with a baseline, crosshair and tooltip. */
export function LineChart({ points, base, h = 180, label, fmt, color = "act" }: { points: { x: string; y: number }[]; base: number; h?: number; label: string; fmt: (v: number) => string; color?: "act" | "down" }) {
  const [at, setAt] = useState<number | null>(null), gid = useId();
  if (points.length < 2) return <Empty>The curve appears after the first few updates.</Empty>;
  const W = 800, L = 4, ys = [...points.map((p) => p.y), base], lo = Math.min(...ys), hi = Math.max(...ys), pad = (hi - lo || 1) * 0.08;
  const x = (i: number) => L + (i / (points.length - 1)) * (W - L * 2), y = (v: number) => h - ((v - lo + pad) / (hi - lo + pad * 2 || 1)) * h;
  const end = points[points.length - 1], p = at == null ? null : points[at];
  return (
    <figure className="relative" aria-label={`${label}, from ${fmt(points[0].y)} to ${fmt(end.y)}`}>
      <div className="mb-1 flex justify-between text-xs text-dim"><span>{p ? p.x : label}</span><span className="text-text">{fmt((p ?? end).y)}</span></div>
      <svg viewBox={`0 0 ${W} ${h}`} preserveAspectRatio="none" className="block w-full" style={{ height: h }}
        onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); setAt(Math.min(points.length - 1, Math.max(0, Math.round(((e.clientX - r.left) / r.width) * (points.length - 1))))); }} onMouseLeave={() => setAt(null)}>
        <defs><linearGradient id={gid} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={`var(--color-${color})`} stopOpacity=".38" /><stop offset="1" stopColor={`var(--color-${color})`} stopOpacity=".03" /></linearGradient></defs>
        {[0.25, 0.5, 0.75].map((f) => <line key={f} x1="0" x2={W} y1={h * f} y2={h * f} stroke="var(--color-line)" strokeOpacity=".6" vectorEffect="non-scaling-stroke" />)}
        <polygon fill={`url(#${gid})`} points={`${x(0)},${h} ${points.map((q, i) => `${x(i)},${y(q.y)}`).join(" ")} ${x(points.length - 1)},${h}`} />
        <line x1="0" x2={W} y1={y(base)} y2={y(base)} stroke="var(--color-dim)" strokeOpacity=".6" strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
        <polyline fill="none" stroke={`var(--color-${color})`} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" points={points.map((q, i) => `${x(i)},${y(q.y)}`).join(" ")} />
        {at != null && <line x1={x(at)} x2={x(at)} y1="0" y2={h} stroke="var(--color-dim)" vectorEffect="non-scaling-stroke" />}
      </svg>
      <figcaption className="mt-1 flex justify-between text-xs text-dim"><span>{points[0].x}</span><span>Low {fmt(lo)} · High {fmt(hi)}</span><span>{end.x}</span></figcaption>
    </figure>
  );
}

export function Toggle({ on, label, onChange, disabled }: { on: boolean; label: string; onChange: (v: boolean) => void; disabled?: boolean }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)} className={`h-5 w-9 shrink-0 rounded-full border p-0.5 transition-colors ${on ? "border-act bg-act" : "border-dim bg-ink"}`}><span className={`block h-3.5 w-3.5 rounded-full transition-transform ${on ? "translate-x-4 bg-ink" : "bg-dim"}`} /></button>;
}

export function NumberInput({ id, value, onChange, step = "any", label }: { id: string; value: number; onChange: (v: number) => void; step?: string; label?: string }) {
  const [text, setText] = useState(String(value)), [seen, setSeen] = useState(value);
  if (seen !== value) { setSeen(value); if (Number(text) !== value) setText(String(value)); }
  return <input id={id} aria-label={label} className="field" type="number" step={step} value={text} onChange={(e) => { setText(e.target.value); if (e.target.value !== "" && !Number.isNaN(+e.target.value)) onChange(+e.target.value); }} />;
}

/** Text tabs. The chosen tab is amber, like the active controls everywhere else. */
export function Tabs<T extends string>({ tabs, at, onChange, label }: { tabs: [T, string][]; at: T; onChange: (t: T) => void; label: string }) {
  return <div role="tablist" aria-label={label} className="flex flex-wrap">{tabs.map(([k, t]) => <button key={k} type="button" role="tab" aria-selected={at === k} className="chip" onClick={() => onChange(k)}>{t}</button>)}</div>;
}

export const pct = (x: number | null | undefined, d = 1) => (x == null ? "–" : `${num(x, d)}%`);
