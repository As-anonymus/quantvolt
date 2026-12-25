"""Independent, vectorised strategies.

Each returns a signed score in [-1, 1] and a boolean `fire`. A score is a rule-based strength,
NOT a probability of profit. Strategies know nothing about capital, orders or risk limits.
"""
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

BULL, BEAR = {"STRONG_BULLISH", "WEAK_BULLISH"}, {"STRONG_BEARISH", "WEAK_BEARISH"}
RANGE = {"SIDEWAYS", "LOW_VOLATILITY"}
MAX_GAP = 0.12  # a larger overnight gap is usually a demerger or other corporate action, so levels are meaningless
EXITS = {"stop_atr": 3.0, "reward_risk": 2.0, "trail_atr": 0.0, "max_hold_min": 180}


@dataclass
class Result:
    score: np.ndarray
    fire: np.ndarray


@dataclass
class Strategy:
    name: str
    title: str
    summary: str
    fn: Callable
    params: dict = field(default_factory=dict)
    long_regimes: set = field(default_factory=set)
    short_regimes: set = field(default_factory=set)
    reasons: Callable | None = None  # set only on strategies people build themselves


def _clip(x):
    return np.clip(np.nan_to_num(np.asarray(x, float)), -1, 1)


def momentum(f, regime, p):
    move = _clip(f.move6 / 3)
    rsi = _clip((f.rsi - 50) / 20)
    macd = _clip(f.macd_hist / (0.15 * f.atr))
    rs = _clip(f.rs / 0.01)
    vol = np.sign(move) * np.clip(np.nan_to_num(f.vol_ratio) - 1, 0, 1)
    score = 0.25 * move + 0.2 * rsi + 0.2 * macd + 0.2 * rs + 0.15 * vol
    stretched = (f.rsi > p["rsi_max"]) | (f.rsi < 100 - p["rsi_max"])
    return score, (np.abs(score) >= p["min_score"]) & ~stretched


def trend(f, regime, p):
    align = (np.sign(f.ema9 - f.ema20) + np.sign(f.ema20 - f.ema50)) / 2
    side = np.sign(f.close - f.vwap)
    score = _clip(0.3 * align + 0.25 * f.st_dir + 0.2 * side + 0.25 * f.structure) * np.clip(np.nan_to_num(f.adx) / 25, 0, 1)
    not_late = np.abs(f.vwap_atr) <= p["max_vwap_atr"]
    return score, (np.abs(score) >= p["min_score"]) & (f.adx >= p["adx_min"]) & not_late


def vwap_cross(f, regime, p):
    prev = (f.close.shift() - f.vwap.shift()).where(f.day == f.day.shift())
    cross = np.where((f.close > f.vwap) & (prev <= 0), 1, np.where((f.close < f.vwap) & (prev >= 0), -1, 0))
    vol = np.clip(np.nan_to_num(f.vol_ratio) / p["vol_min"], 0, 1)
    slope = np.sign(f.ema20 - f.ema20.shift(3))
    score = _clip(np.sign(f.close - f.vwap) * (0.5 * vol + 0.25) + 0.25 * slope)
    return score, (cross != 0) & (f.vol_ratio >= p["vol_min"]) & (slope == cross) & (np.sign(score) == cross)


def breakout(f, regime, p):
    pad, prev = p["pad_atr"] * f.atr, f.close.shift()
    tight = f.range_atr <= p["range_atr_max"]
    up = [(f.orh, 0.35), (f.pdh, 0.35), (f.range_hi.where(tight), 0.3)]
    dn = [(f.orl, 0.35), (f.pdl, 0.35), (f.range_lo.where(tight), 0.3)]
    held = sum(w * (f.close > lv + pad) for lv, w in up) - sum(w * (f.close < lv - pad) for lv, w in dn)
    fresh = (sum(((f.close > lv + pad) & (prev <= lv + pad)).astype(int) for lv, _ in up)
             - sum(((f.close < lv - pad) & (prev >= lv - pad)).astype(int) for lv, _ in dn))
    vol = np.clip(np.nan_to_num(f.vol_ratio) / 3, 0, 1)
    score = _clip(0.7 * held + 0.3 * np.sign(held) * vol)
    strong_close = f.clv * np.sign(fresh) >= p["close_strength"]
    return score, (fresh != 0) & (np.sign(fresh) == np.sign(score)) & (f.vol_ratio >= p["vol_min"]) & strong_close


