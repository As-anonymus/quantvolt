"""Delayed paper trading: 1-minute candles that need no token, with no look-ahead."""
import asyncio

import pandas as pd
import pytest
from sqlalchemy import select

import qt.runtime as R
from qt.db import session
from qt.market import COLS
from qt.models import Notification, Trade, TradingRun
from tests.test_market import ts
from tests.test_runtime import rt  # noqa: F401  (fixture)
from tests.test_trading import cand

T0 = ts("2026-12-23T10:05") + 12  # a few seconds after a 5-minute candle closed


class MinuteFeed:
    """Serves only the candles a real feed would have published by `clock.now`, including the one still forming."""
    token = None

    def __init__(self, clock, candles):
        self.clock, self.candles, self.calls, self.down = clock, candles, [], set()

    async def quotes(self, keys):
        raise AssertionError("delayed mode must not ask for quotes")

    async def today(self, key, tf):
        self.calls.append((key, tf))
        if key in self.down:
            raise R.MarketDataError("no answer")
        rows = self.candles.get(key, []) if tf == "1m" else []
        return pd.DataFrame([r for r in rows if r[0] <= self.clock.now], columns=COLS)


class Clock:
    now = float(T0)

    def time(self):
        return self.now


def minute(hhmm, o, h=None, l=None, c=None):
    h, l, c = h or o, l or o, c or o
    return (ts(f"2026-12-23T{hhmm}"), o, h, l, c, 1e6)


@pytest.fixture
def desk(rt, monkeypatch):  # noqa: F811
    clock = Clock()
    monkeypatch.setattr(R, "time", clock)
    monkeypatch.setattr(R, "market_status", lambda *_: "OPEN")

    async def no_new_bars(bar):
        pass
    monkeypatch.setattr(rt, "_refresh_bars", no_new_bars)  # signals are injected by each test
    rt.mode, rt.clock = "DELAYED", clock

    def load(*candles):
        rt.client = MinuteFeed(clock, {"S0": list(candles)})
    rt.load = load
    return rt


async def at(desk, hhmmss):
    desk.clock.now = ts(f"2026-12-23T{hhmmss}")
    await desk._tick()


def test_order_ignores_candles_that_began_before_the_signal(desk):
    async def go():
        desk.load(minute("10:04", 90), minute("10:05", 90), minute("10:06", 100.0))
        await at(desk, "10:05:12")
        desk.engine.on_close(T0, [cand("S0")], {}, "DELAYED")
        await at(desk, "10:06:10")   # the 10:05 candle is complete, but it began before the signal
        assert "S0" in desk.engine.pending
        await at(desk, "10:06:50")   # the 10:06 candle is still forming
        assert "S0" in desk.engine.pending
        await at(desk, "10:07:10")
        assert desk.engine.positions["S0"].entry == pytest.approx(100, rel=0.001)
        assert desk.engine.positions["S0"].entry_ts == ts("2026-12-23T10:06")
    asyncio.run(go())


def test_each_minute_is_processed_once_even_after_a_failed_download(desk):
    async def go():
        desk.load(minute("10:06", 100), minute("10:07", 100, l=98.0), minute("10:08", 100))
        await at(desk, "10:05:12")
        desk.engine.on_close(T0, [cand("S0", max_hold_min=300)], {}, "DELAYED")
        await at(desk, "10:07:10")
        assert desk.engine.positions
        desk.client.down = {"S0"}
        await at(desk, "10:08:10")
        assert desk.engine.positions
        desk.client.down = set()
        await at(desk, "10:09:10")   # the missed 10:07 candle, which hit the stop, must still count
        t = desk.engine.trades[0]
        assert (t.exit_reason, t.exit_ts) == ("STOP", ts("2026-12-23T10:07"))
        assert len(desk.engine.trades) == 1
    asyncio.run(go())


def test_only_stocks_in_play_are_downloaded_and_once_a_minute(desk):
    async def go():
        desk.load(minute("10:06", 100))
        await at(desk, "10:05:12")
        assert desk.client.calls == []
        desk.engine.on_close(T0, [cand("S0")], {}, "DELAYED")
        await at(desk, "10:07:10")
        await at(desk, "10:07:12")
        await at(desk, "10:07:14")
        assert desk.client.calls == [("S0", "1m")]
    asyncio.run(go())


def test_delayed_data_is_accepted_only_in_delayed_mode(desk):
    from tests.test_trading import engine
    live = engine()
    live.on_close(T0, [cand("S0")], {}, "DELAYED")
    assert not live.pending

    async def go():
        desk.load()
        await at(desk, "10:05:12")
        desk.engine.on_close(T0, [cand("S0")], {}, "STALE")
        assert not desk.engine.pending
        desk.engine.on_close(T0, [cand("S0")], {}, "DELAYED")
        assert desk.engine.pending
    asyncio.run(go())


def test_results_are_recorded_as_delayed_and_the_day_ends_flat(desk, monkeypatch):
    async def go():
        desk.load(minute("10:06", 100), minute("10:07", 100))
        await at(desk, "10:05:12")
        desk.engine.on_close(T0, [cand("S0")], {}, "DELAYED")
        await at(desk, "10:08:10")
        assert desk.engine.positions
        monkeypatch.setattr(R, "market_status", lambda *_: "CLOSED")
        await desk._tick()
        assert desk.engine is None
    asyncio.run(go())
    with session() as s:
        assert [t.env for t in s.scalars(select(Trade))] == ["DELAYED"]
        run = s.scalar(select(TradingRun))
        assert (run.env, run.status) == ("DELAYED", "DONE")


def test_position_and_progress_survive_a_restart(desk):
    async def go():
        desk.load(minute("10:06", 100), minute("10:07", 100), minute("10:08", 100, l=98.0))
        await at(desk, "10:05:12")
        desk.engine.on_close(T0, [cand("S0")], {}, "DELAYED")
        await at(desk, "10:08:10")
        seen = dict(desk.engine.seen)
        assert seen == {"S0": ts("2026-12-23T10:07")}
        desk.rec, desk.minute_at = None, 0  # crash
        await at(desk, "10:09:10")
        assert desk.engine.trades[0].exit_ts == ts("2026-12-23T10:08")
    asyncio.run(go())


def test_a_silent_feed_raises_an_alert(desk):
    async def go():
        desk.load(minute("10:06", 100))
        await at(desk, "10:05:12")
        desk.engine.on_close(T0, [cand("S0")], {}, "DELAYED")
        await at(desk, "10:07:10")
        for m in range(10, 16):
            await at(desk, f"10:{m}:10")
    asyncio.run(go())
    with session() as s:
        assert [n.title for n in s.scalars(select(Notification))].count("Delayed prices have stopped") == 1


def test_switching_modes_closes_the_running_session(desk):
    async def go():
        desk.load()
        await at(desk, "10:05:12")
        first = desk.rec.run_id
        await desk.set_mode("ANALYSIS")
        assert desk.rec is None
        await desk.set_mode("DELAYED")  # needs no token
        await at(desk, "10:06:12")
        assert desk.engine.env == "DELAYED" and desk.rec.run_id != first
    asyncio.run(go())


def test_new_candles_are_probed_with_one_request_before_downloading_all(desk):
    """A slow feed must not burn the rate limit by re-downloading every stock every two seconds."""
    async def go():
        desk.load()
        await R.Runtime._refresh_bars(desk, desk.last_bar + 300)
        assert desk.client.calls == [("NIFTY 50", "5m")]
    asyncio.run(go())
