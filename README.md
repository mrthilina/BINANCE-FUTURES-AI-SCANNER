# Binance USDⓈ-M Futures Liquidity Sweep Scanner

A public-data research scanner for Binance USDⓈ-M USDT perpetual contracts. It does **not** connect to a trading account, request API keys, or place/cancel orders. Every signal is for manual review only.

## Primary strategy

The scanner uses one primary setup, not an EMA/RSI/MACD crossover:

1. **Higher-timeframe structure:** 1H and 4H market structure must agree (higher highs + higher lows for LONG; lower highs + lower lows for SHORT).
2. **Liquidity level:** previous completed daily high/low (PDH/PDL), or the completed UTC 00:00–08:00 Asia session high/low.
3. **Sweep:** price wicks beyond the selected liquidity level and the completed candle closes back inside.
4. **MSS / CHoCH:** a later completed 5m or 15m candle closes through the relevant prior swing level.
5. **Retest:** a subsequent completed candle retests the broken structure level and closes in the intended direction.
6. **Risk plan:** entry is the retest candle close; stop is beyond the sweep wick with a small ATR/price buffer; target is exactly 2R from the actual entry-to-stop distance.

EMA, RSI and MACD are not primary entry conditions. Funding and open interest are supplementary context when available. The scanner selects at most one freshest qualifying setup. If market coverage is incomplete, it withholds a market-wide best signal rather than presenting a partial scan as complete.

## Market universe and schedule

- Source: Binance USDⓈ-M Futures public REST endpoints.
- Eligible contracts: active, trading, USDT-quoted perpetual contracts.
- Liquidity filter: at least 10,000,000 USDT 24h quote volume. This avoids illiquid markets; it is not every listed contract regardless of volume.
- GitHub Actions runs the server-side scan every 15 minutes (UTC), subject to GitHub scheduling delays, and can be started manually.
- Each server scan publishes its JSON, trade history and chart images as a short-lived workflow artifact. A separate Pages workflow overlays that artifact onto the site and then dispatches push alerts. Scan results are not committed to `main`, avoiding a Vercel deployment on every 15-minute scan.
- The dashboard also performs its own browser scan while open. Browser timers may be throttled or paused when the tab/app is suspended or closed; the scheduled server scan is the background source.

## Dashboard

GitHub Pages dashboard:

https://mrthilina.github.io/BINANCE-FUTURES-AI-SCANNER/

The repository is **public**, so never commit credentials, private user data, API keys, VAPID private keys, or mail passwords. Runtime credentials belong only in GitHub Actions Secrets or Vercel Environment Variables.

## Notifications

Background push notifications require all of the following:
- A Vercel deployment serving the `web/api/push` functions and `web/lib/push-store.js` (configure the Vercel project root as `web`).
- Vercel environment variables: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, and `BLOB_READ_WRITE_TOKEN`.
- GitHub Actions authenticates to the push endpoint using its signed OIDC identity; no shared API secret is required.
- The user must subscribe the device using **Enable Signal Alerts**. On iPhone, install the site from Safari using Share → Add to Home Screen, then open the installed web app and grant notification permission.

Optional email alerts require GitHub Actions Secrets:
- `SMTP_USER`
- `SMTP_APP_PASSWORD`
- `ALERT_TO`

A missing or misconfigured notification service means no push/email delivery; the scan JSON still records the market result. Binance may return HTTP 451 when its API is unavailable from a runner or device region. In that case the scan is marked unavailable; the project does not use proxies or VPNs to bypass regional restrictions.

## Historical simulation

The **Binance USD-M Futures Historical Backtest** workflow can be run manually and is scheduled weekly. It replays the 15m version of the same sweep → MSS/CHoCH → retest setup with 1H/4H structure alignment. It tests only the top 10 eligible symbols by current 24h volume, over an approximate 30-day window.

The simulation uses next-candle-open entry, estimated fees and fixed slippage, and assumes stop-loss first when a single OHLC candle touches both stop and target. Historical funding, open interest, news, 5m entries, order-book spread, partial fills, and portfolio concurrency are not replayed. It is not a verified trading track record and does not predict future results.

## Android build

The **Build Binance Futures AI Android APK** workflow packages the web dashboard with Capacitor and uploads a debug APK as a GitHub Actions artifact. A debug APK is for testing and is not a Play Store release.

## Validation

The **Validate Futures Scanner and Dashboard** workflow compiles the Python modules, runs unit tests, checks JavaScript syntax, and validates dashboard assets and JSON files.

## Risk notice

This is an experimental rules-based scanner, not a validated predictive AI system. No win rate, accuracy, or profit is guaranteed. Signals are reference levels, not guaranteed fills. Leverage increases liquidation risk; do not rely on the scanner as a substitute for independent checks or risk management. Paper-trade and independently backtest before considering live trading.
