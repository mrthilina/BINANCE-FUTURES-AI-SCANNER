import concurrent.futures
import csv
import datetime as dt
import math
from pathlib import Path

import feedparser
import pandas as pd
import requests

BASE = "https://fapi.binance.com"
TIMEOUT = 12
MAX_WORKERS = 8
INTERVAL = "15m"
LIMIT = 120
MIN_QUOTE_VOLUME = 1_000_000
POSITIVE = {"surge", "rally", "gain", "approval", "adoption", "inflow", "breakout", "bullish", "launch"}
NEGATIVE = {"crash", "hack", "exploit", "lawsuit", "ban", "outflow", "liquidation", "bearish"}
NEWS_FEEDS = ["https://www.coindesk.com/arc/outboundfeeds/rss/", "https://cointelegraph.com/rss"]
session = requests.Session()
session.headers.update({"User-Agent": "FuturesPaperScanner/1.0"})


def get_json(path, params=None):
    response = session.get(BASE + path, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def ema(series, span):
    return series.ewm(span=span, adjust=False).mean()


def rsi(close, period=14):
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    return 100 - (100 / (1 + rs))


def news_context():
    now = dt.datetime.now(dt.timezone.utc)
    score, headlines = 0, []
    for url in NEWS_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:15]:
                published = entry.get("published_parsed")
                if published:
                    age = (now - dt.datetime(*published[:6], tzinfo=dt.timezone.utc)).total_seconds() / 3600
                    if age > 36:
                        continue
                title = entry.get("title", "").strip()
                if title:
                    words = set(title.lower().replace("-", " ").split())
                    score += len(words & POSITIVE) - len(words & NEGATIVE)
                    headlines.append(title)
        except Exception as exc:
            print(f"News feed unavailable: {url}: {exc}")
    return max(-5, min(5, score)), headlines[:8]


def analyze_symbol(symbol, quote_volume):
    try:
        raw = get_json("/fapi/v1/klines", {"symbol": symbol, "interval": INTERVAL, "limit": LIMIT})
        df = pd.DataFrame(raw, columns=[
            "open_time", "open", "high", "low", "close", "volume", "close_time",
            "quote_volume", "trades", "taker_buy_base", "taker_buy_quote", "ignore"
        ])
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.iloc[:-1].copy()  # closed candles only
        if len(df) < 60:
            return None
        close = df["close"]
        e20, e50 = ema(close, 20), ema(close, 50)
        r = float(rsi(close).iloc[-1])
        macd = ema(close, 12) - ema(close, 26)
        signal_line = ema(macd, 9)
        hist = float((macd - signal_line).iloc[-1])
        avg_vol = float(df["volume"].iloc[-21:-1].mean())
        vol_ratio = float(df["volume"].iloc[-1] / avg_vol) if avg_vol else 0
        last = float(close.iloc[-1])
        atr = float((df["high"] - df["low"]).rolling(14).mean().iloc[-1])
        if not all(math.isfinite(x) for x in [r, hist, vol_ratio, atr]) or atr <= 0:
            return None

        long_score, short_score = 0, 0
        long_reasons, short_reasons = [], []
        if last > e20.iloc[-1] > e50.iloc[-1]:
            long_score += 2
            long_reasons.append("price > EMA20 > EMA50")
        if last < e20.iloc[-1] < e50.iloc[-1]:
            short_score += 2
            short_reasons.append("price < EMA20 < EMA50")
        if hist > 0:
            long_score += 1
            long_reasons.append("MACD histogram positive")
        elif hist < 0:
            short_score += 1
            short_reasons.append("MACD histogram negative")
        if 50 < r < 70:
            long_score += 1
            long_reasons.append(f"RSI {r:.1f}")
        elif 30 < r < 50:
            short_score += 1
            short_reasons.append(f"RSI {r:.1f}")
        if vol_ratio >= 1.3:
            if last >= float(df["open"].iloc[-1]):
                long_score += 1
                long_reasons.append(f"volume {vol_ratio:.1f}x")
            else:
                short_score += 1
                short_reasons.append(f"volume {vol_ratio:.1f}x")

        if long_score >= 4 and long_score > short_score:
            side, score, reasons = "LONG", long_score, long_reasons
        elif short_score >= 4 and short_score > long_score:
            side, score, reasons = "SHORT", short_score, short_reasons
        else:
            return None

        entry = last
        if side == "LONG":
            sl, tp1, tp2, tp3 = entry - 1.5 * atr, entry + 1.5 * atr, entry + 2.25 * atr, entry + 3 * atr
        else:
            sl, tp1, tp2, tp3 = entry + 1.5 * atr, entry - 1.5 * atr, entry - 2.25 * atr, entry - 3 * atr
        return {
            "time_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "symbol": symbol, "side": side, "score_5": score, "entry": round(entry, 8),
            "stop_loss": round(sl, 8), "tp1": round(tp1, 8), "tp2": round(tp2, 8),
            "tp3": round(tp3, 8), "risk_reward_tp1": "1:1",
            "rsi": round(r, 2), "volume_ratio": round(vol_ratio, 2),
            "quote_volume_24h": round(quote_volume, 2), "reasons": "; ".join(reasons),
            "mode": "PAPER ONLY - no orders sent"
        }
    except Exception as exc:
        print(f"{symbol}: {exc}")
        return None


