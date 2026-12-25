"""NSE session rules, candle validation and data freshness."""
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30), "IST")
OPEN = time(9, 15)
IST_OFFSET = 19800
TF_MIN = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "1d": 1440}
COLS = ["ts", "open", "high", "low", "close", "volume"]


def continuous_end(day: date) -> time:
    """End of continuous trading for F&O stocks (our universe).

    NSE's closing auction started 3 Aug 2026, ending continuous trading at 15:15.
    From 7 Dec 2026 continuous trading runs to 15:30 and the auction prints afterwards.
    """
    if date(2026, 8, 3) <= day < date(2026, 12, 7):
        return time(15, 15)
    return time(15, 30)


def to_epoch(dt: datetime) -> int:
    return int(dt.timestamp())


def ist(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, IST)


def day_epoch(day: date, t: time = time(0)) -> int:
    return to_epoch(datetime.combine(day, t, IST))


def minute_of_day(ts) -> np.ndarray:
    return ((np.asarray(ts) + IST_OFFSET) % 86400) // 60


def day_number(ts) -> np.ndarray:
    return (np.asarray(ts) + IST_OFFSET) // 86400


def market_status(now: datetime, holidays: set[date]) -> str:
    now = now.astimezone(IST)
    if now.weekday() >= 5:
        return "WEEKEND"
    if now.date() in holidays:
        return "HOLIDAY"
    if now.time() < OPEN:
        return "PRE_OPEN"
    return "OPEN" if now.time() < continuous_end(now.date()) else "CLOSED"


def freshness(data_ts: float | None, now_ts: float) -> str:
    """LIVE and DELAYED are usable for display; only LIVE may trigger a trade."""
    if data_ts is None:
        return "UNAVAILABLE"
    age = now_ts - data_ts
    if age < -5:
        return "STALE"
    if age <= 15:
        return "LIVE"
    return "DELAYED" if age <= 120 else "STALE"


def _end_minutes(ts: np.ndarray) -> np.ndarray:
    days = day_number(ts)
    uniq, inv = np.unique(days, return_inverse=True)
    ends = [continuous_end(date(1970, 1, 1) + timedelta(days=int(d))) for d in uniq]
    return np.array([e.hour * 60 + e.minute for e in ends])[inv]


def clean_candles(df: pd.DataFrame, tf: str) -> tuple[pd.DataFrame, dict]:
    """Return validated candles, oldest first, and a report of everything removed or missing."""
    report = {"received": len(df), "duplicates": 0, "invalid": 0, "outside_session": 0, "missing": 0}
    if df.empty:
        return df, report
    df = df.sort_values("ts", kind="stable")
    dup = df.duplicated("ts", keep="last")
    report["duplicates"] = int(dup.sum())
    df = df[~dup]

    o, h, l, c = (df[x] for x in ("open", "high", "low", "close"))
    ok = (l > 0) & (h >= o) & (h >= c) & (l <= o) & (l <= c) & (df.volume >= 0)
    report["invalid"] = int((~ok).sum())
    df = df[ok]

    if tf != "1d" and len(df):
        ts = df.ts.to_numpy()
        m = minute_of_day(ts)
        inside = (m >= 9 * 60 + 15) & (m < _end_minutes(ts))
        report["outside_session"] = int((~inside).sum())
        df = df[inside]
        if len(df):
            step = TF_MIN[tf] * 60
            gap = np.diff(df.ts.to_numpy())
            same_day = np.diff(day_number(df.ts)) == 0
            report["missing"] = int((gap[same_day] // step - 1).clip(min=0).sum())
    return df.reset_index(drop=True), report


def resample(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Aggregate intraday candles into larger ones anchored to the 09:15 open."""
    if df.empty:
        return df
    step = TF_MIN[tf] * 60
    base = day_number(df.ts) * 86400 - IST_OFFSET + 555 * 60
    bucket = base + (df.ts.to_numpy() - base) // step * step
    out = df.assign(ts=bucket).groupby("ts", as_index=False).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum"))
    return out[COLS]
