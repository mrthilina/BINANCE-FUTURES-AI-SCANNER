"""Daily BTC/USDT perpetual market brief for push notifications.

Uses completed OKX candles only. It never places orders.
"""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import scanner as s

SYMBOL = "BTC-USDT-SWAP"


def candles(bar, limit=120):
    payload = s.get_json("/api/v5/market/candles", {"instId": SYMBOL, "bar": bar, "limit": str(limit)})
    raw = payload.get("data", [])
    if not raw:
        raise RuntimeError(f"No {bar} BTC candles returned")
    frame = pd.DataFrame(raw, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "volume_base", "quote_volume", "confirm",
    ])
    for col in ("open", "high", "low", "close", "volume"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame[frame["confirm"].astype(str) == "1"].dropna(
        subset=["open", "high", "low", "close", "volume"]
    )
    frame = frame.sort_values("open_time").reset_index(drop=True)
    if len(frame) < 55:
        raise RuntimeError(f"Insufficient completed {bar} BTC candles")
    return frame


def analyse():
    frames = {"1D": candles("1D"), "4H": candles("4H"), "1H": candles("1H")}
    trends = {tf: s.timeframe_state(frame)[0] for tf, frame in frames.items()}
    hourly = frames["1H"]
    four_hour = frames["4H"]
    daily = frames["1D"]
    price = float(hourly["close"].iloc[-1])
    rsi_value = float(s.rsi(hourly["close"]).iloc[-1])
    atr = float(s.true_range_atr(four_hour).iloc[-1])
    if not all(map(lambda x: pd.notna(x) and x > 0, [price, atr, rsi_value])):
        raise RuntimeError("Invalid BTC indicator values")

    news_status = "UNAVAILABLE"
    news_feed_status = dict(s.NEWS_FEED_STATUS)
    news_titles = []
    news_risk = False
    try:
        items, _errors = s.load_news()
        news_status = "PARTIAL" if _errors else "AVAILABLE"
        news_feed_status = dict(s.NEWS_FEED_STATUS)
        news_titles = [x["title"] for x in items[:3]]
        news_risk = any(x["high_risk"] for x in items)
    except Exception:
        news_feed_status = dict(s.NEWS_FEED_STATUS)

    side = "NO TRADE"
    reason = "Higher-timeframe trend or momentum is not sufficiently aligned."
    if trends["1D"] == trends["4H"] == trends["1H"] == "BULLISH" and 45 <= rsi_value <= 68:
        side, reason = "LONG", "1D, 4H and 1H trends are bullish and hourly RSI is in the confirmation range."
    elif trends["1D"] == trends["4H"] == trends["1H"] == "BEARISH" and 32 <= rsi_value <= 55:
        side, reason = "SHORT", "1D, 4H and 1H trends are bearish and hourly RSI is in the confirmation range."

    if news_risk:
        side, reason = "NO TRADE", "A high-risk headline was detected; wait for conditions to settle."

    risk = 1.5 * atr
    entry = price if side != "NO TRADE" else None
    if side == "LONG":
        stop, tp1, tp2, tp3 = price-risk, price+risk, price+2*risk, price+3*risk
    elif side == "SHORT":
        stop, tp1, tp2, tp3 = price+risk, price-risk, price-2*risk, price-3*risk
    else:
        stop = tp1 = tp2 = tp3 = None

    supports = float(daily["low"].tail(20).min())
    resistances = float(daily["high"].tail(20).max())
    now = dt.datetime.now(dt.timezone.utc)
    return {
        "status": "COMPLETE",
        "symbol": "BTC-USDT-SWAP",
        "bias": side,
        "reason": reason,
        "price_reference": round(price, 2),
        "entry_reference": round(entry, 2) if entry is not None else None,
        "stop_loss": round(stop, 2) if stop is not None else None,
        "tp1": round(tp1, 2) if tp1 is not None else None,
        "tp2": round(tp2, 2) if tp2 is not None else None,
        "tp3": round(tp3, 2) if tp3 is not None else None,
        "support_20d": round(supports, 2),
        "resistance_20d": round(resistances, 2),
        "rsi_1h": round(rsi_value, 2),
        "atr_4h": round(atr, 2),
        "trend_1d": trends["1D"],
        "trend_4h": trends["4H"],
        "trend_1h": trends["1H"],
        "news_status": news_status,
        "news_feed_status": news_feed_status,
        "news_headlines": news_titles,
        "news_high_risk": news_risk,
        "report_date_utc": now.date().isoformat(),
        "updated_at_utc": now.isoformat(timespec="seconds"),
        "mode": "Analysis only; manual execution; no orders placed.",
    }


if __name__ == "__main__":
    report = analyse()
    path = Path("web/data/btc-daily.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