def send_email_alert(subject, body):
    """Send a plain-text alert using Gmail SMTP; credentials come only from GitHub Secrets."""
    import os
    import smtplib
    from email.message import EmailMessage

    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "")
    alert_to = os.getenv("ALERT_TO")
    if not all([smtp_user, smtp_password, alert_to]):
        print("Email alert skipped: SMTP_USER, SMTP_APP_PASSWORD, or ALERT_TO secret is missing.")
        return

    message = EmailMessage()
    message["From"] = smtp_user
    message["To"] = alert_to
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
        server.login(smtp_user, smtp_password)
        server.send_message(message)
    print(f"Email alert sent to {alert_to}")


def main():
    print("Binance USD-M Futures scanner starting. PAPER ONLY.")
    exchange = get_json("/fapi/v1/exchangeInfo")
    allowed = {
        item["symbol"] for item in exchange["symbols"]
        if item.get("status") == "TRADING"
        and item.get("contractType") == "PERPETUAL"
        and item.get("quoteAsset") == "USDT"
    }
    tickers = get_json("/fapi/v1/ticker/24hr")
    liquid = []
    for item in tickers:
        symbol = item.get("symbol")
        if symbol in allowed:
            volume = float(item.get("quoteVolume", 0))
            if volume >= MIN_QUOTE_VOLUME:
                liquid.append((symbol, volume))
    print(f"USDT perpetuals discovered: {len(allowed)}; liquid symbols analyzed: {len(liquid)}")

    news_score, headlines = news_context()
    print(f"RSS headline keyword score: {news_score} (context only; not a trade trigger)")
    for headline in headlines:
        print("NEWS:", headline)

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(analyze_symbol, symbol, volume) for symbol, volume in liquid]
        for future in concurrent.futures.as_completed(futures):
            item = future.result()
            if item:
                results.append(item)
    results.sort(key=lambda row: row["score_5"], reverse=True)

    fields = ["time_utc", "symbol", "side", "score_5", "entry", "stop_loss", "tp1", "tp2", "tp3",
              "risk_reward_tp1", "rsi", "volume_ratio", "quote_volume_24h", "reasons", "mode"]
    with open("signals.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    with open("scan_summary.txt", "w", encoding="utf-8") as file:
        file.write(f"Scan time UTC: {dt.datetime.now(dt.timezone.utc).isoformat()}\n")
        file.write(f"USDT perpetual symbols discovered: {len(allowed)}\n")
        file.write(f"Symbols analyzed (24h quote volume >= 1,000,000 USDT): {len(liquid)}\n")
        file.write(f"Qualified candidate signals: {len(results)}\n")
        file.write(f"RSS headline keyword score (context only): {news_score}\n")
        file.write("Experimental rule-based scanner; not verified predictive AI or investment advice.\n")
        file.write("No orders are placed. Validate every candidate with paper trading.\n")
        if not results:
            file.write("NO TRADE: no setup met the current filters.\n")
        for row in results[:20]:
            file.write(f'{row["symbol"]} {row["side"]} score={row["score_5"]}/5 entry={row["entry"]} SL={row["stop_loss"]} TP1={row["tp1"]}\n')
    print(f"Scan complete. Candidate signals: {len(results)}")
    email_lines = [
        f"Scan time UTC: {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}",
        f"Candidate signals: {len(results)}",
        "PAPER ONLY — no orders have been placed.",
        "Experimental scanner output; verify on Binance before considering any trade.",
        ""
    ]
    for row in results[:15]:
        email_lines.append(
            f'{row["symbol"]} {row["side"]} | score {row["score_5"]}/5 | '
            f'Entry {row["entry"]} | SL {row["stop_loss"]} | '
            f'TP1 {row["tp1"]} | TP2 {row["tp2"]} | TP3 {row["tp3"]}'
        )
    if not results:
        email_lines.append("NO TRADE: no setup met the current filters.")
    try:
        send_email_alert(
            f"Binance Futures Scanner: {len(results)} candidate(s)",
            "\\n".join(email_lines)
        )
    except Exception as exc:
        print(f"Email alert failed: {exc}")
    print(Path("scan_summary.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
