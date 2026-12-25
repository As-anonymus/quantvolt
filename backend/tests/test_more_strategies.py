"""The seven later strategies: each fires on the pattern it is named after, and not without it."""
import numpy as np
import pandas as pd
import pytest

from qt.quant.features import build_panel
from qt.quant.strategies import STRATEGIES, defaults, evaluate, explain
from tests.helpers import synthetic

NEW = ("gap_go", "gap_fade", "pullback", "squeeze", "false_break", "leader", "late_day")
CALM = dict(day=1, minute=660, open=100.0, high=100.2, low=99.8, close=100.0, atr=0.5, ema9=100.0, ema20=100.0, ema50=100.0, vwap=100.0, vwap_atr=0.0,
            vol_ratio=1.0, rvol=1.0, adx=15.0, st_dir=0, structure=0, clv=0.0, rs=0.0, chg=0.0, gap=0.0, pdc=100.0, pdh=103.0, pdl=97.0, orh=101.0, orl=99.0,
            bb_up=101.0, bb_lo=99.0, bb_squeeze=1.0, range_hi=101.0, range_lo=99.0, resistance=103.0, support=97.0, first30=0.0, rsi=50.0)


def bars(n=12, before=None, **last):
    f = pd.DataFrame([{**CALM, **(before or {})}] * n)
    for k, v in last.items():
        f.loc[n - 1, k] = v
    return f


CASES = {
    "gap_go": (dict(gap=0.015, minute=600, chg=0.013), dict(close=101.3, open=100.9, high=101.4, vol_ratio=2.5, clv=0.8)),
    "gap_fade": (dict(gap=-0.015, minute=600, orh=99.2, orl=98.2, close=98.8, open=98.8), dict(close=99.4, open=98.9, high=99.5, vol_ratio=1.5, clv=0.8)),
    "pullback": (dict(ema9=101.0, ema20=100.5, ema50=99.5, adx=28.0, st_dir=1, low=100.4, close=100.7, open=100.8), dict(close=101.3, open=100.8, high=101.4)),
    "squeeze": (dict(bb_squeeze=0.5), dict(close=101.4, open=100.8, high=101.5, vol_ratio=2.5, clv=0.8)),
    "false_break": (dict(support=99.0, pdl=99.0, low=98.7, close=98.9, open=99.0), dict(close=99.5, open=98.9, high=99.6, clv=0.8)),
    "leader": (dict(rs=0.02, structure=1, vwap=99.0), dict(close=101.3, open=100.9, high=101.4, vol_ratio=1.6)),
    "late_day": (dict(minute=840, first30=0.008, chg=0.012, vwap=99.5, close=100.4, open=100.5), dict(minute=845, close=100.8, open=100.4, high=100.9)),
}


def mirror(d):
    """The same picture upside down around 100, so every long pattern also proves its short."""
    out = {}
    swap = {"high": "low", "low": "high", "pdh": "pdl", "pdl": "pdh", "orh": "orl", "orl": "orh", "bb_up": "bb_lo", "bb_lo": "bb_up",
            "range_hi": "range_lo", "range_lo": "range_hi", "resistance": "support", "support": "resistance"}
    for k, v in d.items():
        if k in ("gap", "chg", "rs", "structure", "st_dir", "clv", "first30", "vwap_atr"):
            out[k] = -v
        elif k in ("open", "close", "ema9", "ema20", "ema50", "vwap", "pdc") or k in swap:
            out[swap.get(k, k)] = 200 - v
        else:
            out[k] = v
    return out


@pytest.mark.parametrize("name", NEW)
def test_fires_long_and_short_on_its_own_pattern(name):
    before, last = CASES[name]
    for b, l, side in ((before, last, 1), (mirror(before), mirror(last), -1)):
        res = evaluate(name, bars(before=b, **l), pd.DataFrame(), defaults(name))
        assert res.fire[-1] and np.sign(res.score[-1]) == side, (name, side)


@pytest.mark.parametrize("name", NEW)
def test_stays_quiet_in_a_flat_market(name):
    assert not evaluate(name, bars(), pd.DataFrame(), defaults(name)).fire.any()


@pytest.mark.parametrize("name,key,value", [
    ("gap_go", "vol_ratio", 1.0), ("gap_fade", "clv", -0.5), ("squeeze", "vol_ratio", 1.0), ("false_break", "clv", -0.5), ("leader", "vol_ratio", 0.8)])
def test_needs_its_confirmation(name, key, value):
    before, last = CASES[name]
    assert not evaluate(name, bars(before=before, **{**last, key: value}), pd.DataFrame(), defaults(name)).fire[-1]


def test_there_are_fourteen_and_each_can_explain_itself():
    assert len(STRATEGIES) == 14
    r = bars().iloc[-1].to_dict() | {"macd_hist": 0, "move6": 0, "z20": 0, "money_flow": 0}
    for n in STRATEGIES:
        assert len(explain(n, r, 0.5, 1, "SIDEWAYS")) >= 3


def test_scanner_window_gives_the_same_answer_as_full_history():
    """The scanner scores only the last 12 candles of each stock. That must match scoring everything."""
    p = build_panel({"A": synthetic(20, 5), "NIFTY 50": synthetic(20, 3), "NIFTY BANK": synthetic(20, 4)})
    f = p.stocks["A"]
    for name in STRATEGIES:
        full = evaluate(name, f, p.regime, defaults(name))
        for end in range(1200, 1500, 7):
            part = evaluate(name, f.iloc[end - 12:end], p.regime, defaults(name))
            assert part.score[-1] == pytest.approx(full.score[end - 1]) and part.fire[-1] == full.fire[end - 1], (name, end)
