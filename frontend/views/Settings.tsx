"use client";
import { useEffect, useState } from "react";
import { api, useData, useTerminal } from "@/lib/api";
import { dhm, dmy, inr, num, words } from "@/lib/format";
import { Button, Empty, Field, Panel, Problem } from "@/components/ui";

type Conn = { status: string; detail: string };
type Ai = { provider: string; model: string; base_url: string; fallback_model: string };
type Cfg = { connections: Record<string, Conn>; ai: Ai; data: { coverage: Record<string, { candles: number; from: number; to: number; symbols: number }>; last_ingest: { status: string; finished_at: number; report: Record<string, number | string[]> } | null } };

export function Settings() {
  const { st, run } = useTerminal();
  const { data: cfg, reload } = useData<Cfg>("/settings", st.ingest.running);
  const { data: costs } = useData<{ trade: { value: number; breakeven_pct: number; charges: number }[]; typical: number; running: { item: string; cost: string; note: string }[] }>("/costs");
  if (!cfg) return <Empty>Loading settings…</Empty>;
  const rep = cfg.data.last_ingest?.report ?? {};
  return (
    <>
      <div className="grid grid-cols-1 gap-2 lg:grid-cols-2">
        <Connect provider="upstox" title="Live prices from Upstox" conn={cfg.connections.upstox} reload={reload} fields={[["token", "Analytics Token"]]} test
          help="Needed for live paper trading. Delayed paper trading works without it. Create a free Analytics Token in the Upstox developer portal. It is read-only and lasts one year." />
        <Connect provider="groww" title="Groww account" conn={cfg.connections.groww} reload={reload} fields={[["api_key", "TOTP token (or API key)"], ["totp_secret", "TOTP secret"], ["secret", "API secret, only if you use an API key instead"]]}
          help="Shows your real funds, positions and holdings. This version cannot place, change or cancel Groww orders. Never enter your Groww password or an OTP here." />
      </div>
      <div className="grid grid-cols-1 gap-2 lg:grid-cols-2">
        <Panel title="Market history" aside={<Button disabled={st.ingest.running || !!st.replay} onClick={() => run(async () => { await api("/ingest", "POST"); })}>{st.ingest.running ? "Updating…" : "Update now"}</Button>}>
          {!st.demo && <div className="mb-3 max-w-md"><Field label="Stocks to follow" hint="Changing this downloads any missing history, which takes a few minutes. Larger lists take longer to update after each candle.">{(id) => <select id={id} className="field" value={st.universe} disabled={st.ingest.running || !!st.replay} onChange={(e) => run(async () => { await api("/universe", "PUT", { name: e.target.value }); await reload(); })}>{["NIFTY 100", "NIFTY 200", "NIFTY LargeMidcap 250"].map((n) => <option key={n}>{n}</option>)}</select>}</Field></div>}
          <table className="grid-table"><thead><tr><th>Candles</th><th className="n">Stocks and indices</th><th className="n">Count</th><th>From</th><th>To</th></tr></thead><tbody>{Object.entries(cfg.data.coverage).map(([k, c]) => <tr key={k}><td>{k}</td><td className="n">{c.symbols}</td><td className="n">{num(c.candles, 0)}</td><td>{dmy(c.from)}</td><td>{dmy(c.to)}</td></tr>)}</tbody></table>
          {cfg.data.last_ingest && <p className="mt-3 text-dim">Last update {cfg.data.last_ingest.finished_at ? dhm(cfg.data.last_ingest.finished_at) : "in progress"}: {words(cfg.data.last_ingest.status).toLowerCase()}. Removed {num(Number(rep.duplicates ?? 0), 0)} duplicates, {num(Number(rep.invalid ?? 0), 0)} invalid and {num(Number(rep.outside_session ?? 0), 0)} closing-auction candles. {num(Number(rep.missing ?? 0), 0)} are missing.</p>}
        </Panel>
        <AiPanel ai={cfg.ai} reload={reload} />
      </div>
      <Panel title="What this costs">{costs && <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1fr_1.4fr]">
        <div><h3 className="mb-1 font-semibold">Groww charges on one trade</h3><p className="mb-2 text-dim">The price must move this far in your favour just to break even. Slippage is extra.</p><table className="grid-table"><thead><tr><th>Position size</th><th className="n">Charges, buy and sell</th><th className="n">Break-even move</th></tr></thead><tbody>{costs.trade.map((t) => <tr key={t.value} className={t.value === costs.typical ? "bg-raised" : ""}><td>{inr(t.value)}{t.value === costs.typical && <span className="text-dim"> your largest trade</span>}</td><td className="n">{inr(t.charges, 2)}</td><td className="n">{num(t.breakeven_pct)}%</td></tr>)}</tbody></table></div>
        <div className="overflow-x-auto"><h3 className="mb-1 font-semibold">Running costs</h3><table className="grid-table"><tbody>{costs.running.map((r) => <tr key={r.item}><td>{r.item}</td><td>{r.cost}</td><td className="!whitespace-normal text-dim">{r.note}</td></tr>)}</tbody></table></div></div>}</Panel>
    </>
  );
}

