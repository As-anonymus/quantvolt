import asyncio
import hashlib

import httpx
import pytest
import respx
from sqlalchemy import func, select

from qt import ai, models as m, security
from qt.db import session
from qt.providers.groww import GrowwClient, GrowwError
from qt.quant.features import build_panel
from qt.quant.scan import scan
from qt.quant.strategies import defaults
from qt.quant.views import market_view, opportunities
from qt.trading.recorder import Recorder
from qt.trading.engine import Engine
from tests.test_backtest import LOOSE, SECTORS, STRATS, raw

G = "https://api.groww.in"


# ---- security ----

def test_password_hash_round_trip():
    h = security.hash_password("correct horse battery")
    assert "correct" not in h
    assert security.verify_password("correct horse battery", h)
    assert not security.verify_password("wrong", h)


def test_secrets_are_encrypted_in_the_database():
    security.save_secrets("groww", {"api_key": "SENSITIVE-KEY"})
    with session() as s:
        assert "SENSITIVE" not in s.get(m.BrokerConnection, "groww").secrets
    assert security.load_secrets("groww")["api_key"] == "SENSITIVE-KEY"
    assert oct((security.KEY_FILE).stat().st_mode)[-3:] == "600"


# ---- groww ----

@respx.mock
def test_groww_token_uses_documented_checksum_and_is_reused():
    token = respx.post(G + "/v1/token/api/access").mock(return_value=httpx.Response(200, json={"token": "T", "expiry": "2099-01-01T06:00:00"}))
    respx.get(G + "/v1/margins/detail/user").mock(return_value=httpx.Response(200, json={"status": "SUCCESS", "payload": {
        "clear_cash": 5000, "net_margin_used": 0, "equity_margin_details": {"mis_balance_available": 4000}}}))

    async def go():
        c = GrowwClient("KEY", secret="S")
        await c.funds()
        return await c.funds()
    funds = asyncio.run(go())
    assert funds == {"cash": 5000, "margin_used": 0, "intraday_available": 4000}
    assert token.call_count == 1
    import json
    body = json.loads(token.calls[0].request.content)
    assert body["checksum"] == hashlib.sha256(("S" + body["timestamp"]).encode()).hexdigest()
    assert token.calls[0].request.headers["authorization"] == "Bearer KEY"


@respx.mock
def test_groww_failure_is_reported_not_hidden():
    respx.post(G + "/v1/token/api/access").mock(return_value=httpx.Response(200, json={"token": "T"}))
    respx.get(G + "/v1/positions/user").mock(return_value=httpx.Response(200, json={
        "status": "FAILURE", "error": {"code": "GA005", "message": "User not authorised"}}))
    with pytest.raises(GrowwError, match="not authorised"):
        asyncio.run(GrowwClient("K", secret="S").positions())


def test_groww_client_cannot_place_orders():
    names = [n for n in dir(GrowwClient) if not n.startswith("_")]
    assert not [n for n in names if any(w in n for w in ("place", "order_create", "modify", "cancel", "submit"))]


# ---- recorder ----

def run_day(panel):
    eng = Engine(LOOSE, env="REPLAY")
    rec = Recorder.start(eng, "2026-06-19")
    eng.start_day("2026-06-19")
    f = panel.stocks
    times = [t for t in f["S0"].index if f["S0"].loc[t].day == f["S0"].day.iloc[-1]]
    cands = scan(panel, STRATS, SECTORS, times[0])
    for t in times:
        for sym in {*eng.pending, *eng.positions}:
            b = f[sym].loc[t]
            eng.on_price(t, sym, b.open, b.high, b.low, b.close, b.volume)
        eng.on_close(t + 300, cands.get(t + 300, []), {})
        rec.flush(t + 300)
    rec.finish()
    return eng, rec


def test_every_trade_is_traceable_to_its_order_and_signal():
    eng, rec = run_day(build_panel(raw()))
    assert eng.trades
    with session() as s:
        assert s.scalar(select(func.count(m.Trade.id))) == len(eng.trades)
        assert s.scalar(select(func.count(m.Signal.id))) == len(eng.signals)
        for t in s.scalars(select(m.Trade)):
            o = s.get(m.Order, t.entry_order_id)
            sig = s.get(m.Signal, o.signal_id)
            assert (o.symbol, sig.symbol, sig.decision) == (t.symbol, t.symbol, "APPROVED")
        run = s.get(m.TradingRun, rec.run_id)
        assert run.status == "DONE" and run.summary["net"] == pytest.approx(sum(t.net for t in eng.trades), abs=0.01)
        assert s.scalar(select(func.count(m.Position.id))) == 0
        assert {o.status for o in s.scalars(select(m.Order))} <= {"FILLED", "PARTIAL", "EXPIRED", "CANCELLED"}


# ---- views ----

def test_views_only_show_what_was_known_at_the_time():
    p, part = build_panel(raw()), build_panel(raw(75 * 14 + 40))
    ts = int(part.stocks["S0"].index[-1])
    strat = {**STRATS, "confluence": defaults("confluence")}
    assert opportunities(p, ts, strat, LOOSE, SECTORS) == opportunities(part, ts, strat, LOOSE, SECTORS)
    assert market_view(p, ts, SECTORS) == market_view(part, ts, SECTORS)


# ---- ai ----

FACTS = {"regime": "SIDEWAYS", "nifty": 25280.4, "today": {"net": -120.5, "trades": 3}}


def test_unsupported_numbers_in_a_model_answer_are_flagged():
    assert ai.unsupported_numbers("NIFTY is 25,280.4 and you lost 120.5 over 3 trades", FACTS) == []
    assert ai.unsupported_numbers("NIFTY will hit 26000", FACTS) == ["26000"]


@respx.mock
def test_model_failure_leaves_the_rule_based_answer():
    respx.post("http://localhost:11434/api/chat").mock(side_effect=httpx.ConnectError("down"))
    out = asyncio.run(ai.ask_model("What is the trend?", FACTS, {"provider": "ollama", "model": "x"}))
    assert out["status"] == "FAILED" and "not reachable" in out["error"]


def test_readings_the_regime_forbids_are_marked_and_ranked_below_allowed_ones():
    from qt.quant.strategies import STRATEGIES, regime_allows
    p = build_panel(raw())
    strat = {n: defaults(n) for n in STRATEGIES}
    seen = set()
    for ts in p.regime.index[-300::20]:
        label = p.regime.regime.loc[ts]
        rows = opportunities(p, int(ts), strat, LOOSE, SECTORS)
        for o in rows:
            assert o["allowed"] == regime_allows(o["strategy"], label, 1 if o["bias"] == "LONG" else -1)
            seen.add(o["allowed"])
        idle = [o["allowed"] for o in rows if o["action"] == "NO TRADE"]
        assert idle == sorted(idle, reverse=True)
    assert seen == {True, False}


def test_negative_rupees_read_naturally():
    f = {"as_of": "x", "environment": "ANALYSIS", "market": {"regime": {"label": "SIDEWAYS"}},
         "backtest": {"strategies": ["a"], "trades": 1, "gross": -5000, "costs": 10, "net": -5010, "max_drawdown_pct": 1}}
    out = ai.rule_answer("Explain the backtest", f)
    assert "-₹5,010" in out and "₹-" not in out
