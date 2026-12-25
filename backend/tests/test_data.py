import asyncio
from datetime import date

import httpx
import pytest
import respx

from qt.candles import load_candles, save_candles
from qt.market import to_epoch
from qt.providers.upstox import MarketDataError, RateLimiter, UpstoxClient, month_windows
from tests.test_market import frame, ts

BASE = "https://api.upstox.com"


def test_saving_the_same_candles_twice_does_not_duplicate():
    df = frame([(ts("2026-12-23T09:15"), 10, 11, 9, 10, 5)])
    save_candles("ABC", "5m", df)
    save_candles("ABC", "5m", df.assign(close=10.7))
    out = load_candles("ABC", "5m")
    assert list(out.close) == [10.7]


def test_month_windows_cover_range_without_overlap():
    w = month_windows(date(2026, 1, 1), date(2026, 3, 15), 28)
    assert w[0][0] == date(2026, 1, 1) and w[-1][1] == date(2026, 3, 15)
    assert all((b[0] - a[1]).days == 1 for a, b in zip(w, w[1:]))


@respx.mock
def test_historical_candles_are_parsed_oldest_first():
    respx.get(url__startswith=BASE + "/v3/historical-candle/").mock(return_value=httpx.Response(200, json={
        "status": "success", "data": {"candles": [
            ["2026-12-23T09:20:00+05:30", 2, 3, 1, 2, 20, 0], ["2026-12-23T09:15:00+05:30", 1, 2, 1, 2, 10, 0]]}}))
    df = asyncio.run(UpstoxClient().historical("NSE_EQ|X", "5m", date(2026, 12, 23), date(2026, 12, 23)))
    assert list(df.ts) == [ts("2026-12-23T09:15"), ts("2026-12-23T09:20")]


@respx.mock
def test_rejected_token_raises_and_never_returns_made_up_data():
    respx.get(url__startswith=BASE + "/v2/market-quote/quotes").mock(return_value=httpx.Response(401, json={}))
    with pytest.raises(MarketDataError, match="token"):
        asyncio.run(UpstoxClient(token="bad").quotes(["NSE_EQ|X"]))


def test_quotes_without_token_are_refused_before_any_request():
    with pytest.raises(MarketDataError, match="Analytics Token"):
        asyncio.run(UpstoxClient().quotes(["NSE_EQ|X"]))


@respx.mock
def test_quote_carries_exchange_timestamp_and_best_bid_ask():
    respx.get(url__startswith=BASE + "/v2/market-quote/quotes").mock(return_value=httpx.Response(200, json={
        "status": "success", "data": {"NSE_EQ:X": {
            "instrument_token": "NSE_EQ|X", "last_price": 101.5, "volume": 900, "average_price": 100.9,
            "timestamp": "2026-12-23T10:00:00.000+05:30", "last_trade_time": "1782189000000", "net_change": 1.5,
            "ohlc": {"open": 100, "high": 102, "low": 99, "close": 101.5},
            "depth": {"buy": [{"price": 101.45, "quantity": 10, "orders": 1}],
                      "sell": [{"price": 101.55, "quantity": 12, "orders": 1}]}}}}))
    q = asyncio.run(UpstoxClient(token="t").quotes(["NSE_EQ|X"]))["NSE_EQ|X"]
    assert (q["ltp"], q["bid"], q["ask"], q["prev_close"]) == (101.5, 101.45, 101.55, 100.0)
    assert q["ts"] == ts("2026-12-23T10:00")


def test_rate_limiter_waits_when_window_is_full():
    now = [0.0]
    slept = []

    async def sleep(s):
        slept.append(s)
        now[0] += s

    async def go():
        rl = RateLimiter([(2, 1.0)], clock=lambda: now[0], sleep=sleep)
        for _ in range(3):
            await rl.acquire()
    asyncio.run(go())
    assert sum(slept) >= 1.0


def test_a_split_after_saving_history_triggers_a_full_refetch(monkeypatch):
    """The feed restates old prices after a split; keeping ours would mix two price scales."""
    from datetime import datetime
    from qt import ingest
    from qt.market import IST
    from qt.models import Instrument
    today = datetime.now(IST).date()
    days = [today.fromordinal(today.toordinal() - n) for n in (3, 2, 1)]
    bar = lambda d, px: (to_epoch(datetime(d.year, d.month, d.day, 10, tzinfo=IST)), px, px, px, px, 10)
    save_candles("ABC", "5m", frame([bar(days[0], 1000), bar(days[1], 1000)]))
    calls = []

    class Feed:
        async def historical(self, key, tf, start, end):
            calls.append(start)
            return frame([bar(d, 100) for d in days if d >= start])

        async def today(self, key, tf):
            return frame([])
    rep = asyncio.run(ingest.ingest_symbol(Feed(), Instrument(symbol="ABC", upstox_key="k"), "5m", 30))
    assert rep["restated"] == 1 and len(calls) == 2
    assert set(load_candles("ABC", "5m").close) == {100}
