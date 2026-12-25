import numpy as np
import pandas as pd
import pytest

from qt.quant import indicators as ind
from qt.quant.features import build_panel, compute_features
from qt.quant.regime import classify
from qt.quant.strategies import STRATEGIES, defaults, evaluate, regime_allows
from tests.helpers import synthetic


def test_ema_matches_hand_calculation():
    out = ind.ema(pd.Series([1.0, 2.0, 3.0]), 3)  # alpha = 0.5
    assert list(out) == [1.0, 1.5, 2.25]


def test_rsi_matches_wilder_reference():
    # Widely published 14-period worked example (first value 70.46 with SMA seed).
    px = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826, 45.8931,
          46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328]
    out = ind.rsi(pd.Series(px), 14)
    assert out.iloc[:14].isna().all()
    assert out.iloc[14] == pytest.approx(70.53, abs=0.1)
    assert out.iloc[15] == pytest.approx(66.32, abs=0.1)


def test_rsi_is_100_when_price_only_rises():
    assert ind.rsi(pd.Series(np.arange(1, 30.0)), 14).iloc[-1] == 100


def test_atr_of_constant_range_is_that_range():
    n = 40
    df = pd.DataFrame({"high": [11.0] * n, "low": [9.0] * n, "close": [10.0] * n})
    assert ind.atr(df, 14).iloc[-1] == pytest.approx(2.0)


def test_supertrend_flips_with_direction():
    up = np.linspace(100, 130, 60)
    c = np.concatenate([up, np.linspace(130, 95, 60)])
    df = pd.DataFrame({"high": c + .5, "low": c - .5, "close": c})
    d = ind.supertrend(df, 10, 3)[1]
    assert d.iloc[55] == 1 and d.iloc[-1] == -1


def test_vwap_resets_each_session():
    df = synthetic(2)
    v = compute_features(df).vwap
    first = df.iloc[75]
    assert v.iloc[75] == pytest.approx((first.high + first.low + first.close) / 3)


def test_opening_range_is_unknown_until_it_completes():
    f = compute_features(synthetic(3))
    day = f.iloc[150:225]
    assert day.orh.iloc[:2].isna().all()
    assert day.orh.iloc[2] == day.high.iloc[:3].max() == day.orh.iloc[40]


def test_previous_day_levels_come_from_the_previous_session():
    f = compute_features(synthetic(3))
    assert f.pdh.iloc[:75].isna().all()
    assert f.pdh.iloc[80] == f.high.iloc[:75].max()


@pytest.mark.parametrize("cut", [700, 763, 801, 900])
def test_features_never_look_ahead(cut):
    """Values at bar t must be identical whether or not later bars exist."""
    df, idx = synthetic(14), synthetic(14, seed=9)
    full = compute_features(df, idx).iloc[:cut]
    part = compute_features(df.iloc[:cut], idx.iloc[:cut])
    pd.testing.assert_frame_equal(full, part)


@pytest.mark.parametrize("cut", [763, 901])
def test_signals_and_regime_never_look_ahead(cut):
    raw = {"A": synthetic(14, 1), "B": synthetic(14, 2), "NIFTY 50": synthetic(14, 3), "NIFTY BANK": synthetic(14, 4)}
    full = build_panel(raw)
    part = build_panel({k: v.iloc[:cut] for k, v in raw.items()})
    pd.testing.assert_frame_equal(full.regime.iloc[:cut], part.regime)
    for name in STRATEGIES:
        a = evaluate(name, full.stocks["A"], full.regime, defaults(name))
        b = evaluate(name, part.stocks["A"], part.regime, defaults(name))
        np.testing.assert_allclose(a.score[:cut], b.score)
        np.testing.assert_array_equal(a.fire[:cut], b.fire)


def test_uptrend_scores_positive_and_downtrend_negative():
    idx = synthetic(14, 3)
    for drift, sign in ((0.0012, 1), (-0.0012, -1)):
        p = build_panel({"A": synthetic(14, 5, drift), "NIFTY 50": idx, "NIFTY BANK": idx})
        for name in ("momentum", "trend"):
            assert sign * np.nanmean(evaluate(name, p.stocks["A"], p.regime, defaults(name)).score[-300:]) > 0.2


def regime_of(trend, vol=1.0, breadth=0.5, minute=700):
    return classify(np.array([trend]), np.array([trend]), np.array([breadth]), np.array([breadth]),
                    np.array([vol]), np.array([minute]))[0][0]


def test_regime_labels():
    assert regime_of(1, breadth=0.9) == "STRONG_BULLISH"
    assert regime_of(0.4, breadth=0.6) == "WEAK_BULLISH"
    assert regime_of(-1, breadth=0.1) == "STRONG_BEARISH"
    assert regime_of(-0.4, breadth=0.4) == "WEAK_BEARISH"
    assert regime_of(0) == "SIDEWAYS"
    assert regime_of(0, vol=2) == "HIGH_VOLATILITY"
    assert regime_of(0, vol=0.5) == "LOW_VOLATILITY"
    assert regime_of(0.9, breadth=0.1) == "UNCERTAIN"  # index up while most stocks fall
    assert regime_of(1, breadth=0.9, minute=9 * 60 + 20) == "UNCERTAIN"  # too early to tell
    assert regime_of(np.nan) == "UNCERTAIN"


def test_mean_reversion_only_runs_in_range_bound_regimes():
    assert regime_allows("mean_reversion", "SIDEWAYS", 1)
    assert not regime_allows("mean_reversion", "STRONG_BULLISH", -1)
    assert regime_allows("momentum", "STRONG_BULLISH", 1)
    assert not regime_allows("momentum", "STRONG_BULLISH", -1)
    assert not any(regime_allows(s, "UNCERTAIN", 1) for s in STRATEGIES)


def test_no_strategy_fires_on_a_day_with_an_abnormal_overnight_gap():
    raw = {"A": synthetic(14, 1), "NIFTY 50": synthetic(14, 3), "NIFTY BANK": synthetic(14, 4)}
    last_day = slice(75 * 13, None)
    before = build_panel(raw)
    a = raw["A"].copy()
    a.loc[a.index[last_day], ["open", "high", "low", "close"]] *= 0.6  # a demerger, not a crash
    after = build_panel({**raw, "A": a})
    fired = lambda p: sum(evaluate(n, p.stocks["A"], p.regime, defaults(n)).fire[last_day].sum() for n in STRATEGIES)
    assert fired(before) > 0 and fired(after) == 0
