"use client";
import { useEffect, useRef, useState } from "react";
import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, HistogramSeries, IChartApi, IPriceLine, IPrimitivePaneRenderer, ISeriesApi, ISeriesPrimitive, LineSeries, LineStyle, SeriesAttachedParameter, SeriesMarker, Time, UTCTimestamp } from "lightweight-charts";
import { api, Metrics, Opp, useData, useTerminal } from "@/lib/api";
import { dmy, exitWhy, hm, inr, num, signed, tone, words } from "@/lib/format";
import { OppCard } from "@/components/OppCard";
import { Empty, LineChart, Panel, Problem, Side, Tabs } from "@/components/ui";

type Col = (number | null)[];
type Data = { symbol: string; tf: string; tf_minutes: number; series: Record<string, Col> & { ts: number[] }; levels: Record<string, number>; delivery: { day: string; pct: number } | null; trades: { side: string; entry_ts: number; entry: number; exit_ts: number; exit: number; net: number; reason: string }[] };
type Inst = { symbol: string; name: string; sector: string; is_index: boolean; watch: boolean };
const TFS = ["1m", "3m", "5m", "15m", "30m", "1h", "1d"], IST = 19800;
const LINES = { ema9: ["EMA 9", "#338ced"], ema20: ["EMA 20", "#d97a08"], ema50: ["EMA 50", "#e24d8b"], vwap: ["VWAP", "#f3eee8"], bb: ["Bollinger", "#a6998c"] } as const;
const LEVELS: Record<string, string> = { support: "Support", resistance: "Resistance", pdh: "Previous high", pdl: "Previous low", orh: "Opening range high", orl: "Opening range low" };
type On = Record<keyof typeof LINES | "levels" | "profile", boolean>;

type Dock = "tester" | "signal" | "trades" | "movers";

