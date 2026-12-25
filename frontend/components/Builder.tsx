"use client";
import { useEffect, useId, useState } from "react";
import { api, useData, useTerminal } from "@/lib/api";
import { dhm, inr, num } from "@/lib/format";
import { Button, Field, NumberInput, Panel, Problem, Side, Tabs } from "@/components/ui";

type Dir = "both" | "buy" | "sell";
type Rule = { id: string; value: number | null };
export type Spec = { title: string; direction: Dir; rules: Rule[]; need: number; market: string; after: number; before: number; exits: Record<string, number> };
type Cond = { id: string; group: string; buy: string; sell: string; value: number | null; lo: number; hi: number; step: number; flip: boolean };
type Catalogue = { conditions: Cond[]; templates: { about: string; spec: Spec }[]; exits: Record<string, number> };
type Preview = { signals: number; sessions: number; stocks: number; latest: { symbol: string; side: string; ts: number; price: number }[]; true_pct: number[] };

const clock = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
const minutes = (t: string) => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
/** RSI-style numbers are stored for buying. A sell-only strategy shows them the way a seller thinks of them. */
const shown = (c: Cond, d: Dir, v: number) => (c.flip && d === "sell" ? 100 - v : v);
const phrase = (c: Cond, sell: boolean, v: number | null) => (sell ? c.sell : c.buy).replace("{v}", v == null ? "" : String(+(c.flip && sell ? 100 - v : v).toFixed(2)));

export function Builder({ edit, busy, onClose, onSaved }: { edit?: { name: string; enabled: boolean; spec: Spec }; busy: boolean; onClose: () => void; onSaved: (name: string, test: boolean) => Promise<void> }) {
  const { data: cat, error } = useData<Catalogue>("/strategy-builder");
  if (!cat) return <Panel title="Create a strategy"><p className="text-dim">{error || "Loading conditions…"}</p></Panel>;
  return <Form cat={cat} edit={edit} busy={busy} onClose={onClose} onSaved={onSaved} />;
}

