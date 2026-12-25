"""Groww NSE intraday equity charges (groww.in/pricing/stocks, read 25 Dec 2026).

Where Groww's pages disagree on the exchange charge (0.00297% vs 0.00307%) the higher rate is used.
"""
BROKERAGE_PCT, BROKERAGE_MAX, BROKERAGE_MIN = 0.001, 20.0, 5.0
STT_SELL, STAMP_BUY = 0.00025, 0.00003
EXCHANGE, SEBI, IPFT, GST = 0.0000307, 0.000001, 0.000001, 0.18


def order_costs(side: str, value: float) -> dict:
    if value <= 0:
        return dict.fromkeys(("brokerage", "stt", "stamp", "exchange", "sebi", "gst", "total"), 0.0)
    brokerage = min(BROKERAGE_MAX, max(BROKERAGE_MIN, value * BROKERAGE_PCT))
    exchange, sebi = value * (EXCHANGE + IPFT), value * SEBI
    out = {"brokerage": brokerage, "stt": value * STT_SELL if side == "SELL" else 0.0,
           "stamp": value * STAMP_BUY if side == "BUY" else 0.0, "exchange": exchange, "sebi": sebi,
           "gst": GST * (brokerage + exchange + sebi)}
    out["total"] = sum(out.values())
    return out


def round_trip(entry: float, exit_: float, qty: int, side: int) -> float:
    a, b = ("BUY", "SELL") if side > 0 else ("SELL", "BUY")
    return order_costs(a, entry * qty)["total"] + order_costs(b, exit_ * qty)["total"]


def breakeven_pct(value: float) -> float:
    """Price move, in percent, needed just to pay the charges on a position of this size."""
    return (order_costs("BUY", value)["total"] + order_costs("SELL", value)["total"]) / value * 100