export function Chart() {
  const { st, symbol, go } = useTerminal();
  const [tf, setTf] = useState("5m"), [on, setOn] = useState<On>({ ema9: true, ema20: true, ema50: false, vwap: true, bb: false, levels: true, profile: true }), [q, setQ] = useState(""), [dock, setDock] = useState<Dock>("signal");
  const { data, error } = useData<Data>(`/candles/${encodeURIComponent(symbol)}?tf=${tf}`, st.as_of, st.account.trades);
  const { data: list, reload } = useData<Inst[]>("/instruments");
  const { data: opps } = useData<Opp[]>("/opportunities", st.as_of);
  const o = opps?.find((x) => x.symbol === symbol), inst = list?.find((x) => x.symbol === symbol);
  const px = Object.fromEntries((opps ?? []).map((x) => [x.symbol, x]));
  const shown = (list ?? []).filter((i) => (q ? (i.symbol + i.name).toLowerCase().includes(q.toLowerCase()) : true)).sort((a, b) => Number(b.watch) - Number(a.watch) || Number(b.is_index) - Number(a.is_index) || a.symbol.localeCompare(b.symbol));
  const s = data?.series, last = s ? s.close[s.close.length - 1] : null, trades = data?.trades ?? [];
  return (
    <div className="grid min-h-0 flex-1 grid-cols-1 gap-2 lg:grid-cols-[1fr_18rem] lg:grid-rows-[minmax(30rem,1fr)_auto]">
      <section aria-label="Price chart" className="flex min-h-[34rem] min-w-0 flex-col rounded-sm border border-line bg-panel lg:min-h-0">
        <div className="flex flex-wrap items-center gap-0.5 border-b border-line p-1.5">
          <div role="group" aria-label="Timeframe" className="mr-1 flex border-r border-line pr-1">{TFS.map((t) => <button key={t} aria-pressed={tf === t} onClick={() => setTf(t)} className="chip">{t}</button>)}</div>
          {(Object.keys(LINES) as (keyof typeof LINES)[]).map((k) => <button key={k} aria-pressed={on[k]} disabled={k === "vwap" && tf === "1d"} onClick={() => setOn({ ...on, [k]: !on[k] })} className="chip flex items-center gap-1.5"><span className="w-3.5" style={{ borderTop: `2px ${k === "vwap" || k === "bb" ? "dashed" : "solid"} ${LINES[k][1]}`, opacity: on[k] ? 1 : 0.4 }} />{LINES[k][0]}</button>)}
          <button aria-pressed={on.levels} onClick={() => setOn({ ...on, levels: !on.levels })} className="chip">Levels</button>
          <button aria-pressed={on.profile} onClick={() => setOn({ ...on, profile: !on.profile })} className="chip" title="How much traded at each price, over the candles on screen">Volume by price</button>
        </div>
        <div className="flex flex-wrap items-baseline gap-x-3 px-2 pt-1.5"><h2 className="text-[17px] font-semibold">{symbol}</h2>{inst && !inst.is_index && <span className="text-dim">{inst.name}, {inst.sector}</span>}<span className="text-[15px] font-semibold">{num(last)}</span>{o && <span className={tone(o.chg)}>{signed(o.chg, 2, "%")}</span>}{data?.delivery && <span className="text-dim">Delivery {num(data.delivery.pct, 0)}% on {dmy(data.delivery.day)}</span>}</div>
        <Problem>{error}</Problem>
        {data ? s!.ts.length ? <Canvas key={symbol + tf} data={data} on={on} plan={o && o.action !== "NO TRADE" ? o : undefined} /> : <Empty>There are no candles for this period.</Empty> : !error && <Empty>Loading candles…</Empty>}
      </section>
      <div className="flex min-h-0 flex-col gap-2 lg:row-span-2">
        <Panel flush className="max-h-80 lg:max-h-none lg:min-h-0 lg:flex-1" title="Watchlist">
          <div className="sticky top-0 z-20 bg-panel px-2 pb-2"><input aria-label="Find a stock" placeholder="Find a stock" className="field" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <ul>{shown.map((i) => <li key={i.symbol} className={`flex items-center border-b border-line/40 ${i.symbol === symbol ? "bg-act/15" : "hover:bg-raised"}`}>
            <button aria-label={i.watch ? `Remove ${i.symbol} from watchlist` : `Add ${i.symbol} to watchlist`} className={`px-2 py-1 ${i.watch ? "text-act" : "text-dim/50 hover:text-dim"}`} onClick={() => api(`/instruments/${encodeURIComponent(i.symbol)}/watch`, "PUT", { watch: !i.watch }).then(reload)}>{i.watch ? "★" : "☆"}</button>
            <button className="grid min-w-0 flex-1 grid-cols-[1fr_auto_3.6rem] gap-2 py-1 pr-2 text-left" onClick={() => go("chart", i.symbol)}><span className={`truncate font-semibold ${i.symbol === symbol ? "text-act" : ""}`}>{i.symbol}</span><span>{px[i.symbol] && num(px[i.symbol].price)}</span><span className={`text-right ${tone(px[i.symbol]?.chg)}`}>{px[i.symbol] && signed(px[i.symbol].chg, 2, "%")}</span></button></li>)}</ul>
        </Panel>
        {o && <Checks o={o} />}
      </div>
      <Panel flush className="min-h-52 lg:h-60" title={<Tabs<Dock> label="Chart details" at={dock} onChange={setDock} tabs={[["signal", "Signal"], ["tester", "Strategy tester"], ["trades", `Trades (${trades.length})`], ["movers", "Unusual volume"]]} />}>
        {dock === "signal" ? o ? <div className="px-2 pb-2"><OppCard o={o} link={false} /></div> : <Empty>Indices have no trade signals. Pick a stock.</Empty>
          : dock === "tester" ? <Tester />
          : dock === "trades" ? trades.length ? <table className="grid-table"><thead><tr><th>Entered</th><th>Side</th><th className="n">Entry</th><th className="n">Exit</th><th>Why it closed</th><th className="n">Net</th></tr></thead><tbody>{trades.map((t, i) => <tr key={i}><td>{hm(t.entry_ts)}</td><td><Side side={t.side === "BUY" ? "LONG" : "SHORT"} /></td><td className="n">{num(t.entry)}</td><td className="n">{num(t.exit)}</td><td>{exitWhy(t.reason)}</td><td className={`n ${tone(t.net)}`}>{signed(t.net, 0, "₹")}</td></tr>)}</tbody></table> : <Empty>No simulated trades in {symbol} this session.</Empty>
          : <table className="grid-table"><thead><tr><th>Stock</th><th className="n">Price</th><th className="n">Change</th><th className="n">Day volume</th><th>Conditions</th></tr></thead><tbody>{[...(opps ?? [])].sort((a, b) => (b.rvol ?? 0) - (a.rvol ?? 0)).slice(0, 12).map((x) => <tr key={x.symbol}><td><button className="font-semibold hover:text-act" onClick={() => go("chart", x.symbol)}>{x.symbol}</button></td><td className="n">{num(x.price)}</td><td className={`n ${tone(x.chg)}`}>{signed(x.chg, 2, "%")}</td><td className="n text-act">{num(x.rvol, 1)}x</td><td className="text-dim">{x.tags.join(", ")}</td></tr>)}</tbody></table>}
      </Panel>
    </div>
  );
}

