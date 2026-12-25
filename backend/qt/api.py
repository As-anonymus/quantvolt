"""HTTP and WebSocket API. Every route except setup and login needs a session; every write also needs the X-QT header."""
import asyncio
import json
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Literal

import httpx
import pandas as pd
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import ai, ingest, security
from .candles import coverage, load_candles, save_candles
from .config import ROOT, config
from .db import session
from .market import IST, clean_candles, day_epoch, resample, TF_MIN
from .models import (AuditLog, BacktestResult, BrokerConnection, DeliveryStat, IngestRun, Notification, Order, PortfolioSnapshot,
                     Signal, Trade, TradingRun, User)
from .providers.groww import GrowwClient, GrowwError
from .providers.upstox import MarketDataError, UpstoxClient
from .quant import custom
from .quant.features import INDEX, compute_features
from .quant.strategies import STRATEGIES, defaults
from .runtime import get_setting, put_setting, rt
from .trading.backtest import run_backtest
from .trading.costs import breakeven_pct, order_costs
from .trading.metrics import summarise
from .trading.risk import Limits

login_hits: dict[str, deque] = defaultdict(deque)
request_hits: dict[str, deque] = defaultdict(deque)
ai_jobs: dict[str, dict] = {}
groww: dict = {"client": None}
AI_DEFAULT = {"provider": "none", "model": "", "base_url": "http://localhost:1234/v1", "fallback_model": ""}


@asynccontextmanager
async def lifespan(_):
    await rt.start()
    yield
    await rt.stop()
    if groww["client"]:
        await groww["client"].close()


app = FastAPI(title="QuantVolt", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


def throttled(store, key: str, limit: int, window: float = 60) -> bool:
    q, now = store[key], time.monotonic()
    while q and q[0] < now - window:
        q.popleft()
    q.append(now)
    return len(q) > limit


@app.middleware("http")
async def guard(request: Request, call_next):
    host = request.client.host if request.client else "?"
    if request.url.path.startswith("/api/"):
        if throttled(request_hits, host, 900):
            return Response('{"detail":"Too many requests"}', 429, media_type="application/json")
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-qt") != "1":
            return Response('{"detail":"Missing X-QT header"}', 403, media_type="application/json")
    r = await call_next(request)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                      "Content-Security-Policy": "frame-ancestors 'none'; object-src 'none'; base-uri 'self'"})
    if request.url.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


# ---- authentication ----------------------------------------------------------------------

class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=10, max_length=200)


def user(request: Request) -> User:
    u = security.session_user(request.cookies.get("qt_session"))
    if not u:
        raise HTTPException(401, "Sign in to continue")
    return u


def owner(u: User = Depends(user)) -> User:
    if u.role != "owner":
        raise HTTPException(403, "Only the owner can change this")
    return u


def not_demo():
    if config.demo:
        raise HTTPException(409, "This is the demo. Install the terminal on your own computer to use this.")


def _signed_in(u: User, response: Response) -> dict:
    response.set_cookie("qt_session", security.open_session(u.id), httponly=True, samesite="strict", secure=config.cookie_secure,
                        max_age=config.session_hours * 3600)
    return {"username": u.username, "role": u.role}


@app.get("/api/auth/me")
def me(request: Request):
    with session() as s:
        needs_setup = not s.scalar(select(func.count(User.id)))
    u = security.session_user(request.cookies.get("qt_session"))
    return {"needs_setup": needs_setup, "user": {"username": u.username, "role": u.role} if u else None}


@app.post("/api/auth/setup")
def setup(body: Credentials, response: Response):
    with session() as s:
        if s.scalar(select(func.count(User.id))):
            raise HTTPException(409, "This terminal already has an owner")
        u = User(username=body.username, password_hash=security.hash_password(body.password))
        s.add(u)
    security.audit(u.username, "auth.setup")
    return _signed_in(u, response)


@app.post("/api/auth/login")
def login(body: Credentials, request: Request, response: Response):
    if throttled(login_hits, request.client.host if request.client else "?", 5):
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
    with session() as s:
        u = s.scalar(select(User).where(User.username == body.username))
    if not u or not security.verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Username or password is wrong")
    security.audit(u.username, "auth.login")
    return _signed_in(u, response)


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    security.close_session(request.cookies.get("qt_session"))
    response.delete_cookie("qt_session")
    return {"ok": True}


