"""Market regime classification from index trend, breadth and volatility."""
import numpy as np
import pandas as pd

REGIMES = ("STRONG_BULLISH", "WEAK_BULLISH", "SIDEWAYS", "WEAK_BEARISH", "STRONG_BEARISH",
           "HIGH_VOLATILITY", "LOW_VOLATILITY", "UNCERTAIN")
WARMUP_MINUTE = 9 * 60 + 30


def classify(nifty, bank, above_vwap, advancing, vol_ratio, minute):
    """Trends are in [-1, 1]; breadth inputs are fractions; vol_ratio is current over typical volatility."""
    breadth = (above_vwap - 0.5) + (advancing - 0.5)          # [-1, 1]
    index = 0.65 * nifty + 0.35 * bank
    score = 0.55 * index + 0.45 * breadth
    conflict = (np.sign(index) != np.sign(breadth)) & (np.abs(index) > 0.4) & (np.abs(breadth) > 0.4)
    unknown = np.isnan(score) | np.isnan(vol_ratio) | (minute < WARMUP_MINUTE)
    label = np.select(
        [unknown | conflict, score >= 0.5, score <= -0.5, vol_ratio >= 1.6, score >= 0.2, score <= -0.2, vol_ratio <= 0.7],
        ["UNCERTAIN", "STRONG_BULLISH", "STRONG_BEARISH", "HIGH_VOLATILITY", "WEAK_BULLISH", "WEAK_BEARISH", "LOW_VOLATILITY"],
        "SIDEWAYS")
    return label, score


def index_trend(f: pd.DataFrame) -> pd.Series:
    """Direction from EMA alignment, Supertrend and the day's move, scaled by trend strength."""
    direction = (np.sign(f.ema9 - f.ema20) + np.sign(f.ema20 - f.ema50) + f.st_dir + (f.chg / 0.006).clip(-1, 1)) / 4
    strength = (f.adx / 25).clip(0.4, 1.0)
    return direction * strength


def regime_frame(nifty, bank, stocks: dict[str, pd.DataFrame]) -> pd.DataFrame:
    if nifty is None or not stocks:
        return pd.DataFrame(columns=["regime", "score", "above_vwap", "advancing", "vol_ratio"])
    ts = nifty.index
    n = np.zeros(len(ts))
    above, adv = np.zeros(len(ts)), np.zeros(len(ts))
    for f in stocks.values():
        a = f[["close", "vwap", "pdc"]].reindex(ts)
        ok = (a.vwap.notna() & a.pdc.notna()).to_numpy()
        n += ok
        above += ok & (a.close > a.vwap).to_numpy()
        adv += ok & (a.close > a.pdc).to_numpy()
    n = np.where(n > 0, n, np.nan)
    atr_pct = nifty.atr / nifty.close
    vol = (atr_pct / atr_pct.rolling(750, min_periods=300).median()).to_numpy()
    bt = index_trend(bank).reindex(ts) if bank is not None else index_trend(nifty)
    label, score = classify(index_trend(nifty).to_numpy(), bt.to_numpy(), above / n, adv / n, vol, nifty.minute.to_numpy())
    return pd.DataFrame({"regime": label, "score": score, "above_vwap": above / n, "advancing": adv / n, "vol_ratio": vol}, index=ts)