/** What has to line up before a trade, read from the scanner. */
function Checks({ o }: { o: Opp }) {
  const long = o.bias === "LONG", rows: [string, boolean, string][] = [
    ["Entry rule met", o.action !== "NO TRADE", o.strategy_title], ["Allowed in this regime", o.allowed, o.allowed ? "yes" : "no"], ["Enough turnover", o.liquid, `₹${num(o.turnover_cr, 1)} cr`],
    ...Object.entries(o.parts).map(([k, v]): [string, boolean, string] => [`${k[0].toUpperCase()}${k.slice(1)} agrees`, long ? v > 0 : v < 0, signed(v)]),
  ];
  return <Panel title="Signal checks" aside={`${long ? "Long" : "Short"} bias`} className="shrink-0"><ul className="space-y-1">{rows.map(([k, ok, d]) => <li key={k} className="flex gap-2"><span className={ok ? "text-up" : "text-down"} aria-label={ok ? "Yes" : "No"}>{ok ? "✓" : "✕"}</span><span className="flex-1">{k}</span><span className="text-dim">{d}</span></li>)}</ul></Panel>;
}

type Test = { id: number; status: string; request: { from: string; to: string; strategies: string[] }; metrics?: Metrics };
function Tester() {
  const { go } = useTerminal(), { data: tests } = useData<Test[]>("/backtests"), t = tests?.find((x) => x.status === "DONE");
  const { data: d } = useData<{ request: { limits: { capital: number } }; result: { equity: { ts: number; equity: number }[] } }>(t ? `/backtests/${t.id}` : null);
  if (!t) return <Empty>No backtest yet. <button className="text-act underline" onClick={() => go("lab")}>Run one in the Strategy lab</button></Empty>;
  const m = t.metrics!;
  return (
    <div className="grid gap-4 px-3 pb-2 md:grid-cols-[1fr_18rem]">
      <div className="min-w-0">{d && <LineChart h={118} label={`${t.request.strategies.map(words).join(", ")}: all stocks, ${dmy(t.request.from)} to ${dmy(t.request.to)}`} base={d.request.limits.capital} fmt={(v) => inr(v)} points={d.result.equity.map((e) => ({ x: dmy(e.ts), y: e.equity }))} />}</div>
      <dl className="grid content-start gap-y-0.5">{([["Net result", signed(m.net, 0, "₹"), tone(m.net)], ["Charges", inr(m.costs), ""], ["Trades", String(m.trades), ""], ["Win rate", m.win_rate == null ? "–" : `${num(m.win_rate, 1)}%`, ""], ["Profit factor", num(m.profit_factor), ""], ["Largest drawdown", `${num(m.max_drawdown_pct, 1)}%`, ""]] as const).map(([k, v, c]) => <div key={k} className="flex justify-between border-b border-line/50 py-0.5"><dt className="text-dim">{k}</dt><dd className={c}>{v}</dd></div>)}</dl>
    </div>
  );
}

