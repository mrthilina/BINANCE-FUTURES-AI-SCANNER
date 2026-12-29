"""Daily BTC/USDT USDⓈ-M Futures context report; no order placement."""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import scanner as s

SYMBOL = "BTCUSDT"


def analyse():
    frames = {tf: s.get_candles(SYMBOL, tf, 160) for tf in ("1d", "4h", "1h")}
    if any(frame is None for frame in frames.values()):
        raise RuntimeError("Insufficient completed Binance BTC candles for the daily report")
    trends = {tf: s.market_structure_bias(frame) for tf, frame in frames.items()}
    hourly = frames["1h"]
    four_hour = frames["4h"]
    daily = frames["1d"]
    price = float(hourly["close"].iloc[-1])
    rsi_value = float(s.rsi(hourly["close"]).iloc[-1])
    atr = float(s.true_range_atr(four_hour).iloc[-1])
    if not all(pd.notna(x) and x > 0 for x in (price, atr, rsi_value)):
        raise RuntimeError("Invalid BTC market context values")

    news_status, news_feed_status, headlines, high_risk = "UNAVAILABLE", {}, [], False
    try:
        items, errors = s.load_news()
        news_status = "PARTIAL" if errors else "AVAILABLE"
        news_feed_status = dict(s.NEWS_FEED_STATUS)
        headlines = [item["title"] for item in items[:5]]
        high_risk = any(item["high_risk"] for item in items)
    except Exception:
        news_feed_status = dict(s.NEWS_FEED_STATUS)

    aligned = trends["1h"] == trends["4h"] and trends["1h"] in ("BULLISH", "BEARISH")
    bias = trends["1h"] if aligned else "NEUTRAL"
    if high_risk:
        bias = "CAUTION"
        reason = "A high-risk headline keyword was detected; this is a caution flag, not verified sentiment."
    elif aligned:
        reason = "BTC 1H and 4H market structure agree. This is context only, not an entry signal."
    else:
        reason = "BTC 1H and 4H market structure are not aligned; wait for clearer conditions."

    now = dt.datetime.now(dt.timezone.utc)
    return {
        "status": "COMPLETE",
        "source": "BINANCE_USDM_FUTURES",
        "symbol": SYMBOL,
        "bias": bias,
        "reason": reason,
        "price_reference": round(price, 2),
        "rsi_1h": round(rsi_value, 2),
        "atr_4h": round(atr, 2),
        "trend_1d": trends["1d"],
        "trend_4h": trends["4h"],
        "trend_1h": trends["1h"],
        "support_20d": round(float(daily["low"].tail(20).min()), 2),
        "resistance_20d": round(float(daily["high"].tail(20).max()), 2),
        "news_status": news_status,
        "news_feed_status": news_feed_status,
        "news_headlines": headlines,
        "news_high_risk": high_risk,
        "report_date_utc": now.date().isoformat(),
        "updated_at_utc": now.isoformat(timespec="seconds"),
        "mode": "Public Binance Futures data; market context only; no trade orders."
    }


if __name__ == "__main__":
    try:
        report = analyse()
    except Exception as exc:
        report = {
            "status": "FAILED",
            "source": "BINANCE_USDM_FUTURES",
            "symbol": SYMBOL,
            "bias": "UNAVAILABLE",
            "reason": "Binance market data could not be retrieved from this runner.",
            "error": type(exc).__name__ + ": " + str(exc),
            "updated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        }
    path = Path("web/data/btc-daily.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
