"""The trading engine shared by backtest, replay and paper trading.

It only simulates fills; it has no path to a real broker. Callers feed prices in time order:
`on_price` first settles orders and exits, then `on_close` proposes new trades from the bar that just closed.
A signal can therefore never fill on the bar that produced it.
"""
from dataclasses import asdict, dataclass, field

from ..market import minute_of_day
from .costs import order_costs, round_trip
from .risk import Limits, Plan, RiskState, assess, breach, hhmm

SIDE = {1: "BUY", -1: "SELL"}
SIGNAL_LIFE = 600  # seconds an unfilled entry order stays valid


@dataclass
class Candidate:
    symbol: str
    sector: str
    strategy: str
    side: int
    score: float
    regime: str
    close: float
    atr: float
    turnover: float
    volume: float
    reasons: list
    params: dict


@dataclass
class SimOrder:
    client_id: str
    signal_no: int
    symbol: str
    side: str
    qty: int
    limit_price: float
    created_ts: int
    expires_ts: int
    status: str = "PENDING"
    filled_qty: int = 0
    fill_price: float | None = None
    updated_ts: int = 0
    reason: str = ""


@dataclass
class Pos:
    symbol: str
    sector: str
    strategy: str
    side: int
    qty: int
    entry: float
    entry_ts: int
    stop: float
    target: float
    initial_stop: float
    atr: float
    trail_atr: float
    exit_by: int
    last: float
    order_id: str
    exit_request: str = ""

    def pnl(self, px: float | None = None) -> float:
        return ((self.last if px is None else px) - self.entry) * self.side * self.qty


@dataclass
class ClosedTrade:
    symbol: str
    strategy: str
    side: str
    qty: int
    entry_ts: int
    entry_price: float
    exit_ts: int
    exit_price: float
    exit_reason: str
    gross: float
    costs: float
    net: float
    order_id: str


def levels(close: float, atr: float, side: int, k: dict) -> dict:
    """Entry band, stop and target for a signal. The scanner and the engine share this."""
    dist, band = max(k["stop_atr"] * atr, close * 0.003), 0.2 * atr
    return {"entry_lo": round(close - band, 2), "entry_hi": round(close + band, 2), "stop": round(close - side * dist, 2),
            "target": round(close + side * dist * k["reward_risk"], 2)}