/** Volume traded at each price, drawn from the right edge over the candles on screen. */
class Profile implements ISeriesPrimitive<Time> {
  data: Data["series"] | null = null; show = true;
  private at: SeriesAttachedParameter<Time> | null = null;
  attached(p: SeriesAttachedParameter<Time>) { this.at = p; }
  detached() { this.at = null; }
  update() { this.at?.requestUpdate(); }
  paneViews() {
    return [{ zOrder: () => "bottom" as const, renderer: () => ({ draw: (target: Parameters<IPrimitivePaneRenderer["draw"]>[0]) => {
      const p = this.at, d = this.data, r = p?.chart.timeScale().getVisibleLogicalRange();
      if (!p || !d || !r || !this.show) return;
      const a = Math.max(0, Math.floor(r.from)), b = Math.min(d.ts.length - 1, Math.ceil(r.to)); if (b <= a) return;
      let lo = Infinity, hi = -Infinity; for (let i = a; i <= b; i++) { lo = Math.min(lo, d.low[i]!); hi = Math.max(hi, d.high[i]!); }
      const N = 40, step = (hi - lo) / N, bins = Array(N).fill(0); if (!(step > 0)) return;
      for (let i = a; i <= b; i++) { const x = Math.min(N - 1, Math.floor((d.low[i]! - lo) / step)), y = Math.min(N - 1, Math.floor((d.high[i]! - lo) / step)); for (let k = x; k <= y; k++) bins[k] += d.volume[i]! / (y - x + 1); }
      const top = Math.max(...bins); if (!top) return;
      target.useMediaCoordinateSpace(({ context: c, mediaSize }) => bins.forEach((v, k) => {
        const y1 = p.series.priceToCoordinate(lo + step * (k + 1)), y2 = p.series.priceToCoordinate(lo + step * k); if (y1 == null || y2 == null) return;
        const w = (v / top) * mediaSize.width * 0.2; c.fillStyle = v === top ? "rgba(247,154,28,.5)" : "rgba(166,153,140,.24)"; c.fillRect(mediaSize.width - w, y1, w, Math.max(1, y2 - y1 - 1));
      }));
    } }) }];
  }
}

