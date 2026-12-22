# USDT Perpetual Futures Paper Scanner

Experimental paper-only scanner using OKX public market data. It never places orders.

## Live scanner
- Scans active USDT-settled perpetual swaps with at least 5,000,000 USDT estimated 24h quote volume.
- Requires completed 15m, 1h and 4h trend alignment, plus BTC 1h/4h market-regime agreement.
- Uses EMA20/50, RSI, MACD histogram, relative volume, ATR and funding rate.
- Requires relative volume >=1.5x and score >=8/9; selects at most one highest-ranked candidate per scan.
- Fetches recent public RSS headlines from CoinDesk, Cointelegraph and The Block. A keyword-based risk filter can block a candidate on severe negative headlines. This is not an AI model or guaranteed news coverage.
- Compares current open interest and price with the prior scheduled-run snapshot. It requires OI expansion with price-direction confirmation. The first run waits for a baseline.
- Generates an annotated chart and compact HTML email with Entry, Stop Loss, TP1/TP2/TP3, trends, RSI, volume, OI and relevant headlines.
- News is optional: if RSS sources are unavailable, the email/dashboard explicitly marks NEWS UNAVAILABLE while all mandatory market-data, BTC-regime, timeframe, funding, open-interest, and risk checks remain required. Severe negative matched headlines still block a candidate when news is available.\n- Chart rendering is optional: a qualified data-backed signal can still be sent as text if chart generation fails; the missing chart is disclosed. Missing core market data or an incomplete universe still prevents a market-wide best-pick claim.

## Scheduled email
The live scanner workflow is configured for every 15 minutes (UTC). On successful scans it also deploys the mobile dashboard. It sends email when Gmail Actions secrets are configured:
- SMTP_USER: Gmail sender address
- SMTP_APP_PASSWORD: Google App Password
- ALERT_TO: destination address

GitHub-hosted scheduled workflows run from the repository default branch. Therefore this schedule becomes active only after the reviewed pull request is merged into the default branch. Schedules can be delayed by GitHub and are not a guaranteed real-time or 24/7 alert service. A run cannot send a valid signal if market/news data is unavailable.

## Historical backtest
The backtest implementation lives in backtest.py. It fetches up to 30 days of completed 15m candles for the top five liquid USDT perpetuals and tests the price/volume multi-timeframe core with conservative same-candle stop-first handling. It estimates fees and slippage and reports trade count, win rate, compounded return and max drawdown.

The backtest is an approximation, not an exact replay of the live scanner: historical OI snapshots, funding history and historical news are not included. It has a separate daily workflow and can also be run manually from Actions. Treat a small-sample win rate as descriptive only, not predictive.

## Run manually
Open Actions:
- Select OKX USDT Perpetual Paper Scanner and choose Run workflow for a live scan.
- Select Daily Futures Historical Backtest and choose Run workflow for the historical test.
- Download the corresponding artifacts to inspect CSV/JSON reports and charts.

## API and safety
The scanner uses OKX public endpoints and does not need exchange API credentials or trading permissions. If a runner receives HTTP 403/451 or another access error, it marks the scan failed; it does not bypass regional restrictions.

A score is not a win probability. No accuracy, win rate or profit is guaranteed. Keep this project in paper mode and independently verify results before considering any real-money use.