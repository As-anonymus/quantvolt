"""Performance metrics. A ratio that the data cannot support is None, never a flattering default."""
import math

import numpy as np


def _streak(flags) -> int:
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def summarise(trades: list[dict], daily_equity: list[float], capital: float) -> dict:
    """`daily_equity` starts with the opening equity, followed by one closing value per session."""
    net = np.array([t["net"] for t in trades], float)
    wins, losses = net[net > 0], net[net <= 0]
    eq = np.array(daily_equity, float)
    peak = np.maximum.accumulate(eq) if len(eq) else eq
    dd = float(((peak - eq) / peak).max() * 100) if len(eq) else 0.0
    ret = np.diff(eq) / eq[:-1] if len(eq) > 1 else np.array([])
    sd = ret.std(ddof=1) if len(ret) > 2 else 0
    down = math.sqrt((np.minimum(ret, 0) ** 2).mean()) if len(ret) > 2 else 0
    r = lambda x, n=2: None if x is None else round(float(x), n)
    n = len(net)
    return {
        "trades": n, "sessions": len(ret), "net": r(net.sum()), "return_pct": r(net.sum() / capital * 100),
        "gross": r(sum(t["gross"] for t in trades)), "costs": r(sum(t["costs"] for t in trades)),
        "win_rate": r(len(wins) / n * 100) if n else None,
        "profit_factor": r(wins.sum() / -losses.sum()) if n and losses.sum() < 0 else None,
        "expectancy": r(net.mean()) if n else None,
        "avg_win": r(wins.mean()) if len(wins) else None, "avg_loss": r(losses.mean()) if len(losses) else None,
        "payoff": r(wins.mean() / -losses.mean()) if len(wins) and len(losses) and losses.mean() < 0 else None,
        "sharpe": r(ret.mean() / sd * math.sqrt(252)) if sd > 0 else None,
        "sortino": r(ret.mean() / down * math.sqrt(252)) if down > 0 else None,
        "max_drawdown_pct": r(dd),
        "max_consecutive_wins": _streak(net > 0), "max_consecutive_losses": _streak(net <= 0),
        "avg_hold_min": r(np.mean([(t["exit_ts"] - t["entry_ts"]) / 60 for t in trades]), 0) if n else None,
    }
