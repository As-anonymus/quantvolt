import json

import pytest

from qt.trading.costs import breakeven_pct, order_costs, round_trip
from qt.trading.engine import Candidate, Engine
from qt.trading.metrics import summarise
from qt.trading.risk import Limits, Plan, RiskState, assess
from tests.test_market import ts

T0 = ts("2026-12-23T10:00")
OPEN_LIMITS = dict(min_net_rr=0.1, max_daily_deploy_pct=1000)


# ---- costs -------------------------------------------------------------------------------

def test_groww_minimum_brokerage_applies_to_small_orders():
    assert order_costs("BUY", 2000)["brokerage"] == 5
    assert order_costs("BUY", 10_000)["brokerage"] == 10
    assert order_costs("BUY", 100_000)["brokerage"] == 20


def test_stt_only_on_sell_and_stamp_only_on_buy():
    b, s = order_costs("BUY", 100_000), order_costs("SELL", 100_000)
    assert (b["stt"], s["stt"]) == (0, 25)
    assert (b["stamp"], s["stamp"]) == (3, 0)


def test_round_trip_total_by_hand():
    # 2 x 10,000: brokerage 20; exchange 0.614; sebi .02; ipft .02; gst 18% of 20.654; stt 2.5; stamp .3
    assert round_trip(100, 100, 100, 1) == pytest.approx(20 + 0.654 + 3.71772 + 2.5 + 0.3, abs=1e-3)


def test_breakeven_shows_small_trades_are_expensive():
    assert breakeven_pct(2000) > 0.6
    assert breakeven_pct(20_000) < 0.3


# ---- risk --------------------------------------------------------------------------------

def plan(**kw):
    base = dict(symbol="ABC", sector="IT", side=1, price=100.0, entry_lo=99.8, entry_hi=100.2, stop=99.0, target=102.0,
                turnover_5m=5e7, bar_volume=500_000, data_quality="LIVE", ts=T0)
    return Plan(**{**base, **kw})


def state(**kw):
    base = dict(start_equity=100_000, equity=100_000, peak_equity=100_000, available=100_000)
    return RiskState(**{**base, **kw})


def failed(d):
    return {c["name"] for c in d.checks if not c["ok"]}


def test_position_size_keeps_loss_at_stop_within_risk_budget_after_costs():
    lim = Limits(capital=100_000, max_risk_per_trade_pct=0.1, max_alloc_per_trade_pct=100, max_stock_exposure_pct=100,
                 max_sector_exposure_pct=100, **OPEN_LIMITS)
    d = assess(plan(), state(), lim)
    assert d.approved and d.qty > 0
    assert d.qty * 1.0 + round_trip(100, 99, d.qty, 1) <= 100


def test_position_size_never_exceeds_allocation_or_funds():
    lim = Limits(capital=100_000, max_alloc_per_trade_pct=10, max_risk_per_trade_pct=2, **OPEN_LIMITS)
    assert assess(plan(), state(), lim).qty * 100.2 <= 10_000
    assert assess(plan(), state(available=5_000), lim).qty * 100.2 <= 5_000


@pytest.mark.parametrize("st,pl,name", [
    (dict(kill_switch=True), {}, "Kill switch"),
    (dict(halted="Daily loss limit"), {}, "Trading halt"),
    ({}, dict(data_quality="DELAYED"), "Live data"),
    ({}, dict(data_quality="STALE"), "Live data"),
    (dict(equity=97_900), {}, "Daily loss"),
    (dict(peak_equity=104_000), {}, "Daily drawdown"),
    (dict(trades_today=10), {}, "Trades today"),
    (dict(consecutive_losses=4), {}, "Losing streak"),
    (dict(positions={"ABC": dict(value=1000, sector="IT", risk=10)}), {}, "Duplicate"),
    (dict(pending={"ABC": dict(value=1000, sector="IT", risk=10)}), {}, "Duplicate"),
    (dict(positions={f"S{i}": dict(value=100, sector=f"X{i}", risk=1) for i in range(5)}), {}, "Open positions"),
    (dict(positions={"Z": dict(value=40_000, sector="IT", risk=10)}), {}, "Sector exposure"),
    (dict(available=50), {}, "Position size"),
    (dict(deployed_today=1_000_000), {}, "Daily deployment"),
    (dict(cooldown={"ABC": T0 + 60}), {}, "Cooldown"),
    ({}, dict(ts=ts("2026-12-23T09:20")), "Entry window"),
    ({}, dict(ts=ts("2026-12-23T14:45")), "Entry window"),
    ({}, dict(turnover_5m=1000), "Liquidity"),
    ({}, dict(stop=101), "Stop-loss"),
    ({}, dict(target=100.2), "Reward after costs"),
])
def test_each_limit_blocks_the_trade(st, pl, name):
    d = assess(plan(**pl), state(**st), Limits(capital=100_000))
    assert not d.approved and d.qty == 0
    assert name in failed(d)