function Connect({ provider, title, help, fields, conn, reload, test }: { provider: string; title: string; help: string; fields: [string, string][]; conn?: Conn; reload: () => void; test?: boolean }) {
  const [v, setV] = useState<Record<string, string>>({}), [msg, setMsg] = useState(""), [err, setErr] = useState("");
  const act = async (fn: () => Promise<void>) => { setMsg(""); setErr(""); try { await fn(); } catch (e) { setErr((e as Error).message); } reload(); };
  const check = async () => { if (test) { const r = await api<{ ok: boolean; detail: string }>("/credentials/upstox/test", "POST"); r.ok ? setMsg(r.detail) : setErr(r.detail); } else { const r = await api<{ connected: boolean; error: string | null }>("/groww/account"); r.connected ? setMsg("Groww is connected") : setErr(r.error ?? "Not connected"); } };
  return (
    <Panel title={title} aside={conn ? words(conn.status) : "Not connected"}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); act(async () => { await api(`/credentials/${provider}`, "PUT", v); setV({}); await check(); }); }}>
        <p className="text-dim">{help}</p>
        {fields.map(([k, l]) => <Field key={k} label={l}>{(id) => <input id={id} className="field" type="password" autoComplete="off" value={v[k] ?? ""} placeholder={conn ? "Saved. Enter a new value to replace it." : ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} />}</Field>)}
        <Problem>{err}</Problem>{msg && <p role="status">{msg}</p>}
        <div className="flex flex-wrap gap-2"><Button type="submit" kind="main" disabled={!Object.values(v).some(Boolean)}>Save and connect</Button>{conn && <><Button onClick={() => act(check)}>Check connection</Button><Button onClick={() => act(async () => { await api(`/credentials/${provider}`, "DELETE"); })}>Remove</Button></>}</div>
        <p className="text-xs text-dim">Encrypted on this computer. It is never shown again.</p>
      </form>
    </Panel>
  );
}

function AiPanel({ ai, reload }: { ai: Ai; reload: () => void }) {
  const { data: models } = useData<string[]>("/ai/models");
  const [d, setD] = useState(ai), [key, setKey] = useState(""), [msg, setMsg] = useState(""), [err, setErr] = useState("");
  useEffect(() => setD(ai), [ai]);
  const save = async () => { setErr(""); setMsg(""); try { if (key) { await api("/credentials/ai", "PUT", { api_key: key }); setKey(""); } await api("/ai/settings", "PUT", d); setMsg("AI settings saved"); reload(); } catch (e) { setErr((e as Error).message); } };
  return (
    <Panel title="AI explanations" aside="Optional. Trading never waits for it.">
      <div className="space-y-3">
        <Field label="Provider">{(id) => <select id={id} className="field" value={d.provider} onChange={(e) => setD({ ...d, provider: e.target.value })}><option value="none">Off, use built-in answers only</option><option value="ollama">Ollama on this computer</option><option value="openai_compatible">OpenAI-compatible server</option></select>}</Field>
        {d.provider !== "none" && <Field label="Model" hint={d.provider === "ollama" && models && !models.length ? "Ollama is not running or has no models yet." : undefined}>{(id) => <><input id={id} className="field" list="models" value={d.model} onChange={(e) => setD({ ...d, model: e.target.value })} /><datalist id="models">{models?.map((m) => <option key={m} value={m} />)}</datalist></>}</Field>}
        {d.provider === "openai_compatible" && <><Field label="Server address" hint="If this is a hosted service, facts about your trades are sent to it.">{(id) => <input id={id} className="field" value={d.base_url} onChange={(e) => setD({ ...d, base_url: e.target.value })} />}</Field><Field label="API key, if it needs one">{(id) => <input id={id} type="password" autoComplete="off" className="field" value={key} onChange={(e) => setKey(e.target.value)} />}</Field><Field label="Ollama model to fall back to">{(id) => <input id={id} className="field" value={d.fallback_model} onChange={(e) => setD({ ...d, fallback_model: e.target.value })} />}</Field></>}
        <Problem>{err}</Problem><div className="flex items-center gap-3"><Button kind="main" onClick={save}>Save AI settings</Button>{msg && <span role="status">{msg}</span>}</div>
      </div>
    </Panel>
  );
}
