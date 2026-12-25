"""Upstox market data (official v2/v3 REST API).

Candles and the holiday calendar currently answer without a token. Quotes need the free,
read-only Analytics Token. This client has no order methods: orders belong to the broker.
"""
import asyncio
import time
from collections import deque
from datetime import date, datetime, timedelta
from urllib.parse import quote

import httpx
import pandas as pd

from ..market import COLS

BASE = "https://api.upstox.com"
UNITS = {"1m": ("minutes", 1, 28), "5m": ("minutes", 5, 28), "1d": ("days", 1, 3600)}


class MarketDataError(RuntimeError):
    pass


class RateLimiter:
    """Sliding-window limiter. Defaults sit under Upstox's 50/s, 500/min and 2,000/30min."""

    def __init__(self, windows=((15, 1.0), (400, 60.0), (1800, 1800.0)), clock=time.monotonic, sleep=asyncio.sleep):
        self.windows = [(n, w, deque()) for n, w in windows]
        self.clock, self.sleep = clock, sleep
        self._lock: asyncio.Lock | None = None

    async def acquire(self):
        self._lock = self._lock or asyncio.Lock()
        async with self._lock:
            while True:
                now, wait = self.clock(), 0.0
                for n, w, q in self.windows:
                    while q and q[0] <= now - w:
                        q.popleft()
                    if len(q) >= n:
                        wait = max(wait, q[0] + w - now)
                if wait <= 0:
                    break
                await self.sleep(wait + 0.001)
            for _, _, q in self.windows:
                q.append(self.clock())


def month_windows(start: date, end: date, days: int) -> list[tuple[date, date]]:
    out = []
    while start <= end:
        stop = min(start + timedelta(days=days - 1), end)
        out.append((start, stop))
        start = stop + timedelta(days=1)
    return out


def _parse(rows: list) -> pd.DataFrame:
    df = pd.DataFrame([[int(datetime.fromisoformat(r[0]).timestamp()), *map(float, r[1:6])] for r in rows], columns=COLS)
    return df.sort_values("ts", ignore_index=True)


class UpstoxClient:
    def __init__(self, token: str | None = None):
        self.token = token
        self.limiter = RateLimiter()
        self.http = httpx.AsyncClient(base_url=BASE, timeout=20, headers={"Accept": "application/json"})

    async def close(self):
        await self.http.aclose()

    async def _get(self, path: str, params: dict | None = None):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        error = ""
        for attempt in range(4):
            await self.limiter.acquire()
            try:
                r = await self.http.get(path, params=params, headers=headers)
            except httpx.HTTPError as e:
                error = f"network error: {type(e).__name__}"
            else:
                if r.status_code == 200:
                    return r.json()["data"]
                if r.status_code in (401, 403):
                    raise MarketDataError("Upstox rejected the token, or this data needs one")
                error = f"HTTP {r.status_code}"
                if r.status_code != 429 and r.status_code < 500:
                    raise MarketDataError(f"Upstox refused the request: {error}")
            await asyncio.sleep(0.5 * 2 ** attempt)
        raise MarketDataError(f"Upstox did not answer after 4 tries ({error})")

    async def historical(self, key: str, tf: str, start: date, end: date) -> pd.DataFrame:
        unit, n, days = UNITS[tf]
        frames = []
        for a, b in month_windows(start, end, days):
            data = await self._get(f"/v3/historical-candle/{quote(key)}/{unit}/{n}/{b}/{a}")
            if data["candles"]:
                frames.append(_parse(data["candles"]))
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLS)

    async def today(self, key: str, tf: str) -> pd.DataFrame:
        unit, n, _ = UNITS[tf]
        return _parse((await self._get(f"/v3/historical-candle/intraday/{quote(key)}/{unit}/{n}"))["candles"])

    async def holidays(self) -> list[date]:
        return [date.fromisoformat(h["date"]) for h in await self._get("/v2/market/holidays")
                if "NSE" in h.get("closed_exchanges", [])]

    async def quotes(self, keys: list[str]) -> dict[str, dict]:
        if not self.token:
            raise MarketDataError("Live quotes need a free Upstox Analytics Token")
        out = {}
        for i in range(0, len(keys), 400):
            data = await self._get("/v2/market-quote/quotes", {"instrument_key": ",".join(keys[i:i + 400])})
            for q in data.values():
                depth = q.get("depth") or {}
                bid = (depth.get("buy") or [{}])[0]
                ask = (depth.get("sell") or [{}])[0]
                last = q.get("last_trade_time")
                out[q["instrument_token"]] = {
                    "ts": int(datetime.fromisoformat(q["timestamp"]).timestamp()),
                    "trade_ts": int(last) // 1000 if last else None,
                    "ltp": q["last_price"], "volume": q.get("volume") or 0, "vwap": q.get("average_price"),
                    "prev_close": round(q["last_price"] - (q.get("net_change") or 0), 2),
                    **{k: q["ohlc"][k] for k in ("open", "high", "low")},
                    "bid": bid.get("price") or None, "bid_qty": bid.get("quantity") or 0,
                    "ask": ask.get("price") or None, "ask_qty": ask.get("quantity") or 0,
                }
        return out
