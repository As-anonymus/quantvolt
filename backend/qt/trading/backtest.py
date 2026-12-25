"""Event-driven backtest over a feature panel, using the same engine and risk rules as paper trading."""
from collections import defaultdict
from dataclasses import asdict

import numpy as np

from ..market import day_number, ist, minute_of_day
from ..quant.features import INDEX, Panel
from ..quant.scan import BAR, scan
from .engine import Engine
from .metrics import summarise
from .risk import Limits


def run_backtest(panel: Panel, strategies: dict[str, dict], limits: Limits, sectors: dict[str, str],
                 start: int = 0, end: int | None = None, slippage_bps: float = 3.0) -> dict:
    cands = scan(panel, strategies, sectors, start, end)
    bars = {s: dict(zip(f.index.tolist(), f[["open", "high", "low", "close", "volume"]].to_numpy().tolist())) for s, f in panel.stocks.items()}
    times = sorted({t for b in bars.values() for t in b if t >= start and (end is None or t < end)})
    eng = Engine(limits, env="BACKTEST", slippage_bps=slippage_bps)
    equity, day = [], None
    for t in times:
        d = int(day_number(t))
        if d != day:
            if day is not None:
                _force_flat(eng, prev, bars)
                equity.append({"ts": prev, "equity": round(eng.equity(), 2)})
            day = d
            eng.start_day(ist(t).date().isoformat())
        for sym in [*eng.pending, *(s for s in eng.positions if s not in eng.pending)]:
            if b := bars[sym].get(t):
                eng.on_price(t, sym, *b)
        eng.on_close(t + BAR, cands.get(t + BAR, []), {s: bars[s][t][3] for s in eng.positions if t in bars[s]})
        prev = t
    if times:
        _force_flat(eng, prev, bars)
        equity.append({"ts": prev, "equity": round(eng.equity(), 2)})
    return report(eng, equity, limits.capital, panel, times)


def _force_flat(eng: Engine, t: int, bars):
    """Safety net for a stock whose data stops before square-off: close at its last known price."""
    for p in list(eng.positions.values()):
        eng._exit(t, p, p.last * (1 - p.side * eng.slip), "NO_DATA")
    eng._cancel_pending("Session ended", t)


def report(eng: Engine, equity, capital, panel, times) -> dict:
    trades = [asdict(t) for t in eng.trades]
    curve = [capital, *(e["equity"] for e in equity)]
    split = int(len(equity) * 0.7)
    cut = equity[split]["ts"] if split < len(equity) else 0
    cut_day = int(day_number(cut)) if cut else 0
    first = [t for t in trades if day_number(t["entry_ts"]) < cut_day]
    last = [t for t in trades if day_number(t["entry_ts"]) >= cut_day]
    by = defaultdict(list)
    for t in trades:
        by[t["strategy"]].append(t)
    regimes = defaultdict(lambda: [0, 0.0])
    regime_at = panel.regime.regime.to_dict() if len(panel.regime) else {}
    for t in trades:
        r = regimes[regime_at.get(t["entry_ts"] - BAR, "UNCERTAIN")]
        r[0] += 1
        r[1] += t["net"]
    bench = None
    if INDEX in panel.indices and times:
        c = panel.indices[INDEX].close
        c = c[(c.index >= times[0]) & (c.index <= times[-1])]
        bench = round((c.iloc[-1] / c.iloc[0] - 1) * 100, 2) if len(c) else None
    rejected = defaultdict(int)
    for s in eng.signals:
        if s["decision"] == "REJECTED":
            rejected[next(c["name"] for c in s["risk_checks"] if not c["ok"])] += 1
    return {
        "metrics": summarise(trades, curve, capital),
        "in_sample": summarise(first, curve[:split + 1], capital), "out_sample": summarise(last, curve[split:], capital),
        "split_ts": cut, "by_strategy": {k: summarise(v, [], capital) for k, v in sorted(by.items())},
        "by_regime": {k: {"trades": n, "net": round(v, 2)} for k, (n, v) in sorted(regimes.items())},
        "exits": {k: sum(t["exit_reason"] == k for t in trades) for k in sorted({t["exit_reason"] for t in trades})},
        "signals": len(eng.signals), "rejected_by": dict(sorted(rejected.items(), key=lambda x: -x[1])),
        "benchmark_pct": bench, "equity": equity, "trades": trades}