def mean_reversion(f, regime, p):
    stretch = -_clip(f.z20 / 3)
    rsi = _clip((50 - f.rsi) / 30)
    dev = -_clip(f.vwap_atr / 5)
    score = 0.4 * stretch + 0.3 * rsi + 0.3 * dev
    side = np.where((f.z20 <= -p["z_min"]) & (f.rsi <= p["rsi_low"]), 1,
                    np.where((f.z20 >= p["z_min"]) & (f.rsi >= 100 - p["rsi_low"]), -1, 0))
    turning = np.sign(f.close - f.open) == side
    return score, (side != 0) & turning & (f.adx <= p["adx_max"]) & (np.sign(score) == side)


def volume(f, regime, p):
    body = _clip((f.close - f.open) / f.atr)
    spike = np.clip(np.nan_to_num(f.vol_ratio) / 4, 0, 1)
    score = _clip(0.5 * np.sign(body) * spike + 0.3 * _clip(f.money_flow / 0.4) + 0.2 * body)
    agree = np.sign(body) == np.sign(f.money_flow)
    return score, (f.vol_ratio >= p["spike_min"]) & (f.rvol >= p["rvol_min"]) & agree & (np.abs(score) >= p["min_score"])


def _cross(f, level, side):
    """This close is beyond the level and the last one was not."""
    return ((f.close - level) * side > 0) & ((f.close.shift() - level) * side <= 0)


def _signed(side, confirm):
    return _clip(side * (0.5 + 0.5 * np.clip(np.nan_to_num(confirm), 0, 1)))


def gap_go(f, regime, p):
    side = np.sign(f.gap)
    level = f.orh.where(side > 0, f.orl)
    fire = ((f.gap.abs() >= p["gap_min"] / 100) & f.minute.between(570, p["until_min"]) & _cross(f, level, side)
            & (f.vol_ratio >= p["vol_min"]) & (f.clv * side >= 0.4))
    return _signed(side.where(f.gap.abs() >= p["gap_min"] / 100, 0), f.gap.abs() / 0.03 + f.vol_ratio / 8), fire


def gap_fade(f, regime, p):
    side = -np.sign(f.gap)
    level = f.orh.where(side > 0, f.orl)
    fire = ((f.gap.abs() >= p["gap_min"] / 100) & f.minute.between(570, p["until_min"]) & _cross(f, level, side)
            & (f.vol_ratio >= p["vol_min"]) & (f.clv * side >= 0.4))
    return _signed(side.where(f.gap.abs() >= p["gap_min"] / 100, 0), f.gap.abs() / 0.03 + f.vol_ratio / 8), fire


def pullback(f, regime, p):
    side = np.sign(f.ema20 - f.ema50)
    near = 0.1 * f.atr
    touched = ((f.low <= f.ema20 + near).rolling(4).max() > 0).where(side > 0, (f.high >= f.ema20 - near).rolling(4).max() > 0)
    resumed = ((f.close - f.ema9) * side > 0) & ((f.close.shift() - f.ema9.shift()) * side <= 0) & ((f.close - f.open) * side > 0)
    return _signed(side, f.adx / 50), touched.astype(bool) & resumed & (f.adx >= p["adx_min"]) & (f.st_dir == side)


