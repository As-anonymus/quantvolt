"""Strategies people build themselves by picking conditions, with no code.

A strategy is plain data: a list of condition ids and numbers. Nothing a user types is ever executed.
Each condition has a buying form and its mirror image for selling. Numbers are stored in their buying form.
"""
import re
from dataclasses import dataclass
from typing import Callable, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, field_validator, model_validator

from .strategies import BEAR, BULL, EXITS, RANGE, STRATEGIES, Strategy, _cross, evaluate, regime_allows

FULL_STRENGTH = 0.7  # every condition met. Built-in strategies fire at about 0.55 to 0.75, so none crowds the others out
MAX_STRATEGIES = 30
EXIT_RANGE = {"stop_atr": (0.5, 20), "reward_risk": (0.5, 10), "trail_atr": (0, 20), "max_hold_min": (5, 375)}


@dataclass(frozen=True)
class Condition:
    id: str
    group: str
    buy: str           # {v} marks where the number goes
    sell: str
    fn: Callable       # (features, side, value) -> boolean per bar, where side is 1 to buy and -1 to sell
    value: float | None = None
    lo: float = 0
    hi: float = 0
    step: float = 0.1
    neutral: bool = False  # says nothing about direction, such as high volume
    flip: bool = False     # selling uses 100 minus the number, as RSI does

    def text(self, side: int, v: float | None) -> str:
        shown = 100 - v if self.flip and side < 0 and v is not None else v
        return (self.buy if side > 0 else self.sell).replace("{v}", f"{shown:g}" if shown is not None else "")


def _cross_line(f, line, side):
    """Crossing a line that restarts each morning only counts within the same day."""
    same_day = (f.day == f.day.shift()).to_numpy()
    return ((f.close - line) * side > 0) & ((f.close.shift() - line.shift()) * side <= 0) & same_day


C = Condition
CONDITIONS: dict[str, Condition] = {c.id: c for c in [
    C("above_vwap", "Price", "Price is above VWAP", "Price is below VWAP", lambda f, s, v: (f.close - f.vwap) * s > 0),
    C("cross_vwap", "Price", "Price crosses above VWAP", "Price crosses below VWAP", lambda f, s, v: _cross_line(f, f.vwap, s)),
    C("above_ema20", "Price", "Price is above its 20-bar average", "Price is below its 20-bar average", lambda f, s, v: (f.close - f.ema20) * s > 0),
    C("day_with", "Price", "Up at least {v}% today", "Down at least {v}% today", lambda f, s, v: f.chg * s >= v / 100, 1, 0.1, 20),
    C("day_against", "Price", "Down at least {v}% today", "Up at least {v}% today", lambda f, s, v: f.chg * s <= -v / 100, 1, 0.1, 20),
    C("gap_with", "Price", "Opened at least {v}% above yesterday's close", "Opened at least {v}% below yesterday's close",
      lambda f, s, v: f.gap * s >= v / 100, 0.8, 0.1, 12),
    C("gap_against", "Price", "Opened at least {v}% below yesterday's close", "Opened at least {v}% above yesterday's close",
      lambda f, s, v: f.gap * s <= -v / 100, 0.8, 0.1, 12),
    C("candle", "Price", "The candle closes higher than it opened", "The candle closes lower than it opened", lambda f, s, v: (f.close - f.open) * s > 0),
    C("break_open", "Breakouts", "Price breaks above the first 15 minutes' high", "Price breaks below the first 15 minutes' low",
      lambda f, s, v: _cross(f, f.orh if s > 0 else f.orl, s)),
    C("break_day", "Breakouts", "Price breaks above yesterday's high", "Price breaks below yesterday's low",
      lambda f, s, v: _cross(f, f.pdh if s > 0 else f.pdl, s)),
    C("break_hour", "Breakouts", "Price makes a new one-hour high", "Price makes a new one-hour low",
      lambda f, s, v: _cross(f, f.range_hi if s > 0 else f.range_lo, s)),
    C("averages", "Trend", "Averages line up upwards (9 above 20 above 50)", "Averages line up downwards (9 below 20 below 50)",
      lambda f, s, v: ((f.ema9 - f.ema20) * s > 0) & ((f.ema20 - f.ema50) * s > 0)),
    C("supertrend", "Trend", "Supertrend points up", "Supertrend points down", lambda f, s, v: f.st_dir == s),
    C("structure", "Trend", "Making higher highs and higher lows", "Making lower highs and lower lows", lambda f, s, v: f.structure * s >= 1),
    C("trend_strong", "Trend", "The trend is strong (ADX at least {v})", "The trend is strong (ADX at least {v})",
      lambda f, s, v: f.adx >= v, 25, 5, 60, 1, neutral=True),
    C("trend_weak", "Trend", "There is no strong trend (ADX at most {v})", "There is no strong trend (ADX at most {v})",
      lambda f, s, v: f.adx <= v, 20, 5, 60, 1, neutral=True),
    C("rsi_low", "Momentum", "RSI is below {v}", "RSI is above {v}", lambda f, s, v: f.rsi < v if s > 0 else f.rsi > 100 - v, 30, 5, 95, 1, flip=True),
    C("rsi_high", "Momentum", "RSI is above {v}", "RSI is below {v}", lambda f, s, v: f.rsi > v if s > 0 else f.rsi < 100 - v, 55, 5, 95, 1, flip=True),
    C("macd", "Momentum", "MACD is above its signal line", "MACD is below its signal line", lambda f, s, v: f.macd_hist * s > 0),
    C("macd_cross", "Momentum", "MACD crosses above its signal line", "MACD crosses below its signal line",
      lambda f, s, v: (f.macd_hist * s > 0) & (f.macd_hist.shift() * s <= 0)),
    C("fast_move", "Momentum", "Rose fast: at least {v} ATR in 30 minutes", "Fell fast: at least {v} ATR in 30 minutes",
      lambda f, s, v: f.move6 * s >= v, 2, 0.5, 10, 0.5),
    C("stretched", "Momentum", "Unusually low: {v} standard deviations below average", "Unusually high: {v} standard deviations above average",
      lambda f, s, v: f.z20 * s <= -v, 2, 0.5, 4),
    C("beats_nifty", "Momentum", "Ahead of NIFTY by at least {v}% today", "Behind NIFTY by at least {v}% today", lambda f, s, v: f.rs * s >= v / 100, 1, 0.1, 20),
    C("volume", "Volume", "Volume is at least {v}x normal", "Volume is at least {v}x normal", lambda f, s, v: f.vol_ratio >= v, 1.5, 0.5, 20, neutral=True),
    C("day_volume", "Volume", "The day's volume is at least {v}x normal", "The day's volume is at least {v}x normal",
      lambda f, s, v: f.rvol >= v, 1.3, 0.5, 20, neutral=True),
    C("money_flow", "Volume", "Buyers are in control (money flow at least {v})", "Sellers are in control (money flow at least {v})",
      lambda f, s, v: f.money_flow * s >= v, 0.2, 0.05, 0.9, 0.05),
    C("quiet", "Volume", "Prices were unusually quiet (band at most {v}x its usual width)", "Prices were unusually quiet (band at most {v}x its usual width)",
      lambda f, s, v: f.bb_squeeze.shift() <= v, 0.7, 0.2, 1, 0.05, neutral=True),
]}


