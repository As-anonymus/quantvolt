"""Technical indicators. Every function is causal: row t uses rows up to and including t."""
import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def wilder(s: pd.Series, n: int) -> pd.Series:
    """Wilder smoothing seeded with a simple average, as in the original definition."""
    x = s.to_numpy(float)
    out = np.full(len(x), np.nan)
    ok = np.flatnonzero(~np.isnan(x))
    if len(ok) < n:
        return pd.Series(out, s.index)
    i = ok[0] + n - 1
    seeded = x[i:].copy()
    seeded[0] = x[ok[0]:i + 1].mean()
    out[i:] = pd.Series(seeded).ewm(alpha=1 / n, adjust=False).mean()
    return pd.Series(out, s.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up, down = wilder(d.clip(lower=0), n), wilder(-d.clip(upper=0), n)
    total = up + down
    return (100 * up / total.where(total > 0)).where((total > 0) | total.isna(), 50.0)


def macd(close: pd.Series, fast=12, slow=26, sig=9):
    line = ema(close, fast) - ema(close, slow)
    signal = ema(line, sig)
    return line, signal, line - signal


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df.close.shift()
    return pd.concat([df.high - df.low, (df.high - prev).abs(), (df.low - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return wilder(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14):
    up, down = df.high.diff(), -df.low.diff()
    plus = up.where((up > down) & (up > 0), 0.0).where(up.notna())
    minus = down.where((down > up) & (down > 0), 0.0).where(down.notna())
    a = atr(df, n)
    pdi, mdi = 100 * wilder(plus, n) / a, 100 * wilder(minus, n) / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).where(lambda x: x > 0)
    return wilder(dx, n), pdi, mdi


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    mid, sd = close.rolling(n).mean(), close.rolling(n).std(ddof=0)
    return mid, mid + k * sd, mid - k * sd, (close - mid) / sd.where(sd > 0)


def supertrend(df: pd.DataFrame, n: int = 10, mult: float = 3.0):
    mid, a = (df.high + df.low) / 2, atr(df, n)
    ub, lb, c = (mid + mult * a).tolist(), (mid - mult * a).tolist(), df.close.tolist()
    line, direction = [np.nan] * len(c), [0] * len(c)
    fu = fl = None
    d = 1
    for i in range(len(c)):
        if ub[i] != ub[i]:
            continue
        fu = ub[i] if fu is None or ub[i] < fu or c[i - 1] > fu else fu
        fl = lb[i] if fl is None or lb[i] > fl or c[i - 1] < fl else fl
        d = 1 if c[i] > fu else -1 if c[i] < fl else d
        line[i], direction[i] = (fl if d == 1 else fu), d
    return pd.Series(line, df.index), pd.Series(direction, df.index)
