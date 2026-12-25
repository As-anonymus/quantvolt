import numpy as np
import pytest

from qt.quant.features import build_panel
from qt.quant.scan import scan
from qt.quant.strategies import defaults
from qt.trading.backtest import run_backtest
from qt.trading.risk import Limits
from tests.helpers import synthetic

LOOSE = Limits(capital=100_000, min_net_rr=0, min_turnover_5m=0, max_trades_per_day=100, max_daily_deploy_pct=1000)


def raw(n=1125):
    d = {f"S{i}": synthetic(15, i, 0.0002 * (-1) ** i) for i in range(4)}
    d |= {"NIFTY 50": synthetic(15, 50), "NIFTY BANK": synthetic(15, 51)}
    return {k: v.iloc[:n] for k, v in d.items()}


SECTORS = {f"S{i}": f"X{i}" for i in range(4)}
STRATS = {s: defaults(s) for s in ("momentum", "breakout", "volume", "mean_reversion", "vwap")}


def test_backtest_books_balance():
    r = run_backtest(build_panel(raw()), STRATS, LOOSE, SECTORS)
    assert r["metrics"]["trades"] > 5
    assert r["equity"][-1]["equity"] == pytest.approx(100_000 + sum(t["net"] for t in r["trades"]), abs=0.1)
    assert all(t["net"] == pytest.approx(t["gross"] - t["costs"]) and t["costs"] > 0 for t in r["trades"])


def test_no_position_is_held_overnight():
    r = run_backtest(build_panel(raw()), STRATS, LOOSE, SECTORS)
    assert all((t["entry_ts"] + 19800) // 86400 == (t["exit_ts"] + 19800) // 86400 for t in r["trades"])


def test_past_trades_do_not_change_when_future_data_arrives():
    """End-to-end look-ahead check: rerun with later sessions removed."""
    cut = 75 * 12
    full = run_backtest(build_panel(raw()), STRATS, LOOSE, SECTORS)["trades"]
    part = run_backtest(build_panel(raw(cut)), STRATS, LOOSE, SECTORS)["trades"]
    end = synthetic(15, 0).ts.iloc[cut]
    assert part and [t for t in full if t["entry_ts"] < end] == part


def test_scan_groups_candidates_by_bar_close():
    p = build_panel(raw())
    c = scan(p, STRATS, SECTORS)
    bar_starts = set(np.asarray(p.stocks["S0"].index))
    assert c and all(ts - 300 in bar_starts for ts in c)
