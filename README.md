# OKX USDT Perpetual Live Market Signal Scanner

A private-repository scanner that analyses **live OKX public market data** and sends at most one ranked signal per completed scan. It is designed for **manual execution by the user in OKX**: it does not place orders and does not need exchange API keys.

## What it checks
- Active USDT-settled perpetual swaps with at least 5,000,000 USDT estimated 24h quote volume.
- Completed 15m, 1h and 4h candles, plus BTC 1h/4h market-regime agreement.
- EMA20/50, RSI, MACD histogram, relative volume, ATR, funding rate and open interest.
- Recent public RSS headlines from CoinDesk, Cointelegraph and The Block. The risk filter is keyword-based, not AI sentiment or comprehensive news coverage.
- Open-interest/price change against the previous scheduled-run snapshot. The first run establishes a baseline.
- Entry reference, stop loss, TP1/TP2/TP3 and an annotated chart where chart generation succeeds.

## Signal and execution model
- **Live market data; manual order entry.** A signal is an analysis result, not an order. The user must independently verify the current OKX price, spread, liquidity, contract settings and risk before deciding whether to enter.
- The scanner never places, modifies or closes exchange orders. No OKX API credentials are used.
- It selects at most one highest-ranked candidate per scan. If no candidate meets every filter, it reports NO TRADE rather than forcing a setup.
- A score is not a win probability. This is an experimental rule-based scanner, not a validated predictive AI system. No accuracy, win rate or profit is guaranteed.
- If news feeds are unavailable, the output explicitly reports NEWS UNAVAILABLE; missing critical market data or an incomplete market scan prevents a market-wide best-pick claim.
- If chart rendering fails, a data-backed signal may be delivered without a chart and the missing chart is disclosed.

## Scheduled email and scan artifacts
The GitHub Actions workflow runs every 15 minutes (UTC), subject to GitHub schedule delays, and can also be started manually. Gmail notifications require these repository Actions secrets:
- `SMTP_USER`: Gmail sender address
- `SMTP_APP_PASSWORD`: Google App Password
- `ALERT_TO`: destination address

Each run uploads a **private GitHub Actions artifact** containing the mobile dashboard files, scan summary, CSV and available charts. Download it from the successful workflow run while signed into GitHub. Artifacts are retained for 7 days.

## Dashboard hosting and repository privacy
The source repository remains private. GitHub Pages deployment has deliberately been removed because Pages is not enabled for this private repository/account, and enabling a public deployment would risk exposing dashboard data. The dashboard is currently packaged as a private Actions artifact, not published at a public URL. A persistent hosted URL requires a separately connected hosting account with private-repository deployment and appropriate access controls; do not make this repository public just to enable Pages.

## Historical testing and limitations
The separate `backtest.py` is an approximate historical test. It does not replay historical funding, open-interest snapshots or news and must not be treated as proof of live performance. Scheduled scans may be delayed or fail. Always check the live OKX order book and define your own position size and loss limit.

## Run manually
Open the private repository's Actions tab, select **OKX USDT Perpetual Live Market Signal Scanner**, then choose **Run workflow**. Download the private dashboard/scan artifact from that run to inspect its output.