def test_shorts_can_be_disabled():
    d = assess(plan(side=-1, stop=101, target=98), state(), Limits(capital=100_000, allow_short=False))
    assert "Short selling" in failed(d)


def test_limits_reject_reckless_values():
    with pytest.raises(ValueError):
        Limits(capital=100_000, max_risk_per_trade_pct=50)


# ---- engine ------------------------------------------------------------------------------

def engine(**kw):
    lim = Limits(**{**dict(capital=100_000, max_alloc_per_trade_pct=20, max_risk_per_trade_pct=1), **OPEN_LIMITS, **kw})
    e = Engine(lim, env="PAPER", slippage_bps=0)
    e.start_day("2026-12-23")
    return e


def cand(symbol="ABC", side=1, score=0.8, atr=0.5, close=100.0, **params):
    return Candidate(symbol=symbol, sector="IT", strategy="momentum", side=side, score=score, regime="WEAK_BULLISH",
                     close=close, atr=atr, turnover=5e7, volume=500_000, reasons=["x"],
                     params={"stop_atr": 2, "reward_risk": 2, "trail_atr": 0, "max_hold_min": 60, **params})


def enter(e, **kw):
    e.on_close(T0, [cand(**kw)], {})
    e.on_price(T0, "ABC", 100, 100, 100, 100, volume=1e6)
    return e.positions["ABC"]


def test_signal_fills_on_the_next_price_not_the_signal_bar():
    e = engine()
    e.on_close(T0, [cand()], {})
    assert not e.positions and "ABC" in e.pending
    e.on_price(T0, "ABC", 100.05, 100.1, 100, 100.1, volume=1e6)
    assert e.positions["ABC"].entry == pytest.approx(100.05)


def test_limit_order_does_not_chase_a_runaway_price():
    e = engine()
    e.on_close(T0, [cand()], {})
    e.on_price(T0, "ABC", 101, 102, 100.9, 101.5, volume=1e6)
    assert not e.positions
    e.on_price(T0 + 700, "ABC", 100, 100, 100, 100, volume=1e6)
    assert not e.positions and not e.pending  # expired, not filled late
    assert e.orders[0].status == "EXPIRED"


def test_thin_volume_gives_a_partial_fill():
    e = engine()
    e.on_close(T0, [cand()], {})
    e.on_price(T0, "ABC", 100, 100, 100, 100, volume=1000)
    assert e.positions["ABC"].qty == 50  # 5% participation
    assert e.orders[0].status == "PARTIAL"


def test_when_stop_and_target_share_a_bar_the_stop_is_assumed():
    e = engine()
    enter(e)
    e.on_price(T0 + 300, "ABC", 100, 103, 98, 101, volume=1e6)
    assert e.trades[0].exit_reason == "STOP" and e.trades[0].exit_price == 99


def test_gap_through_stop_fills_at_the_worse_open():
    e = engine()
    enter(e)
    e.on_price(T0 + 300, "ABC", 97, 98, 96, 97, volume=1e6)
    assert e.trades[0].exit_price == 97


def test_target_exit_books_net_profit_after_costs():
    e = engine()
    p = enter(e)
    qty = p.qty
    e.on_price(T0 + 300, "ABC", 100, 102.5, 99.5, 102, volume=1e6)
    t = e.trades[0]
    assert (t.exit_reason, t.exit_price) == ("TARGET", 102)
    assert t.net == pytest.approx(2 * qty - round_trip(100, 102, qty, 1))
    assert e.equity() == pytest.approx(100_000 + t.net)


def test_short_position_profits_when_price_falls():
    e = engine()
    enter(e, side=-1)
    e.on_price(T0 + 300, "ABC", 100, 100.2, 97.5, 98, volume=1e6)
    assert e.trades[0].gross > 0 and e.trades[0].side == "SELL"