# ---- state and market data ---------------------------------------------------------------

@app.get("/api/state")
def state(_: User = Depends(user)):
    return rt.state()


@app.websocket("/ws")
async def ws(sock: WebSocket):
    origin, host = sock.headers.get("origin", ""), sock.headers.get("host", "")
    if origin.split("://")[-1] != host and origin not in config.cors_origins.split(","):
        return await sock.close(1008)
    token = sock.cookies.get("qt_session")
    if not security.session_user(token):
        return await sock.close(1008)
    await sock.accept()
    last, beat = "", 0.0
    try:
        while True:
            if time.monotonic() - beat > 15:
                if not security.session_user(token):
                    return await sock.close(1008)
                beat, last = time.monotonic(), ""
            msg = json.dumps(await asyncio.to_thread(rt.state))
            if msg != last:
                await sock.send_text(msg)
                last = msg
            await asyncio.sleep(0.7)
    except (WebSocketDisconnect, RuntimeError):
        pass


def _need(x):
    if x is None:
        raise HTTPException(503, "Market history is still loading. Try again in a moment.")
    return x


@app.get("/api/market")
def market(_: User = Depends(user)):
    return _need(rt.view("market"))


@app.get("/api/opportunities")
def scanner(_: User = Depends(user)):
    return _need(rt.view("opportunities"))


@app.get("/api/instruments")
def instruments(_: User = Depends(user)):
    return [{"symbol": i.symbol, "name": i.name, "sector": i.sector, "is_index": i.is_index, "watch": i.watch} for i in ingest.instruments()]


class Watch(BaseModel):
    watch: bool


@app.put("/api/instruments/{symbol}/watch")
def watch(symbol: str, body: Watch, _: User = Depends(owner)):
    from .models import Instrument
    with session() as s:
        row = s.get(Instrument, symbol)
        if not row:
            raise HTTPException(404, "Unknown stock")
        row.watch = body.watch
    return {"ok": True}


@app.get("/api/candles/{symbol}")
async def candles(symbol: str, tf: Literal["1m", "3m", "5m", "15m", "30m", "1h", "1d"] = "5m", _: User = Depends(user)):
    if symbol not in rt.raw:
        raise HTTPException(404, "Unknown stock")
    cutoff = rt.as_of() + 300
    today = day_epoch(datetime.fromtimestamp(cutoff, IST).date())
    if tf in ("1m", "3m"):
        if config.demo:
            raise HTTPException(409, "The demo has no candles shorter than 5 minutes.")
        start = today - 6 * 86400
        df = load_candles(symbol, "1m", start, cutoff)
        if df.empty or df.ts.iloc[-1] < cutoff - 1800:
            day = datetime.fromtimestamp(cutoff, IST).date()
            try:
                got = await rt.client.historical(rt.keys[symbol], "1m", day - timedelta(days=6), day)
            except MarketDataError as e:
                raise HTTPException(502, str(e)) from None
            save_candles(symbol, "1m", clean_candles(got, "1m")[0])
            df = load_candles(symbol, "1m", start, cutoff)
        idx = None
    elif tf == "1d":
        df = load_candles(symbol, "1d", 0, today if rt.replay else None)
        idx = None
    else:
        raw = rt.raw[symbol]
        df, idx = raw[raw.ts < cutoff], rt.raw.get(INDEX)
    if tf not in ("1m", "5m", "1d"):
        df = resample(df, tf)
    f = (await asyncio.to_thread(compute_features, df)).tail(900 if tf != "1d" else 600)
    cols = ["ts", "open", "high", "low", "close", "volume", "ema9", "ema20", "ema50", "bb_up", "bb_lo", "rsi", "macd", "macd_sig", "macd_hist"]
    if tf != "1d":
        cols.append("vwap")
    rows = f[cols].astype(object).where(f[cols].notna(), None)
    out = {c: ([int(x) for x in rows[c]] if c == "ts" else [None if x is None else round(float(x), 3) for x in rows[c]]) for c in cols}
    lv = {}
    if rt.panel and symbol in rt.panel.stocks and rt.as_of() in rt.panel.stocks[symbol].index:
        r = rt.panel.stocks[symbol].loc[rt.as_of()]
        lv = {k: round(float(r[k]), 2) for k in ("support", "resistance", "pdh", "pdl", "orh", "orl") if pd.notna(r[k])}
    trades = []
    if rt.rec:
        with session() as s:
            trades = [{"side": t.side, "entry_ts": t.entry_ts, "entry": t.entry_price, "exit_ts": t.exit_ts, "exit": t.exit_price, "net": round(t.net, 2),
                       "reason": t.exit_reason} for t in s.scalars(select(Trade).where(Trade.run_id == rt.rec.run_id, Trade.symbol == symbol))]
    with session() as s:
        deliv = s.scalar(select(DeliveryStat).where(DeliveryStat.symbol == symbol, DeliveryStat.day < datetime.fromtimestamp(cutoff, IST).date().isoformat())
                         .order_by(DeliveryStat.day.desc()))
    return {"symbol": symbol, "tf": tf, "tf_minutes": TF_MIN[tf], "series": out, "levels": lv, "trades": trades,
            "delivery": {"day": deliv.day, "pct": deliv.delivery_pct} if deliv else None}


