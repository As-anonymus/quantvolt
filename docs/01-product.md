# Product

## Requirements

**Who it is for:** one person trading their own Groww account from their own computer.

**Core promise:** see whether an intraday idea survives real charges before risking money on it.

| Need | Where it is met |
|---|---|
| Know the market's condition | Regime, breadth and sectors, recomputed on each 5-minute candle |
| Find candidates | Scanner over the NIFTY 200 with entry, stop, target and evidence |
| Know if a rule works | Backtest with Groww charges, slippage and a held-back final 30% |
| Practise without money | Replay of past sessions; paper trading on live prices |
| Never exceed a loss limit unknowingly | Independent risk engine, trading halt, kill switch |
| Understand a decision | Every signal stores its reasons and all risk checks |
| Pay nothing for the app | Runs locally on free data |

**Out of scope:** guaranteed returns, pooled or managed money, signals for other people, derivatives.

**Rules that do not bend:** no trade on stale data; no silent switch between live and simulated data; no figure shown without its environment; the AI layer can never trade.

## Priorities

| Priority | Feature | Status |
|---|---|---|
| Must | History, validation, indicators, 14 strategies, a no-code strategy builder, regime, scanner | Built |
| Must | Costs, risk engine, backtest, replay, paper trading, kill switch | Built; paper not yet run against a live market |
| Must | Terminal interface, sign-in, audit trail | Built |
| Should | Groww funds, positions and holdings (read-only) | Built |
| Should | Optional local AI explanations | Built; not yet run against a real model |
| Next | ML models and calibrated probabilities | Phase 4 |
| Later | Live orders | Phase 5, only after the gates in [the roadmap](07-roadmap-and-operations.md) |

## Market and launch

- **Customer:** first, the owner. Possible later groups are active retail traders, algorithm developers and quant hobbyists.
- **Difference:** charges and failed tests are shown as prominently as wins. Everything runs locally, and the same engine drives backtest, replay and paper trading.
- **Alternatives (from general knowledge, not a fresh survey):** Streak and Tradetron (hosted, no-code strategies), TradingView (charting and scripts), broker terminals (execution), Backtrader and similar libraries (code only).
- **Launch:** personal use, then open source if it proves useful. Channels would be GitHub, trading-developer communities and written backtest studies.
- **Pricing hypothesis:** the app stays free. Paid analytics or hosting is a separate product decision, and offering signals or execution to others changes the legal position.

## Success measures

| Area | Measure | Target |
|---|---|---|
| Data | Missing candles in the last 60 sessions | Under 0.1% |
| Data | Price age during market hours | Under 15 seconds |
| Signals | Candle close to decision | Under 30 seconds |
| Trading | Profit factor after charges, held-back period | Over 1.2 on at least 100 trades |
| Trading | Paper result against backtest of the same days | Within 20% |
| Product | Strategies tested; paper sessions completed | Tracked separately from profit |
