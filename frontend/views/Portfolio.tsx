"use client";
import { api, useData, useTerminal } from "@/lib/api";
import { exitWhy, hm, inr, num, signed, tone, words } from "@/lib/format";
import { Button, Empty, Panel, Problem, Side } from "@/components/ui";

export function Positions() {
  const { st, run, go } = useTerminal();
  if (!st.positions.length) return <Empty>{st.env === "ANALYSIS" ? "Analysis mode does not open positions. Start a replay or paper trading to see them here." : "No open positions right now."}</Empty>;
  return <table className="grid-table"><thead><tr><th>Stock</th><th>Side</th><th className="n">Qty</th><th className="n">Entry</th><th className="n">Last</th><th className="n">Stop</th><th className="n">Target</th><th className="n">Unrealised</th><th /></tr></thead>
    <tbody>{st.positions.map((p) => <tr key={p.symbol}><td><button className="font-semibold hover:underline" onClick={() => go("chart", p.symbol)}>{p.symbol}</button></td><td><Side side={p.side} /></td><td className="n">{p.qty}</td><td className="n">{num(p.entry)}</td><td className="n">{num(p.last)}</td><td className="n">{num(p.stop)}</td><td className="n">{num(p.target)}</td><td className={`n ${tone(p.pnl)}`}>{signed(p.pnl, 0, "₹")}</td><td className="n"><Button className="!h-6 !px-2" disabled={p.exiting} onClick={() => run(() => api(`/positions/${encodeURIComponent(p.symbol)}/exit`, "POST"))}>{p.exiting ? "Closing" : "Close"}</Button></td></tr>)}</tbody></table>;
}

export type Trade = { id: number; symbol: string; strategy: string; side: string; qty: number; entry_ts: number; entry_price: number; exit_ts: number; exit_price: number; exit_reason: string; gross: number; costs: number; net: number };
type Order = { id: number; client_id: string; symbol: string; side: string; qty: number; filled_qty: number; limit_price: number; status: string; reason: string; created_ts: number };
type Account = { connected: boolean; error: string | null; funds?: { cash: number; margin_used: number; intraday_available: number }; positions?: { symbol: string; qty: number; avg_price: number; product: string; realised: number }[]; holdings?: { symbol: string; qty: number; avg_price: number }[]; allocated?: number; allocation_covered?: boolean };

export function ClosedTrades({ trades }: { trades: Trade[] | null }) {
  return trades?.length ? <table className="grid-table"><thead><tr><th>Time</th><th>Stock</th><th>Side</th><th className="n">Qty</th><th className="n">Entry</th><th className="n">Exit</th><th>Why it closed</th><th className="n">Charges</th><th className="n">Net</th></tr></thead><tbody>{trades.map((t) => <tr key={t.id}><td>{hm(t.exit_ts)}</td><td className="font-semibold">{t.symbol}</td><td><Side side={t.side === "BUY" ? "LONG" : "SHORT"} /></td><td className="n">{t.qty}</td><td className="n">{num(t.entry_price)}</td><td className="n">{num(t.exit_price)}</td><td>{exitWhy(t.exit_reason)}</td><td className="n">{inr(t.costs)}</td><td className={`n ${tone(t.net)}`}>{signed(t.net, 0, "₹")}</td></tr>)}</tbody></table> : <Empty>No trades have closed in this session.</Empty>;
}

export function Portfolio() {
  const { st, go } = useTerminal();
  const { data: trades } = useData<Trade[]>("/trades", st.account.trades, st.run_id);
  const { data: orders } = useData<Order[]>("/orders", st.as_of, st.run_id, st.positions.length, st.pending.length);
  const { data: g, error, reload } = useData<Account>("/groww/account");
  return (
    <>
      <Panel title={<>Simulated positions <span className="font-normal text-dim">{words(st.env)}</span></>} flush><Positions /></Panel>
      <div className="grid grid-cols-1 gap-2 xl:grid-cols-2">
        <Panel title="Closed trades" aside="After all charges" flush><ClosedTrades trades={trades} /></Panel>
        <Panel title="Orders" aside="Simulated" flush>{orders?.length ? <table className="grid-table"><thead><tr><th>Time</th><th>Stock</th><th>Side</th><th className="n">Filled</th><th className="n">Limit</th><th>Status</th><th>Order ID</th></tr></thead><tbody>{orders.map((o) => <tr key={o.id} title={o.reason}><td>{hm(o.created_ts)}</td><td className="font-semibold">{o.symbol}</td><td><Side side={o.side} /></td><td className="n">{o.filled_qty} / {o.qty}</td><td className="n">{num(o.limit_price)}</td><td>{words(o.status)}</td><td className="text-dim">{o.client_id}</td></tr>)}</tbody></table> : <Empty>No orders in this session.</Empty>}</Panel>
      </div>
      <Panel title="Groww account" aside={<button className="hover:text-text" onClick={reload}>Refresh</button>}>
        <Problem>{error || g?.error}</Problem>
        {g && !g.connected && !g.error && <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-dim">Connect Groww to see your real funds, positions and holdings. Access is read-only.</p><Button onClick={() => go("settings")}>Connect in Settings</Button></div>}
        {g?.connected && <div className="space-y-3"><dl className="flex flex-wrap gap-x-10 gap-y-2">{[["Cash in Groww", inr(g.funds!.cash)], ["Available for intraday", inr(g.funds!.intraday_available)], ["Margin used", inr(g.funds!.margin_used)], ["Your allocation here", inr(g.allocated)]].map(([k, v]) => <div key={k}><dt className="text-xs text-dim">{k}</dt><dd className="text-base font-semibold">{v}</dd></div>)}</dl>
          {!g.allocation_covered && <p className="border-l-2 border-warn bg-warn/10 px-3 py-2">Your allocation is larger than the intraday funds Groww reports.</p>}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2"><Real title="Real positions" rows={g.positions!} /><Real title="Real holdings" rows={g.holdings!} /></div></div>}
      </Panel>
    </>
  );
}
function Real({ title, rows }: { title: string; rows: { symbol: string; qty: number; avg_price: number }[] }) {
  return <div><h3 className="mb-1 font-semibold">{title}</h3>{rows.length ? <table className="grid-table"><tbody>{rows.map((r) => <tr key={r.symbol}><td>{r.symbol}</td><td className="n">{r.qty}</td><td className="n">{num(r.avg_price)}</td></tr>)}</tbody></table> : <p className="text-dim">None</p>}</div>;
}
