"""Strategies built without code: the rules do what their words say, both ways round, and stay safe to store and edit."""
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from qt.quant import custom
from qt.quant.custom import CONDITIONS, Spec, build
from qt.quant.features import build_panel
from qt.quant.strategies import STRATEGIES, evaluate
from tests.helpers import synthetic
from tests.test_api import H, anon, client  # noqa: F401
from tests.test_more_strategies import bars, mirror

# before, last bar: a picture in which the buying form of each condition is newly true
TRUE = {
    "above_vwap": ({}, dict(close=100.5)), "cross_vwap": (dict(close=99.9), dict(close=100.5)), "above_ema20": ({}, dict(close=100.5)),
    "day_with": ({}, dict(chg=0.015)), "day_against": ({}, dict(chg=-0.015)), "gap_with": ({}, dict(gap=0.01)), "gap_against": ({}, dict(gap=-0.01)),
    "candle": ({}, dict(close=100.5)), "break_open": ({}, dict(close=101.2)), "break_day": ({}, dict(close=103.2)), "break_hour": ({}, dict(close=101.2)),
    "averages": ({}, dict(ema9=102, ema20=101, ema50=100)), "supertrend": ({}, dict(st_dir=1)), "structure": ({}, dict(structure=1)),
    "trend_strong": ({}, dict(adx=30)), "trend_weak": (dict(adx=40), dict(adx=15)), "rsi_low": ({}, dict(rsi=25)), "rsi_high": ({}, dict(rsi=60)),
    "macd": (dict(macd_hist=-0.1), dict(macd_hist=0.1)), "macd_cross": (dict(macd_hist=-0.1), dict(macd_hist=0.1)), "fast_move": (dict(move6=0.0), dict(move6=2.5)),
    "stretched": (dict(z20=0.0), dict(z20=-2.5)), "beats_nifty": ({}, dict(rs=0.015)), "volume": ({}, dict(vol_ratio=2)), "day_volume": ({}, dict(rvol=2)),
    "money_flow": (dict(money_flow=0.0), dict(money_flow=0.4)), "quiet": (dict(bb_squeeze=0.5), {}),
}


def flip(d):
    out = {k: v for k, v in mirror({k: v for k, v in d.items() if k not in ("rsi", "macd_hist", "move6", "z20", "money_flow")}).items()}
    out |= {k: -d[k] for k in ("macd_hist", "move6", "z20", "money_flow") if k in d}
    return out | ({"rsi": 100 - d["rsi"]} if "rsi" in d else {})


@pytest.mark.parametrize("cid", CONDITIONS)
def test_each_condition_matches_its_words_both_ways(cid):
    before, last = TRUE[cid]
    c = CONDITIONS[cid]
    for b, l, side in ((before, last, 1), (flip(before), flip(last), -1)):
        got = np.asarray(c.fn(bars(before=b, **l), side, c.value), bool)
        assert got[-1], (cid, side)
        if cid not in ("quiet",):
            assert not got[-2], (cid, side)
        if not c.neutral:
            assert not np.asarray(c.fn(bars(before=b, **l), -side, c.value), bool)[-1], (cid, side)


def fire(spec, f):
    return evaluate(build("x", spec), f, pd.DataFrame(), spec.exits)


def test_all_or_at_least_n_conditions():
    rules = [{"id": "above_vwap"}, {"id": "volume", "value": 2}, {"id": "supertrend"}]
    f = bars(close=100.5, vol_ratio=3)  # two of the three hold
    assert not fire(Spec(title="All", rules=rules), f).fire[-1]
    r = fire(Spec(title="Two", rules=rules, need=2), f)
    assert r.fire[-1] and r.score[-1] == pytest.approx(0.7 * 2 / 3)


def test_direction_and_entry_hours():
    down = bars(close=99.5)
    rule = [{"id": "above_vwap"}]
    assert fire(Spec(title="Both", rules=rule), down).score[-1] < 0
    assert not fire(Spec(title="Buy", rules=rule, direction="buy"), down).fire.any()
    assert fire(Spec(title="Sell", rules=rule, direction="sell"), down).fire[-1]
    # the candle that starts at 11:00 is only known at 11:05
    assert not fire(Spec(title="Early", rules=rule, before=664), down).fire.any()
    assert fire(Spec(title="Just", rules=rule, before=665), down).fire[-1]