# ---- trading control ---------------------------------------------------------------------

class Mode(BaseModel):
    mode: Literal["ANALYSIS", "PAPER", "DELAYED", "LIVE"]


@app.post("/api/mode")
async def set_mode(body: Mode, u: User = Depends(owner)):
    if body.mode == "LIVE":
        raise HTTPException(403, "Live trading is not built. This version cannot send orders to Groww.")
    try:
        await rt.set_mode(body.mode)
    except PermissionError as e:
        raise HTTPException(409, str(e)) from None
    security.audit(u.username, "mode.set", mode=body.mode)
    return rt.state()


class ReplayStart(BaseModel):
    day: date
    speed: float = Field(2, ge=0.5, le=50)


@app.get("/api/replay/days")
def replay_days(_: User = Depends(user)):
    return rt.days()


@app.post("/api/replay")
async def replay_start(body: ReplayStart, u: User = Depends(owner)):
    try:
        await rt.start_replay(body.day.isoformat(), body.speed)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    security.audit(u.username, "replay.start", day=body.day.isoformat())
    return rt.state()


class ReplayChange(BaseModel):
    paused: bool | None = None
    speed: float | None = Field(None, ge=0.5, le=50)


@app.patch("/api/replay")
def replay_change(body: ReplayChange, _: User = Depends(owner)):
    if not rt.replay:
        raise HTTPException(409, "No replay is running")
    rt.replay.update(body.model_dump(exclude_none=True))
    return rt.state()


@app.delete("/api/replay")
async def replay_stop(_: User = Depends(owner)):
    await rt.stop_replay()
    return rt.state()


class Kill(BaseModel):
    reason: str = Field("Stopped by user", max_length=200)


class Resume(BaseModel):
    confirm: Literal["RESUME"]


@app.post("/api/kill")
async def kill(body: Kill, u: User = Depends(owner)):
    rt.kill(body.reason)
    security.audit(u.username, "kill.on", reason=body.reason)
    return rt.state()


@app.post("/api/resume")
async def resume(_: Resume, u: User = Depends(owner)):
    rt.resume()
    security.audit(u.username, "kill.off")
    return rt.state()


@app.post("/api/positions/{symbol}/exit")
async def exit_position(symbol: str, u: User = Depends(owner)):
    if not rt.engine or symbol not in rt.engine.positions:
        raise HTTPException(404, "No open position in this stock")
    rt.engine.request_exit(symbol)
    security.audit(u.username, "position.exit", symbol=symbol, env=rt.engine.env)
    return rt.state()


# ---- records -----------------------------------------------------------------------------

def _row(x, *skip) -> dict:
    return {c.name: getattr(x, c.name) for c in x.__table__.columns if c.name not in skip}


def _list(model, where, limit):
    with session() as s:
        return [_row(x) for x in s.scalars(select(model).where(*where).order_by(model.id.desc()).limit(limit))]


def _run(run_id: int | None) -> int:
    return run_id or (rt.rec.run_id if rt.rec else -1)


@app.get("/api/signals")
def signals(run_id: int | None = None, limit: int = 200, _: User = Depends(user)):
    return _list(Signal, [Signal.run_id == _run(run_id)], min(limit, 1000))


@app.get("/api/orders")
def orders(run_id: int | None = None, limit: int = 200, _: User = Depends(user)):
    return _list(Order, [Order.run_id == _run(run_id)], min(limit, 1000))