function Canvas({ data, on, plan }: { data: Data; on: On; plan?: Opp }) {
  const box = useRef<HTMLDivElement>(null), ref = useRef<{ chart: IChartApi; s: Record<string, ISeriesApi<"Candlestick"> | ISeriesApi<"Line"> | ISeriesApi<"Histogram">>; markers: ReturnType<typeof createSeriesMarkers<Time>>; lines: IPriceLine[]; profile: Profile; fitted: boolean } | null>(null);
  const [tip, setTip] = useState<number | null>(null);
  const daily = data.tf === "1d";
  useEffect(() => {
    const chart = createChart(box.current!, {
      autoSize: true, layout: { background: { type: ColorType.Solid, color: "#121010" }, textColor: "#a6998c", fontFamily: getComputedStyle(document.body).fontFamily, fontSize: 11, panes: { separatorColor: "#2c2521" } },
      grid: { vertLines: { color: "#1d1917" }, horzLines: { color: "#1d1917" } }, rightPriceScale: { borderColor: "#2c2521" }, timeScale: { borderColor: "#2c2521", timeVisible: !daily, secondsVisible: false, rightOffset: 6 }, crosshair: { mode: 0 },
    });
    const line = (color: string, pane = 0, style = LineStyle.Solid, width: 1 | 2 = 2) => chart.addSeries(LineSeries, { color, lineWidth: width, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }, pane);
    const price = chart.addSeries(CandlestickSeries, { upColor: "#1fae8e", downColor: "#f0564a", wickUpColor: "#1fae8e", wickDownColor: "#f0564a", borderVisible: false });
    const s = {
      price, volume: chart.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false }),
      ema9: line(LINES.ema9[1]), ema20: line(LINES.ema20[1]), ema50: line(LINES.ema50[1]), vwap: line(LINES.vwap[1], 0, LineStyle.Dashed), bb_up: line(LINES.bb[1], 0, LineStyle.Dashed, 1), bb_lo: line(LINES.bb[1], 0, LineStyle.Dashed, 1),
      rsi: line("#f3eee8", 1), macd_hist: chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, 2), macd: line("#338ced", 2), macd_sig: line("#d97a08", 2),
    };
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
    price.priceScale().applyOptions({ scaleMargins: { top: 0.06, bottom: 0.18 } });
    for (const p of [30, 70]) s.rsi.createPriceLine({ price: p, color: "#2c2521", lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, title: "" });
    chart.panes()[0].setStretchFactor(5); chart.panes()[1].setStretchFactor(1); chart.panes()[2].setStretchFactor(1);
    const profile = new Profile(); price.attachPrimitive(profile);
    ref.current = { chart, s, profile, markers: createSeriesMarkers(price, []), lines: [], fitted: false };
    chart.subscribeCrosshairMove((e) => setTip(e.logical == null || !e.point ? null : Math.round(e.logical)));
    return () => { chart.remove(); ref.current = null; };
  }, [daily]);

  useEffect(() => {
    const r = ref.current; if (!r) return;
    const d = data.series, t = d.ts.map((x) => (x + IST) as UTCTimestamp);
    const set = (k: string, col: Col | undefined, show = true) => r.s[k].setData(show && col ? (t.map((time, i) => (col[i] == null ? { time } : { time, value: col[i]! })) as never) : []);
    r.profile.data = d; r.profile.show = on.profile; r.profile.update();
    r.s.price.setData(t.map((time, i) => ({ time, open: d.open[i]!, high: d.high[i]!, low: d.low[i]!, close: d.close[i]! })) as never);
    r.s.volume.setData(t.map((time, i) => ({ time, value: d.volume[i]!, color: d.close[i]! >= d.open[i]! ? "#1fae8e55" : "#f0564a55" })) as never);
    set("ema9", d.ema9, on.ema9); set("ema20", d.ema20, on.ema20); set("ema50", d.ema50, on.ema50); set("vwap", d.vwap, on.vwap); set("bb_up", d.bb_up, on.bb); set("bb_lo", d.bb_lo, on.bb);
    set("rsi", d.rsi); set("macd", d.macd); set("macd_sig", d.macd_sig);
    r.s.macd_hist.setData(t.map((time, i) => ({ time, value: d.macd_hist[i] ?? 0, color: (d.macd_hist[i] ?? 0) >= 0 ? "#1fae8e88" : "#f0564a88" })) as never);
    const step = data.tf_minutes * 60, snap = (ts: number) => { let k = -1; for (let i = d.ts.length - 1; i >= 0; i--) if (d.ts[i] <= ts) { k = i; break; } return k >= 0 && ts < d.ts[k] + Math.max(step, 86400) ? t[k] : null; };
    const marks: SeriesMarker<Time>[] = [];
    for (const x of data.trades) {
      const long = x.side === "BUY", a = snap(x.entry_ts), b = snap(x.exit_ts);
      if (a != null) marks.push({ time: a, position: long ? "belowBar" : "aboveBar", shape: long ? "arrowUp" : "arrowDown", color: "#f3eee8", text: long ? "Buy" : "Sell" });
      if (b != null) marks.push({ time: b, position: long ? "aboveBar" : "belowBar", shape: "circle", color: x.net >= 0 ? "#1fae8e" : "#f0564a", text: `Exit ${signed(x.net, 0, "₹")}` });
    }
    r.markers.setMarkers(marks.sort((a, b) => (a.time as number) - (b.time as number)));
    r.lines.forEach((l) => r.s.price.removePriceLine(l));
    const lv: [string, number, string][] = plan ? [["Stop", plan.stop, "#f0564a"], ["Target", plan.target, "#1fae8e"]] : [];
    if (on.levels && !daily) for (const [k, v] of Object.entries(data.levels)) lv.push([LEVELS[k], v, "#7d6f62"]);
    r.lines = lv.map(([title, price, color]) => r.s.price.createPriceLine({ title, price, color, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: true }));
    if (!r.fitted) { r.chart.timeScale().setVisibleLogicalRange({ from: t.length - 130, to: t.length + 6 }); r.fitted = true; }
  }, [data, on, plan, daily]);

  const d = data.series, i = tip != null && tip >= 0 && tip < d.ts.length ? tip : d.ts.length - 1;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap gap-x-3 px-2 py-1 text-xs text-dim">{(["open", "high", "low", "close"] as const).map((k) => <span key={k}>{k[0].toUpperCase()} <span className="text-text">{num(d[k][i])}</span></span>)}<span>Vol <span className="text-text">{num(d.volume[i], 0)}</span></span><span>RSI <span className="text-text">{num(d.rsi[i], 1)}</span></span><span>MACD <span className="text-text">{num(d.macd[i])}</span> signal <span className="text-text">{num(d.macd_sig[i])}</span></span></div>
      <div ref={box} className="min-h-0 flex-1" role="img" aria-label={`${data.symbol} ${data.tf} candlestick chart with volume, RSI and MACD`} />
    </div>
  );
}