def squeeze(f, regime, p):
    side = np.where(f.close > f.bb_up, 1, np.where(f.close < f.bb_lo, -1, 0))
    fire = (side != 0) & (f.bb_squeeze.shift() <= p["squeeze_max"]) & (f.vol_ratio >= p["vol_min"]) & (f.clv * side >= 0.4)
    return _signed(side, f.vol_ratio / 5), fire


def false_break(f, regime, p):
    pad, late = p["pad_atr"] * f.atr, f.minute >= 600
    dipped, popped = f.low.rolling(6).min(), f.high.rolling(6).max()
    up = sum(((dipped < lv - pad) & _cross(f, lv, 1)).astype(int) for lv in (f.pdl, f.orl)) > 0
    down = sum(((popped > lv + pad) & _cross(f, lv, -1)).astype(int) for lv in (f.pdh, f.orh)) > 0
    side = up.astype(int) - down.astype(int)
    return _signed(side, f.clv.abs()), (side != 0) & late & (f.clv * side >= 0.4)


def leader(f, regime, p):
    side = np.sign(f.rs)
    level = f.range_hi.where(side > 0, f.range_lo)
    fire = ((f.rs.abs() >= p["rs_min"] / 100) & (f.structure * side > 0) & ((f.close - f.vwap) * side > 0) & _cross(f, level, side)
            & (f.vol_ratio >= p["vol_min"]))
    return _signed(side, f.rs.abs() / 0.04), fire


def late_day(f, regime, p):
    side = np.sign(f.first30)
    fire = (f.minute.between(840, 865) & (f.first30.abs() >= p["early_min"] / 100) & (f.chg * side >= p["day_min"] / 100)
            & ((f.close - f.vwap) * side > 0) & ((f.close - f.open) * side > 0))
    return _signed(side, f.chg.abs() / 0.03), fire


def confluence_parts(f, regime):
    market = regime.score.reindex(f.index) if len(regime) else pd.Series(np.nan, f.index)
    return {
        "momentum": np.asarray(momentum(f, regime, defaults("momentum"))[0], float),
        "trend": np.asarray(trend(f, regime, defaults("trend"))[0], float),
        "volume": np.asarray(volume(f, regime, defaults("volume"))[0], float),
        "breakout": np.asarray(breakout(f, regime, defaults("breakout"))[0], float),
        "regime": _clip(market),
    }


def confluence(f, regime, p):
    parts = confluence_parts(f, regime)
    w = {k: max(0.0, p[f"w_{k}"]) for k in parts}
    total = sum(w.values()) or 1.0
    score = sum(w[k] / total * parts[k] for k in parts)
    agree = sum((np.sign(parts[k]) == np.sign(score)) & (np.abs(parts[k]) > 0.15) for k in parts)
    return score, (np.abs(score) >= p["min_score"]) & (agree >= p["min_agree"])