@dataclass
class Engine:
    limits: Limits
    env: str = "PAPER"
    slippage_bps: float = 3.0
    realised: float = 0.0
    day: str = ""
    start_equity: float = 0.0
    peak_equity: float = 0.0
    trades_today: int = 0
    consecutive_losses: int = 0
    deployed_today: float = 0.0
    halted: str | None = None
    killed: bool = False
    positions: dict[str, Pos] = field(default_factory=dict)
    pending: dict[str, tuple[SimOrder, Pos]] = field(default_factory=dict)
    cooldown: dict[str, int] = field(default_factory=dict)
    signals: list = field(default_factory=list)
    orders: list = field(default_factory=list)
    trades: list = field(default_factory=list)
    events: list = field(default_factory=list)
    seq: int = 0
    seen: dict[str, int] = field(default_factory=dict)  # last minute candle processed per stock (delayed mode)

    def __post_init__(self):
        self.slip = self.slippage_bps / 10_000

    # ---- account ----
    def equity(self) -> float:
        open_pnl = sum(p.pnl() - order_costs(SIDE[p.side], p.entry * p.qty)["total"] for p in self.positions.values())
        return self.limits.capital + self.realised + open_pnl

    def available(self) -> float:
        used = sum(p.entry * p.qty for p in self.positions.values()) + sum(o.limit_price * o.qty for o, _ in self.pending.values())
        return max(0.0, min(self.limits.capital, self.limits.capital + self.realised) - used)

    def risk_state(self) -> RiskState:
        def item(p: Pos, qty, px):
            return {"value": px * qty, "sector": p.sector, "risk": (px - p.stop) * p.side * qty}
        return RiskState(
            start_equity=self.start_equity, equity=self.equity(), peak_equity=self.peak_equity, available=self.available(),
            trades_today=self.trades_today, consecutive_losses=self.consecutive_losses, deployed_today=self.deployed_today,
            positions={k: item(p, p.qty, p.last) for k, p in self.positions.items()},
            pending={k: item(p, o.qty, o.limit_price) for k, (o, p) in self.pending.items()},
            cooldown=self.cooldown, kill_switch=self.killed, halted=self.halted, accept_delayed=self.env == "DELAYED")

    def start_day(self, day: str):
        """Reset daily counters. The kill switch deliberately stays on until the user resumes."""
        self.day, self.halted = day, None
        self.start_equity = self.peak_equity = self.equity()
        self.trades_today = self.consecutive_losses = 0
        self.deployed_today = 0.0
        self.cooldown = {}

    def kill(self, reason: str, ts: int = 0):
        self.killed = True
        self._cancel_pending(f"Kill switch: {reason}", ts)
        self._event("risk", "bad", "Kill switch on", reason)

    def request_exit(self, symbol: str, reason: str = "MANUAL"):
        self.positions[symbol].exit_request = reason

    # ---- market input ----
    def on_price(self, ts: int, symbol: str, o: float, h: float, l: float, c: float, volume: float | None = None,
                 bid: float | None = None, ask: float | None = None):
        if symbol in self.pending:
            self._try_fill(ts, symbol, o, h, l, volume, bid, ask)
        p = self.positions.get(symbol)
        if p:
            p.last = c
            self._try_exit(ts, p, o, h, l, bid, ask)
        self._check_account(ts)

    def on_close(self, ts: int, candidates: list[Candidate], closes: dict[str, float], quality: str = "LIVE"):
        for sym, px in closes.items():
            p = self.positions.get(sym)
            if p and p.trail_atr > 0:
                new = px - p.side * p.trail_atr * p.atr
                p.stop = max(p.stop, new) if p.side > 0 else min(p.stop, new)
        for sym in [s for s, (o, _) in self.pending.items() if ts >= o.expires_ts]:
            self._close_order(sym, "EXPIRED", "Price did not return to the entry range", ts)
        for cand in sorted(candidates, key=lambda x: -abs(x.score)):
            self._propose(ts, cand, quality)

    # ---- internals ----
    def _event(self, kind, level, title, body=""):
        self.events.append({"kind": kind, "level": level, "title": title, "body": body})

    def _propose(self, ts: int, c: Candidate, quality: str):
        k = c.params
        plan = Plan(symbol=c.symbol, sector=c.sector, side=c.side, price=c.close, **levels(c.close, c.atr, c.side, k),
                    turnover_5m=c.turnover, bar_volume=c.volume, data_quality=quality, ts=ts)
        d = assess(plan, self.risk_state(), self.limits)
        self.signals.append({
            "ts": ts, "symbol": c.symbol, "strategy": c.strategy, "side": SIDE[c.side], "score": round(abs(c.score), 3),
            "decision": "APPROVED" if d.approved else "REJECTED", "regime": c.regime, "reasons": c.reasons, "risk_checks": d.checks,
            "plan": {"price": c.close, "entry_lo": plan.entry_lo, "entry_hi": plan.entry_hi, "stop": plan.stop, "target": plan.target,
                     "reward_risk": k["reward_risk"], "qty": d.qty, "max_risk": round(d.risk, 2),
                     "hold_min": int(k["max_hold_min"]), "expires_ts": ts + SIGNAL_LIFE}})
        if not d.approved:
            return
        self.seq += 1
        limit = plan.entry_hi if c.side > 0 else plan.entry_lo
        order = SimOrder(f"{self.env}-{self.day.replace('-', '')}-{self.seq:04d}", len(self.signals) - 1, c.symbol, SIDE[c.side], d.qty,
                         limit, ts, ts + SIGNAL_LIFE, updated_ts=ts)
        self.orders.append(order)
        self.deployed_today += limit * d.qty
        self.trades_today += 1
        self.pending[c.symbol] = (order, Pos(c.symbol, c.sector, c.strategy, c.side, d.qty, limit, 0, plan.stop, plan.target, plan.stop,
                                             c.atr, k["trail_atr"], int(k["max_hold_min"]) * 60, c.close, order.client_id))
        self._event("signal", "info", f"{SIDE[c.side]} {c.symbol} at {limit:,.2f}", f"{c.strategy}: stop {plan.stop:,.2f}, target {plan.target:,.2f}")

    def _close_order(self, sym, status, reason, ts):
        o, _ = self.pending.pop(sym)
        o.status, o.reason, o.updated_ts = status, reason, ts
        self.deployed_today -= o.limit_price * o.qty
        self.trades_today -= 1

    def _cancel_pending(self, reason, ts):
        for sym in list(self.pending):
            self._close_order(sym, "CANCELLED", reason, ts)

    def _try_fill(self, ts, sym, o, h, l, volume, bid, ask):
        order, p = self.pending[sym]
        if ts >= order.expires_ts:
            return self._close_order(sym, "EXPIRED", "Price did not return to the entry range", ts)
        market = (ask if p.side > 0 else bid) or o
        price = market * (1 + p.side * self.slip)
        if (price - order.limit_price) * p.side > 0:
            touched = l < order.limit_price if p.side > 0 else h > order.limit_price
            if not touched:
                return
            price = order.limit_price
        qty = order.qty
        if volume is not None:
            qty = min(qty, int(volume * self.limits.max_participation_pct / 100))
        if qty <= 0:
            return
        self.pending.pop(sym)
        order.filled_qty, order.fill_price, order.updated_ts = qty, price, ts
        order.status = "FILLED" if qty == order.qty else "PARTIAL"
        order.reason = "" if qty == order.qty else "Unfilled quantity cancelled: thin volume"
        p.qty, p.entry, p.entry_ts, p.last, p.exit_by = qty, price, ts, price, ts + p.exit_by
        self.positions[sym] = p
        self._event("fill", "info", f"{SIDE[p.side]} {qty} {sym} at {price:,.2f}", f"Simulated fill, {p.strategy}")

    def _try_exit(self, ts, p: Pos, o, h, l, bid, ask):
        s = p.side
        market = (bid if s > 0 else ask) or o
        worse = lambda px: px * (1 - s * self.slip)
        entry_bar = ts == p.entry_ts
        if not entry_bar:
            if p.exit_request:
                return self._exit(ts, p, worse(market), p.exit_request)
            if int(minute_of_day(ts)) >= hhmm(self.limits.square_off):
                return self._exit(ts, p, worse(market), "SQUARE_OFF")
            if (market - p.stop) * s <= 0:
                return self._exit(ts, p, worse(market), "STOP")
            if ts >= p.exit_by:
                return self._exit(ts, p, worse(market), "TIME")
        low_side, high_side = (l, h) if s > 0 else (h, l)
        if (low_side - p.stop) * s <= 0:
            return self._exit(ts, p, worse(p.stop), "STOP")
        if not entry_bar and (high_side - p.target) * s > 0:
            return self._exit(ts, p, p.target, "TARGET")

    def _exit(self, ts, p: Pos, price, reason):
        del self.positions[p.symbol]
        gross, cost = p.pnl(price), round_trip(p.entry, price, p.qty, p.side)
        net = gross - cost
        self.realised += net
        self.consecutive_losses = self.consecutive_losses + 1 if net < 0 else 0
        self.cooldown[p.symbol] = ts + self.limits.cooldown_min * 60
        self.trades.append(ClosedTrade(p.symbol, p.strategy, SIDE[p.side], p.qty, p.entry_ts, p.entry, ts, price, reason, gross, cost, net, p.order_id))
        self._event("exit", "good" if net >= 0 else "warn", f"Closed {p.symbol}: {'+' if net >= 0 else '-'}₹{abs(net):,.0f} net",
                    f"{reason.replace('_', ' ').lower()} at {price:,.2f}")

    def _check_account(self, ts):
        eq = self.equity()
        self.peak_equity = max(self.peak_equity, eq)
        why = None if self.halted else breach(self.start_equity, eq, self.peak_equity, self.limits)
        if why:
            self.halted = why
            self._cancel_pending(why, ts)
            if self.limits.flatten_on_halt:
                for p in self.positions.values():
                    p.exit_request = "RISK_HALT"
            self._event("risk", "bad", "Trading halted for the day", why)

    # ---- persistence ----
    _STATE = ("env", "slippage_bps", "realised", "day", "start_equity", "peak_equity", "trades_today", "consecutive_losses",
              "deployed_today", "halted", "killed", "cooldown", "seq", "seen")

    def dump(self) -> dict:
        return {**{k: getattr(self, k) for k in self._STATE},
                "positions": {k: asdict(p) for k, p in self.positions.items()},
                "pending": {k: [asdict(o), asdict(p)] for k, (o, p) in self.pending.items()}}

    @classmethod
    def load(cls, d: dict, limits: Limits) -> "Engine":
        e = cls(limits, **{k: d[k] for k in cls._STATE if k in d})
        e.positions = {k: Pos(**p) for k, p in d["positions"].items()}
        e.pending = {k: (SimOrder(**o), Pos(**p)) for k, (o, p) in d["pending"].items()}
        return e
