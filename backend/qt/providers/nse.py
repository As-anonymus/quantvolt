"""NSE's published daily files (index membership and end-of-day delivery report). No website scraping."""
import csv
import io
from datetime import date

import httpx

BASE = "https://nsearchives.nseindia.com"
HEADERS = {"User-Agent": "Mozilla/5.0"}


async def _csv(http: httpx.AsyncClient, url: str) -> list[dict] | None:
    r = await http.get(url, headers=HEADERS, timeout=30)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(io.StringIO(r.text))]


# Each list and its size. Upstox allows 2,000 requests per half hour and every stock needs one per 5-minute candle,
# so 500 stocks could not be kept up to date during the day.
UNIVERSES = {"NIFTY 100": ("ind_nifty100list", 100), "NIFTY 200": ("ind_nifty200list", 200), "NIFTY LargeMidcap 250": ("ind_niftylargemidcap250list", 250)}


async def members(http: httpx.AsyncClient, name: str) -> list[dict]:
    rows = await _csv(http, f"{BASE}/content/indices/{UNIVERSES[name][0]}.csv") or []
    return [dict(symbol=r["Symbol"], name=r["Company Name"], sector=r["Industry"], isin=r["ISIN Code"])
            for r in rows if r["Series"] == "EQ"]


async def delivery(http: httpx.AsyncClient, day: date) -> dict[str, tuple[float, float]] | None:
    rows = await _csv(http, f"{BASE}/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv")
    if rows is None:
        return None
    return {r["SYMBOL"]: (float(r["TTL_TRD_QNTY"]), float(r["DELIV_PER"]))
            for r in rows if r["SERIES"] == "EQ" and r["DELIV_PER"] not in ("-", "")}


async def groww_instruments(http: httpx.AsyncClient) -> dict[str, dict]:
    """Groww's public instrument file. Its is_intraday column is 0 for every stock, so it is not used."""
    r = await http.get("https://growwapi-assets.groww.in/instruments/instrument.csv", timeout=60)
    r.raise_for_status()
    return {row["trading_symbol"]: {"tick_size": float(row["tick_size"] or 0.05), "tradable": row["buy_allowed"] == row["sell_allowed"] == "1"}
            for row in csv.DictReader(io.StringIO(r.text))
            if row["exchange"] == "NSE" and row["segment"] == "CASH" and row["series"] == "EQ"}