def test_slippage_always_hurts():
    e = engine()
    e.slip = 0.001
    enter(e)
    assert e.positions["ABC"].entry == pytest.approx(100.1)
    e.on_price(T0 + 300, "ABC", 100, 100, 98, 99, volume=1e6)
    assert e.trades[0].exit_price < e.trades[0].entry_price - 1


def test_positions_are_squared_off_and_time_limited():
    e = engine()
    enter(e)
    e.on_price(T0 + 3600, "ABC", 100, 100, 100, 100, volume=1e6)
    assert e.trades[0].exit_reason == "TIME"
    e = engine()
    e.on_close(T0, [cand(max_hold_min=600)], {})
    e.on_price(T0, "ABC", 100, 100, 100, 100, volume=1e6)
    e.on_price(ts("2026-12-23T15:00"), "ABC", 100, 100, 100, 100, volume=1e6)
    assert e.trades[0].exit_reason == "SQUARE_OFF"


def test_trailing_stop_only_ratchets_in_our_favour():
    e = engine()
    p = enter(e, trail_atr=1, reward_risk=5)
    e.on_close(T0 + 300, [], {"ABC": 102.0})
    assert p.stop == pytest.approx(101.5)
    e.on_close(T0 + 600, [], {"ABC": 101.0})
    assert p.stop == pytest.approx(101.5)


def test_daily_loss_halts_trading_and_closes_everything():
    e = engine()
    enter(e)
    e.limits = e.limits.model_copy(update={"max_daily_loss_pct": 0.1})
    e.on_price(T0 + 300, "ABC", 99.4, 99.4, 99.4, 99.4, volume=1e6)
    assert e.halted
    e.on_price(T0 + 600, "ABC", 99.4, 99.4, 99.4, 99.4, volume=1e6)
    assert e.trades[0].exit_reason == "RISK_HALT"
    e.on_close(T0 + 900, [cand("XYZ")], {})
    assert not e.pending
    e.start_day("2026-12-24")
    assert not e.halted


def test_kill_switch_cancels_pending_and_survives_a_new_day():
    e = engine()
    e.on_close(T0, [cand()], {})
    e.kill("user")
    assert not e.pending and e.orders[0].status == "CANCELLED"
    e.start_day("2026-12-24")
    e.on_close(T0 + 86400, [cand()], {})
    assert not e.pending


def test_stale_data_cannot_open_a_trade():
    e = engine()
    e.on_close(T0, [cand()], {}, quality="STALE")
    assert not e.pending and e.signals[0]["decision"] == "REJECTED"


def test_two_strategies_on_one_stock_place_one_order():
    e = engine()
    e.on_close(T0, [cand(score=0.7), cand(score=0.9)], {})
    assert [o.status for o in e.orders] == ["PENDING"]
    assert sorted(s["decision"] for s in e.signals) == ["APPROVED", "REJECTED"]


def test_engine_state_survives_a_restart():
    e = engine()
    enter(e)
    saved = json.loads(json.dumps(e.dump()))
    e2 = Engine.load(saved, e.limits)
    e2.on_price(T0 + 300, "ABC", 97, 98, 96, 97, volume=1e6)
    e.on_price(T0 + 300, "ABC", 97, 98, 96, 97, volume=1e6)
    assert e2.equity() == e.equity() and e2.consecutive_losses == 1


# ---- metrics -----------------------------------------------------------------------------

def test_metrics_by_hand():
    m = summarise([dict(net=100, gross=120, costs=20, entry_ts=0, exit_ts=60), dict(net=-50, gross=-30, costs=20, entry_ts=0, exit_ts=60),
                   dict(net=-10, gross=10, costs=20, entry_ts=0, exit_ts=60)],
                  [1000, 1100, 1050, 1040], 1000)
    assert m["net"] == 40 and m["return_pct"] == 4
    assert m["win_rate"] == pytest.approx(33.33, abs=0.01)
    assert m["profit_factor"] == pytest.approx(100 / 60, abs=0.01)
    assert m["max_drawdown_pct"] == pytest.approx(60 / 1100 * 100, abs=0.01)
    assert m["max_consecutive_losses"] == 2 and m["expectancy"] == pytest.approx(40 / 3, abs=0.01)


def test_metrics_with_no_trades_do_not_invent_ratios():
    m = summarise([], [1000, 1000], 1000)
    assert m["trades"] == 0 and m["win_rate"] is None and m["sharpe"] is None and m["profit_factor"] is None