_TREND = dict(long_regimes=BULL, short_regimes=BEAR)
STRATEGIES: dict[str, Strategy] = {s.name: s for s in [
    Strategy("momentum", "Momentum", "Strong moves backed by RSI, MACD, volume and strength against NIFTY.", momentum,
             {"min_score": 0.6, "rsi_max": 80, **EXITS}, **_TREND),
    Strategy("trend", "Trend following", "Aligned EMAs, Supertrend, VWAP side and higher-high structure with ADX.", trend,
             {"min_score": 0.75, "adx_min": 25, "max_vwap_atr": 6, **EXITS}, **_TREND),
    Strategy("vwap", "VWAP cross", "Price reclaims or loses VWAP on above-normal volume.", vwap_cross,
             {"vol_min": 1.5, **EXITS}, BULL | {"SIDEWAYS"}, BEAR | {"SIDEWAYS"}),
    Strategy("breakout", "Breakout", "Opening range, previous-day or tight-range breaks confirmed by volume and close.", breakout,
             {"vol_min": 2.0, "pad_atr": 0.1, "close_strength": 0.4, "range_atr_max": 4, **EXITS},
             BULL | {"SIDEWAYS", "HIGH_VOLATILITY"}, BEAR | {"SIDEWAYS", "HIGH_VOLATILITY"}),
    Strategy("mean_reversion", "Mean reversion", "Fades statistically stretched prices in range-bound markets.", mean_reversion,
             {"z_min": 2.2, "rsi_low": 28, "adx_max": 30, **EXITS, "reward_risk": 1.5, "max_hold_min": 90}, RANGE, RANGE),
    Strategy("volume", "Volume surge", "Unusual volume with accumulation or distribution in the same direction.", volume,
             {"spike_min": 4.0, "rvol_min": 1.3, "min_score": 0.55, **EXITS}, BULL | {"SIDEWAYS"}, BEAR | {"SIDEWAYS"}),
    Strategy("confluence", "Confluence", "Weighted blend of momentum, trend, volume, breakout and market regime.", confluence,
             {"w_momentum": 0.25, "w_trend": 0.25, "w_volume": 0.20, "w_breakout": 0.15, "w_regime": 0.15,
              "min_score": 0.55, "min_agree": 4, **EXITS}, **_TREND),
    Strategy("gap_go", "Gap and go", "The open jumps, then price breaks the opening range in the same direction.", gap_go,
             {"gap_min": 0.8, "vol_min": 1.5, "until_min": 645, **EXITS}, BULL | {"SIDEWAYS", "HIGH_VOLATILITY"}, BEAR | {"SIDEWAYS", "HIGH_VOLATILITY"}),
    Strategy("gap_fade", "Gap fade", "The open jumps but fails, and price breaks the opening range back towards yesterday's close.", gap_fade,
             {"gap_min": 0.8, "vol_min": 1.2, "until_min": 660, **EXITS, "reward_risk": 1.5, "max_hold_min": 120}, BULL | RANGE, BEAR | RANGE),
    Strategy("pullback", "Trend pullback", "A trending stock dips to its 20-bar average, then turns back with the trend.", pullback,
             {"adx_min": 22, **EXITS}, **_TREND),
    Strategy("squeeze", "Squeeze", "Price leaves an unusually narrow Bollinger band on above-normal volume.", squeeze,
             {"squeeze_max": 0.65, "vol_min": 1.8, **EXITS}, BULL | RANGE, BEAR | RANGE),
    Strategy("false_break", "False break", "Price breaks yesterday's or the opening range's edge, fails, and closes back inside.", false_break,
             {"pad_atr": 0.1, **EXITS, "reward_risk": 1.5, "max_hold_min": 120}, RANGE, RANGE),
    Strategy("leader", "Market leader", "A stock clearly ahead of (or behind) NIFTY makes a new one-hour high (or low).", leader,
             {"rs_min": 1.5, "vol_min": 1.3, **EXITS}, BULL | {"SIDEWAYS"}, BEAR | {"SIDEWAYS"}),
    Strategy("late_day", "Late-day drift", "A strong first half hour that still holds in the afternoon carries towards the close.", late_day,
             {"early_min": 0.5, "day_min": 0.7, **EXITS, "max_hold_min": 60}, BULL | {"SIDEWAYS"}, BEAR | {"SIDEWAYS"}),
]}


def defaults(name: str) -> dict:
    return dict(STRATEGIES[name].params)


def regime_allows(name: str | Strategy, regime: str, side: int) -> bool:
    s = STRATEGIES[name] if isinstance(name, str) else name
    return regime in (s.long_regimes if side > 0 else s.short_regimes)


def evaluate(name: str | Strategy, f: pd.DataFrame, regime: pd.DataFrame, params: dict) -> Result:
    """Score every bar. `fire` marks only the first bar of a new condition, never each bar it persists."""
    s = STRATEGIES[name] if isinstance(name, str) else name
    score, fire = s.fn(f, regime, params)
    score = np.nan_to_num(np.asarray(score, float))
    fire = np.asarray(fire, bool) & (score != 0) & ~(np.abs(f.gap.to_numpy()) > MAX_GAP)
    side = np.where(fire, np.sign(score), 0)
    prev = np.concatenate([[0], side[:-1]])
    return Result(score, fire & (side != prev))


