"""Choosing how many stocks to follow."""
import asyncio

import pytest

from qt import ingest
from qt.models import Instrument
from qt.db import session
from qt.providers import nse
from qt.runtime import put_setting
from tests.test_api import H, anon, client  # noqa: F401


def rows(n):
    return [dict(symbol=f"S{i}", name=f"Stock {i}", sector="IT", isin=f"INE{i:09d}") for i in range(n)]


class Up:
    async def holidays(self):
        return []


def sync(monkeypatch, listed):
    async def members(http, name):
        return rows(listed[name])

    async def meta(http):
        return {}
    monkeypatch.setattr(nse, "members", members)
    monkeypatch.setattr(nse, "groww_instruments", meta)
    return asyncio.run(ingest.sync_universe(Up(), None))


def test_default_is_200_and_shrinking_drops_the_extra_stocks(monkeypatch):
    listed = {"NIFTY 100": 100, "NIFTY 200": 200}
    assert sync(monkeypatch, listed) == 200
    put_setting("universe", {"name": "NIFTY 100"})
    assert sync(monkeypatch, listed) == 100
    assert len(ingest.instruments(stocks_only=True)) == 100 and len(ingest.instruments()) == 103


def test_a_broken_list_never_wipes_the_stocks(monkeypatch):
    sync(monkeypatch, {"NIFTY 200": 200})
    with pytest.raises(RuntimeError, match="NIFTY 200"):
        sync(monkeypatch, {"NIFTY 200": 3})
    assert len(ingest.instruments(stocks_only=True)) == 200


def test_choice_is_checked_saved_and_starts_a_download(client, monkeypatch):  # noqa: F811
    from qt.runtime import rt
    started = []

    async def fake():
        started.append(1)
    monkeypatch.setattr(rt, "ingest", fake)
    monkeypatch.setattr(rt, "rec", None)
    monkeypatch.setattr(rt, "replay", None)
    assert client.put("/api/universe", json={"name": "NIFTY 500"}, headers=H).status_code == 422
    assert client.put("/api/universe", json={"name": "NIFTY LargeMidcap 250"}, headers=H).status_code == 200
    assert started and client.get("/api/state").json()["universe"] == "NIFTY LargeMidcap 250"
    monkeypatch.setattr(rt, "replay", {"day": "x", "bar": 0})
    assert client.put("/api/universe", json={"name": "NIFTY 100"}, headers=H).status_code == 409


def test_every_list_can_be_refreshed_within_the_rate_limit():
    from qt.providers.upstox import RateLimiter
    per_half_hour = next(n for n, w, _ in RateLimiter().windows if w == 1800)
    assert max(nse.UNIVERSES[n][1] for n in nse.UNIVERSES) * 6 < per_half_hour
