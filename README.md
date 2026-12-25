# QuantVolt

A local, free-to-run quantitative trading terminal for NSE equities. It scans the NIFTY 200, tests strategies on real history, replays past sessions and paper trades with simulated money.

https://github.com/user-attachments/assets/d2a6696b-34c6-4d30-9418-09c41c4e0504

Turn the sound on. The companies and prices are invented. [Full HD version](https://github.com/As-anonymus/quantvolt/raw/main/media/demo.mp4)

**It cannot place real orders.** It reads your Groww account and simulates everything else.

**No strategy here has shown a reliable profit.** All 14 built-in ones lost money after charges on real data. See [backtest results](docs/03-quant-and-ml.md#what-the-backtests-show) before you trust any signal. This is not investment advice.

## Features

- **Dashboard:** equity, drawdown, profit waterfall, sector allocation and a stock heat map
- **Replay:** trade any stored session again, candle by candle
- **Paper trading:** delayed prices with no account, or live prices with a free token
- **200 stocks:** follow the NIFTY 100, NIFTY 200 or NIFTY LargeMidcap 250
- **Scanner and markets:** ranked signals with reasons, market regime, breadth and sectors
- **Chart:** EMAs, VWAP, Bollinger bands, RSI, MACD, key levels and volume by price
- **Build your own strategy:** pick conditions from menus, with no code, and see how often they would have triggered
- **Strategy lab:** 14 built-in strategies, editable settings, and backtests with Groww's charges and held-back data
- **Risk engine:** 19 checks on every signal, daily limits and a kill switch
- **Assistant:** plain-English answers from your own recorded data, with an optional local AI model
- **Private:** runs on your computer, with broker keys encrypted

## Build your own strategy

1. Open **Strategy lab** and select **Create strategy**.
2. Start blank or from a template, and give it a name.
3. Pick conditions, such as "Price crosses above VWAP" or "Volume is at least 2x normal". There are 27.
4. For something more complex, stack up to 12 conditions and choose how many must match, such as any 4 of 5.
5. Set the stop, the target and the longest hold. **More options** has entry times, market conditions and a trailing stop.
6. Select **Save and test** to backtest it.

It stays off until you turn it on in the list. Every trade still has to pass the risk checks.

## Set up

### 1. Install two tools

| Tool | macOS | Windows and Linux |
|---|---|---|
| [uv](https://docs.astral.sh/uv/getting-started/installation/) (installs Python for you) | `brew install uv` | See the link |
| [Node.js](https://nodejs.org/en/download) 22 or newer | `brew install node` | See the link |

The scripts need a Bash shell. On Windows, use [WSL](https://learn.microsoft.com/windows/wsl/install).

### 2. Get the code

Select **Code** at the top of this page, copy the address, then:

```bash
git clone <the address you copied> quantvolt
cd quantvolt
```

### 3. Try the demo (optional)

```bash
./scripts/demo.sh
```

Open http://localhost:8001 and create any username and password. The companies and prices are invented, and nothing is downloaded except the app's own packages.

### 4. Start the real terminal

```bash
./scripts/start.sh
```

Open http://localhost:8000 and create the owner account. The first start downloads about six months of candles, which takes a few minutes. Press Ctrl+C to stop.

### 5. Connect accounts (optional)

Enter keys only under **Settings** in the terminal. Never put them in a file, a chat or this repository.

| Connection | Gives you | How |
|---|---|---|
| Upstox | Live paper trading | With an active Upstox account, open [Developer Apps](https://account.upstox.com/developer/apps#analytics), then **Analytics**, then **Generate Token** |
| Groww | A read-only view of your funds and holdings | On [Groww's API Keys page](https://groww.in/trade-api/api-keys), choose **Generate TOTP token** and copy the token and its secret |

### 6. Open it from your phone (optional)

Keep the terminal running at home and reach it over a private network instead of putting it on the internet:

1. Install [Tailscale](https://tailscale.com/download) on the computer and the phone, and sign in to the same account on both.
2. On the computer, run `tailscale serve --bg 8000`.
3. Open the `https://…ts.net` address it prints on your phone.

The computer must stay on. This setup is not yet tested. **Do not expose the real terminal to the public internet:** it holds broker keys, and Upstox allows personal use of its data only while it is not shown to others.

### If something goes wrong

| Problem | Fix |
|---|---|
| `Install uv first` or `Install Node.js` | Finish step 1, then open a new terminal window |
| `address already in use` | Another copy is running. Stop it, or start with `QT_PORT=8005 ./scripts/start.sh` |
| The Upstox page is blank | Your account or its NSE equity segment may not be active yet |
| Forgotten password | There is no reset. Stop the terminal and move the `data/` folder away to start fresh |

## Use

| Mode | Prices | Money | Needs |
|---|---|---|---|
| Analysis | Stored history, updated during the day | None | Nothing |
| Replay | A past session, candle by candle | Simulated | Nothing |
| Delayed paper | Today's 1-minute candles, 1–2 minutes old | Simulated | Nothing |
| Live paper | Live | Simulated | Free Upstox Analytics Token |
| Real money | – | Real | **Not built** |

Turn either paper mode on or off with the switches at the top of every page. Their results are kept apart.

Add the Upstox token and, optionally, Groww API keys under **Settings**. They are encrypted on this computer.

## Develop

```bash
cd backend && uv run pytest
```

For interface work, run `./scripts/start.sh` and, in `frontend/`, `npm run dev`, then open http://localhost:3000.

- Docker (configuration written, not yet built or tested): `docker compose up --build`
- Back up the database and its key: `./scripts/backup.sh`
- Restore: stop the terminal, then copy both files from a folder in `backups/` into `data/`
- After changing `qt/models.py`: `cd backend && PYTHONPATH=. uv run alembic revision --autogenerate -m "what changed"`

## Documents

1. [Product: requirements, priorities, market, metrics](docs/01-product.md)
2. [Architecture: system, data flow, database, API, security](docs/02-architecture.md)
3. [Quant and ML: strategies, regime, results, model roadmap](docs/03-quant-and-ml.md)
4. [Data and Groww feasibility](docs/04-data-and-groww.md)
5. [Risk specification](docs/05-risk.md)
6. [Interface](docs/06-interface.md)
7. [Roadmap, testing, operations](docs/07-roadmap-and-operations.md)
