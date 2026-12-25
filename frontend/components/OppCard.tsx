"use client";
import { Opp, useTerminal } from "@/lib/api";
import { num, signed, tone } from "@/lib/format";
import { Button, Side } from "./ui";

export function OppCard({ o, link = true }: { o: Opp; link?: boolean }) {
  const { go } = useTerminal();
  return (
    <article className="flex flex-col rounded-sm border border-line bg-ink p-3">
      <div className="flex items-start justify-between gap-2"><div><h3 className="text-[15px] font-semibold">{o.symbol}</h3><p className="text-xs text-dim">{o.strategy_title}</p></div><div className="text-right"><div className="text-[15px]">{num(o.price)} <span className={tone(o.chg)}>{signed(o.chg, 2, "%")}</span></div>{o.action === "NO TRADE" ? <span className="text-dim">No trade, {o.allowed ? `${o.bias.toLowerCase()} bias` : "off in this regime"}</span> : <Side side={o.action} />}</div></div>
      <dl className="my-2.5 grid grid-cols-4 gap-2 border-y border-line/60 py-2">
        {[["Entry", `${num(o.entry_lo)}–${num(o.entry_hi)}`], ["Stop", num(o.stop)], ["Target", num(o.target)], ["Net R:R", num(o.net_rr)]].map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-xs text-dim">{k}</dt><dd className="break-words">{v}</dd></div>)}
      </dl>
      <p className="flex-1 text-dim">{o.reasons.slice(0, 3).join(". ")}.</p>
      <div className="mt-2 flex items-center justify-between"><span className="text-xs text-dim" title="A rule-based strength from 0 to 1. It is not a probability of profit.">Strength {num(o.score)} of 1</span>{link && <Button onClick={() => go("chart", o.symbol)}>Open chart</Button>}</div>
    </article>
  );
}
