"""Independent risk engine. It has the final say: strategies propose, this module disposes.

Pure functions with no knowledge of strategies, brokers or the database, so every rule can be tested alone.
"""
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, model_validator

from ..market import minute_of_day
from .costs import round_trip


def hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


class Limits(BaseModel):
    """User-configurable limits. The bounds are hard ceilings the user cannot exceed by accident."""
    capital: float = Field(100_000, ge=1_000, le=100_000_000)
    max_alloc_per_trade_pct: float = Field(20, gt=0, le=100)
    max_stock_exposure_pct: float = Field(20, gt=0, le=100)
    max_sector_exposure_pct: float = Field(40, gt=0, le=100)
    max_daily_deploy_pct: float = Field(200, gt=0, le=1000)
    max_risk_per_trade_pct: float = Field(0.5, gt=0, le=3)
    max_daily_loss_pct: float = Field(2, gt=0, le=10)
    max_daily_drawdown_pct: float = Field(3, gt=0, le=15)
    max_open_positions: int = Field(5, ge=1, le=25)
    max_trades_per_day: int = Field(10, ge=1, le=100)
    max_consecutive_losses: int = Field(4, ge=1, le=20)
    max_participation_pct: float = Field(5, gt=0, le=20)
    min_turnover_5m: float = Field(2_500_000, ge=0)
    min_net_rr: float = Field(1.0, ge=0, le=10)
    cooldown_min: int = Field(30, ge=0, le=375)
    entry_start: str = Field("09:30", pattern=r"^\d\d:\d\d$")
    entry_end: str = Field("14:30", pattern=r"^\d\d:\d\d$")
    square_off: str = Field("15:00", pattern=r"^\d\d:\d\d$")
    allow_short: bool = True
    flatten_on_halt: bool = True

    @model_validator(mode="after")
    def _times(self):
        if not hhmm("09:15") <= hhmm(self.entry_start) < hhmm(self.entry_end) < hhmm(self.square_off) <= hhmm("15:10"):
            raise ValueError("Times must run entry start < entry end < square-off, with square-off no later than 15:10")
        return self


@dataclass
class Plan:
    symbol: str
    sector: str
    side: int
    price: float
    entry_lo: float
    entry_hi: float
    stop: float
    target: float
    turnover_5m: float
    bar_volume: float
    data_quality: str
    ts: int


@dataclass
class RiskState:
    start_equity: float
    equity: float
    peak_equity: float
    available: float
    trades_today: int = 0
    consecutive_losses: int = 0
    deployed_today: float = 0.0
    positions: dict = field(default_factory=dict)  # symbol -> {value, sector, risk}
    pending: dict = field(default_factory=dict)
    cooldown: dict = field(default_factory=dict)   # symbol -> earliest re-entry time
    kill_switch: bool = False
    halted: str | None = None
    accept_delayed: bool = False  # true only for the delayed paper environment


@dataclass
class Decision:
    approved: bool
    qty: int
    risk: float
    checks: list


def breach(start: float, equity: float, peak: float, lim: Limits) -> str | None:
    """Account-level limits that stop trading for the day."""
    if start - equity >= lim.capital * lim.max_daily_loss_pct / 100:
        return "Daily loss limit reached"
    if peak - equity >= lim.capital * lim.max_daily_drawdown_pct / 100:
        return "Daily drawdown limit reached"
    return None


