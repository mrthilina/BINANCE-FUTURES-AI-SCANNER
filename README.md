# USDT Perpetual Futures Paper Scanner

An experimental, **paper-only** multi-timeframe scanner using OKX's official public market-data API.

## Market data and scanner logic
- Reads live USDT-margined perpetual swap instruments and 24-hour quote-volume tickers from OKX.
- Filters for active USDT-settled perpetual contracts with at least 5,000,000 USDT 24-hour quote volume.
- Uses closed 15-minute candles as the setup trigger, with 1-hour and 4-hour EMA20/EMA50 trend alignment required.
- Calculates RSI, MACD histogram, relative volume and Wilder-style true-range ATR.
- Reads current funding rate and open interest from OKX public endpoints.
- Produces illustrative Entry Reference, Stop Loss and TP1/TP2/TP3 levels using 1.5 ATR initial risk.
- Generates an annotated PNG chart for every qualified signal, showing completed 15m candles, EMA20/EMA50, RSI, MACD histogram, Entry, Stop Loss and TP1/TP2/TP3.\n- Attaches up to 10 signal charts to the Gmail alert; all generated charts plus `signals.csv` and `scan_summary.txt` are uploaded as a GitHub Actions artifact.
- Distinguishes a clean NO TRADE result from an incomplete scan or API error.
- Can send email alerts when Gmail SMTP secrets are configured.

## Run
Open the repository's **Actions** tab, select **OKX USDT Perpetual Paper Scanner**, choose **Run workflow**, then open the run and download the `futures-scan-results` artifact.

The workflow is configured for every 15 minutes. GitHub scheduled workflows run from the repository's default branch, so the schedule will not become active until the reviewed changes are merged into that branch. GitHub-hosted scheduled runs can be delayed and are not a continuous 24/7 service.

## Email alerts
Configure these repository Actions secrets:
- `SMTP_USER`: Gmail address used to send alerts.
- `SMTP_APP_PASSWORD`: Google App Password (not the normal Gmail password).
- `ALERT_TO`: destination email address.

Do not put passwords or API keys in source code or commit them to the repository. The scanner uses only public OKX market-data endpoints and does not need exchange API credentials.

## API access note
The scanner uses OKX's documented public market-data endpoints for instruments, tickers, candles, funding rates and open interest. OKX states that public market data endpoints do not require authentication, but API services may still be subject to jurisdictional availability and terms. If the GitHub runner receives a regional HTTP 403/451 or another access error, the scan is marked FAILED; do not use a proxy or VPN to bypass regional restrictions. Use only an officially permitted service and hosting location.

An optional GitHub Actions repository variable named `OKX_API_BASE` can specify an official OKX API base URL if OKX documents one for the user's region. If unset, the scanner uses `https://www.okx.com`.

## Important limitations
- The scanner is rule-based experimental software, not a validated predictive AI system.
- A high score is not a probability of success and does not guarantee profit.
- No historical backtest or persistent paper portfolio has been implemented yet. Signal charts are visual summaries of the scanner's rules, not independent confirmation or proof of predictive accuracy. If chart generation fails for any candidate, the scan is marked PARTIAL.
- Email is optional; no Telegram or mobile push integration is implemented.
- GitHub Actions timing is not guaranteed to match candle close time.
- If some symbols fail during analysis, output is marked PARTIAL; a partial scan must not be interpreted as a clean NO TRADE result.
- No orders are ever placed. Never add trading permissions or exchange API secrets for this paper-only project.

Signals are experimental research outputs, not investment advice. Verify each candidate against an independent live chart and paper trade before considering any real-money use.
