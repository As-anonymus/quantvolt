"""Turns raw 5-minute candles into the causal feature set every strategy reads."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..market import day_number, minute_of_day
from . import indicators as ind
from .regime import regime_frame

OPENING_BARS = 3   # 09:15-09:30
VOL_DAYS = 10
INDEX, BANK, VIX = "NIFTY 50", "NIFTY BANK", "INDIA VIX"


def _same_minute_average(values: pd.Series, day, minute) -> np.ndarray:
    """Average of the same time slot over the previous VOL_DAYS sessions, excluding today."""
    grid = pd.DataFrame({"d": day, "m": minute, "v": values.to_numpy()}).pivot(index="d", columns="m", values="v")
    avg = grid.rolling(VOL_DAYS, min_periods=5).mean().shift(1)
    return avg.to_numpy()[np.searchsorted(avg.index, day), np.searchsorted(avg.columns, minute)]


def compute_features(df: pd.DataFrame, index_df: pd.DataFrame | None = None) -> pd.DataFrame:
    f = df.reset_index(drop=True).copy()
    c, v = f.close, f.volume
    day, minute = day_number(f.ts), minute_of_day(f.ts)
    f["day"], f["minute"] = day, minute
    g = f.groupby("day", sort=False)

    for n in (9, 20, 50):
        f[f"ema{n}"] = ind.ema(c, n)
    f["rsi"] = ind.rsi(c)
    f["macd"], f["macd_sig"], f["macd_hist"] = ind.macd(c)
    f["atr"] = ind.atr(f)
    f["adx"], f["pdi"], f["mdi"] = ind.adx(f)
    f["st"], f["st_dir"] = ind.supertrend(f)
    f["bb_mid"], f["bb_up"], f["bb_lo"], f["z20"] = ind.bollinger(c)
    width = f.bb_up - f.bb_lo
    f["bb_squeeze"] = width / width.rolling(75).mean()
    f["move6"] = (c - c.shift(6)) / f.atr
    f["hv"] = np.log(c).diff().rolling(75).std()

    cum_v = g.volume.cumsum()
    tp = (f.high + f.low + c) / 3
    f["vwap"] = (tp * v).groupby(f.day).cumsum() / cum_v.where(cum_v > 0)
    f["vwap_atr"] = (c - f.vwap) / f.atr

    f["vol_ratio"] = v / _same_minute_average(v, day, minute)
    f["rvol"] = cum_v / _same_minute_average(cum_v, day, minute)
    rng = (f.high - f.low)
    clv = ((2 * c - f.high - f.low) / rng.where(rng > 0)).fillna(0)
    f["money_flow"] = (clv * v).rolling(12).sum() / v.rolling(12).sum().where(lambda x: x > 0)
    f["clv"] = clv

    n_bar = g.cumcount()
    first = n_bar < OPENING_BARS
    done = n_bar >= OPENING_BARS - 1
    f["orh"] = f.high.where(first).groupby(f.day).cummax().groupby(f.day).ffill().where(done)
    f["orl"] = f.low.where(first).groupby(f.day).cummin().groupby(f.day).ffill().where(done)

    daily = g.agg(h=("high", "max"), l=("low", "min"), c=("close", "last")).shift(1)
    for col, src in (("pdh", "h"), ("pdl", "l"), ("pdc", "c")):
        f[col] = daily[src].reindex(day).to_numpy()
    f["chg"] = c / f.pdc - 1
    f["gap"] = g.open.transform("first") / f.pdc - 1
    f["first30"] = f.chg.where(n_bar == 5).groupby(f.day).ffill()  # move from yesterday's close by 09:45, known from then on

    f["range_hi"], f["range_lo"] = f.high.rolling(12).max().shift(1), f.low.rolling(12).min().shift(1)
    f["range_atr"] = (f.range_hi - f.range_lo) / f.atr
    f["resistance"], f["support"] = f.high.rolling(75).max().shift(1), f.low.rolling(75).min().shift(1)
    hi, lo = f.high.rolling(12).max(), f.low.rolling(12).min()
    f["structure"] = (np.sign(hi - hi.shift(12)) + np.sign(lo - lo.shift(12))) / 2
    f["turnover"] = (c * v).rolling(75).mean()

    f["rs"] = np.nan
    if index_df is not None and len(index_df):
        ix = index_df.reset_index(drop=True)
        d = pd.Series(day_number(ix.ts))
        prev = ix.close.groupby(d).last().shift(1)
        idx_chg = pd.Series((ix.close / prev.reindex(d).to_numpy() - 1).to_numpy(), index=ix.ts)
        f["rs"] = f.chg - idx_chg.reindex(f.ts).to_numpy()
    return f


@dataclass
class Panel:
    """Features for the whole universe plus the market regime, all indexed by bar start time."""
    stocks: dict[str, pd.DataFrame]
    indices: dict[str, pd.DataFrame]
    regime: pd.DataFrame


def build_panel(raw: dict[str, pd.DataFrame]) -> Panel:
    idx_raw = raw.get(INDEX)
    indices = {k: compute_features(raw[k]).set_index("ts", drop=False) for k in (INDEX, BANK, VIX) if k in raw and len(raw[k])}
    stocks = {k: compute_features(df, idx_raw).set_index("ts", drop=False) for k, df in raw.items()
              if k not in (INDEX, BANK, VIX) and len(df)}
    return Panel(stocks, indices, regime_frame(indices.get(INDEX), indices.get(BANK), stocks))
