# BINANCE-FUTURES-AI-SCANNER

An experimental, **paper-only** Binance USD-M Futures market scanner.

## Current prototype
- Discovers active USDT-margined perpetual futures symbols.
- Analyzes symbols with 24-hour quote volume of at least 1,000,000 USDT using closed 15-minute candles.
- Uses EMA20/EMA50 trend, MACD histogram, RSI and relative volume to score candidate LONG/SHORT setups.
- Calculates illustrative ATR-based Entry, Stop Loss and TP1/TP2/TP3 levels.
- Reads recent CoinDesk and Cointelegraph RSS headlines and prints a basic keyword score as broad market context.
- Saves `signals.csv` and `scan_summary.txt` as a GitHub Actions artifact.

## Run
Open the repository's **Actions** tab, select **Binance Futures Paper Scanner**, choose **Run workflow**, then open the run and download the `futures-scan-results` artifact.

The workflow is scheduled every 30 minutes. GitHub scheduled runs can be delayed; this is not a continuous 24/7 server.

## Important limitations
- This is a rule-based prototype, not a validated predictive AI system.
- The headline keyword score is broad context only; it is not yet a symbol-specific news model and does not change the signal score.
- The scanner discovers all eligible USDT perpetual symbols but analyzes only those meeting the minimum 24-hour quote-volume threshold.
- No backtest, persistent paper portfolio, trade execution, or push notifications are implemented yet.
- No Binance API key is used. No orders are sent. Never add trading permissions or API secrets for this paper-only prototype.

Signals are experimental research outputs, not financial advice. Verify independently and paper-test before considering any real-money use.