@app.get("/api/trades")
def trades(run_id: int | None = None, limit: int = 200, _: User = Depends(user)):
    return _list(Trade, [Trade.run_id == _run(run_id)], min(limit, 1000))


@app.get("/api/equity")
def equity(run_id: int | None = None, _: User = Depends(user)):
    with session() as s:
        return [{"ts": t, "equity": e} for t, e in s.execute(select(PortfolioSnapshot.ts, PortfolioSnapshot.equity)
                                                             .where(PortfolioSnapshot.run_id == _run(run_id)).order_by(PortfolioSnapshot.id))]


@app.get("/api/runs")
def runs(_: User = Depends(user)):
    with session() as s:
        return [_row(r, "summary") | {"summary": {} if "state" in r.summary else r.summary}
                for r in s.scalars(select(TradingRun).order_by(TradingRun.id.desc()).limit(60))]


@app.get("/api/performance")
def performance(_: User = Depends(user)):
    """Backtest, replay, paper and live side by side. Environments are never merged."""
    out = {}
    with session() as s:
        for env in ("REPLAY", "DELAYED", "PAPER", "LIVE"):
            rs = list(s.scalars(select(TradingRun).where(TradingRun.env == env).order_by(TradingRun.id)))
            ts = [dict(net=t.net, gross=t.gross, costs=t.costs, entry_ts=t.entry_ts, exit_ts=t.exit_ts, run=t.run_id)
                  for t in s.scalars(select(Trade).where(Trade.env == env).order_by(Trade.exit_ts))]
            if not rs:
                out[env] = None
                continue
            cap = rs[-1].capital
            curve = [cap]
            for r in rs:
                curve.append(curve[-1] + sum(t["net"] for t in ts if t["run"] == r.id))
            out[env] = summarise(ts, curve, cap)
        bt = s.scalar(select(BacktestResult).where(BacktestResult.status == "DONE").order_by(BacktestResult.id.desc()))
        out["BACKTEST"] = bt.result["metrics"] if bt else None
    return out


@app.get("/api/notifications")
def notifications(_: User = Depends(user)):
    return _list(Notification, [], 100)


@app.post("/api/notifications/read")
def mark_read(_: User = Depends(user)):
    with session() as s:
        s.query(Notification).filter(~Notification.read).update({"read": True})
    return {"ok": True}


@app.get("/api/audit")
def audit_log(_: User = Depends(user)):
    return _list(AuditLog, [], 200)


# ---- strategies and backtests ------------------------------------------------------------

@app.get("/api/strategies")
def strategies(_: User = Depends(user)):
    cfg, own = rt.strategies(enabled_only=False), get_setting("custom_strategies", {})
    return [{"name": n, "title": s.title, "summary": s.summary, "defaults": s.params, **cfg[n], "spec": own.get(n, {}).get("spec"),
             "regimes": {"long": sorted(s.long_regimes), "short": sorted(s.short_regimes)}} for n, s in STRATEGIES.items()]


def _params(name: str, given: dict) -> dict:
    base = defaults(name)
    if unknown := set(given) - set(base):
        raise HTTPException(422, f"Unknown parameters for {name}: {', '.join(sorted(unknown))}")
    out = {**base, **given}
    if not custom.exits_ok(out):
        raise HTTPException(422, "Exit settings are outside the allowed range")
    return out


class StrategyUpdate(BaseModel):
    enabled: bool
    params: dict[str, float] = {}


@app.put("/api/strategies/{name}")
def update_strategy(name: str, body: StrategyUpdate, u: User = Depends(owner)):
    from .models import StrategyConfig
    if name not in STRATEGIES:
        raise HTTPException(404, "Unknown strategy")
    with session() as s:
        s.merge(StrategyConfig(strategy=name, enabled=body.enabled, params=_params(name, body.params)))
    security.audit(u.username, "strategy.update", strategy=name, **body.model_dump())
    return {"ok": True}


# ---- strategies people build themselves ----

def _save_custom(name: str, spec: custom.Spec | None, u: User, action: str):
    """Store the rules, or mark them deleted when there are none. Old results keep the name, so it is never reused."""
    from .models import StrategyConfig
    if name in rt.testing:
        raise HTTPException(409, "A backtest is using this strategy. Try again when it finishes")
    saved = get_setting("custom_strategies", {})
    saved[name] = {"spec": spec.model_dump()} if spec else {**saved[name], "deleted": True}
    put_setting("custom_strategies", saved)
    with session() as s:
        row = s.get(StrategyConfig, name)
        if spec:
            s.merge(StrategyConfig(strategy=name, enabled=bool(row and row.enabled), params=spec.exits))
        elif row:
            s.delete(row)
    custom.load(saved)
    rt._views.clear()
    security.audit(u.username, action, strategy=name, **({"spec": spec.model_dump()} if spec else {}))


