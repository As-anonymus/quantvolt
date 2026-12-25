"""Turns strategy results into trade candidates. Used unchanged by backtest, replay and paper trading."""
from ..market import TF_MIN
from ..trading.engine import Candidate
from .features import Panel
from .strategies import evaluate, explain, regime_allows

BAR = TF_MIN["5m"] * 60


def scan(panel: Panel, strategies: dict[str, dict], sectors: dict[str, str], start: int = 0, end: int | None = None) -> dict[int, list[Candidate]]:
    """Candidates keyed by the time their bar CLOSED, which is the first moment they can be known."""
    out: dict[int, list[Candidate]] = {}
    regimes = panel.regime.regime.to_dict() if len(panel.regime) else {}
    for sym, f in panel.stocks.items():
        for name, params in strategies.items():
            res = evaluate(name, f, panel.regime, params)
            for i in res.fire.nonzero()[0]:
                ts = int(f.index[i])
                if ts < start or (end is not None and ts >= end):
                    continue
                side, regime = (1 if res.score[i] > 0 else -1), regimes.get(ts, "UNCERTAIN")
                row = f.iloc[i]
                if not regime_allows(name, regime, side) or not row.atr > 0:
                    continue
                out.setdefault(ts + BAR, []).append(Candidate(
                    symbol=sym, sector=sectors.get(sym, "Unknown"), strategy=name, side=side, score=float(res.score[i]),
                    regime=regime, close=float(row.close), atr=float(row.atr), turnover=float(row.turnover or 0),
                    volume=float(row.volume), reasons=explain(name, row, float(res.score[i]), side, regime), params=params))
    return out
