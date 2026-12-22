# BINANCE-FUTURES-AI-SCANNER

An experimental, **paper-only** Binance USD-M Futures market scanner.

## Scanner logic
- Discovers active USDT-margined perpetual futures symbols.
- Filters for at least 5,000,000 USDT 24-hour quote volume.
- Uses closed 15-minute candles as the setup trigger, with 1-hour and 4-hour EMA20/EMA50 trend alignment required.
- Calculates RSI, MACD histogram, relative volume and Wilder-style true-range ATR.
- Reads current funding rate and open interest as market context.
- Produces illustrative Entry Reference, Stop Loss and TP1/TP2/TP3 levels using 1.5 ATR initial risk.
- Requires a high rule score and aligned trends; if no setup qualifies, it reports NO TRADE.
- Saves `signals.csv` and `scan_summary.txt` as a GitHub Actions artifact.
- Distinguishes a clean NO TRADE result from a partial scan with per-symbol data/API errors.
- Can send email alerts when Gmail SMTP secrets are configured.

## Run
Open the repository's **Actions** tab, select **Binance Futures Paper Scanner**, choose **Run workflow**, then open the run and download the `futures-scan-results` artifact.

The workflow is configured for every 15 minutes. GitHub scheduled workflows run from the repository's default branch, so this schedule will not become active until the reviewed changes are merged into that branch. GitHub-hosted scheduled runs can be delayed and are not a continuous 24/7 service.

## Email alerts
Configure these repository Actions secrets:
- `SMTP_USER`: Gmail address used to send alerts.
- `SMTP_APP_PASSWORD`: Google App Password (not the normal Gmail password).
- `ALERT_TO`: destination email address.

Do not put passwords or API keys in source code or commit them to the repository. This scanner does not need a Binance API key.

## Market-data access note
The default endpoint is Binance's official USD-M Futures API: `https://fapi.binance.com`. If a GitHub-hosted runner receives HTTP 451, the request is being blocked based on the runner's request location or route. That does not prove the user's own Binance account is restricted. Do not use proxies or VPNs to bypass regional restrictions. Run only from a hosting/data-access location that is officially permitted for the user and service.

An optional GitHub Actions repository variable named `BINANCE_FAPI_BASE` can set an officially supported endpoint if Binance provides one for the user's region. If the variable is unset or empty, the scanner safely falls back to the official default endpoint.

## Important limitations
- This is a rule-based experimental scanner, not a validated predictive AI system.
- A high score is not a probability of success and does not guarantee profit.
- No historical backtest or persistent paper portfolio has been implemented yet.
- No push notification service or mobile app integration is implemented; email is optional.
- GitHub Actions timing is not guaranteed to match candle close time.
- If some symbols fail during analysis, the output is marked PARTIAL; a partial scan must not be interpreted as a clean NO TRADE result.
- No orders are ever placed. Never add trading permissions or Binance API secrets for this paper-only project.

Signals are experimental research outputs, not investment advice. Validate every setup with independent chart review and paper trading before considering any real-money use.
