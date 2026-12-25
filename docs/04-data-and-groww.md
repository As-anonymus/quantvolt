# Data and Groww feasibility

Checked on 25 December 2026. Re-check prices and limits before relying on them.

## Groww API

| Capability | Official API | Used here |
|---|---|---|
| Sign-in by API key and secret (approved daily) or TOTP | Yes | Yes |
| Funds, positions, holdings, order list | Yes | Yes, read-only |
| Place, modify, cancel orders; status; trades | Yes | No (Phase 5) |
| Idempotency key (`order_reference_id`, 8–20 characters) | Yes | No (Phase 5) |
| OCO exits for intraday equity | Yes | No (Phase 5) |
| Live prices, historical candles | Paid: ₹499 + GST a month | No; Upstox instead |

- Groww's [plan page](https://groww.in/blog/api-trading-on-groww) lists a ₹0 plan covering everything except live and backtesting data. It does not say how long that lasts. Its [API page](https://groww.in/trade-api) mentions only the ₹499 price.
- API orders need a [registered static IP](https://groww.in/blog/static-ip-api-trading-setup). Groww estimates ₹300 to ₹1,000 a month from an internet provider. Whether reading funds also needs one is not documented.
- Documented limits: 10 orders a second and 250 a minute; 20 account requests a second and 500 a minute; 150 token requests a day.
- Groww's pages disagree on the TOTP flow's daily approval, the intraday history window and the order-list page size. Test each before depending on it.
- Groww's instrument file has an `is_intraday` column that is 0 for every stock, so it cannot be used to check intraday eligibility.

## Market data

| Source | Kind | Cost | Role |
|---|---|---|---|
| Upstox candles | Historical and same-day; minutes since January 2022 | ₹0 | Main history. Worked without a token when tested, though the docs show one. Same-day candles also drive delayed paper trading |
| Upstox quotes | Live, with depth | ₹0 with an [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) | Live paper trading |
| NSE daily files | End of day | ₹0 | Index membership, sectors, delivery volume |
| Groww market data | Live and historical | ₹499 + GST a month | Not used |
| Yahoo Finance | Unofficial | ₹0 | Not used; 63 of 4,501 test candles were blank |
| NSE website | Not an API | – | Not used; scraping is excluded |

If Upstox starts requiring a token for candles, the same free Analytics Token covers it.

## Accuracy checks

- **Why not 500 stocks:** Upstox allows 2,000 requests per half hour and each stock needs one per 5-minute candle, so 500 would need about 3,000. The largest list offered is 250.
- All NIFTY 100 stocks' open, high, low and close for 24 December 2026 match NSE's own report exactly.
- 1.04 million 5-minute candles loaded with no gaps inside sessions.
- NSE changed its closing auction on 3 August and 7 December 2026. The session end is date-dependent and auction prints are excluded.
- Splits appear already adjusted in Upstox data. Demergers are not (for example Vedanta, 30 April 2026), so charts show a false fall there.

## States shown to the user

| State | Meaning | Can it open a trade? |
|---|---|---|
| Live | Last trade within 15 seconds | Yes, simulated |
| Delayed | Up to 2 minutes old | Only in delayed paper trading, simulated |
| Stale | Older | No |
| Market closed | Stored history | No |
| Historical | Replay clock | Only inside the replay |