def _own(name: str) -> dict:
    row = get_setting("custom_strategies", {}).get(name)
    if not row or row.get("deleted"):
        raise HTTPException(404, "Only strategies you created can be changed here")
    return row


@app.get("/api/strategy-builder")
def strategy_builder(_: User = Depends(user)):
    return custom.catalogue()


@app.post("/api/strategy-builder/preview")
async def preview_strategy(body: custom.Spec, _: User = Depends(user)):
    return await asyncio.to_thread(custom.preview, body, _need(rt.panel))


@app.post("/api/strategies")
def create_strategy(body: custom.Spec, u: User = Depends(owner)):
    saved = get_setting("custom_strategies", {})
    if sum(not r.get("deleted") for r in saved.values()) >= custom.MAX_STRATEGIES:
        raise HTTPException(409, f"You can keep {custom.MAX_STRATEGIES} strategies of your own. Delete one first")
    if body.title.lower() in {s.title.lower() for s in STRATEGIES.values()}:
        raise HTTPException(409, "You already have a strategy with that name")
    name = custom.new_id(body.title, saved)
    _save_custom(name, body, u, "strategy.create")
    return {"name": name}


@app.put("/api/strategies/{name}/rules")
def edit_strategy(name: str, body: custom.Spec, u: User = Depends(owner)):
    _own(name)
    if body.title.lower() in {s.title.lower() for n, s in STRATEGIES.items() if n != name}:
        raise HTTPException(409, "You already have a strategy with that name")
    _save_custom(name, body, u, "strategy.edit")
    return {"name": name}


@app.delete("/api/strategies/{name}")
def delete_strategy(name: str, u: User = Depends(owner)):
    _own(name)
    _save_custom(name, None, u, "strategy.delete")
    return {"ok": True}


class BacktestRequest(BaseModel):
    strategies: dict[str, dict[str, float]] = Field(min_length=1)
    sessions: int = Field(60, ge=5, le=1000)
    capital: float | None = Field(None, ge=1000, le=1e8)
    slippage_bps: float = Field(3, ge=0, le=50)


@app.post("/api/backtests")
async def backtest(body: BacktestRequest, tasks: BackgroundTasks, _: User = Depends(owner)):
    panel = _need(rt.panel)
    strat = {}
    for n, p in body.strategies.items():
        if n not in STRATEGIES:
            raise HTTPException(422, f"Unknown strategy {n}")
        strat[n] = _params(n, p)
    lim = rt.limits()
    if body.capital:
        lim = lim.model_copy(update={"capital": body.capital})
    days = rt.days()[:body.sessions]
    if not days:
        raise HTTPException(409, "Not enough history to backtest")
    start = day_epoch(date.fromisoformat(days[-1]))
    req = {"strategies": strat, "sessions": len(days), "from": days[-1], "to": days[0], "slippage_bps": body.slippage_bps, "limits": lim.model_dump(),
           "rules": {n: STRATEGIES[n].summary for n in strat if STRATEGIES[n].reasons}, "titles": {n: STRATEGIES[n].title for n in strat}}
    with session() as s:
        row = BacktestResult(request=req)
        s.add(row)
        s.flush()
        rid = row.id
    rt.testing += strat

    def work():
        try:
            res, status = run_backtest(panel, strat, lim, rt.sectors, start, None, body.slippage_bps), "DONE"
        except Exception as e:
            res, status = {"error": f"{type(e).__name__}: {e}"}, "FAILED"
        finally:
            for n in strat:
                rt.testing.remove(n)
        with session() as s:
            r = s.get(BacktestResult, rid)
            r.status, r.result = status, res
    tasks.add_task(asyncio.to_thread, work)
    return {"id": rid}


@app.get("/api/backtests")
def backtests(_: User = Depends(user)):
    with session() as s:
        return [{"id": r.id, "created_at": r.created_at, "status": r.status, "request": {k: r.request[k] for k in ("sessions", "from", "to", "slippage_bps")}
                 | {"strategies": [r.request.get("titles", {}).get(n, n) for n in r.request["strategies"]], "capital": r.request["limits"]["capital"]}, "metrics": r.result.get("metrics")}
                for r in s.scalars(select(BacktestResult).order_by(BacktestResult.id.desc()).limit(25))]


