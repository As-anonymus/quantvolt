"""Database schema. Money is INR; timestamps are UTC epoch seconds unless noted."""
import time

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def now() -> int:
    return int(time.time())


def pk():
    return mapped_column(Integer, primary_key=True, autoincrement=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = pk()
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="owner")  # owner | viewer
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[int] = mapped_column(BigInteger)


class BrokerConnection(Base):
    """A connection and its encrypted credentials. `secrets` is a Fernet token, never plaintext."""
    __tablename__ = "broker_connections"
    provider: Mapped[str] = mapped_column(String(16), primary_key=True)  # groww | upstox | ai
    secrets: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="UNVERIFIED")
    detail: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[int] = mapped_column(BigInteger, default=now, onupdate=now)


class Setting(Base):
    """User trading settings, risk limits and engine state, one JSON document per key."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=now, onupdate=now)


class Instrument(Base):
    __tablename__ = "instruments"
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    isin: Mapped[str | None] = mapped_column(String(16))
    sector: Mapped[str] = mapped_column(String(64))
    upstox_key: Mapped[str] = mapped_column(String(64))
    tick_size: Mapped[float] = mapped_column(Float, default=0.05)
    is_index: Mapped[bool] = mapped_column(Boolean, default=False)
    tradable: Mapped[bool] = mapped_column(Boolean, default=True)
    watch: Mapped[bool] = mapped_column(Boolean, default=False)


class Candle(Base):
    __tablename__ = "candles"
    __table_args__ = {"sqlite_with_rowid": False}
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    tf: Mapped[str] = mapped_column(String(4), primary_key=True)
    ts: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # bar START
    open: Mapped[float]
    high: Mapped[float]
    low: Mapped[float]
    close: Mapped[float]
    volume: Mapped[float]


class DeliveryStat(Base):
    """Delivery volume from NSE's daily report; only known after the close."""
    __tablename__ = "delivery_stats"
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    traded_qty: Mapped[float]
    delivery_pct: Mapped[float]


class IngestRun(Base):
    __tablename__ = "ingest_runs"
    id: Mapped[int] = pk()
    started_at: Mapped[int] = mapped_column(BigInteger, default=now)
    finished_at: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    report: Mapped[dict] = mapped_column(JSON, default=dict)


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"
    id: Mapped[int] = pk()
    ts: Mapped[int] = mapped_column(BigInteger, index=True)
    regime: Mapped[str] = mapped_column(String(24))
    data: Mapped[dict] = mapped_column(JSON)


class StrategyConfig(Base):
    __tablename__ = "strategy_configs"
    strategy: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    params: Mapped[dict] = mapped_column(JSON, default=dict)


class TradingRun(Base):
    """One paper, replay or live session. Every order belongs to exactly one run and environment."""
    __tablename__ = "trading_runs"
    id: Mapped[int] = pk()
    env: Mapped[str] = mapped_column(String(8))  # PAPER | REPLAY | LIVE
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    session_day: Mapped[str] = mapped_column(String(10))
    capital: Mapped[float]
    started_at: Mapped[int] = mapped_column(BigInteger, default=now)
    ended_at: Mapped[int | None] = mapped_column(BigInteger)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class Signal(Base):
    __tablename__ = "signals"
    id: Mapped[int] = pk()
    run_id: Mapped[int] = mapped_column(ForeignKey("trading_runs.id"), index=True)
    ts: Mapped[int] = mapped_column(BigInteger)
    symbol: Mapped[str] = mapped_column(String(32))
    strategy: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(4))
    score: Mapped[float]
    decision: Mapped[str] = mapped_column(String(16))  # APPROVED | REJECTED
    plan: Mapped[dict] = mapped_column(JSON)
    reasons: Mapped[list] = mapped_column(JSON)
    risk_checks: Mapped[list] = mapped_column(JSON)
    regime: Mapped[str] = mapped_column(String(24))


class Prediction(Base):
    """Reserved for Phase 4; no model writes here yet."""
    __tablename__ = "predictions"
    id: Mapped[int] = pk()
    ts: Mapped[int] = mapped_column(BigInteger)
    symbol: Mapped[str] = mapped_column(String(32))
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"))
    horizon_min: Mapped[int]
    output: Mapped[dict] = mapped_column(JSON)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(64))
    trained_through: Mapped[int] = mapped_column(BigInteger)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("run_id", "client_id"),)
    id: Mapped[int] = pk()
    run_id: Mapped[int] = mapped_column(ForeignKey("trading_runs.id"), index=True)
    client_id: Mapped[str] = mapped_column(String(48))  # idempotency key
    signal_id: Mapped[int | None] = mapped_column(ForeignKey("signals.id"))
    env: Mapped[str] = mapped_column(String(8))
    broker_order_id: Mapped[str | None] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int]
    filled_qty: Mapped[int] = mapped_column(Integer, default=0)
    limit_price: Mapped[float]
    status: Mapped[str] = mapped_column(String(16))  # PENDING | FILLED | PARTIAL | EXPIRED | CANCELLED
    reason: Mapped[str] = mapped_column(Text, default="")
    created_ts: Mapped[int] = mapped_column(BigInteger)
    updated_ts: Mapped[int] = mapped_column(BigInteger)


class Execution(Base):
    __tablename__ = "executions"
    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    ts: Mapped[int] = mapped_column(BigInteger)
    qty: Mapped[int]
    price: Mapped[float]


class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (UniqueConstraint("run_id", "symbol"),)
    id: Mapped[int] = pk()
    run_id: Mapped[int] = mapped_column(ForeignKey("trading_runs.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(JSON)


class Trade(Base):
    __tablename__ = "trades"
    id: Mapped[int] = pk()
    run_id: Mapped[int] = mapped_column(ForeignKey("trading_runs.id"), index=True)
    entry_order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    env: Mapped[str] = mapped_column(String(8))
    symbol: Mapped[str] = mapped_column(String(32))
    strategy: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int]
    entry_ts: Mapped[int] = mapped_column(BigInteger)
    entry_price: Mapped[float]
    exit_ts: Mapped[int] = mapped_column(BigInteger)
    exit_price: Mapped[float]
    exit_reason: Mapped[str] = mapped_column(String(24))
    gross: Mapped[float]
    costs: Mapped[float]
    net: Mapped[float]


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"
    id: Mapped[int] = pk()
    run_id: Mapped[int] = mapped_column(ForeignKey("trading_runs.id"), index=True)
    ts: Mapped[int] = mapped_column(BigInteger)
    equity: Mapped[float]
    open_positions: Mapped[int]


class RiskEvent(Base):
    __tablename__ = "risk_events"
    id: Mapped[int] = pk()
    ts: Mapped[int] = mapped_column(BigInteger, default=now)
    kind: Mapped[str] = mapped_column(String(32))
    detail: Mapped[str] = mapped_column(Text)


class BacktestResult(Base):
    __tablename__ = "backtest_results"
    id: Mapped[int] = pk()
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    request: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON, default=dict)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = pk()
    ts: Mapped[int] = mapped_column(BigInteger, default=now)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = pk()
    ts: Mapped[int] = mapped_column(BigInteger, default=now)
    kind: Mapped[str] = mapped_column(String(32))
    level: Mapped[str] = mapped_column(String(8), default="info")  # info | good | warn | bad
    env: Mapped[str] = mapped_column(String(8), default="SYSTEM")
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)


Index("ix_trades_env", Trade.env, Trade.exit_ts)
