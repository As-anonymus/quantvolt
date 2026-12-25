# Architecture

One Python process serves the API and the built interface. SQLite holds everything. Modules are separated by imports, not by network calls.

```mermaid
flowchart LR
  UI[Next.js terminal] <-->|REST, WebSocket| API[FastAPI: auth, validation, audit]
  API --> RT[Runtime: clock, modes, live loop]
  UP[Upstox: candles, quotes] --> ING[Ingestion and validation] --> DB[(SQLite)]
  NSE[NSE daily files] --> ING
  UP -->|quotes| RT
  DB --> F[Features and regime] --> S[Strategies] --> E[Trading engine]
  E <--> R[Risk engine]
  E --> REC[Recorder] --> DB
  RT --> E
  G[Groww: read-only account] --> API
  DB --> AI[Optional AI explanations] --> API
```

## Component rules

| Module | May not |
|---|---|
| `quant/` strategies | Know about capital, orders or limits |
| `trading/risk.py` | Import strategies, brokers or the database |
| `trading/engine.py` | Reach a real broker |
| `providers/groww.py` | Place, change or cancel orders; a test enforces this |
| `ai.py` | Be imported by anything in `quant/` or `trading/` |

## Folders

```text
backend/qt/
  market.py       NSE sessions, candle validation, freshness
  ingest.py       universe, history, delivery data, split detection
  candles.py      candle storage
  providers/      upstox.py, nse.py, groww.py
  quant/          indicators, features, regime, strategies, custom (user-built), scan, views
  trading/        costs, risk, engine, backtest, recorder, metrics
  runtime.py      modes, replay, live loop
  ai.py           model providers, grounding check, built-in answers
  security.py     passwords, sessions, encryption, audit
  api.py          routes and WebSocket
backend/migrations/   database versions
backend/tests/        tests
frontend/             views, components, lib
```

## Data flow

1. Ingestion downloads 5-minute and daily candles and converts times to IST sessions.
2. Validation removes duplicates, impossible bars and closing-auction prints, and counts missing candles.
3. If the feed restates stored prices by more than 2%, as after a split, that stock's history is downloaded again.
4. Features are computed once per stock. Every value at a candle uses only that candle and earlier ones; tests prove it by truncating history.
5. During market hours quotes arrive every 2 seconds and new 5-minute candles about 8 seconds after each close.

Upstox also offers a WebSocket feed. One REST request already covers every instrument (up to 253) every 2 seconds within the rate limits, so the WebSocket feed is left for when faster exits are needed.

## Trading flow

```mermaid
sequenceDiagram
  participant S as Strategies
  participant E as Engine
  participant R as Risk engine
  participant D as Database
  S->>E: Candidate, when a candle closes
  E->>R: Plan with stop and target
  R-->>E: Quantity, or rejection with every check
  E->>D: Signal and decision
  Note over E: Order waits for the NEXT price
  E->>E: Fill at limit or better, else expire after 10 minutes
  E->>E: Exit on stop, target, time limit, 15:00 or risk halt
  E->>D: Order, execution, trade and equity in one transaction
```

Fill assumptions lean against the strategy: slippage on entries and stops, stop assumed first when a candle touches both stop and target, gaps fill at the worse price, and fills are capped at 5% of candle volume.

### Delayed paper trading

Upstox's same-day 1-minute candles need no token today, so this mode uses them in place of live quotes.

1. Signals come from the same 5-minute candles as live paper trading.
2. About 6 seconds after each minute closes, the app downloads 1-minute candles only for stocks with an order or position.
3. An order can fill only on a candle that **began after** its signal. A candle still forming is ignored.
4. Every candle is processed once and in order. If a download fails, the missed candles are applied next time.
5. After 5 minutes without a new candle, an alert says stops cannot be checked.

Fills and exits are recorded 1–2 minutes late, and a stop is only noticed after its candle closes. The risk engine accepts delayed prices in this mode alone.

## Database

| Group | Tables |
|---|---|
| Access | users, auth_sessions, broker_connections (encrypted), settings, audit_logs |
| Market | instruments, candles, delivery_stats, ingest_runs, market_snapshots |
| Trading | trading_runs → signals → orders → executions; trades, positions, portfolio_snapshots |
| Research | strategy_configs, backtest_results, model_versions, predictions (reserved for Phase 4) |
| Oversight | risk_events, notifications |

- Each trade links to its order, and each order to the signal and risk checks that produced it.
- Every run belongs to one environment: REPLAY, DELAYED, PAPER or (reserved) LIVE. The app never adds them together.
- `orders` is unique on run and client ID, which prevents duplicates.
- Definitions are in `backend/qt/models.py`. PostgreSQL is possible through `QT_DATABASE_URL` but is untested and needs a driver added.

## API

The running server documents every route at `/api/docs`.

| Area | Routes |
|---|---|
| Access | `/api/auth/{me,setup,login,logout}` |
| State | `/ws`, `/api/state`, `/api/market`, `/api/opportunities`, `/api/candles/{symbol}` |
| Control | `/api/mode`, `/api/replay`, `/api/kill`, `/api/resume`, `/api/positions/{symbol}/exit` |
| Records | `/api/{signals,orders,trades,equity,runs,performance,notifications,audit}` |
| Research | `/api/strategies`, `/api/strategy-builder`, `/api/backtests` |
| Setup | `/api/{settings,limits,credentials,ingest,costs}`, `/api/groww/account`, `/api/ai/*` |

## Security

- Listens on this computer only by default.
- Passwords use scrypt. Session tokens are random, stored hashed, and sent in HTTP-only, same-site cookies.
- Broker keys are encrypted with a key in `data/secret.key`, readable only by your user account. Anyone with both that file and the database can read the keys, so protect backups.
- Saved keys are never returned by the API. The Groww password and OTPs are never requested.
- Every write needs a custom header as well as the cookie, which blocks cross-site requests. Logins are limited to 5 a minute.
- Owner and viewer roles are enforced, but only the owner account can be created today.
- Serving beyond this computer requires HTTPS and `QT_COOKIE_SECURE=true`.