function Form({ cat, edit, busy, onClose, onSaved }: { cat: Catalogue; edit?: { name: string; enabled: boolean; spec: Spec }; busy: boolean; onClose: () => void; onSaved: (name: string, test: boolean) => Promise<void> }) {
  const { run } = useTerminal();
  const blank: Spec = { title: "", direction: "both", rules: [{ id: "above_vwap", value: null }], need: 0, market: "any", after: 555, before: 930, exits: cat.exits };
  const [s, setS] = useState<Spec>(edit?.spec ?? blank), [from, setFrom] = useState(edit ? -2 : -1);
  const [look, setLook] = useState<Preview | null>(null), [problem, setProblem] = useState(""), [saving, setSaving] = useState(false), wayId = useId();
  const set = (p: Partial<Spec>) => setS((x) => ({ ...x, ...p }));
  const by = Object.fromEntries(cat.conditions.map((c) => [c.id, c])), groups = [...new Set(cat.conditions.map((c) => c.group))];
  const used = new Set(s.rules.map((r) => r.id)), free = cat.conditions.filter((c) => !used.has(c.id)), sell = s.direction === "sell";
  const setRule = (i: number, r: Rule) => set({ rules: s.rules.map((x, j) => (j === i ? r : x)) });
  const setRules = (rules: Rule[]) => set({ rules, need: s.need >= rules.length ? 0 : s.need });

  // The name does not change what would trigger, so it is left out of the check.
  const { title, ...rest } = s, key = JSON.stringify(rest);
  useEffect(() => {
    let old = false;
    const t = setTimeout(() => api<Preview>("/strategy-builder/preview", "POST", { ...JSON.parse(key), title: "Preview" })
      .then((d) => { if (!old) { setLook(d); setProblem(""); } }).catch((e) => { if (!old) { setLook(null); setProblem(e.message); } }), 350);
    return () => { old = true; clearTimeout(t); };
  }, [key]);

  const save = (test: boolean) => run(async () => {
    setSaving(true);
    try { const r = await api<{ name: string }>(edit ? `/strategies/${edit.name}/rules` : "/strategies", edit ? "PUT" : "POST", s); await onSaved(r.name, test); } finally { setSaving(false); }
  });
  const ready = title.trim().length >= 3 && !problem && !saving;
  const need = s.need || s.rules.length, lines = s.rules.map((r) => phrase(by[r.id], sell, r.value));
  const perDay = look ? look.signals / Math.max(1, look.sessions) : 0;
  const rare = look && s.rules.length > 1 ? look.true_pct.indexOf(Math.min(...look.true_pct)) : -1;

  return (
    <Panel title={edit ? `Edit ${edit.spec.title}` : "Create a strategy"} aside={<Button kind="quiet" onClick={onClose}>Close</Button>}>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1fr_24rem]">
        <div className="min-w-0 space-y-5">
          {!edit && <div><h3 className="mb-1.5 font-semibold">Start from</h3>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">{[{ about: "Pick your own conditions", spec: blank }, ...cat.templates].map((t, i) => <button key={i} type="button" aria-pressed={from === i - 1} onClick={() => { setFrom(i - 1); setS({ ...t.spec }); }} className={`rounded-sm border p-2.5 text-left transition-colors ${from === i - 1 ? "border-act bg-act/10" : "border-line hover:border-dim"}`}><span className="block font-semibold">{t.spec.title || "Blank"}</span><span className="block text-xs text-dim">{t.about}</span></button>)}</div></div>}

          <div className="flex flex-wrap items-end gap-x-5 gap-y-3">
            <div className="w-64"><Field label="Name">{(id) => <input id={id} className="field" maxLength={40} placeholder="My breakout" value={title} onChange={(e) => set({ title: e.target.value })} />}</Field></div>
            <div><div className="label" id={wayId}>Trade</div><div className="flex h-8 items-center"><Tabs<Dir> label="Direction" tabs={[["both", "Buy and sell"], ["buy", "Only buy"], ["sell", "Only sell"]]} at={s.direction} onChange={(direction) => set({ direction })} /></div></div>
          </div>

          <div>
            <h3 className="mb-1.5 font-semibold">{sell ? "Sell when" : "Buy when"}</h3>
            <ul className="space-y-2">{s.rules.map((r, i) => { const c = by[r.id], v = r.value ?? c.value; return (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <select className="field !w-auto min-w-0 max-w-full flex-1 basis-72" aria-label={`Condition ${i + 1}`} value={r.id} onChange={(e) => setRule(i, { id: e.target.value, value: by[e.target.value].value })}>{groups.map((g) => <optgroup key={g} label={g}>{cat.conditions.filter((x) => x.group === g && (x.id === r.id || !used.has(x.id))).map((x) => <option key={x.id} value={x.id}>{(sell ? x.sell : x.buy).replace("{v}", "…")}</option>)}</optgroup>)}</select>
                <span className="w-24">{c.value != null && <NumberInput key={`${r.id}${sell}`} id={`rule-${i}`} label={`Number for condition ${i + 1}`} step={String(c.step)} value={shown(c, s.direction, v!)} onChange={(x) => setRule(i, { ...r, value: shown(c, s.direction, x) })} />}</span>
                <span className="w-36 whitespace-nowrap text-xs text-dim">{look && look.true_pct.length === s.rules.length ? `True ${num(look.true_pct[i], 1)}% of candles` : ""}</span>
                <Button kind="quiet" aria-label={`Remove condition ${i + 1}`} disabled={s.rules.length === 1} onClick={() => setRules(s.rules.filter((_, j) => j !== i))}>Remove</Button>
              </li>); })}</ul>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <Button disabled={!free.length || s.rules.length >= 12} onClick={() => setRules([...s.rules, { id: free[0].id, value: free[0].value }])}>Add a condition</Button>
              {s.rules.length > 1 && <select className="field !w-auto" aria-label="How many conditions must match" value={s.need} onChange={(e) => set({ need: +e.target.value })}><option value={0}>All must match</option>{s.rules.slice(1).map((_, i) => <option key={i} value={i + 1}>At least {i + 1} must match</option>)}</select>}
            </div>
            {s.direction === "both" && <p className="mt-2 text-xs text-dim">It sells on the mirror image, for example when: {s.rules.map((r) => phrase(by[r.id], true, r.value)).join("; ")}.</p>}
          </div>

          <div><h3 className="mb-1.5 font-semibold">Get out</h3>
            <div className="grid max-w-2xl grid-cols-1 gap-3 sm:grid-cols-3">
              <Field label="Stop loss (ATR)" hint="1 ATR is the usual size of one 5-minute candle">{(id) => <NumberInput id={id} value={s.exits.stop_atr} step="0.5" onChange={(v) => set({ exits: { ...s.exits, stop_atr: v } })} />}</Field>
              <Field label="Target (times the risk)" hint="2 means aiming to make twice what you risk">{(id) => <NumberInput id={id} value={s.exits.reward_risk} step="0.5" onChange={(v) => set({ exits: { ...s.exits, reward_risk: v } })} />}</Field>
              <Field label="Longest hold (minutes)" hint="Closes the trade after this long">{(id) => <NumberInput id={id} value={s.exits.max_hold_min} step="5" onChange={(v) => set({ exits: { ...s.exits, max_hold_min: v } })} />}</Field>
            </div></div>

          <details className="max-w-2xl"><summary className="font-semibold text-dim hover:text-text">More options</summary>
            <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Market conditions">{(id) => <select id={id} className="field" value={s.market} onChange={(e) => set({ market: e.target.value })}><option value="any">Any clear market</option><option value="trend">Only with the market&apos;s trend</option><option value="range">Only when the market is flat or quiet</option></select>}</Field>
              <Field label="Trailing stop (ATR, 0 is off)">{(id) => <NumberInput id={id} value={s.exits.trail_atr} step="0.5" onChange={(v) => set({ exits: { ...s.exits, trail_atr: v } })} />}</Field>
              <Field label="Earliest entry">{(id) => <input id={id} type="time" className="field" min="09:15" max="15:25" value={clock(s.after)} onChange={(e) => e.target.value && set({ after: minutes(e.target.value) })} />}</Field>
              <Field label="Latest entry" hint="Your risk limits can still stop entries earlier">{(id) => <input id={id} type="time" className="field" min="09:20" max="15:30" value={clock(s.before)} onChange={(e) => e.target.value && set({ before: minutes(e.target.value) })} />}</Field>
            </div></details>
        </div>

        <aside className="space-y-4 xl:border-l xl:border-line xl:pl-5">
          <div><h3 className="mb-1 font-semibold">In plain words</h3><p>{sell ? "Sell" : "Buy"} when {need === lines.length ? (lines.length > 1 ? "all of these are true" : "this is true") : `at least ${need} of these ${lines.length} are true`}:</p><ul className="mt-1 list-disc space-y-0.5 pl-4 text-dim">{lines.map((l, i) => <li key={i}>{l}</li>)}</ul></div>
          <div aria-live="polite"><h3 className="mb-1 font-semibold">How often it would trigger</h3>
            {problem ? <Problem>{problem}</Problem> : !look ? <p className="text-dim">Checking recent sessions…</p> : <>
              <p><span className="text-2xl font-semibold">{num(look.signals, 0)}</span> signals in the last {look.sessions} sessions, across {look.stocks} stocks</p>
              <p className="mt-1 text-dim">{look.signals === 0 ? `Nothing matched. ${rare >= 0 ? `"${lines[rare]}" is the hardest to meet. ` : ""}Loosen a number or need fewer matches.` : perDay > 60 ? "That is a lot. Your limits allow only a few trades a day, so add a condition to be choosier." : perDay < 0.5 ? "That is rare, so a backtest may have too few trades to judge." : `About ${num(perDay, perDay < 10 ? 1 : 0)} a day, before your risk checks.`}</p>
              {look.latest.length > 0 && <table className="grid-table mt-2"><tbody>{look.latest.map((x) => <tr key={x.symbol + x.ts}><td className="!px-0 font-semibold">{x.symbol}</td><td><Side side={x.side} /></td><td className="n">{inr(x.price, 2)}</td><td className="n !px-0 text-dim">{dhm(x.ts)}</td></tr>)}</tbody></table>}</>}</div>
          <div className="space-y-2 border-t border-line pt-4">
            <div className="flex flex-wrap gap-2"><Button kind="main" disabled={!ready || busy} onClick={() => save(true)}>Save and test</Button><Button disabled={!ready} onClick={() => save(false)}>Save</Button></div>
            <p className="text-xs text-dim">{title.trim().length < 3 ? "Give it a name to save it. " : ""}{edit?.enabled ? "This strategy is on, so changes apply from the next candle." : "It stays off until you turn it on in the list."} Triggering often says nothing about making money, so test it first.</p>
          </div>
        </aside>
      </div>
    </Panel>
  );
}
