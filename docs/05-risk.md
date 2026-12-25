# Risk specification

The risk engine decides whether a trade is allowed and how large it is. Strategies cannot override it, and every check is saved with the signal, including on approved trades.

## Limits

These defaults are starting values, not advice. All can be changed on the Risk page, within the ceilings.

| Limit | Default | Ceiling |
|---|---|---|
| Allocated capital | ₹1,00,000 (simulated) | – |
| One trade / one stock | 20% / 20% | 100% |
| One sector | 40% | 100% |
| Traded in a day | 200% of capital | 1,000% |
| Loss per trade at the stop, including charges | 0.5% | 3% |
| Daily loss | 2% | 10% |
| Fall from the day's high | 3% | 15% |
| Open positions / trades a day | 5 / 10 | 25 / 100 |
| Losses in a row | 4 | 20 |
| Share of a candle's volume | 5% | 20% |
| Average turnover per 5 minutes | at least ₹25 lakh | – |
| Reward per ₹1 risked, after charges | at least 1.0 | – |
| Entries / forced close | 09:30–14:30 / 15:00 | Close by 15:10 |

Leverage is never used: positions cannot exceed allocated capital.

## Position size

The smallest of: the loss budget divided by the distance to the stop (with charges included), the trade, stock, sector and daily caps, free funds, remaining daily loss room, and the volume share. If no whole share fits, there is no trade.

## Order of authority

```mermaid
flowchart TD
  A[Signal] --> B{Kill switch or halt?} -- yes --> X[Rejected, reason saved]
  B -- no --> C{Live data, inside hours?} -- no --> X
  C -- yes --> D{Daily limits left?} -- no --> X
  D -- yes --> E{Exposure, liquidity, stop, reward?} -- fail --> X
  E -- pass --> F[Quantity set] --> G[Limit order, never chased]
  G --> H{Daily loss or drawdown hit later?} -- yes --> I[Halt: cancel orders, close positions]
```

- **Halt:** automatic, ends the next trading day.
- **Kill switch:** manual, cancels waiting orders and blocks new ones. It survives restarts and stays on until you type RESUME. Open positions keep their stops and targets.

## What it cannot do

- A stop limits a normal loss, not a gap. Prices can jump past it.
- Stops run inside this app. If the app or connection stops during paper trading, exits wait until it returns. Live trading must therefore place exits at the broker.
- Broker reconciliation has nothing to reconcile until live orders exist.