@pytest.mark.parametrize("bad", [
    {"rules": []}, {"rules": [{"id": "__import__"}]}, {"rules": [{"id": "volume", "value": 999}]}, {"rules": [{"id": "volume"}]},
    {"rules": [{"id": "macd"}, {"id": "macd"}]}, {"rules": [{"id": "macd"}], "need": 2}, {"rules": [{"id": "macd"}], "after": 800, "before": 700},
    {"rules": [{"id": "macd"}], "exits": {"stop_atr": 0}}, {"rules": [{"id": "macd"}], "title": "  a "}])
def test_unusable_strategies_are_refused(bad):
    with pytest.raises(ValidationError):
        Spec(**{"title": "Fine", **bad})


def test_words_follow_the_direction():
    r = [{"id": "rsi_low", "value": 30}]
    assert "RSI is below 30" in Spec(title="Dip", rules=r, direction="buy").summary()
    assert "RSI is above 70" in Spec(title="Top", rules=r, direction="sell").summary()


def panel():
    return build_panel({k: synthetic(days=26, seed=n) for k, n in (("NIFTY 50", 9), ("A", 2), ("B", 3))})


def test_preview_agrees_with_the_scanner():
    from qt.quant.scan import scan
    p, spec = panel(), Spec(title="Cross", rules=[{"id": "cross_vwap"}])
    out = custom.preview(spec, p, sessions=5)
    STRATEGIES["cross"] = build("cross", spec)
    start = int(sorted(set(p.regime.index // 86400))[-5]) * 86400
    assert out["signals"] == sum(len(v) for v in scan(p, {"cross": spec.exits}, {}, start).values()) > 0
    assert out["sessions"] == 5 and 0 < out["true_pct"][0] < 100


def test_templates_are_valid_and_none_reads_the_future():
    p = panel()
    f = p.stocks["A"]
    for t in custom.TEMPLATES:
        spec = Spec(**t["spec"])
        whole, cut = fire(spec, f), fire(spec, f.iloc[:700])
        assert (whole.fire[:700] == cut.fire).all()


BODY = {"title": "My dip buyer", "rules": [{"id": "cross_vwap"}, {"id": "volume", "value": 1}], "exits": {"stop_atr": 2}}


def test_create_edit_test_and_delete(client, monkeypatch):  # noqa: F811
    from qt.runtime import rt
    assert client.post("/api/strategies", json=BODY).status_code == 403
    name = client.post("/api/strategies", json=BODY, headers=H).json()["name"]
    assert name == "my_dip_buyer"
    get = lambda: {s["name"]: s for s in client.get("/api/strategies").json()}
    mine = get()[name]
    assert not mine["enabled"] and mine["params"]["stop_atr"] == 2 and mine["spec"]["title"] == "My dip buyer"
    assert client.post("/api/strategies", json=BODY, headers=H).status_code == 409

    monkeypatch.setattr(rt, "panel", panel())
    monkeypatch.setattr(rt, "last_bar", int(rt.panel.regime.index[-1]))
    assert client.post("/api/strategy-builder/preview", json=BODY, headers=H).json()["sessions"] > 0
    rid = client.post("/api/backtests", json={"strategies": {name: {}}, "sessions": 5}, headers=H).json()["id"]
    done = client.get(f"/api/backtests/{rid}").json()
    assert done["status"] == "DONE" and "crosses above VWAP" in done["request"]["rules"][name] and rt.testing == []

    client.put(f"/api/strategies/{name}", json={"enabled": True, "params": {"stop_atr": 4}}, headers=H)
    assert client.put(f"/api/strategies/{name}/rules", json={**BODY, "title": "Renamed"}, headers=H).status_code == 200
    assert get()[name]["title"] == "Renamed" and get()[name]["enabled"] and get()[name]["params"]["stop_atr"] == 2

    monkeypatch.setattr(rt, "testing", [name])
    assert client.delete(f"/api/strategies/{name}", headers=H).status_code == 409
    monkeypatch.setattr(rt, "testing", [])
    assert client.delete(f"/api/strategies/{name}", headers=H).status_code == 200
    assert name not in get()
    assert client.post("/api/strategies", json=BODY, headers=H).json()["name"] == "my_dip_buyer_2", "a used name would mix old and new results"


def test_built_in_strategies_cannot_be_edited_or_deleted(client):  # noqa: F811
    assert client.delete("/api/strategies/momentum", headers=H).status_code == 404
    assert client.put("/api/strategies/momentum/rules", json=BODY, headers=H).status_code == 404


def test_saved_strategies_return_after_a_restart(client):  # noqa: F811
    from fastapi.testclient import TestClient
    from qt.api import app
    name = client.post("/api/strategies", json=BODY, headers=H).json()["name"]
    custom.load({})
    with TestClient(app):
        assert name in STRATEGIES
