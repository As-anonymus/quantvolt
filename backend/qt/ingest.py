"""Historical ingestion: universe, candles, holidays and delivery data."""
import asyncio
import logging
from datetime import date, datetime, timedelta

import httpx
import pandas as pd
from sqlalchemy import select

from .candles import delete_candles, last_ts, load_candles, save_candles
from .db import session
from .market import IST, clean_candles, ist, market_status
from .models import DeliveryStat, IngestRun, Instrument, Setting, now
from .providers import nse
from .providers.upstox import UpstoxClient

log = logging.getLogger("qt.ingest")
INDICES = {"NIFTY 50": "NSE_INDEX|Nifty 50", "NIFTY BANK": "NSE_INDEX|Nifty Bank", "INDIA VIX": "NSE_INDEX|India VIX"}
DEFAULT_UNIVERSE = "NIFTY 200"
progress: dict = {"running": False, "done": 0, "total": 0, "error": None}


def instruments(stocks_only: bool = False) -> list[Instrument]:
    with session() as s:
        q = select(Instrument).order_by(Instrument.symbol)
        return list(s.scalars(q.where(~Instrument.is_index) if stocks_only else q))


def universe(key: str = "universe") -> str | None:
    """The chosen stock list, or with "universe_loaded" the one last downloaded."""
    with session() as s:
        row = s.get(Setting, key)
        return row.value["name"] if row else DEFAULT_UNIVERSE if key == "universe" else None


def load_holidays() -> set[date]:
    with session() as s:
        row = s.get(Setting, "holidays")
        return {date.fromisoformat(d) for d in row.value["dates"]} if row else set()


async def sync_universe(client: UpstoxClient, http: httpx.AsyncClient) -> int:
    name = universe()
    stocks = await nse.members(http, name)
    if len(stocks) < nse.UNIVERSES[name][1] * 0.9:  # a cut-short file must not remove the stocks we already follow
        raise RuntimeError(f"NSE's {name} list looks incomplete ({len(stocks)} stocks)")
    try:
        meta = await nse.groww_instruments(http)
    except httpx.HTTPError as e:
        log.warning("Groww instrument file unavailable (%s); keeping existing tick sizes", type(e).__name__)
        meta = {}
    holidays = {d.isoformat() for d in await client.holidays()} | {d.isoformat() for d in load_holidays()}
    with session() as s:
        for sym, key in INDICES.items():
            s.merge(Instrument(symbol=sym, name=sym.title(), sector="Index", upstox_key=key, is_index=True, tradable=False))
        for r in stocks:
            row = s.get(Instrument, r["symbol"]) or Instrument(symbol=r["symbol"])
            row.name, row.sector, row.isin, row.is_index = r["name"], r["sector"], r["isin"], False
            row.upstox_key = f"NSE_EQ|{r['isin']}"
            if m := meta.get(r["symbol"]):
                row.tick_size, row.tradable = m["tick_size"], m["tradable"]
            s.add(row)
        listed = {r["symbol"] for r in stocks}
        for row in s.scalars(select(Instrument).where(~Instrument.is_index)):
            if row.symbol not in listed:
                s.delete(row)  # its candles stay stored, so adding it back later is quick
        s.merge(Setting(key="universe_loaded", value={"name": name}))
        s.merge(Setting(key="holidays", value={"dates": sorted(holidays)}))
    return len(stocks)


