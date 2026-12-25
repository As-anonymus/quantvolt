"""Live state of the terminal: data feed, feature panel, and the one active trading run.

Modes: ANALYSIS (no trades), PAPER (live prices, simulated fills), DELAYED (1-minute candles that need no token,
simulated fills), REPLAY (a past session, simulated fills).
There is deliberately no LIVE mode here.
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func, select

from . import ingest
from .candles import load_candles
from .config import config
from .db import session
from .market import COLS, IST, OPEN, clean_candles, day_epoch, day_number, freshness, ist, market_status
from .models import BacktestResult, MarketSnapshot, Notification, Setting, Signal, StrategyConfig, Trade
from .providers.upstox import MarketDataError, UpstoxClient
from .quant.features import INDEX, Panel, build_panel
from .quant.scan import BAR, scan
from .quant import custom
from .quant.strategies import STRATEGIES, defaults
from .quant.views import market_view, opportunities
from .security import load_secrets, set_status
from .trading.engine import Engine
from .trading.recorder import Recorder
from .trading.risk import Limits

log = logging.getLogger("qt.runtime")
DEFAULT_ENABLED = {"confluence", "mean_reversion"}
QUOTE_SECONDS = 2
SIMULATED = ("PAPER", "DELAYED")  # modes that trade today's session with simulated money
MINUTE_LAG = 6         # seconds to wait after a minute closes before asking for its candle
SILENT_AFTER = 300     # seconds without a new minute candle before warning


def get_setting(key: str, default: dict) -> dict:
    with session() as s:
        row = s.get(Setting, key)
        return {**default, **row.value} if row else dict(default)


def put_setting(key: str, value: dict):
    with session() as s:
        s.merge(Setting(key=key, value=value))


def notify(kind: str, level: str, title: str, body: str = "", env: str = "SYSTEM"):
    with session() as s:
        s.add(Notification(kind=kind, level=level, title=title, body=body, env=env))


class Runtime:
    def __init__(self):
        self.raw: dict = {}
        self.panel: Panel | None = None
        self.sectors: dict[str, str] = {}
        self.keys: dict[str, str] = {}
        self.quotes: dict[str, dict] = {}
        self.quote_error: str | None = None
        self.data_status = "UNAVAILABLE"
        self.mode = "ANALYSIS"
        self.rec: Recorder | None = None
        self.replay: dict | None = None
        self.replay_task: asyncio.Task | None = None
        self.last_bar = 0
        self.minute_at = 0  # the minute last requested in delayed mode
        self.silent = False
        self.last_regime: str | None = None
        self.client: UpstoxClient | None = None
        self.tasks: list[asyncio.Task] = []
        self._views: dict = {}
        self.testing: list[str] = []  # strategies used by backtests that are still running
        self.lock = asyncio.Lock()

    # ---- settings ----
    def limits(self) -> Limits:
        return Limits(**get_setting("limits", {}))

    def control(self) -> dict:
        return get_setting("control", {"killed": False, "reason": "", "mode": "ANALYSIS"})

    def strategies(self, enabled_only=True) -> dict:
        with session() as s:
            rows = {r.strategy: r for r in s.scalars(select(StrategyConfig))}
        out = {}
        for name in list(STRATEGIES):
            row = rows.get(name)
            on = row.enabled if row else name in DEFAULT_ENABLED
            params = {**defaults(name), **(row.params if row else {})}
            if on or not enabled_only:
                out[name] = params if enabled_only else {"enabled": on, "params": params}
        return out

    @property
    def engine(self) -> Engine | None:
        return self.rec.engine if self.rec else None

    # ---- lifecycle ----
    async def start(self):
        custom.load(get_setting("custom_strategies", {}))
        self.client = UpstoxClient(load_secrets("upstox").get("token"))
        self.mode = self.control()["mode"]
        if config.background:
            self.tasks = [asyncio.create_task(self._boot()), asyncio.create_task(self._loop())]

    async def stop(self):
        for t in [*self.tasks, self.replay_task]:
            if t:
                t.cancel()
        if self.client:
            await self.client.close()

    async def _boot(self):
        try:
            await self.reload()
            if not config.demo and (self._history_is_old() or ingest.universe("universe_loaded") != ingest.universe()):
                await self.ingest()
        except Exception:
            log.exception("startup data load failed")
            notify("data", "bad", "Could not load market history", "Open Settings and update the data.")

    def _history_is_old(self) -> bool:
        day, hol = datetime.now(IST), ingest.load_holidays()
        if day.hour < 16:
            day -= timedelta(days=1)
        while day.weekday() >= 5 or day.date() in hol:
            day -= timedelta(days=1)
        return self.last_bar < day_epoch(day.date())

    async def set_token(self, token: str):
        old, self.client = self.client, UpstoxClient(token)
        if old:
            await old.close()
        self.quote_error = None

    async def ingest(self):
        rep = await ingest.ingest_all(self.client)
        await self.reload()
        if rep.get("status") != "DONE":
            notify("data", "warn", "Market history update had problems", str(rep.get("error") or f"{len(rep.get('failed', []))} downloads failed"))

    async def reload(self):
        def work():
            ins = ingest.instruments()
            raw = {i.symbol: load_candles(i.symbol, "5m") for i in ins}
            return ins, raw, build_panel(raw)
        ins, raw, panel = await asyncio.to_thread(work)
        self.sectors = {i.symbol: i.sector for i in ins}
        self.keys = {i.symbol: i.upstox_key for i in ins}
        self.raw, self._views = raw, {}
        self.panel = panel if panel.stocks and len(panel.regime) else None
        self.last_bar = int(panel.regime.index[-1]) if self.panel else 0

    # ---- clock ----
    def as_of(self) -> int:
        """Start time of the newest bar the user may see. In replay this is the replay clock."""
        return self.replay["bar"] if self.replay else self.last_bar

    def view(self, name: str):
        ts = self.as_of()
        if not self.panel or not ts:
            return None
        strategies, lim = self.strategies(), self.limits()
        key = (name, ts, str(strategies), lim.model_dump_json(), id(self.panel))
        if self._views.get(name, (None,))[0] != key:
            data = (market_view(self.panel, ts, self.sectors) if name == "market"
                    else opportunities(self.panel, ts, strategies or {"confluence": defaults("confluence")}, lim, self.sectors))
            self._views[name] = (key, data)
        return self._views[name][1]

    # ---- live loop ----
    async def _loop(self):
        while True:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("live tick failed")
            await asyncio.sleep(QUOTE_SECONDS)

    async def _tick(self):
        now = time.time()
        status = "CLOSED" if config.demo else market_status(ist(int(time.time())), ingest.load_holidays())
        if status != "OPEN":
            self.data_status = "CLOSED" if self.last_bar else "UNAVAILABLE"
            if self.engine and self.engine.env in SIMULATED:
                await self._end_session()
            return
        if self.client.token and self.keys:
            try:
                got = await self.client.quotes(list(self.keys.values()))
                names = {v: k for k, v in self.keys.items()}
                self.quotes = {names[k]: q for k, q in got.items() if k in names}
                self.quote_error = None
            except MarketDataError as e:
                if self.quote_error != str(e):
                    notify("connection", "bad", "Live prices stopped", str(e))
                self.quote_error = str(e)
        ages = [q["ts"] for q in self.quotes.values()]
        newest = float(np.median(ages)) if ages else None
        before, self.data_status = self.data_status, freshness(newest, now) if self.client.token else "DELAYED" if now - self.last_bar < 900 else "STALE"
        if before == "LIVE" and self.data_status == "STALE":
            notify("data", "bad", "Market data is stale", "New trades are blocked until live prices return.")

        async with self.lock:
            if self.mode in SIMULATED and not self.rec:
                self._begin_session()
            if self.engine and self.engine.env == "PAPER":
                for sym in {*self.engine.pending, *self.engine.positions}:
                    q = self.quotes.get(sym)
                    if q and freshness(q["trade_ts"] or q["ts"], now) == "LIVE":
                        px = q["ltp"]
                        self.engine.on_price(int(now), sym, px, px, px, px, None, q["bid"], q["ask"])
                if len(self.engine.events) > self.rec.done["events"]:
                    self.rec.flush(int(now))
            if self.engine and self.engine.env == "DELAYED":
                await self._feed_minutes(now)
        bar = int(now - 8) // BAR * BAR - BAR
        if bar > self.last_bar and bar >= day_epoch(ist(int(now)).date(), OPEN):
            await self._refresh_bars(bar)

    async def _refresh_bars(self, bar: int):
        """Fetch the candle that just closed, rebuild features, then let the engine act on it once."""
        try:  # one cheap request first, so a slow feed is not asked for every stock every two seconds
            probe = await self.client.today(self.keys[INDEX], "5m")
        except MarketDataError:
            return
        if probe.empty or probe.ts.max() < bar:
            return
        gate = asyncio.Semaphore(8)

        async def one(sym, key):
            async with gate:
                try:
                    df = await self.client.today(key, "5m")
                except MarketDataError:
                    return sym, None
                return sym, clean_candles(df[df.ts <= bar], "5m")[0]
        got = [x for x in await asyncio.gather(*(one(*k) for k in self.keys.items())) if x[1] is not None and len(x[1])]
        if not got:
            return
        midnight = day_epoch(ist(int(time.time())).date())
        for sym, df in got:
            old = self.raw[sym]
            self.raw[sym] = pd.concat([old[old.ts < midnight], df[COLS]], ignore_index=True)
        self.panel = await asyncio.to_thread(build_panel, self.raw)
        self.last_bar = int(self.panel.regime.index[-1])
        if self.last_bar < bar:
            return
        view = self.view("market")
        regime = view["regime"]["label"]
        with session() as s:
            s.add(MarketSnapshot(ts=bar, regime=regime, data={k: view[k] for k in ("regime", "breadth", "sectors")}))
        if self.last_regime and regime != self.last_regime:
            notify("regime", "info", f"Market regime is now {regime.replace('_', ' ').lower()}", f"Previously {self.last_regime.replace('_', ' ').lower()}")
        self.last_regime = regime
        async with self.lock:
            if self.engine and self.engine.env in SIMULATED:
                self._sync_engine()
                now = int(time.time())
                late = now - (bar + BAR) > 90
                delayed = self.engine.env == "DELAYED"
                quality = "DELAYED" if delayed else self.data_status
                closes = {s: float(self.panel.stocks[s].close.iloc[-1]) for s in self.engine.positions} if delayed else {
                    k: q["ltp"] for k, q in self.quotes.items()}
                cands = scan(self.panel, self.strategies(), self.sectors, bar, bar + BAR).get(bar + BAR, [])
                self.engine.on_close(now, cands, closes, "STALE" if late else quality)
                self.rec.flush(now)

    def _sync_engine(self):
        self.engine.limits = self.limits()
        c = self.control()
        if c["killed"] and not self.engine.killed:
            self.engine.kill(c["reason"], int(time.time()))
        elif not c["killed"]:
            self.engine.killed = False

    async def _feed_minutes(self, now: float):
        """Delayed mode: walk completed 1-minute candles, in order, for stocks with an order or position.

        An order may only fill on a candle that began after its signal, so the delay never reveals a price early.
        """
        eng, rec = self.engine, self.rec
        active = {*eng.pending, *eng.positions}
        eng.seen = {s: t for s, t in eng.seen.items() if s in active}
        minute = int(now - MINUTE_LAG) // 60
        if not active or minute == self.minute_at:
            return
        self.minute_at = minute

        async def one(sym):
            try:
                return sym, await self.client.today(self.keys[sym], "1m")
            except MarketDataError:
                return sym, None  # candles missed now are picked up next minute, because `seen` does not move
        got = await asyncio.gather(*(one(s) for s in sorted(active)))
        if self.rec is not rec:
            return  # the session was closed while downloading
        steps = []
        for sym, df in got:
            if df is None or df.empty:
                continue
            first = eng.pending[sym][0].created_ts if sym in eng.pending else eng.positions[sym].entry_ts + 1
            since = max(first, eng.seen.get(sym, 0) + 1)
            df = clean_candles(df[(df.ts >= since) & (df.ts + 60 <= now)], "1m")[0]
            steps += [(int(r.ts), sym, r) for r in df.itertuples()]
        for t, sym, r in sorted(steps, key=lambda x: x[:2]):
            if sym in eng.pending or sym in eng.positions:
                eng.on_price(t, sym, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume))
                eng.seen[sym] = t
        waiting = [eng.seen.get(s) or (eng.pending[s][0].created_ts if s in eng.pending else eng.positions[s].entry_ts)
                   for s in {*eng.pending, *eng.positions}]
        silent = bool(waiting) and now - max(waiting) > SILENT_AFTER
        if silent and not self.silent:
            notify("data", "bad", "Delayed prices have stopped", "Stops and targets cannot be checked until new candles arrive.", "DELAYED")
        self.silent = silent
        if steps or silent:
            rec.flush(int(now))

    def _begin_session(self):
        day = ist(int(time.time())).date().isoformat()
        self.rec = Recorder.resume(self.mode, day, self.limits())
        self.minute_at, self.silent = 0, False
        if not self.rec:
            eng = Engine(self.limits(), env=self.mode)
            eng.start_day(day)
            self.rec = Recorder.start(eng, day)
        self._sync_engine()
        self.rec.flush(int(time.time()))

    async def _end_session(self):
        async with self.lock:
            if not self.engine:
                return
            for p in list(self.engine.positions.values()):
                self.engine._exit(int(time.time()), p, p.last * (1 - p.side * self.engine.slip), "SESSION_END")
            self.engine._cancel_pending("Session ended", int(time.time()))
            self.rec.flush(int(time.time()))
            self.rec.finish()
            self.rec = None

    async def set_mode(self, mode: str):
        if config.demo and mode != "ANALYSIS":
            raise PermissionError("The demo has no market to follow. Use Replay to trade a past demo session.")
        if mode == "PAPER" and not self.client.token:
            raise PermissionError("Paper trading needs live prices. Add your free Upstox Analytics Token in Settings, or use Replay.")
        if self.replay:
            await self.stop_replay()
        if self.engine and self.engine.env != mode:
            await self._end_session()
        self.mode = mode
        put_setting("control", {**self.control(), "mode": mode})

    # ---- replay ----
    def days(self) -> list[str]:
        if not self.panel:
            return []
        warm = 20  # indicators and volume averages need history before the first replayed day
        return [ist(int(d) * 86400).date().isoformat() for d in np.unique(day_number(self.panel.regime.index))[warm:]][::-1]

    async def start_replay(self, day: str, speed: float):
        if day not in self.days():
            raise ValueError("There is no stored session for that day")
        if self.engine and self.engine.env in SIMULATED:
            raise ValueError("Stop paper trading before starting a replay")
        await self.stop_replay()
        idx = self.panel.regime.index
        start = day_epoch(datetime.fromisoformat(day).date())
        times = [int(t) for t in idx[(idx >= start) & (idx < start + 86400)]]
        eng = Engine(self.limits(), env="REPLAY")
        eng.start_day(day)
        self.rec = Recorder.start(eng, day)
        self._sync_engine()
        self.replay = {"day": day, "speed": speed, "paused": False, "bar": times[0], "step": 0, "steps": len(times), "done": False}
        cands = scan(self.panel, self.strategies(), self.sectors, start, start + 86400)
        self.replay_task = asyncio.create_task(self._run_replay(times, cands, self.panel))

    async def _run_replay(self, times, cands, panel):
        eng, rec = self.engine, self.rec
        try:
            for i, t in enumerate(times):
                while self.replay["paused"]:
                    await asyncio.sleep(0.1)
                self._sync_engine()
                for sym in {*eng.pending, *eng.positions}:
                    f = panel.stocks[sym]
                    if t in f.index:
                        b = f.loc[t]
                        eng.on_price(t, sym, float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume))
                closes = {s: float(panel.stocks[s].close.loc[t]) for s in eng.positions if t in panel.stocks[s].index}
                eng.on_close(t + BAR, cands.get(t + BAR, []), closes)
                rec.flush(t + BAR)
                self.replay.update(bar=t, step=i + 1)
                await asyncio.sleep(1 / self.replay["speed"])
            rec.finish()
            self.replay["done"] = True
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("replay failed")
            self.replay["done"] = True
            rec.finish("FAILED")
            notify("system", "bad", "Replay stopped unexpectedly", "See the server log for details.", "REPLAY")

    async def stop_replay(self):
        if self.replay_task:
            self.replay_task.cancel()
            await asyncio.gather(self.replay_task, return_exceptions=True)
        if self.replay and not self.replay["done"]:
            self.rec.finish("STOPPED")
        if self.replay:
            self.rec = None
        self.replay = self.replay_task = None

    def kill(self, reason: str):
        put_setting("control", {**self.control(), "killed": True, "reason": reason})
        if self.engine:
            self._sync_engine()
            self.rec.flush(self.now_ts())
        else:
            notify("risk", "bad", "Kill switch on", reason)

    def resume(self):
        put_setting("control", {**self.control(), "killed": False, "reason": ""})
        if self.engine:
            self._sync_engine()

    def now_ts(self) -> int:
        return self.replay["bar"] + BAR if self.replay else int(time.time())

    # ---- read models ----
    def state(self) -> dict:
        lim, ctl, e, ts = self.limits(), self.control(), self.engine, self.as_of()
        market = self.view("market")
        with session() as s:
            unread = s.scalar(select(func.count(Notification.id)).where(~Notification.read))
            closed = s.execute(select(Trade.net, Trade.costs).where(Trade.run_id == self.rec.run_id)).all() if self.rec else []
        nets = [n for n, _ in closed]
        env = "REPLAY" if self.replay else self.mode
        status = "REPLAY" if self.replay else self.data_status
        # Copy first: this runs in a worker thread while the engine keeps trading on the event loop.
        held, waiting = (list(e.positions.values()), list(e.pending.values())) if e else ([], [])
        positions = [{
            "symbol": p.symbol, "sector": p.sector, "strategy": p.strategy, "side": "LONG" if p.side > 0 else "SHORT", "qty": p.qty,
            "entry": round(p.entry, 2), "last": p.last, "stop": round(p.stop, 2), "target": p.target, "pnl": round(p.pnl(), 2),
            "pnl_pct": round(p.pnl() / (p.entry * p.qty) * 100, 2), "entry_ts": p.entry_ts, "exit_by": p.exit_by, "exiting": bool(p.exit_request)}
            for p in held]
        eq = e.equity() if e else lim.capital
        return {
            "demo": config.demo, "universe": "the demo companies" if config.demo else ingest.universe(), "env": env, "mode": self.mode, "killed": ctl["killed"], "kill_reason": ctl["reason"], "halted": e.halted if e else None,
            "market_status": market_status(ist(int(time.time())), ingest.load_holidays()), "as_of": ts + BAR if ts else None, "ready": self.panel is not None,
            "data": {"status": status, "has_token": bool(self.client and self.client.token), "error": self.quote_error},
            "regime": market["regime"] if market else None, "indices": [{k: i[k] for k in ("name", "price", "chg")} for i in market["indices"]] if market else [],
            "account": {
                "allocated": lim.capital, "equity": round(eq, 2), "available": round(e.available() if e else lim.capital, 2),
                "realised": round(sum(nets), 2), "unrealised": round(sum(p["pnl"] for p in positions), 2), "costs": round(sum(c for _, c in closed), 2),
                "trades": len(nets), "win_rate": round(sum(n > 0 for n in nets) / len(nets) * 100, 1) if nets else None,
                "drawdown": round(e.peak_equity - eq, 2) if e else 0, "day_loss": round(max(0, e.start_equity - eq), 2) if e else 0,
                "loss_limit": lim.capital * lim.max_daily_loss_pct / 100, "drawdown_limit": lim.capital * lim.max_daily_drawdown_pct / 100,
                "orders_today": e.trades_today if e else 0, "order_limit": lim.max_trades_per_day,
                "losing_streak": e.consecutive_losses if e else 0, "streak_limit": lim.max_consecutive_losses,
                "exposure": round(sum(p["last"] * p["qty"] for p in positions), 2),
                "open_risk": round(sum(max(0, (p.last - p.stop) * p.side * p.qty) for p in held), 2)},
            "positions": positions,
            "pending": [{"symbol": o.symbol, "side": o.side, "qty": o.qty, "limit": o.limit_price, "expires_ts": o.expires_ts} for o, _ in waiting],
            "replay": self.replay, "run_id": self.rec.run_id if self.rec else None, "ingest": dict(ingest.progress), "unread": unread,
            "strategies": list(self.strategies())}

    def facts(self, question: str) -> dict:
        """The grounded snapshot given to the assistant."""
        st, market, opps = self.state(), self.view("market"), self.view("opportunities") or []
        run = st["run_id"]
        with session() as s:
            trades = list(s.scalars(select(Trade).where(Trade.run_id == run))) if run else []
            signals = list(s.scalars(select(Signal).where(Signal.run_id == run).order_by(Signal.id.desc()))) if run else []
            bt = s.scalar(select(BacktestResult).where(BacktestResult.status == "DONE").order_by(BacktestResult.id.desc()))
        by: dict[str, float] = {}
        rej: dict[str, int] = {}
        for t in trades:
            by[t.strategy] = round(by.get(t.strategy, 0) + t.net, 2)
        for g in signals:
            if g.decision == "REJECTED":
                k = next(c["name"] for c in g.risk_checks if not c["ok"])
                rej[k] = rej.get(k, 0) + 1
        words = set(question.upper().replace("?", " ").replace(",", " ").replace(".", " ").split())
        # Skip symbols that are ordinary English words unless typed in capitals.
        stock = next((o for o in opps if o["symbol"] in words and (o["symbol"] in question or len(o["symbol"]) > 5)), None)
        brief = lambda o: {k: o[k] for k in ("symbol", "price", "chg", "rs", "action", "strategy_title", "score")}
        worst = min(trades, key=lambda t: t.net) if trades else None
        a = st["account"]
        return {
            "as_of": ist(st["as_of"]).strftime("%d %b %Y %H:%M IST"), "environment": st["env"], "data_status": st["data"]["status"],
            "market": {k: market[k] for k in ("regime", "breadth", "sectors")} | {"indices": st["indices"]},
            "leaders": [brief(o) for o in sorted(opps, key=lambda o: -(o["rs"] or -99))[:5]],
            "signals_now": [brief(o) for o in opps if o["action"] != "NO TRADE"][:8],
            "stock": stock, "stock_signals": [{"side": g.side, "strategy": g.strategy, "decision": g.decision, "risk_checks": g.risk_checks, "reasons": g.reasons}
                                              for g in signals if stock and g.symbol == stock["symbol"]][:2],
            "account": {"allocated": a["allocated"], "equity": a["equity"], "exposure": a["exposure"], "open_risk": a["open_risk"], "open": len(st["positions"]),
                        "daily_loss_limit": a["loss_limit"], "halted": st["halted"], "kill_switch": st["killed"]},
            "positions": st["positions"],
            "today": {"trades": len(trades), "gross": round(sum(t.gross for t in trades), 2), "costs": round(sum(t.costs for t in trades), 2),
                      "net": round(sum(t.net for t in trades), 2), "by_strategy": by,
                      "worst": {"symbol": worst.symbol, "net": round(worst.net, 2), "exit_reason": worst.exit_reason, "strategy": worst.strategy} if worst and worst.net < 0 else None},
            "rejections": dict(sorted(rej.items(), key=lambda x: -x[1])),
            "backtest": {"strategies": list(bt.request["strategies"]), **{k: bt.result["metrics"][k] for k in ("trades", "gross", "costs", "net", "win_rate", "profit_factor", "max_drawdown_pct")}} if bt else None}


rt = Runtime()
