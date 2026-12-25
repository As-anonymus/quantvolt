"""Demo mode: invented companies and prices, so anyone can try the terminal without accounts or downloads.

Nothing here is market data. The names are made up, the prices come from a seeded random walk, and the interface
shows a "Demo data" label whenever this mode is on. It uses its own database and refuses to run on a real one.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select

from .candles import save_candles
from .config import config
from .db import session
from .market import COLS, OPEN, continuous_end, day_epoch
from .models import Candle, Instrument

LAST_DAY = date(2026, 12, 24)
SECTORS = {"Financial Services": "BANK", "Information Technology": "TECH", "Automobile": "AUTO", "Healthcare": "CARE", "Metals & Mining": "METAL",
           "Power": "POWER", "Consumer Goods": "FOODS", "Construction": "BUILD", "Telecommunication": "TEL", "Consumer Services": "MART"}
FIRST = ["ZEPH", "NOVAQ", "LUMO", "VANTR", "ORBIX", "KIVO", "PLEXA", "QUILL", "TERRO", "WYND",
         "AXOR", "BRYNN", "CYLO", "DRAVO", "ELIXA", "FENRO", "GLIDE", "HEXON", "IVORA", "JUNO"]


def _names(n: int):
    return [(f"{f}{suffix}", f"{f.title()} {suffix.title()} (invented)", sector) for f in FIRST for sector, suffix in SECTORS.items()][:n]


def _days(n: int) -> list[date]:
    out, d = [], LAST_DAY
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def _candles(rng, ts, closes, start, vol_scale, base_volume, minute) -> pd.DataFrame:
    opens = np.r_[start, closes[:-1]]
    spread = np.abs(rng.normal(0, vol_scale, (2, len(ts)))) * closes
    shape = 0.7 + 1.8 * ((minute - minute.mean()) / np.ptp(minute)) ** 2 * 2
    moved = 1 + np.abs(closes / opens - 1) / vol_scale * 0.6
    volume = np.round(base_volume * shape * moved * rng.lognormal(0, 0.35, len(ts)))
    return pd.DataFrame(dict(zip(COLS, (ts, opens, np.maximum(opens, closes) + spread[0], np.minimum(opens, closes) - spread[1], closes, volume)))).round(2)


def seed(stocks: int = 200, sessions: int = 60, seed_value: int = 7):
    rng = np.random.default_rng(seed_value)
    ts, day_no = [], []
    for k, d in enumerate(_days(sessions)):
        bars = np.arange(day_epoch(d, OPEN), day_epoch(d, continuous_end(d)), 300)
        ts.append(bars)
        day_no.append(np.full(len(bars), k))
    ts, day_no = np.concatenate(ts), np.concatenate(day_no)
    minute = (ts + 19800) % 86400 // 60
    n = len(ts)

    def walk(sigma, trend):  # drift that changes about every two hours gives sessions a direction
        drift = np.repeat(rng.normal(0, trend, n // 24 + 1), 24)[:n]
        return drift + rng.normal(0, sigma, n)
    market = walk(0.0005, 0.00016)
    sector = {s: walk(0.0004, 0.00012) for s in SECTORS}
    with session() as s:
        s.execute(delete(Candle))
        s.execute(delete(Instrument))
        for name in ("NIFTY 50", "NIFTY BANK", "INDIA VIX"):
            s.add(Instrument(symbol=name, name=f"{name} (demo values)", sector="Index", upstox_key=f"DEMO|{name}", is_index=True, tradable=False))
        for sym, name, sec in _names(stocks):
            s.add(Instrument(symbol=sym, name=name, sector=sec, upstox_key=f"DEMO|{sym}"))
    frames = {}
    for name, ret, start in (("NIFTY 50", market, 25000.0), ("NIFTY BANK", market + sector["Financial Services"] * 0.7, 60000.0)):
        frames[name] = _candles(rng, ts, start * np.exp(np.cumsum(ret)), start, 0.0003, 1, minute)
        frames[name]["volume"] = 0
    vix = 13 * np.exp(np.cumsum(-3 * market + rng.normal(0, 0.001, n)) - 0.0)
    frames["INDIA VIX"] = _candles(rng, ts, np.clip(vix, 9, 32), 13.0, 0.0005, 1, minute).assign(volume=0)
    for sym, _, sec in _names(stocks):
        start, beta = float(np.exp(rng.uniform(np.log(180), np.log(5200)))), rng.uniform(0.6, 1.4)
        ret = beta * market + sector[sec] + walk(0.0012, 0.0003)
        frames[sym] = _candles(rng, ts, start * np.exp(np.cumsum(ret)), start, 0.0007, 9e7 / start * rng.uniform(0.5, 1.6), minute)
    for sym, f in frames.items():
        save_candles(sym, "5m", f)
        g = f.groupby(day_no)
        save_candles(sym, "1d", pd.DataFrame({"ts": [day_epoch(d) for d in _days(sessions)], "open": g.open.first(), "high": g.high.max(),
                                              "low": g.low.min(), "close": g.close.last(), "volume": g.volume.sum()}))


def main():
    """Fill an empty demo database. Does nothing if it is already filled."""
    if not config.demo:
        raise RuntimeError("Set QT_DEMO=true first. Demo data must never go into a real database.")
    with session() as s:
        if s.scalar(select(func.count()).select_from(Instrument)):
            if s.scalar(select(func.count()).select_from(Instrument).where(~Instrument.upstox_key.startswith("DEMO|"))):
                raise RuntimeError("This database holds real instruments. Point QT_DATA_DIR at an empty folder for the demo.")
            return
    print("Creating demo data (invented companies and prices)…", flush=True)
    seed()
