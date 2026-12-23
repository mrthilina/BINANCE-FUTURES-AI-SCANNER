# OKX USDT Perpetual Live Market Signal Scanner

A private-repository scanner that analyses live OKX public market data and publishes a public-safe dashboard snapshot. Signals are for **manual review and manual order entry only**. The scanner never sends exchange orders and does not use OKX API credentials.

## Live market scan

The GitHub Actions scanner runs every 15 minutes (UTC), subject to GitHub scheduling delays, and can be started manually. It reviews active USDT-settled perpetual swaps with at least 5,000,000 USDT estimated 24h quote volume, completed 15m/1h/4h candles, BTC regime, EMA20/50, RSI, MACD, volume, ATR, funding, open interest and recent public RSS headlines.

The open-interest trend requires a prior scheduled snapshot; the first scan establishes the baseline. News filtering uses headline keywords, not AI sentiment or complete news coverage. If news is unavailable, the dashboard discloses this. If a scan fails, the public dashboard is updated to FAILED and any previous signal is withheld rather than shown as current.

At most one highest-ranked qualifying setup is selected. If no setup meets every filter, it shows NO TRADE. A score is not a win probability. This is an experimental rules-based research tool, not a validated predictive system. No win rate or profit is guaranteed. Entry values are reference prices, not guaranteed fills. Verify current OKX order book, spread, funding, contract rules and risk before deciding to trade.

## Public dashboard and repository privacy

The production dashboard is hosted on Vercel at:

https://binance-futures-ai-scanner-mrthilina.vercel.app

The GitHub source repository remains private. The public website exposes only the static dashboard files, public-safe latest scan JSON and generated chart images; it does not expose repository source code or GitHub Actions secrets. Do not put credentials, personal information or API keys in the public dashboard payload.

After each scanner run, GitHub Actions commits only `web/data/latest.json` and `web/charts/` to the private repository. Vercel redeploys the static site from the private GitHub connection. Those generated-data commits are excluded from triggering another scanner run, avoiding a loop. The dashboard refreshes its data periodically in the browser.

Email notifications require repository Actions secrets:
- `SMTP_USER`: Gmail sender address
- `SMTP_APP_PASSWORD`: Google App Password
- `ALERT_TO`: destination address

## Separate historical performance test

Historical testing is separate from the live signal workflow and displayed at:

https://binance-futures-ai-scanner-mrthilina.vercel.app/performance.html

The `OKX Separate Historical Performance Test` workflow can be run manually and is scheduled weekly. It publishes a separate report and stores the full trade CSV as a private GitHub Actions artifact. The current backtest is an approximate 30-day, small-universe price/volume proxy; it does not reproduce historical funding, open-interest changes or news, and it does not model concurrent capital allocation. Its sequential compounded return and drawdown are illustrative only, not a realistic portfolio track record or evidence of future performance.

## Manual controls

- Live scan: GitHub repository → Actions → **OKX USDT Perpetual Live Market Signal Scanner** → Run workflow.
- Historical test: GitHub repository → Actions → **OKX Separate Historical Performance Test** → Run workflow.
- Repository visibility should remain **Private**. The Vercel site is intentionally public by link; the GitHub source is not.

