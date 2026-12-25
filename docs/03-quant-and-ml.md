# Quant and ML

## What the backtests show

NIFTY 200 stocks, 119 sessions from early July to 24 December 2026 (20 earlier ones only warm up the indicators), ₹1,00,000 capital, default limits, Groww charges and 0.03% slippage each way. Each strategy ran alone.

| Strategy | Trades | Before charges | Charges | Net | Win rate | Profit factor | Net, last 30% |
|---|---|---|---|---|---|---|---|
| Mean reversion | 25 | +₹951 | ₹1,265 | −₹314 | 40.0% | 0.88 | −₹355 |
| Gap fade | 155 | +₹1,118 | ₹7,820 | −₹6,702 | 38.1% | 0.61 | −₹1,490 |
| False break | 309 | −₹6,141 | ₹15,173 | −₹21,314 | 34.6% | 0.37 | −₹7,590 |
| Gap and go | 388 | −₹10,679 | ₹18,929 | −₹29,607 | 31.7% | 0.42 | −₹8,594 |
| Late-day drift | 562 | −₹4,098 | ₹26,910 | −₹31,008 | 24.7% | 0.23 | −₹8,375 |
| Volume surge | 1,107 | +₹4,422 | ₹49,221 | −₹44,798 | 35.6% | 0.56 | −₹10,290 |
| Confluence | 1,048 | −₹1,074 | ₹47,455 | −₹48,529 | 32.4% | 0.50 | −₹8,056 |
| Market leader | 1,044 | −₹949 | ₹47,855 | −₹48,804 | 33.8% | 0.53 | −₹11,268 |
| Trend following | 1,004 | −₹4,867 | ₹45,344 | −₹50,211 | 31.3% | 0.41 | −₹10,844 |
| Breakout | 1,058 | −₹2,537 | ₹47,924 | −₹50,461 | 32.1% | 0.48 | −₹9,600 |
| Squeeze | 951 | −₹9,024 | ₹43,657 | −₹52,681 | 29.9% | 0.37 | −₹12,692 |
| Trend pullback | 975 | −₹11,522 | ₹44,172 | −₹55,695 | 28.8% | 0.34 | −₹16,384 |
| Momentum | 984 | −₹13,847 | ₹43,916 | −₹57,762 | 32.0% | 0.37 | −₹14,496 |
| VWAP cross | 989 | −₹17,398 | ₹44,679 | −₹62,077 | 29.9% | 0.33 | −₹15,656 |

**All fourteen lose money after charges. None is ready for real money.** Only three make anything before charges, and far less than the charges cost, at about ₹45 to ₹50 a trade. Mean reversion and gap fade lose least mainly because they trade least.

The last seven strategies were added on 25 December 2026. Their settings were fixed before any result was seen and were not tuned afterwards. An earlier NIFTY 100 run showed mean reversion up ₹979 on 9 trades. With 200 stocks and 25 trades that became a loss, which is why small samples are not trusted here.

Sensible next steps are fewer trades, longer holds and larger expected moves, each judged on data the change was not fitted to.

**Known biases:** the stock list is today's NIFTY 200, so past results are slightly flattered (survivorship). Only six months are covered. Five-minute candles hide the order of prices inside each candle.

## Strategies

All use 5-minute candles, fire once when a condition first becomes true, and score from −1 to 1. A score is rule strength, **not a probability**.

| Strategy | Fires when | Regimes |
|---|---|---|
| Momentum | 30-minute move, RSI, MACD, strength against NIFTY and volume agree; RSI not extreme | Trending, same direction |
| Trend following | EMA 9/20/50, Supertrend, VWAP side and swing structure align with ADX ≥ 25 | Trending, same direction |
| VWAP cross | Price crosses VWAP on 1.5x volume with EMA slope | Trending, or sideways |
| Breakout | Close beyond opening range, previous day or tight range, on 2x volume with a strong close | Trending, sideways, high volatility |
| Mean reversion | 2.2 standard deviations from average, RSI extreme, low ADX and a turning candle | Sideways, low volatility |
| Volume surge | 4x volume with money flow in the same direction | Trending, or sideways |
| Confluence | Weighted blend: momentum 25, trend 25, volume 20, breakout 15, regime 15 | Trending, same direction |
| Gap and go | Opens at least 0.8% away from yesterday's close, then breaks the opening range the same way by 10:45 | Trending, sideways, high volatility |
| Gap fade | Opens at least 0.8% away, then breaks the opening range back towards yesterday's close by 11:00 | Same direction, sideways, low volatility |
| Trend pullback | ADX ≥ 22 trend dips to its 20-bar average, then closes back beyond its 9-bar average | Trending, same direction |
| Squeeze | Closes outside a Bollinger band that was at most 0.65x its usual width, on 1.8x volume | Same direction, sideways, low volatility |
| False break | Breaks yesterday's or the opening range's edge, then closes back inside within six candles | Sideways, low volatility |
| Market leader | At least 1.5 points ahead of or behind NIFTY, with a new one-hour high or low | Trending, or sideways |
| Late-day drift | First half hour moved 0.5% and the day still holds 0.7% the same way, from 14:00 | Trending, or sideways |

**Shared exits:** stop at 3 ATR (at least 0.3%), target at 2 times risk, 180-minute limit, optional trailing stop. Mean reversion uses 1.5 times risk and 90 minutes, gap fade and false break 1.5 times and 120 minutes, and late-day drift 60 minutes.

### Strategies you build

**Create strategy** in the Strategy lab combines up to 12 of 27 ready-made conditions. A strategy is stored as data and never run as code.

- **Matching:** all conditions, or at least N of them. Trading both ways uses each condition's mirror image to sell. If both sides match equally, there is no trade.
- **Score:** the share of conditions met, scaled so that a full match is 0.7. That is close to where built-in strategies fire, so none crowds the others out.
- **Same path as the rest:** they fire once per new match, stay off in an uncertain market, and go through the same risk checks and charges.
- **History:** each backtest records the rules it used. A deleted strategy's internal name is never reused, so old and new results cannot mix.

Trying many combinations until one looks good usually finds luck. Judge a strategy on the held-back 30% and then on paper.

No strategy fires on a day that opens more than 12% from the previous close, because that is usually a demerger or similar event.

## Regime

Score = 55% index trend (NIFTY 65, BANK NIFTY 35) + 45% breadth (stocks above VWAP and above yesterday's close).

| Regime | Rule, in order |
|---|---|
| Uncertain | Before 09:30, missing data, or index and breadth strongly disagree. All strategies off |
| Strong bullish / bearish | Score beyond ±0.5 |
| High volatility | NIFTY's ATR at least 1.6x its typical level |
| Weak bullish / bearish | Score beyond ±0.2 |
| Low volatility | ATR at most 0.7x typical |
| Sideways | Everything else |

## ML roadmap (Phase 4, not built)

1. **Question:** given that a rule fired, will the trade clear its charges? This is narrower and more useful than predicting the next price.
2. **Labels:** target, stop or time limit first, after charges. Classes are up, down and sideways.
3. **Baselines:** always "no trade", then logistic regression.
4. **Challengers:** random forest, then LightGBM or XGBoost. LSTM, temporal convolution or transformers only if boosted trees clearly beat the baseline and more history is available.
5. **Validation:** walk-forward by date, with a one-day gap between training and test. Never shuffle rows.
6. **Calibration:** reliability curve and Brier score. A probability is shown only if it is calibrated on unseen data.
7. **Adoption gate:** beats the baseline after charges in at least 4 of 6 walk-forward windows, then 30 paper sessions.

The feature set, model_versions and predictions tables are ready for this work.
