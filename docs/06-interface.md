# Interface

**Principle:** you can always tell which money is on screen. The bar across the top and the name beside the logo change by environment: grey for analysis, blue for live paper, yellow for delayed paper, violet for replay. Red is reserved for live, which is not built.

```text
┌ environment colour ─────────────────────────────────────────────┐
│ Name  Dashboard Markets Scanner Chart Portfolio Lab Risk …      │
│ Environment   NIFTY  BANK NIFTY  VIX        data state   STOP   │
├─────────────────────────────────────────────────────────────────┤
│ Dashboard                       │ Chart                         │
│ Capital, result, trades strip   │ ┌ Candles, volume ┐ ┌ Watch ┐ │
│ ┌ Equity curve ───┐ ┌ Risk ──┐  │ │ by price, RSI,  │ │ list  │ │
│ ┌ Waterfall ┐ ┌ Sectors ┐ ┌ Heat│ │ MACD            │ ├ Signal┤ │
│ ┌ Positions, signals, closed ┐  │ ┌ Tester, trades ─┐ │ checks│ │
└─────────────────────────────────────────────────────────────────┘
```

Amber on warm black marks the name, the current page, active controls and neutral data. Every dashboard panel shows recorded data: before a session starts, the waterfall is replaced by sector moves and the equity curve by NIFTY 50.

| View | Answers |
|---|---|
| Dashboard | What is happening and how much risk is used? |
| Markets | What kind of market is this, and which sectors lead? |
| Scanner | Which stocks qualify, and why? |
| Chart | Where are the levels, signals and my trades? |
| Portfolio | What is open, what closed and why, and what does Groww hold? |
| Strategy lab | Does this rule survive charges and unseen data? |
| Risk | What are the limits, and why was a trade refused? |
| Assistant | Plain-language answers from recorded data |
| Settings | Connections, history, AI and costs |

**Conventions:** gains and losses always carry a sign or arrow as well as colour, and the pair passes a colour-blindness check. Times are IST. Money uses Indian digit grouping. Below 30 trades the win rate is marked as too few to judge. The layout works down to phone width.
