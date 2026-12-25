# Roadmap, testing and operations

## Roadmap

| Phase | Content | Status |
|---|---|---|
| 1 | Data, charts, sign-in, dashboard, Groww read access | Built |
| 2 | Strategies, regime, scanner | Built |
| 3 | Backtest, replay, paper trading, risk, analytics | Built; needs live-market sessions |
| 4 | ML models with calibrated probabilities | Next, see [ML roadmap](03-quant-and-ml.md#ml-roadmap-phase-4-not-built) |
| 5 | Live orders through Groww | Blocked by the gates below |

### Gates before any live order

- [ ] One strategy has a profit factor over 1.2 after charges on at least 100 held-back trades
- [ ] 30 live-price paper sessions (delayed sessions do not count), with results within 20% of a backtest of the same days
- [ ] Static IP registered with Groww
- [ ] Exits placed at the broker (OCO) and tested, so a crash cannot leave a position unprotected
- [ ] Positions reconciled with Groww at start-up, after every fill and every minute; any mismatch stops trading
- [ ] Partial fills, rejections, timeouts and duplicate requests tested with the smallest possible order
- [ ] Every order shown and approved by you at first
- [ ] You have checked the exchange and broker rules that apply to you

## Testing

Run `cd backend && uv run pytest`. The tests use a temporary database and never contact the internet.

| Risk | How it is tested |
|---|---|
| Seeing the future | Features, signals, scanner and whole backtests give identical results when later data is removed |
| Backtest differs from trading | A replayed day must match a backtest of that day trade for trade |
| Wrong charges or metrics | Compared with hand calculations |
| Limits bypassed | Each limit has its own test that it alone blocks a trade |
| Trading on old prices | Live paper refuses delayed quotes; delayed paper cannot fill on a candle that began before the signal |
| Lost state | Engine and paper session resume after a restart |
| Leaked secrets | Encrypted at rest; API responses searched for saved values |

**Not yet tested against the real thing:** same-day candles arriving during market hours, Upstox quotes with a token, a full live paper session, an AI model, the Docker image and PostgreSQL. There are no automated interface tests; the views were checked by hand.

## Operations

- **Updates:** history updates when the app starts and is behind, or from Settings.
- **Keep it running:** paper trading needs the app open and the computer awake from 09:15 to 15:30.
- **Logs:** one JSON line per event on standard output.
- **Monitoring:** the header shows data state. Alerts cover stale prices, lost connections, halts and failed updates.
- **Backups:** `./scripts/backup.sh` keeps the newest 14. Each contains the encryption key, so store them privately. To automate it, run it daily from cron.
- **Notifications:** in-app only. Every alert goes through one table, so Telegram or email can read from there later.

## Risk checklist

| Risk | Handling |
|---|---|
| Strategies have no edge | Shown plainly in the lab; live trading blocked by the gates |
| Upstox changes its free access | One provider file to replace; Groww data is the paid fallback |
| Market timings change again | One function, `continuous_end`, holds the dates |
| Index membership changes | List refreshes on each update; stocks that leave are dropped and their candles kept. An incomplete list is refused |
| Computer sleeps or loses connection | Trades blocked on stale data; paper session resumes |
| Extended results look good by chance | Held-back period, trade-count warnings, no automatic tuning |
