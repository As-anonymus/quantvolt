"""Scanner and market overview as they stood at one moment. Nothing after `ts` is read."""
import numpy as np
import pandas as pd

from ..trading.costs import round_trip
from ..trading.engine import levels
from ..trading.risk import Limits
from .features import Panel
from .strategies import STRATEGIES, confluence_parts, evaluate, explain, regime_allows


def _n(x, d=2):
    return None if x is None or not np.isfinite(x) else round(float(x), d)


def regime_at(panel: Panel, ts: int) -> dict:
    if ts not in panel.regime.index:
        return {"label": "UNCERTAIN", "score": None, "above_vwap": None, "advancing": None, "vol_ratio": None}
    r = panel.regime.loc[ts]
    return {"label": r.regime, **{k: _n(r[k], 3) for k in ("score", "above_vwap", "advancing", "vol_ratio")}}


def _tags(r, regime: str) -> list[str]:
    near = lambda level: abs(r.close - level) <= 0.5 * r.atr
    rules = [
        ("High momentum", abs(r.move6) >= 3), ("Volume surge", r.vol_ratio >= 3),
        ("VWAP breakout", r.vol_ratio >= 1.5 and 0 < abs(r.vwap_atr) <= 1), ("Near support", near(r.support)),
        ("Near resistance", near(r.resistance)), ("Strong vs NIFTY", r.rs >= 0.01), ("Weak vs NIFTY", r.rs <= -0.01),
        ("Unusual range", (r.high - r.low) >= 2.5 * r.atr), ("Possible reversal", abs(r.z20) >= 2 and (r.rsi <= 30 or r.rsi >= 70)),
    ]
    return [name for name, ok in rules if ok]


def opportunities(panel: Panel, ts: int, strategies: dict[str, dict], limits: Limits, sectors: dict[str, str]) -> list[dict]:
    tails, last = [], []
    for sym, f in panel.stocks.items():
        i = f.index.searchsorted(ts, side="right")
        if i < 12 or f.index[i - 1] != ts:
            continue  # no candle for this moment: the stock is left out rather than shown with an old price
        tails.append(f.iloc[i - 12:i])
        last.append(sym)
    if not tails:
        return []
    joined, ends = pd.concat(tails), np.arange(len(tails)) * 12 + 11
    regime = regime_at(panel, ts)["label"]
    results = {n: evaluate(n, joined, panel.regime, p) for n, p in strategies.items()}
    parts = confluence_parts(joined, panel.regime)
    out = []
    for sym, i in zip(last, ends):
        r = joined.iloc[i]
        if not r.atr > 0:
            continue
        picks = []
        for n, res in results.items():
            sc = float(res.score[i])
            side = 1 if sc > 0 else -1
            allowed = regime_allows(n, regime, side)
            picks.append((bool(res.fire[i]) and allowed, allowed, abs(sc), n, sc, side))
        fired, allowed, _, name, score, side = max(picks)
        lv = levels(float(r.close), float(r.atr), side, strategies[name])
        qty = max(1, int(limits.capital * limits.max_alloc_per_trade_pct / 100 / r.close))
        cost = round_trip(r.close, lv["target"], qty, side)
        rr = (abs(lv["target"] - r.close) * qty - cost) / (abs(r.close - lv["stop"]) * qty + cost)
        trend = np.sign(r.ema9 - r.ema20) + np.sign(r.ema20 - r.ema50) + r.st_dir
        out.append({
            "symbol": sym, "sector": sectors.get(sym, "Unknown"), "price": _n(r.close), "chg": _n(r.chg * 100), "volume": _n(r.volume, 0),
            "turnover_cr": _n(r.turnover / 1e7), "rvol": _n(r.rvol), "vol_ratio": _n(r.vol_ratio), "rsi": _n(r.rsi, 1), "adx": _n(r.adx, 1),
            "rs": _n(r.rs * 100), "vwap_atr": _n(r.vwap_atr), "trend": "UP" if trend >= 2 else "DOWN" if trend <= -2 else "MIXED",
            "action": ("BUY" if side > 0 else "SELL") if fired else "NO TRADE", "bias": "LONG" if side > 0 else "SHORT", "allowed": allowed,
            "strategy": name, "strategy_title": STRATEGIES[name].title, "score": _n(abs(score)), **lv,
            "reward_risk": strategies[name]["reward_risk"], "net_rr": _n(rr), "hold_min": int(strategies[name]["max_hold_min"]),
            "ts": ts, "tags": _tags(r, regime), "reasons": explain(name, r, score, side, regime),
            "parts": {k: _n(v[i]) for k, v in parts.items()}, "liquid": bool(r.turnover >= limits.min_turnover_5m)})
    return sorted(out, key=lambda x: (x["action"] == "NO TRADE", not x["allowed"], -(x["score"] or 0), x["symbol"]))


def market_view(panel: Panel, ts: int, sectors: dict[str, str]) -> dict:
    def snap(f):
        i = f.index.searchsorted(ts, side="right")
        return f.iloc[i - 1] if i and f.index[i - 1] == ts else None
    rows = []
    for sym, f in panel.stocks.items():
        r = snap(f)
        if r is not None and np.isfinite(r.chg):
            rows.append({"symbol": sym, "sector": sectors.get(sym, "Unknown"), "price": _n(r.close), "chg": _n(r.chg * 100),
                         "rvol": _n(r.rvol), "turnover_cr": _n(r.turnover / 1e7)})
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r["sector"], []).append(r["chg"])
    by = lambda k, rev: sorted(rows, key=lambda r: (r[k] or 0, r["symbol"]), reverse=rev)[:8]
    idx = []
    for name, f in panel.indices.items():
        r = snap(f)
        if r is not None:
            day = f[(f.day == r.day) & (f.index <= ts)]
            idx.append({"name": name, "price": _n(r.close), "chg": _n(r.chg * 100), "spark": [_n(x) for x in day.close.tolist()]})
    return {"ts": ts, "regime": regime_at(panel, ts), "indices": idx,
            "breadth": {"advancing": sum(r["chg"] > 0 for r in rows), "declining": sum(r["chg"] < 0 for r in rows), "total": len(rows)},
            "sectors": sorted(({"sector": k, "chg": _n(sum(v) / len(v)), "stocks": len(v)} for k, v in groups.items()), key=lambda x: -x["chg"]),
            "gainers": by("chg", True), "losers": by("chg", False), "volume": by("rvol", True)}
