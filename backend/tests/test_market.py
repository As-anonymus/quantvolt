from datetime import date, datetime, time

import pandas as pd

from qt.market import (IST, clean_candles, continuous_end, freshness, market_status, resample, to_epoch)


def ts(s):
    return to_epoch(datetime.fromisoformat(s).replace(tzinfo=IST))


def frame(rows):
    return pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])


def test_continuous_session_end_follows_nse_timing_changes():
    assert continuous_end(date(2026, 7, 31)) == time(15, 30)
    assert continuous_end(date(2026, 8, 3)) == time(15, 15)
    assert continuous_end(date(2026, 12, 4)) == time(15, 15)
    assert continuous_end(date(2026, 12, 7)) == time(15, 30)


def test_closing_auction_print_is_not_a_tradable_candle():
    df = frame([(ts("2026-12-23T15:25"), 10, 11, 9, 10, 5), (ts("2026-12-23T15:35"), 10, 12, 10, 12, 9999)])
    out, report = clean_candles(df, "5m")
    assert list(out.ts) == [ts("2026-12-23T15:25")]
    assert report["outside_session"] == 1


def test_duplicates_keep_latest_and_impossible_bars_are_dropped():
    t1, t2 = ts("2026-12-23T09:15"), ts("2026-12-23T09:20")
    df = frame([(t1, 10, 11, 9, 10, 5), (t1, 10, 11, 9, 10.5, 6), (t2, 10, 9, 11, 10, 5)])
    out, report = clean_candles(df, "5m")
    assert list(out.close) == [10.5]
    assert (report["duplicates"], report["invalid"]) == (1, 1)


def test_missing_candles_are_counted_within_a_traded_day():
    df = frame([(ts("2026-12-23T09:15"), 10, 11, 9, 10, 5), (ts("2026-12-23T09:30"), 10, 11, 9, 10, 5)])
    _, report = clean_candles(df, "5m")
    assert report["missing"] == 2


def test_resample_anchors_to_market_open():
    rows = [(ts("2026-12-23T09:15") + 300 * i, 10 + i, 11 + i, 9 + i, 10.5 + i, 1) for i in range(13)]
    out = resample(frame(rows), "1h")
    assert list(out.ts) == [ts("2026-12-23T09:15"), ts("2026-12-23T10:15")]
    first = out.iloc[0]
    assert (first.open, first.high, first.low, first.close, first.volume) == (10, 22, 9, 21.5, 12)


def test_market_status():
    hol = {date(2026, 12, 25)}
    at = lambda s: datetime.fromisoformat(s).replace(tzinfo=IST)
    assert market_status(at("2026-12-25T11:00"), hol) == "HOLIDAY"
    assert market_status(at("2026-12-26T11:00"), hol) == "WEEKEND"
    assert market_status(at("2026-12-24T09:14"), hol) == "PRE_OPEN"
    assert market_status(at("2026-12-24T11:00"), hol) == "OPEN"
    assert market_status(at("2026-12-24T15:30"), hol) == "CLOSED"


def test_freshness_distinguishes_live_delayed_stale_unavailable():
    assert freshness(None, 1000) == "UNAVAILABLE"
    assert freshness(995, 1000) == "LIVE"
    assert freshness(940, 1000) == "DELAYED"
    assert freshness(500, 1000) == "STALE"
    assert freshness(1100, 1000) == "STALE"  # a clock from the future is not trustworthy