class Rule(BaseModel):
    id: str
    value: float | None = None

    @model_validator(mode="after")
    def check(self):
        c = CONDITIONS.get(self.id)
        if not c:
            raise ValueError("That condition does not exist")
        if c.value is None:
            self.value = None
        else:
            self.value = c.value if self.value is None else self.value
            if not c.lo <= self.value <= c.hi:
                raise ValueError(f"\"{c.buy.replace('{v}', '…')}\" needs a number from {c.lo:g} to {c.hi:g}")
        return self


class Spec(BaseModel):
    title: str = Field(max_length=40)
    direction: Literal["both", "buy", "sell"] = "both"
    rules: list[Rule] = Field(min_length=1, max_length=12)
    need: int = Field(0, ge=0, le=12)  # 0 means every condition
    market: Literal["any", "trend", "range"] = "any"
    after: int = Field(555, ge=555, le=925)   # minutes after midnight, compared with the moment the candle closes
    before: int = Field(930, ge=560, le=930)
    exits: dict[str, float] = {}

    @field_validator("title")
    @classmethod
    def named(cls, v):
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("Give the strategy a name of at least 3 letters")
        return v

    @model_validator(mode="after")
    def check(self):
        ids = [r.id for r in self.rules]
        if len(set(ids)) < len(ids):
            raise ValueError("The same condition is listed twice")
        if self.need > len(ids):
            raise ValueError("More conditions are required than you have added")
        if self.direction == "both" and all(CONDITIONS[i].neutral for i in ids):
            raise ValueError("These conditions do not say which way to trade. Add one about price or trend, or choose only buying or only selling")
        if self.before <= self.after:
            raise ValueError("The latest entry must be after the earliest entry")
        if set(self.exits) - set(EXITS):
            raise ValueError("Unknown exit setting")
        self.exits = {**EXITS, **self.exits}
        if not exits_ok(self.exits):
            raise ValueError("The stop, target or holding time is outside the allowed range")
        return self

    def required(self) -> int:
        return self.need or len(self.rules)

    def summary(self) -> str:
        side = -1 if self.direction == "sell" else 1
        texts = [CONDITIONS[r.id].text(side, r.value) for r in self.rules]
        head = {"both": "Buys, or sells on the reverse, when", "buy": "Buys when", "sell": "Sells when"}[self.direction]
        how = "all of these are true" if self.required() == len(texts) else f"at least {self.required()} of these are true"
        return f"{head} {how}: {'; '.join(texts)}."


def exits_ok(p: dict) -> bool:
    return all(lo <= p[k] <= hi for k, (lo, hi) in EXIT_RANGE.items())