def assess(p: Plan, s: RiskState, lim: Limits) -> Decision:
    checks: list[dict] = []

    def check(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    cap = lim.capital
    worst = p.entry_hi if p.side > 0 else p.price  # price used for sizing
    held = {**s.positions, **s.pending}
    sector_used = sum(x["value"] for x in held.values() if x["sector"] == p.sector)
    open_risk = sum(max(0.0, x["risk"]) for x in held.values())
    loss, dd = s.start_equity - s.equity, s.peak_equity - s.equity
    minute = int(minute_of_day(p.ts))
    loss_room = cap * lim.max_daily_loss_pct / 100 - max(0.0, loss) - open_risk

    check("Kill switch", not s.kill_switch, "On" if s.kill_switch else "Off")
    check("Trading halt", not s.halted, s.halted or "None")
    check("Live data", p.data_quality == "LIVE" or (s.accept_delayed and p.data_quality == "DELAYED"), f"Price data is {p.data_quality.lower()}")
    check("Entry window", hhmm(lim.entry_start) <= minute <= hhmm(lim.entry_end), f"{lim.entry_start} to {lim.entry_end}")
    check("Daily loss", loss < cap * lim.max_daily_loss_pct / 100, f"₹{max(0, loss):,.0f} of ₹{cap * lim.max_daily_loss_pct / 100:,.0f} used")
    check("Daily drawdown", dd < cap * lim.max_daily_drawdown_pct / 100, f"₹{max(0, dd):,.0f} of ₹{cap * lim.max_daily_drawdown_pct / 100:,.0f} used")
    check("Trades today", s.trades_today < lim.max_trades_per_day, f"{s.trades_today} of {lim.max_trades_per_day}")
    check("Losing streak", s.consecutive_losses < lim.max_consecutive_losses, f"{s.consecutive_losses} of {lim.max_consecutive_losses}")
    check("Duplicate", p.symbol not in held, "Already holding or ordering this stock" if p.symbol in held else "No open order or position")
    check("Cooldown", s.cooldown.get(p.symbol, 0) <= p.ts, f"{lim.cooldown_min} min after an exit")
    check("Open positions", len(held) < lim.max_open_positions, f"{len(held)} of {lim.max_open_positions}")
    check("Short selling", p.side > 0 or lim.allow_short, "Allowed" if lim.allow_short else "Disabled")
    check("Liquidity", p.turnover_5m >= lim.min_turnover_5m, f"₹{p.turnover_5m:,.0f} average per 5 min; needs ₹{lim.min_turnover_5m:,.0f}")
    valid_stop = (p.entry_lo - p.stop) * p.side > 0 if p.side > 0 else p.stop > p.entry_hi
    check("Stop-loss", valid_stop and (p.target - p.price) * p.side > 0, f"Stop {p.stop:,.2f}, target {p.target:,.2f}")

    per_share = abs(worst - p.stop)
    sector_room = cap * lim.max_sector_exposure_pct / 100 - sector_used
    deploy_room = cap * lim.max_daily_deploy_pct / 100 - s.deployed_today
    check("Sector exposure", sector_room >= worst, f"₹{sector_used:,.0f} of ₹{cap * lim.max_sector_exposure_pct / 100:,.0f} in {p.sector}")
    check("Daily deployment", deploy_room >= worst, f"₹{s.deployed_today:,.0f} of ₹{cap * lim.max_daily_deploy_pct / 100:,.0f} used")

    budget = min(cap * lim.max_risk_per_trade_pct / 100, max(0.0, loss_room))
    value_cap = min(cap * lim.max_alloc_per_trade_pct / 100, cap * lim.max_stock_exposure_pct / 100, s.available, sector_room, deploy_room)
    qty = 0
    if valid_stop and per_share > 0:
        qty = max(0, int(min(budget / per_share, value_cap / worst, p.bar_volume * lim.max_participation_pct / 100)))
        while qty and qty * per_share + round_trip(worst, p.stop, qty, p.side) > budget:
            over = qty * per_share + round_trip(worst, p.stop, qty, p.side) - budget
            qty -= max(1, int(over / (per_share * 2)))
        qty = max(0, qty)
    risk = qty * per_share + round_trip(worst, p.stop, qty, p.side) if qty else 0.0
    check("Position size", qty > 0, f"{qty} shares, ₹{qty * worst:,.0f}" if qty else "No whole share fits the limits")
    check("Risk per trade", qty > 0 and risk <= budget + 1e-6, f"₹{risk:,.0f} at stop including charges; limit ₹{budget:,.0f}")

    size = qty or max(1, int(value_cap / worst)) if value_cap > 0 else 1
    cost = round_trip(p.price, p.target, size, p.side)
    rr = (abs(p.target - p.price) * size - cost) / (abs(p.price - p.stop) * size + cost)
    check("Reward after costs", rr >= lim.min_net_rr, f"{rr:.2f} net reward per ₹1 risked; needs {lim.min_net_rr:.2f}")

    ok = all(c["ok"] for c in checks)
    return Decision(ok, qty if ok else 0, risk if ok else 0.0, checks)
