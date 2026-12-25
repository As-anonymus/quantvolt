"use client";
import { useState } from "react";
import { api, useTerminal } from "@/lib/api";
import { words } from "@/lib/format";
import { Button, Panel, Problem } from "@/components/ui";

type Job = { status: string; answer?: string; error?: string; model?: string; latency_s?: number; unsupported?: string[]; cached?: boolean };
type Turn = { q: string; a: string; as_of: string; env: string; job?: Job };
const ASK = ["What is the current market trend?", "Which sectors are showing strength?", "Why were trades rejected?", "What is my current risk?", "Summarise today's performance", "Explain the latest backtest", "Why does RELIANCE have this reading?"];

export function Assistant() {
  const { go } = useTerminal();
  const [turns, setTurns] = useState<Turn[]>([]), [q, setQ] = useState(""), [err, setErr] = useState(""), [busy, setBusy] = useState(false);
  const ask = async (question: string) => {
    if (question.trim().length < 3) return;
    setBusy(true); setErr("");
    try {
      const r = await api<{ answer: string; as_of: string; environment: string; job: string | null }>("/ai/ask", "POST", { question });
      setTurns((t) => [{ q: question, a: r.answer, as_of: r.as_of, env: r.environment, job: r.job ? { status: "RUNNING" } : undefined }, ...t]); setQ("");
      if (r.job) poll(r.job, question);
    } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  const poll = async (id: string, question: string) => {
    for (;;) {
      await new Promise((r) => setTimeout(r, 1000));
      const j = await api<Job>(`/ai/jobs/${id}`).catch((e) => ({ status: "FAILED", error: e.message }) as Job);
      if (j.status !== "RUNNING") { setTurns((t) => { const i = t.findIndex((x) => x.q === question && x.job?.status === "RUNNING"); return t.map((x, k) => (k === i ? { ...x, job: j } : x)); }); return; }
    }
  };
  return (
    <Panel title="Assistant" aside="Answers use this terminal's recorded data. It cannot place trades." className="flex-1">
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}><input aria-label="Your question" className="field" placeholder="Ask about the market, a stock, your trades or your risk" value={q} onChange={(e) => setQ(e.target.value)} maxLength={400} /><Button type="submit" kind="main" disabled={busy}>Ask</Button></form>
      <div className="mt-2 flex flex-wrap gap-1.5">{ASK.map((s) => <button key={s} className="rounded-sm border border-line px-2 py-1 text-dim hover:border-dim hover:text-text" onClick={() => ask(s)}>{s}</button>)}</div>
      <div className="mt-3"><Problem>{err}</Problem></div>
      <div className="mt-3 max-w-3xl divide-y divide-line">{turns.map((t, i) => <article key={turns.length - i} className="space-y-2 py-4">
        <h3 className="text-[15px] font-semibold">{t.q}</h3><p className="text-[14px] leading-relaxed">{t.a}</p><p className="text-xs text-dim">From recorded data, {words(t.env).toLowerCase()}, {t.as_of}</p>
        {t.job && <div className="border-l-2 border-line pl-3">{t.job.status === "RUNNING" ? <p className="text-dim">The AI model is writing a longer explanation…</p> : t.job.status === "FAILED" ? <p className="text-dim">The AI model did not answer: {t.job.error}. The answer above is unaffected.</p> : <><p className="whitespace-pre-wrap leading-relaxed">{t.job.answer}</p><p className="mt-1 text-xs text-dim">Written by {t.job.model} in {t.job.latency_s}s</p>{!!t.job.unsupported?.length && <p className="mt-1 text-xs text-warn">Check these figures. They are not in the terminal&apos;s data: {t.job.unsupported.join(", ")}</p>}</>}</div>}
      </article>)}</div>
      {!turns.length && <p className="mt-6 text-dim">Pick a question or type your own. For longer explanations, add a free local model in <button className="underline" onClick={() => go("settings")}>Settings</button>.</p>}
    </Panel>
  );
}