def met(spec: Spec, f: pd.DataFrame, side: int) -> list[np.ndarray]:
    """For each condition, whether it holds on each bar. A missing value never counts as true."""
    return [np.asarray(CONDITIONS[r.id].fn(f, side, r.value), bool) for r in spec.rules]


def _rule(spec: Spec) -> Callable:
    def fn(f, regime, p):
        n, need = len(spec.rules), spec.required()
        count = {s: sum(x.astype(int) for x in met(spec, f, s)) if spec.direction in ("both", d) else np.zeros(len(f), int)
                 for s, d in ((1, "buy"), (-1, "sell"))}
        side = np.sign(count[1] - count[-1])  # when both sides match equally there is no direction, so no trade
        most = np.maximum(count[1], count[-1])
        known = np.asarray(f.minute) + 5
        return side * most / n * FULL_STRENGTH, (most >= need) & (known >= spec.after) & (known <= spec.before)
    return fn


def build(name: str, spec: Spec) -> Strategy:
    everywhere = BULL | BEAR | RANGE | {"HIGH_VOLATILITY"}
    longs, shorts = {"any": (everywhere, everywhere), "trend": (BULL, BEAR), "range": (RANGE, RANGE)}[spec.market]

    def reasons(score: float, side: int) -> list[str]:
        n = len(spec.rules)
        return [f"{round(abs(score) / FULL_STRENGTH * n)} of your {n} conditions met", *(CONDITIONS[r.id].text(side, r.value) for r in spec.rules)]
    return Strategy(name, spec.title, spec.summary(), _rule(spec), dict(spec.exits), longs, shorts, reasons)


def new_id(title: str, taken) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:26].strip("_") or "custom"
    name, i = base, 2
    while name in taken or name in STRATEGIES:
        name, i = f"{base}_{i}", i + 1
    return name


def load(saved: dict[str, dict]):
    """Make the registry match what is saved. Deleted strategies stay in storage so their names are never reused."""
    for n in [n for n, s in STRATEGIES.items() if s.reasons]:
        del STRATEGIES[n]
    for n, row in saved.items():
        if not row.get("deleted"):
            STRATEGIES[n] = build(n, Spec(**row["spec"]))


def preview(spec: Spec, panel, sessions: int = 20) -> dict:
    """How often these conditions would have given a signal lately, and how often each one was true."""
    s = build("preview", spec)
    days = sorted({int(d) for d in panel.regime.index // 86400})[-sessions:]
    start, regimes = days[0] * 86400, panel.regime.regime.to_dict()
    held, bars, signals = np.zeros(len(spec.rules)), 0, []
    for sym, f in panel.stocks.items():
        recent = f.index.to_numpy() >= start
        res = evaluate(s, f, panel.regime, spec.exits)
        for i in (res.fire & recent).nonzero()[0]:
            side, ts = (1 if res.score[i] > 0 else -1), int(f.index[i])
            if regime_allows(s, regimes.get(ts, "UNCERTAIN"), side):
                signals.append({"symbol": sym, "side": "BUY" if side > 0 else "SELL", "ts": ts + 300, "price": round(float(f.close.iloc[i]), 2)})
        shown = -1 if spec.direction == "sell" else 1  # the wording on screen, not its mirror image
        held += [float((x & recent).sum()) for x in met(spec, f, shown)]
        bars += int(recent.sum())
    signals.sort(key=lambda x: (-x["ts"], x["symbol"]))
    return {"signals": len(signals), "sessions": len(days), "stocks": len({x["symbol"] for x in signals}), "latest": signals[:5],
            "true_pct": [round(100 * h / bars, 1) if bars else 0 for h in held]}


def _t(title, about, rules, **kw):
    return {"about": about, "spec": Spec(title=title, rules=[{"id": i, "value": v} for i, v in rules], **kw).model_dump()}


TEMPLATES = [
    _t("Volume breakout", "Joins a stock as it breaks out on heavy volume", [("break_open", None), ("volume", 2), ("above_vwap", None)]),
    _t("Buy the dip", "Buys a sharp fall that starts to turn up", [("rsi_low", 30), ("stretched", 2), ("candle", None)],
       direction="buy", market="range", exits={"reward_risk": 1.5, "max_hold_min": 90}),
    _t("VWAP bounce", "Trades a move back across VWAP in the direction of the trend", [("cross_vwap", None), ("supertrend", None), ("volume", 1.5)]),
    _t("Trend score", "A more complex one: any 7 of 8 signs must agree",
       [("averages", None), ("supertrend", None), ("above_vwap", None), ("macd", None), ("beats_nifty", 1.5), ("trend_strong", 35), ("break_hour", None), ("volume", 2)],
       need=7, market="trend"),
]


def catalogue() -> dict:
    keys = ("id", "group", "buy", "sell", "value", "lo", "hi", "step", "neutral", "flip")
    return {"conditions": [{k: getattr(c, k) for k in keys} for c in CONDITIONS.values()], "templates": TEMPLATES, "exits": EXITS}
