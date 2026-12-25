"""Persists engine activity. Each flush is one transaction, so an order never exists without its signal."""
from dataclasses import asdict

from sqlalchemy import select

from ..db import session
from ..models import Execution, Notification, Order, PortfolioSnapshot, Position, RiskEvent, Signal, Trade, TradingRun, now
from .engine import Engine
from .metrics import summarise
from .risk import Limits


class Recorder:
    def __init__(self, engine: Engine, run_id: int):
        self.engine, self.run_id = engine, run_id
        self.signal_ids: dict[int, int] = {}
        self.order_ids: dict[str, int] = {}
        self.done = {"signals": 0, "trades": 0, "events": 0}
        self.settled: set[str] = set()

    @classmethod
    def start(cls, engine: Engine, day: str) -> "Recorder":
        with session() as s:
            run = TradingRun(env=engine.env, session_day=day, capital=engine.limits.capital)
            s.add(run)
            s.flush()
            return cls(engine, run.id)

    @classmethod
    def resume(cls, env: str, day: str, limits: Limits) -> "Recorder | None":
        """Pick up today's unfinished run after a restart, with its positions and counters intact."""
        with session() as s:
            run = s.scalar(select(TradingRun).where(TradingRun.env == env, TradingRun.session_day == day,
                                                    TradingRun.status == "RUNNING").order_by(TradingRun.id.desc()))
            if not run or "state" not in run.summary:
                return None
            rec = cls(Engine.load(run.summary["state"], limits), run.id)
            rec.order_ids = dict(s.execute(select(Order.client_id, Order.id).where(Order.run_id == run.id)).all())
            rec.engine.orders = [o for o, _ in rec.engine.pending.values()]
            return rec

    def flush(self, ts: int):
        e = self.engine
        with session() as s:
            for i in range(self.done["signals"], len(e.signals)):
                row = Signal(run_id=self.run_id, **e.signals[i])
                s.add(row)
                s.flush()
                self.signal_ids[i] = row.id
            for o in e.orders:
                if o.client_id in self.settled:
                    continue
                oid = self.order_ids.get(o.client_id)
                row = s.get(Order, oid) if oid else Order(
                    run_id=self.run_id, client_id=o.client_id, signal_id=self.signal_ids.get(o.signal_no), env=e.env, symbol=o.symbol,
                    side=o.side, qty=o.qty, limit_price=o.limit_price, created_ts=o.created_ts)
                row.status, row.filled_qty, row.reason, row.updated_ts = o.status, o.filled_qty, o.reason, o.updated_ts
                s.add(row)
                s.flush()
                self.order_ids[o.client_id] = row.id
                if o.filled_qty:
                    s.add(Execution(order_id=row.id, ts=o.updated_ts, qty=o.filled_qty, price=o.fill_price))
                if o.status != "PENDING":
                    self.settled.add(o.client_id)
            for t in e.trades[self.done["trades"]:]:
                d = asdict(t)
                s.add(Trade(run_id=self.run_id, env=e.env, entry_order_id=self.order_ids.get(d.pop("order_id")), **d))
            for ev in e.events[self.done["events"]:]:
                s.add(Notification(ts=ts, env=e.env, **ev))
                if ev["kind"] == "risk":
                    s.add(RiskEvent(ts=ts, kind=ev["title"], detail=ev["body"]))
            s.query(Position).filter(Position.run_id == self.run_id).delete()
            s.add_all(Position(run_id=self.run_id, symbol=k, data=asdict(p)) for k, p in e.positions.items())
            s.add(PortfolioSnapshot(run_id=self.run_id, ts=ts, equity=round(e.equity(), 2), open_positions=len(e.positions)))
            s.get(TradingRun, self.run_id).summary = {"state": e.dump()}
        self.done = {"signals": len(e.signals), "trades": len(e.trades), "events": len(e.events)}

    def finish(self, status: str = "DONE"):
        with session() as s:
            run = s.get(TradingRun, self.run_id)
            trades = [dict(net=t.net, gross=t.gross, costs=t.costs, entry_ts=t.entry_ts, exit_ts=t.exit_ts)
                      for t in s.scalars(select(Trade).where(Trade.run_id == self.run_id))]
            run.status, run.ended_at = status, now()
            run.summary = summarise(trades, [run.capital, run.capital + sum(t["net"] for t in trades)], run.capital)
