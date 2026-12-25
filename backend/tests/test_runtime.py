import asyncio
import time

import pytest
from sqlalchemy import select

import qt.runtime as R
from qt.db import session
from qt.market import day_epoch
from qt.models import Notification, Trade, TradingRun
from qt.quant.features import build_panel
from qt.quant.strategies import defaults
from qt.trading.backtest import run_backtest
from tests.helpers import synthetic
from tests.test_backtest import LOOSE, SECTORS, STRATS
from tests.test_trading import cand

RAW = {f"S{i}": synthetic(24, i, 0.0002 * (-1) ** i) for i in range(4)} | {"NIFTY 50": synthetic(24, 50), "NIFTY BANK": synthetic(24, 51)}
PANEL = build_panel(RAW)


@pytest.fixture
def rt(monkeypatch):
    r = R.Runtime()
    r.raw, r.panel, r.sectors = RAW, PANEL, SECTORS
    r.keys = {k: k for k in RAW}
    r.last_bar = int(PANEL.regime.index[-1])
    R.put_setting("limits", LOOSE.model_dump())
    monkeypatch.setattr(r, "strategies", lambda enabled_only=True: STRATS)
    return r


def trade_key(t):
    get = (lambda k: t[k]) if isinstance(t, dict) else (lambda k: getattr(t, k))
    return (get("symbol"), get("entry_ts"), get("exit_ts"), get("qty"), round(get("net"), 6))


def test_replay_matches_backtest_exactly(rt):
    async def go():
        day = rt.days()[0]
        await rt.start_replay(day, 5000)
        await rt.replay_task
        return day
    day = asyncio.run(go())
    start = day_epoch(__import__("datetime").date.fromisoformat(day))
    bt = run_backtest(PANEL, STRATS, LOOSE, SECTORS, start, start + 86400)
    with session() as s:
        got = [trade_key(t) for t in s.scalars(select(Trade).order_by(Trade.id))]
        assert s.scalar(select(TradingRun)).status == "DONE"
    assert got and got == [trade_key(t) for t in bt["trades"]]


def test_replay_clock_hides_later_bars(rt):
    async def go():
        await rt.start_replay(rt.days()[0], 50)
        await asyncio.sleep(0.15)
        st, view = rt.state(), rt.view("market")
        await rt.stop_replay()
        return st, view
    st, view = asyncio.run(go())
    assert st["env"] == "REPLAY" and st["data"]["status"] == "REPLAY"
    assert view["ts"] < rt.last_bar
    assert rt.replay is None and rt.engine is None


class FakeFeed:
    token = "t"

    def __init__(self, age=0, price=100.0):
        self.age, self.price = age, price

    async def quotes(self, keys):
        t = int(time.time()) - self.age
        return {k: {"ts": t, "trade_ts": t, "ltp": self.price, "bid": self.price, "ask": self.price} for k in keys}

    async def today(self, key, tf):
        return synthetic(1).iloc[:0]


def paper(rt, monkeypatch, feed, status="OPEN"):
    monkeypatch.setattr(R, "market_status", lambda *_: status)
    rt.mode, rt.client = "PAPER", feed


def test_paper_fills_only_on_fresh_quotes(rt, monkeypatch):
    async def go():
        paper(rt, monkeypatch, FakeFeed(age=60))
        await rt._tick()
        eng = rt.engine
        assert eng.env == "PAPER"
        lim = {"entry_start": "09:15"}
        monkeypatch.setattr("qt.trading.risk.minute_of_day", lambda ts: 600)
        monkeypatch.setattr("qt.trading.engine.minute_of_day", lambda ts: 600)
        eng.on_close(int(time.time()), [cand("S0")], {})
        assert "S0" in eng.pending, lim
        await rt._tick()
        assert not eng.positions and rt.data_status == "DELAYED"
        rt.client = FakeFeed(age=0)
        await rt._tick()
        assert "S0" in eng.positions and rt.data_status == "LIVE"
    asyncio.run(go())


def test_paper_session_ends_flat_when_the_market_closes(rt, monkeypatch):
    async def go():
        paper(rt, monkeypatch, FakeFeed())
        monkeypatch.setattr("qt.trading.risk.minute_of_day", lambda ts: 600)
        monkeypatch.setattr("qt.trading.engine.minute_of_day", lambda ts: 600)
        await rt._tick()
        rt.engine.on_close(int(time.time()), [cand("S0")], {})
        await rt._tick()
        assert rt.engine.positions
        monkeypatch.setattr(R, "market_status", lambda *_: "CLOSED")
        await rt._tick()
        assert rt.engine is None
    asyncio.run(go())
    with session() as s:
        assert [t.exit_reason for t in s.scalars(select(Trade))] == ["SESSION_END"]
        assert s.scalar(select(TradingRun)).status == "DONE"


def test_losing_live_prices_raises_an_alert_and_does_not_invent_quotes(rt, monkeypatch):
    class Broken(FakeFeed):
        async def quotes(self, keys):
            raise R.MarketDataError("token rejected")

    async def go():
        paper(rt, monkeypatch, Broken())
        await rt._tick()
        await rt._tick()
    asyncio.run(go())
    assert rt.quotes == {} and rt.data_status == "UNAVAILABLE"
    with session() as s:
        assert [n.title for n in s.scalars(select(Notification))] == ["Live prices stopped"]


def test_paper_run_resumes_after_restart(rt, monkeypatch):
    async def go():
        paper(rt, monkeypatch, FakeFeed())
        await rt._tick()
        first = rt.rec.run_id
        rt.engine.realised = -50.0
        rt.rec.flush(int(time.time()))
        rt.rec = None  # simulate a crash
        await rt._tick()
        assert (rt.rec.run_id, rt.engine.realised) == (first, -50.0)
    asyncio.run(go())


def test_assistant_answers_come_from_the_snapshot(rt):
    from qt.ai import rule_answer, unsupported_numbers
    for q in ("What is the market trend?", "Which sectors are strong?", "What is my risk?", "Summarise today", "Which stocks are strongest?"):
        f = rt.facts(q)
        assert unsupported_numbers(rule_answer(q, f), f) == []
