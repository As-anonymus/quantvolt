import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .db import engine
from .market import COLS
from .models import Candle

_insert = sqlite_insert if engine.dialect.name == "sqlite" else pg_insert


def save_candles(symbol: str, tf: str, df: pd.DataFrame) -> int:
    """Upsert, so re-ingesting a range corrects it instead of duplicating it."""
    if df.empty:
        return 0
    vals = df[COLS].astype(float)
    rows = [dict(zip(("symbol", "tf", *COLS), (symbol, tf, int(r[0]), *r[1:]))) for r in vals.itertuples(index=False, name=None)]
    stmt = _insert(Candle)
    stmt = stmt.on_conflict_do_update(index_elements=["symbol", "tf", "ts"], set_={c: stmt.excluded[c] for c in COLS[1:]})
    with engine.begin() as conn:
        conn.execute(stmt, rows)  # executemany: compiled once
    return len(rows)


def load_candles(symbol: str, tf: str, start: int = 0, end: int | None = None) -> pd.DataFrame:
    q = select(*[getattr(Candle, c) for c in COLS]).where(Candle.symbol == symbol, Candle.tf == tf, Candle.ts >= start)
    if end is not None:
        q = q.where(Candle.ts < end)
    with engine.connect() as c:
        return pd.DataFrame(c.execute(q.order_by(Candle.ts)).all(), columns=COLS)


def last_ts(symbol: str, tf: str) -> int | None:
    with engine.connect() as c:
        return c.execute(select(func.max(Candle.ts)).where(Candle.symbol == symbol, Candle.tf == tf)).scalar()


def coverage() -> dict:
    with engine.connect() as c:
        rows = c.execute(select(Candle.tf, func.count(), func.min(Candle.ts), func.max(Candle.ts),
                                func.count(func.distinct(Candle.symbol))).group_by(Candle.tf)).all()
    return {tf: {"candles": n, "from": a, "to": b, "symbols": s} for tf, n, a, b, s in rows}


def delete_candles(symbol: str, tf: str | None = None):
    with engine.begin() as c:
        c.execute(delete(Candle).where(Candle.symbol == symbol, *([Candle.tf == tf] if tf else [])))