@app.get("/api/backtests/{rid}")
def backtest_detail(rid: int, _: User = Depends(user)):
    with session() as s:
        r = s.get(BacktestResult, rid)
    if not r:
        raise HTTPException(404, "No such backtest")
    return _row(r)


# ---- settings and connections ------------------------------------------------------------

@app.get("/api/settings")
def settings(_: User = Depends(user)):
    with session() as s:
        conns = {c.provider: {"status": c.status, "detail": c.detail, "updated_at": c.updated_at} for c in s.scalars(select(BrokerConnection))}
        run = s.scalar(select(IngestRun).order_by(IngestRun.id.desc()))
    return {"limits": rt.limits().model_dump(), "connections": conns, "ai": get_setting("ai", AI_DEFAULT),
            "data": {"coverage": coverage(), "last_ingest": _row(run) if run else None}}


@app.put("/api/limits")
def put_limits(body: Limits, u: User = Depends(owner)):
    before = rt.limits().model_dump()
    put_setting("limits", body.model_dump())
    security.audit(u.username, "limits.update", changed={k: [before[k], v] for k, v in body.model_dump().items() if before[k] != v})
    return body


class Secrets(BaseModel):
    token: str = Field("", max_length=4000)
    api_key: str = Field("", max_length=4000)
    secret: str = Field("", max_length=4000)
    totp_secret: str = Field("", max_length=400)


@app.put("/api/credentials/{provider}", dependencies=[Depends(not_demo)])
async def put_credentials(provider: Literal["upstox", "groww", "ai"], body: Secrets, u: User = Depends(owner)):
    values = {k: v.strip() for k, v in body.model_dump().items() if v.strip()}
    if not values:
        raise HTTPException(422, "Nothing to save")
    security.save_secrets(provider, values)
    security.audit(u.username, "credentials.save", provider=provider)
    if provider == "upstox":
        await rt.set_token(values.get("token", ""))
    elif provider == "groww":
        groww["client"] = None
    return {"ok": True}


@app.delete("/api/credentials/{provider}")
async def delete_credentials(provider: Literal["upstox", "groww", "ai"], u: User = Depends(owner)):
    with session() as s:
        if row := s.get(BrokerConnection, provider):
            s.delete(row)
    if provider == "upstox":
        await rt.set_token("")
    elif provider == "groww":
        groww["client"] = None
    security.audit(u.username, "credentials.delete", provider=provider)
    return {"ok": True}


@app.post("/api/credentials/upstox/test", dependencies=[Depends(not_demo)])
async def test_upstox(_: User = Depends(owner)):
    try:
        q = await rt.client.quotes([rt.keys.get("RELIANCE", "NSE_EQ|INE002A01018")])
        security.set_status("upstox", "CONNECTED", f"Received {len(q)} quote")
        return {"ok": True, "detail": "Upstox accepted the token"}
    except MarketDataError as e:
        security.set_status("upstox", "ERROR", str(e))
        return {"ok": False, "detail": str(e)}


@app.get("/api/groww/account")
async def groww_account(_: User = Depends(user)):
    """Groww is the source of truth for real money. Failures are shown, never replaced with paper figures."""
    creds = security.load_secrets("groww")
    if not creds.get("api_key"):
        return {"connected": False, "error": None}
    if not groww["client"]:
        groww["client"] = GrowwClient(creds["api_key"], creds.get("secret", ""), creds.get("totp_secret", ""))
    c = groww["client"]
    try:
        funds = await c.funds()
        positions, holdings = await asyncio.gather(c.positions(), c.holdings())
    except GrowwError as e:
        security.set_status("groww", "ERROR", str(e))
        return {"connected": False, "error": str(e)}
    security.set_status("groww", "CONNECTED")
    alloc, avail = rt.limits().capital, funds["intraday_available"] or 0
    return {"connected": True, "funds": funds, "positions": positions, "holdings": holdings, "allocated": alloc, "allocation_covered": alloc <= avail}