def explain(name: str, r, score: float, side: int, regime: str) -> list[str]:
    """Plain-language evidence, built only from the recorded feature values."""
    if own := STRATEGIES[name].reasons:
        return [*own(score, side), f"Market regime: {regime.replace('_', ' ').lower()}"]
    up = side > 0
    num = lambda x, d=1: "n/a" if x is None or x != x else f"{x:,.{d}f}"
    vol = f"Volume is {num(r['vol_ratio'])}x its usual level for this time of day"
    side_vwap = f"Price is {num(abs(r['vwap_atr']))} ATR {'above' if r['vwap_atr'] > 0 else 'below'} VWAP ({num(r['vwap'], 2)})"
    rs = f"{'Ahead of' if r['rs'] > 0 else 'Behind'} NIFTY by {num(abs(r['rs']) * 100, 2)} points today"
    trend_txt = f"ADX {num(r['adx'])} with Supertrend {'up' if r['st_dir'] > 0 else 'down'}"
    gap = f"Opened {num(abs(r['gap']) * 100, 2)}% {'above' if r['gap'] > 0 else 'below'} yesterday's close"
    lines = {
        "momentum": [f"RSI {num(r['rsi'])}; moved {num(r['move6'])} ATR in 30 minutes", rs, vol],
        "trend": [f"EMA 9/20/50 at {num(r['ema9'], 2)} / {num(r['ema20'], 2)} / {num(r['ema50'], 2)}", trend_txt, side_vwap],
        "vwap": [f"Price just {'reclaimed' if up else 'lost'} VWAP ({num(r['vwap'], 2)})", vol, trend_txt],
        "breakout": [f"Closed {'above' if up else 'below'} a key level (opening range {num(r['orl'], 2)}-{num(r['orh'], 2)}, "
                     f"previous day {num(r['pdl'], 2)}-{num(r['pdh'], 2)})", vol, trend_txt],
        "mean_reversion": [f"Price is {num(abs(r['z20']))} standard deviations {'below' if up else 'above'} its 20-bar average",
                           f"RSI {num(r['rsi'])}", trend_txt],
        "volume": [vol, f"Day volume is {num(r['rvol'])}x normal", f"Money flow {num(r['money_flow'], 2)} (-1 to 1)"],
        "confluence": [f"Blended score {num(score, 2)}", trend_txt, rs, vol],
        "gap_go": [gap, f"Opening range {num(r['orl'], 2)}-{num(r['orh'], 2)}", vol],
        "gap_fade": [gap, f"Opening range {num(r['orl'], 2)}-{num(r['orh'], 2)}", vol],
        "pullback": [f"EMA 9/20/50 at {num(r['ema9'], 2)} / {num(r['ema20'], 2)} / {num(r['ema50'], 2)}", trend_txt, side_vwap],
        "squeeze": [f"Bollinger band is {num(r['bb_squeeze'], 2)}x its usual width", vol, trend_txt],
        "false_break": [f"Opening range {num(r['orl'], 2)}-{num(r['orh'], 2)}, previous day {num(r['pdl'], 2)}-{num(r['pdh'], 2)}", side_vwap, trend_txt],
        "leader": [rs, f"One-hour range {num(r['range_lo'], 2)}-{num(r['range_hi'], 2)}", vol],
        "late_day": [f"Moved {num(r['first30'] * 100, 2)}% in the first half hour and {num(r['chg'] * 100, 2)}% so far today", side_vwap, rs],
    }[name]
    return [*lines, f"Market regime: {regime.replace('_', ' ').lower()}"]
