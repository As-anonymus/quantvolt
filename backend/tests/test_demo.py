"""Demo mode: made-up companies and prices, clearly marked, with no outside contact and no broker keys."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from qt import demo, ingest
from qt.config import config


@pytest.fixture
def demo_app(monkeypatch):
    monkeypatch.setattr(config, "demo", True)

    async def no_network(*a, **k):
        raise AssertionError("demo mode must not use the network")
    monkeypatch.setattr(httpx.AsyncClient, "send", no_network)
    demo.seed(stocks=6, sessions=24)
    from qt.api import app
    from qt.runtime import rt
    with TestClient(app, headers={"X-QT": "1"}) as c:
        asyncio.run(rt.reload())
        assert c.post("/api/auth/setup", json={"username": "visitor", "password": "a-long-password"}).status_code == 200
        yield c


def test_same_prices_every_time():
    demo.seed(stocks=3, sessions=8)
    from qt.candles import load_candles
    name = next(i.symbol for i in ingest.instruments() if not i.is_index)
    first = load_candles(name, "5m")
    demo.seed(stocks=3, sessions=8)
    assert load_candles(name, "5m").equals(first)
    assert len(first) > 8 * 70 and (first.high >= first[["open", "close"]].max(axis=1)).all() and (first.low <= first[["open", "close"]].min(axis=1)).all()


def test_state_says_demo_and_replay_works(demo_app):
    s = demo_app.get("/api/state").json()
    assert s["demo"] is True and s["ready"]
    day = demo_app.get("/api/replay/days").json()[0]
    assert demo_app.post("/api/replay", json={"day": day, "speed": 20}).json()["env"] == "REPLAY"


@pytest.mark.parametrize("method,path,body", [
    ("PUT", "/api/credentials/groww", {"api_key": "x"}), ("POST", "/api/ingest", None), ("POST", "/api/mode", {"mode": "DELAYED"}),
])
def test_demo_refuses_keys_downloads_and_todays_trading(demo_app, method, path, body):
    r = demo_app.request(method, path, json=body)
    assert r.status_code == 409 and "demo" in r.json()["detail"].lower()


def test_seed_refuses_a_real_database(monkeypatch):
    monkeypatch.setattr(config, "demo", False)
    with pytest.raises(RuntimeError):
        demo.main()