@app.post("/api/ingest", dependencies=[Depends(not_demo)])
async def start_ingest(tasks: BackgroundTasks, _: User = Depends(owner)):
    if ingest.progress["running"]:
        raise HTTPException(409, "An update is already running")
    if rt.replay:
        raise HTTPException(409, "Stop the replay before updating data")
    tasks.add_task(rt.ingest)
    return {"ok": True}


class Universe(BaseModel):
    name: Literal["NIFTY 100", "NIFTY 200", "NIFTY LargeMidcap 250"]


@app.put("/api/universe", dependencies=[Depends(not_demo)])
async def set_universe(body: Universe, tasks: BackgroundTasks, u: User = Depends(owner)):
    if ingest.progress["running"]:
        raise HTTPException(409, "Wait for the current update to finish")
    if rt.replay or rt.engine:
        raise HTTPException(409, "Stop the replay or paper trading before changing the stock list")
    put_setting("universe", {"name": body.name})
    security.audit(u.username, "universe.set", name=body.name)
    tasks.add_task(rt.ingest)
    return {"ok": True}


@app.get("/api/costs")
def costs(_: User = Depends(user)):
    a = rt.limits()
    typical = a.capital * a.max_alloc_per_trade_pct / 100
    return {
        "trade": [{"value": v, "breakeven_pct": round(breakeven_pct(v), 3), "charges": round(order_costs("BUY", v)["total"] + order_costs("SELL", v)["total"], 2)}
                  for v in sorted({2000, 5000, 10000, 20000, 50000, 100000, typical})], "typical": typical,
        "running": [
            {"item": "QuantVolt", "cost": "₹0", "note": "Runs on your computer. No subscription or commission."},
            {"item": "Upstox market data", "cost": "₹0", "note": "Upstox lists its Analytics Token as free. Needs an Upstox account."},
            {"item": "NSE daily files", "cost": "₹0", "note": "Index membership and delivery volume."},
            {"item": "Groww account API", "cost": "₹0", "note": "Groww's Free Trial plan covers funds, positions and orders. No end date is stated."},
            {"item": "Groww market data", "cost": "₹499 + GST a month", "note": "Optional and not used here."},
            {"item": "Static IP for real orders", "cost": "About ₹300 to ₹1,000 a month", "note": "Groww's estimate for an internet provider. Only needed for live trading, which is not built."},
            {"item": "Local AI model", "cost": "₹0", "note": "Optional. Uses your computer's memory and power."},
            {"item": "Hosted AI model", "cost": "Set by the provider", "note": "Only if you add one. Facts from this terminal are sent to it."}]}


# ---- assistant ---------------------------------------------------------------------------

class AiSettings(BaseModel):
    provider: Literal["none", "ollama", "openai_compatible"]
    model: str = Field("", max_length=100)
    base_url: str = Field("", max_length=300, pattern=r"^(https?://.+)?$")
    fallback_model: str = Field("", max_length=100)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=400)


@app.put("/api/ai/settings", dependencies=[Depends(not_demo)])
def ai_settings(body: AiSettings, u: User = Depends(owner)):
    put_setting("ai", body.model_dump())
    security.audit(u.username, "ai.update", provider=body.provider, model=body.model)
    return body


@app.get("/api/ai/models")
async def ai_models(_: User = Depends(user)):
    return await ai.ollama_models()


@app.post("/api/ai/ask")
async def ask(body: Question, tasks: BackgroundTasks, _: User = Depends(user)):
    _need(rt.panel)
    facts = await asyncio.to_thread(rt.facts, body.question)
    cfg, job = get_setting("ai", AI_DEFAULT), None
    if cfg["provider"] != "none" and cfg["model"]:
        job = uuid.uuid4().hex
        while len(ai_jobs) > 50:
            ai_jobs.pop(next(iter(ai_jobs)))
        ai_jobs[job] = {"status": "RUNNING"}

        async def work():
            ai_jobs[job] = await ai.ask_model(body.question, facts, cfg)
        tasks.add_task(work)
    return {"answer": ai.rule_answer(body.question, facts), "as_of": facts["as_of"], "environment": facts["environment"], "job": job}


@app.get("/api/ai/jobs/{job}")
def ai_job(job: str, _: User = Depends(user)):
    return ai_jobs.get(job) or {"status": "FAILED", "error": "This answer has expired"}


# The built interface, when present, is served by this same process.
UI = ROOT / "frontend" / "out"
if UI.exists():
    app.mount("/", StaticFiles(directory=UI, html=True), name="ui")