async def ingest_symbol(client: UpstoxClient, inst: Instrument, tf: str, days: int) -> dict:
    """Fetch only what is missing, re-reading the last stored day in case it was partial."""
    now_ist = datetime.now(IST)
    end = now_ist.date()
    last = last_ts(inst.symbol, tf)
    start = ist(last).date() if last else end - timedelta(days=days)
    df = await client.historical(inst.upstox_key, tf, start, end)
    restated = bool(last) and _restated(load_candles(inst.symbol, tf, int(df.ts.min()) if len(df) else last), df)
    if restated:
        log.warning("%s %s history was restated (split or bonus); downloading it again", inst.symbol, tf)
        df = await client.historical(inst.upstox_key, tf, end - timedelta(days=days), end)
    if tf != "1d" and market_status(now_ist, load_holidays()) in ("OPEN", "CLOSED"):
        live = await client.today(inst.upstox_key, tf)
        if len(live):
            df = pd.concat([df, live], ignore_index=True)
            step = {"1m": 60, "5m": 300}[tf]
            df = df[df.ts + step <= now_ist.timestamp()]  # never store a candle that is still forming
    clean, report = clean_candles(df, tf)
    if restated:
        delete_candles(inst.symbol, tf)  # each timeframe detects and repairs itself
        delete_candles(inst.symbol, "1m")  # on-demand chart cache; it refills when next viewed
    save_candles(inst.symbol, tf, clean)
    return {**report, "restated": int(restated)}


def _restated(ours: pd.DataFrame, theirs: pd.DataFrame) -> bool:
    """True when the feed now reports clearly different prices for candles we already hold."""
    both = ours.merge(theirs, on="ts", suffixes=("", "_new"))
    return len(both) > 0 and bool((both.close_new / both.close - 1).abs().median() > 0.02)


async def ingest_all(client: UpstoxClient, days: int = 200) -> dict:
    if progress["running"]:
        return progress
    progress.update(running=True, done=0, total=0, error=None)
    with session() as s:
        run = IngestRun()
        s.add(run)
        s.flush()
        run_id = run.id
    totals = {"received": 0, "duplicates": 0, "invalid": 0, "outside_session": 0, "missing": 0, "restated": 0, "failed": []}
    status = "DONE"
    try:
        async with httpx.AsyncClient() as http:
            await sync_universe(client, http)
            jobs = [(i, tf) for i in instruments() for tf in ("5m", "1d")]
            progress["total"] = len(jobs)
            gate = asyncio.Semaphore(6)

            async def one(inst, tf):
                async with gate:
                    try:
                        rep = await ingest_symbol(client, inst, tf, 900 if tf == "1d" else days)
                        for k, v in rep.items():
                            totals[k] += v
                    except Exception as e:
                        log.warning("ingest %s %s failed: %s", inst.symbol, tf, e)
                        totals["failed"].append(f"{inst.symbol} {tf}: {e}")
                    progress["done"] += 1
            await asyncio.gather(*(one(*j) for j in jobs))
            totals["delivery_days"] = await ingest_delivery(http)
        if totals["failed"]:
            status = "PARTIAL"
    except Exception as e:
        log.exception("ingest failed")
        status = "FAILED"
        progress["error"] = totals["error"] = f"{type(e).__name__}: {e}"
    with session() as s:
        run = s.get(IngestRun, run_id)
        run.finished_at, run.status, run.report = now(), status, totals
    progress["running"] = False
    return {"status": status, **totals}


async def ingest_delivery(http: httpx.AsyncClient, days: int = 25) -> int:
    symbols = {i.symbol for i in instruments(stocks_only=True)}
    with session() as s:
        have = set(s.scalars(select(DeliveryStat.day).distinct()))
    hol, saved = load_holidays(), 0
    for n in range(days):
        day = datetime.now(IST).date() - timedelta(days=n)
        if day.weekday() >= 5 or day in hol or day.isoformat() in have:
            continue
        rows = await nse.delivery(http, day)
        if not rows:
            continue
        with session() as s:
            for sym, (qty, pct) in rows.items():
                if sym in symbols:
                    s.merge(DeliveryStat(symbol=sym, day=day.isoformat(), traded_qty=qty, delivery_pct=pct))
        saved += 1
    return saved


async def _main():
    from .db import Base, engine
    from . import models  # noqa: F401
    Base.metadata.create_all(engine)
    c = UpstoxClient()
    try:
        print(await ingest_all(c))
    finally:
        await c.close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(_main())
