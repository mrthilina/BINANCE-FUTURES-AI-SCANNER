import concurrent.futures
import csv
import datetime as dt
import html
import math
import os
import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# OKX official public USDT perpetual market-data API. Public endpoints need no API key.
BASE = (os.getenv("OKX_API_BASE") or "https://www.okx.com").rstrip("/")
TIMEOUT = 15
MAX_WORKERS = 5
LIMIT = 150
MIN_QUOTE_VOLUME = 5_000_000
TIMEFRAMES = ("15m", "1h", "4h")
OKX_BARS = {"15m": "15m", "1h": "1H", "4h": "4H"}
session = requests.Session()
session.headers.update({"User-Agent": "OKXLiveMarketSignalScanner/4.0"})
retry = Retry(
    total=3,
    connect=3,
    read=2,
    backoff_factor=0.7,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset(["GET"]),
)
adapter = HTTPAdapter(max_retries=retry, pool_connections=MAX_WORKERS, pool_maxsize=MAX_WORKERS)
session.mount("https://", adapter)
session.mount("http://", adapter)

OI_HISTORY_PATH = Path("oi_history.json")
OI_HISTORY = {}
NEWS_ITEMS = []
NEWS_STATUS = "NOT_CHECKED"
NEWS_FEED_STATUS = {}
OI_CURRENT = {}
NEWS_FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "The Block": "https://www.theblock.co/rss.xml",
}
POSITIVE_NEWS = ("approval", "approved", "adoption", "inflow", "partnership", "launch", "upgrade", "record high", "etf inflow")
NEGATIVE_NEWS = ("hack", "exploit", "lawsuit", "ban", "banned", "outflow", "liquidation", "bankruptcy", "arrest", "breach", "investigation", "sec sues", "insolvency")
HIGH_RISK_NEWS = ("hack", "exploit", "breach", "bankruptcy", "insolvency", "exchange suspends", "withdrawals halted", "stablecoin depeg")


def parse_news_datetime(value):
    """Parse RSS RFC-822 or Atom ISO-8601 timestamps as aware UTC datetimes."""
    if not value:
        return None
    from email.utils import parsedate_to_datetime
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def load_news():
    """Fetch recent crypto headlines; disclose per-feed health and use keyword flags only."""
    global NEWS_FEED_STATUS
    found = []
    errors = []
    feed_status = {}
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    atom_ns = "{http://www.w3.org/2005/Atom}"
    for source, url in NEWS_FEEDS.items():
        try:
            response = session.get(url, timeout=TIMEOUT)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            entries = root.findall(".//item")
            atom_feed = False
            if not entries:
                entries = root.findall(".//" + atom_ns + "entry")
                atom_feed = True
            source_count = 0
            for entry in entries[:50]:
                title = (entry.findtext("title") or entry.findtext(atom_ns + "title") or "").strip()
                description = (entry.findtext("description") or entry.findtext(atom_ns + "summary") or "").strip()
                published = (entry.findtext("pubDate") or entry.findtext(atom_ns + "updated") or entry.findtext(atom_ns + "published") or "").strip()
                link = (entry.findtext("link") or "").strip()
                if not link and atom_feed:
                    link_node = entry.find(atom_ns + "link")
                    if link_node is not None:
                        link = (link_node.attrib.get("href") or "").strip()
                if not title:
                    continue
                published_dt = parse_news_datetime(published)
                if published_dt and published_dt < cutoff:
                    continue
                text_blob = re.sub(r"<[^>]+>", " ", title + " " + description)
                text_blob = re.sub(r"\s+", " ", text_blob).strip()
                lower = text_blob.lower()
                pos = sum(term in lower for term in POSITIVE_NEWS)
                neg = sum(term in lower for term in NEGATIVE_NEWS)
                risk = any(term in lower for term in HIGH_RISK_NEWS)
                found.append({
                    "source": source, "title": title[:300], "text": text_blob[:1200],
                    "link": link, "published_utc": published_dt.isoformat(timespec="seconds") if published_dt else None,
                    "positive": pos, "negative": neg, "high_risk": risk,
                })
                source_count += 1
            feed_status[source] = "AVAILABLE" if source_count else "NO_RECENT_HEADLINES"
        except Exception as exc:
            feed_status[source] = "UNAVAILABLE"
            errors.append(f"{source}: {type(exc).__name__}: {exc}")
    NEWS_FEED_STATUS = feed_status
    if not found:
        raise RuntimeError("No recent headlines could be loaded from any crypto news feed: " + "; ".join(errors))
    unique, seen = [], set()
    for item in found:
        key = re.sub(r"[^a-z0-9]", "", item["title"].lower())[:100]
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique, errors


def news_for_symbol(symbol):
    base = symbol.split("-")[0].lower()
    matches = []
    for item in NEWS_ITEMS:
        blob = (item["title"] + " " + item["text"]).lower()
        if base in blob or (base == "btc" and "bitcoin" in blob) or (base == "eth" and "ethereum" in blob):
            matches.append(item)
        elif any(term in blob for term in ("federal reserve", "interest rate", "inflation", "sec ", "cftc", "treasury", "war", "tariff", "recession")):
            matches.append(item)
    score = sum(item["positive"] - item["negative"] for item in matches)
    dangerous = any(item["high_risk"] for item in matches)
    return score, dangerous, matches[:3]


def load_oi_history():
    global OI_HISTORY
    try:
        OI_HISTORY = json.loads(OI_HISTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        OI_HISTORY = {}


def oi_trend_for(symbol, current_oi_usd, current_price):
    previous = OI_HISTORY.get(symbol, [])
    if not previous:
        return None, "WAITING_FOR_BASELINE"
    old = previous[-1]
    old_oi = float(old.get("oi_usd", 0))
    old_price = float(old.get("price", 0))
    if old_oi <= 0 or old_price <= 0:
        return None, "WAITING_FOR_BASELINE"
    oi_change = (current_oi_usd / old_oi - 1) * 100
    price_change = (current_price / old_price - 1) * 100
    if oi_change >= 0.2 and price_change > 0.1:
        label = "OI_UP_PRICE_UP"
    elif oi_change >= 0.2 and price_change < -0.1:
        label = "OI_UP_PRICE_DOWN"
    elif oi_change <= -0.2:
        label = "OI_FALLING"
    else:
        label = "OI_FLAT"
    return round(oi_change, 3), label


def save_oi_snapshot(symbol, oi_usd, price):
    history = OI_HISTORY.setdefault(symbol, [])
    history.append({"ts": dt.datetime.now(dt.timezone.utc).isoformat(), "oi_usd": oi_usd, "price": price})
    OI_HISTORY[symbol] = history[-96:]
    OI_HISTORY_PATH.write_text(json.dumps(OI_HISTORY, indent=2), encoding="utf-8")



def get_json(path, params=None):
    response = session.get(BASE + path, params=params, timeout=TIMEOUT)
    if response.status_code in (403, 451):
        raise RuntimeError(
            f"OKX public API returned HTTP {response.status_code} from this runner. "
            "The endpoint is unavailable on this request route or region. "
            "No proxy or VPN bypass is attempted."
        )
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") not in (None, "0", 0):
        raise RuntimeError(f"OKX API error {payload.get('code')}: {payload.get('msg', 'unknown error')}")
    return payload

def ema(series, span):
    return series.ewm(span=span, adjust=False).mean()


def rsi(close, period=14):
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    result = 100 - (100 / (1 + rs))
    # Define edge cases explicitly: uninterrupted gains -> 100, losses -> 0,
    # and a flat market -> neutral 50 (rather than returning NaN).
    result = result.mask((loss == 0) & (gain > 0), 100.0)
    result = result.mask((gain == 0) & (loss > 0), 0.0)
    result = result.mask((gain == 0) & (loss == 0), 50.0)
    return result


def true_range_atr(df, period=14):
    previous_close = df["close"].shift(1)
    ranges = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - previous_close).abs(),
            (df["low"] - previous_close).abs(),
        ],
        axis=1,
    )
    return ranges.max(axis=1).ewm(alpha=1 / period, adjust=False).mean()


def get_candles(symbol, interval):
    payload = get_json(
        "/api/v5/market/candles",
        {"instId": symbol, "bar": OKX_BARS[interval], "limit": str(LIMIT)},
    )
    raw = payload.get("data", [])
    if not raw:
        return None
    df = pd.DataFrame(
        raw,
        columns=["open_time", "open", "high", "low", "close", "volume",
                 "volume_base", "quote_volume", "confirm"],
    )
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    # OKX returns newest first; retain only completed candles, then sort oldest first.
    df = df[df["confirm"].astype(str) == "1"].copy()
    df = df.dropna(subset=["open", "high", "low", "close", "volume"])
    df = df.sort_values("open_time").reset_index(drop=True)
    return df if len(df) >= 55 else None


def timeframe_state(df):
    close = df["close"]
    fast = ema(close, 20)
    slow = ema(close, 50)
    last = float(close.iloc[-1])
    e20, e50 = float(fast.iloc[-1]), float(slow.iloc[-1])
    if last > e20 > e50:
        trend = "BULLISH"
    elif last < e20 < e50:
        trend = "BEARISH"
    else:
        trend = "NEUTRAL"
    return trend, last, e20, e50


def ticker_quote_volume_usdt(ticker):
    # OKX reports derivative volCcy24h in base currency; convert to USDT
    # notional using the current last price.
    base_volume = float(ticker.get("volCcy24h", 0) or 0)
    last_price = float(ticker.get("last", 0) or 0)
    return base_volume * last_price


def market_context(symbol):
    # OKX public funding and open-interest endpoints; no API key or order permission.
    funding_data = get_json("/api/v5/public/funding-rate", {"instId": symbol}).get("data", [])
    oi_data = get_json(
        "/api/v5/public/open-interest",
        {"instType": "SWAP", "instId": symbol},
    ).get("data", [])
    if not funding_data or not oi_data:
        raise RuntimeError(f"Missing funding/open-interest context for {symbol}")
    funding = float(funding_data[0]["fundingRate"])
    open_interest = float(oi_data[0].get("oiCcy") or oi_data[0].get("oi") or 0.0)
    open_interest_usd = float(oi_data[0].get("oiUsd") or 0.0)
    return funding, open_interest, open_interest_usd


def get_btc_market_bias():
    """Use BTC 1h/4h completed-candle trend as a broad market-regime filter."""
    frames = {tf: get_candles("BTC-USDT-SWAP", tf) for tf in ("1h", "4h")}
    if any(frame is None for frame in frames.values()):
        raise RuntimeError("BTC market-regime candles unavailable; refusing to issue a signal")
    states = {tf: timeframe_state(frames[tf])[0] for tf in ("1h", "4h")}
    if states["1h"] == states["4h"] and states["1h"] in ("BULLISH", "BEARISH"):
        return states["1h"]
    return "NEUTRAL"


def analyze_symbol(symbol, quote_volume, market_bias):
    try:
        frames = {}
        for interval in TIMEFRAMES:
            df = get_candles(symbol, interval)
            if df is None:
                return {"_error": f"Insufficient candle data for {interval}", "_symbol": symbol}
            frames[interval] = df

        df = frames["15m"]
        close = df["close"]
        r = float(rsi(close).iloc[-1])
        rsi_1h = float(rsi(frames["1h"]["close"]).iloc[-1])
        rsi_4h = float(rsi(frames["4h"]["close"]).iloc[-1])
        macd_histograms = {}
        for tf in ("1h", "4h"):
            tf_macd = ema(frames[tf]["close"], 12) - ema(frames[tf]["close"], 26)
            tf_signal = ema(tf_macd, 9)
            macd_histograms[tf] = float((tf_macd - tf_signal).iloc[-1])
        macd = ema(close, 12) - ema(close, 26)
        signal_line = ema(macd, 9)
        hist = float((macd - signal_line).iloc[-1])
        macd_value = float(macd.iloc[-1])
        macd_signal_value = float(signal_line.iloc[-1])
        avg_vol = float(df["volume"].iloc[-21:-1].mean())
        vol_ratio = float(df["volume"].iloc[-1] / avg_vol) if avg_vol > 0 else 0.0
        atr = float(true_range_atr(df).iloc[-1])
        entry = float(close.iloc[-1])
        candle_open = float(df["open"].iloc[-1])

        timeframe_metrics = {tf: timeframe_state(frames[tf]) for tf in TIMEFRAMES}
        states = {tf: timeframe_metrics[tf][0] for tf in TIMEFRAMES}
        funding, open_interest, open_interest_usd = market_context(symbol)
        OI_CURRENT[symbol] = (open_interest_usd, entry)
        oi_change_pct, oi_label = oi_trend_for(symbol, open_interest_usd, entry)
        news_score, news_risk, news_matches = news_for_symbol(symbol)
        values = [r, rsi_1h, rsi_4h, macd_histograms["1h"], macd_histograms["4h"], hist, vol_ratio, atr, entry, funding, open_interest, open_interest_usd]
        if not all(math.isfinite(x) for x in values) or atr <= 0 or entry <= 0:
            return None

        long_score = 0
        short_score = 0
        long_reasons, short_reasons = [], []

        # Require both higher timeframes to agree with the 15m trigger.
        if states["1h"] == "BULLISH":
            long_score += 2
            long_reasons.append("1h trend bullish (EMA20 > EMA50)")
        if states["4h"] == "BULLISH":
            long_score += 2
            long_reasons.append("4h trend bullish (EMA20 > EMA50)")
        if states["1h"] == "BEARISH":
            short_score += 2
            short_reasons.append("1h trend bearish (EMA20 < EMA50)")
        if states["4h"] == "BEARISH":
            short_score += 2
            short_reasons.append("4h trend bearish (EMA20 < EMA50)")

        if states["15m"] == "BULLISH":
            long_score += 2
            long_reasons.append("15m trend bullish")
        if states["15m"] == "BEARISH":
            short_score += 2
            short_reasons.append("15m trend bearish")

        if hist > 0:
            long_score += 1
            long_reasons.append("15m MACD histogram positive")
        elif hist < 0:
            short_score += 1
            short_reasons.append("15m MACD histogram negative")

        if 50 < r < 68:
            long_score += 1
            long_reasons.append(f"15m RSI {r:.1f}")
        elif 32 < r < 50:
            short_score += 1
            short_reasons.append(f"15m RSI {r:.1f}")

        if vol_ratio >= 1.25:
            if entry > candle_open:
                long_score += 1
                long_reasons.append(f"15m volume {vol_ratio:.2f}x")
            elif entry < candle_open:
                short_score += 1
                short_reasons.append(f"15m volume {vol_ratio:.2f}x")

        # Avoid entries heavily crowded by same-direction funding.
        if funding >= 0.001:
            long_score -= 1
            long_reasons.append(f"positive funding caution ({funding:.4%})")
        elif funding <= -0.001:
            short_score -= 1
            short_reasons.append(f"negative funding caution ({funding:.4%})")

        # Require a prior OI snapshot, expanding OI with price confirmation, and no severe negative headline.
        if oi_change_pct is None or oi_change_pct < 0.2:
            return None
        if NEWS_STATUS in ("AVAILABLE", "PARTIAL") and (news_risk or news_score <= -2):
            return None
        if (market_bias == "BULLISH" and oi_label != "OI_UP_PRICE_UP") or (market_bias == "BEARISH" and oi_label != "OI_UP_PRICE_DOWN"):
            return None
        # Require BTC market regime and all symbol timeframes to agree.
        if market_bias not in ("BULLISH", "BEARISH"):
            return None
        if states["1h"] == states["4h"] == "BULLISH" and states["15m"] == "BULLISH" and market_bias == "BULLISH":
            if 52 <= r <= 67 and vol_ratio >= 1.5 and long_score >= 8 and long_score > short_score:
                side, score, reasons = "LONG", long_score, long_reasons
            else:
                return None
        elif states["1h"] == states["4h"] == "BEARISH" and states["15m"] == "BEARISH" and market_bias == "BEARISH":
            if 33 <= r <= 48 and vol_ratio >= 1.5 and short_score >= 8 and short_score > long_score:
                side, score, reasons = "SHORT", short_score, short_reasons
            else:
                return None
        else:
            return None

        risk = 1.5 * atr
        if side == "LONG":
            sl = entry - risk
            tp1, tp2, tp3 = entry + risk, entry + 2 * risk, entry + 3 * risk
        else:
            sl = entry + risk
            tp1, tp2, tp3 = entry - risk, entry - 2 * risk, entry - 3 * risk

        return {
            "time_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "symbol": symbol,
            "side": side,
            "score_9": score,
            "entry_reference": round(entry, 10),
            "stop_loss": round(sl, 10),
            "tp1": round(tp1, 10),
            "tp2": round(tp2, 10),
            "tp3": round(tp3, 10),
            "risk_reward_tp1": "1:1",
            "rsi_15m": round(r, 2),
            "rsi_1h": round(rsi_1h, 2),
            "rsi_4h": round(rsi_4h, 2),
            "macd_histogram_1h": round(macd_histograms["1h"], 10),
            "macd_histogram_4h": round(macd_histograms["4h"], 10),
            "macd_15m": round(macd_value, 10),
            "macd_signal_15m": round(macd_signal_value, 10),
            "macd_histogram_15m": round(hist, 10),
            "ema20_15m": round(timeframe_metrics["15m"][2], 10),
            "ema50_15m": round(timeframe_metrics["15m"][3], 10),
            "ema20_1h": round(timeframe_metrics["1h"][2], 10),
            "ema50_1h": round(timeframe_metrics["1h"][3], 10),
            "ema20_4h": round(timeframe_metrics["4h"][2], 10),
            "ema50_4h": round(timeframe_metrics["4h"][3], 10),
            "volume_ratio_15m": round(vol_ratio, 2),
            "funding_rate": funding,
            "open_interest": open_interest,
            "open_interest_usd": open_interest_usd,
            "oi_change_pct": oi_change_pct,
            "oi_trend": oi_label,
            "news_score": news_score,
            "news_status": NEWS_STATUS,
            "news_headlines": " | ".join(item["title"] for item in news_matches) or ("No matching headlines" if NEWS_STATUS == "AVAILABLE" else "News unavailable"),
            "trend_15m": states["15m"],
            "trend_1h": states["1h"],
            "trend_4h": states["4h"],
            "btc_market_bias": market_bias,
            "atr_percent": round((atr / entry) * 100, 3),
            "quote_volume_24h": round(quote_volume, 2),
            "reasons": "; ".join(reasons),
            "mode": "LIVE MARKET DATA — MANUAL EXECUTION; no orders sent",
        }
    except Exception as exc:
        # Preserve failures separately from "no valid setup" so API/data errors
        # cannot be silently reported as a clean NO TRADE scan.
        message = f"{type(exc).__name__}: {exc}"
        print(f"{symbol}: analysis failed: {message}")
        return {"_error": message, "_symbol": symbol}


def create_signal_chart(symbol, row, output_dir="chart_images"):
    """Create a PNG with 15m candles, EMA overlays, RSI/MACD and trade levels."""
    df = get_candles(symbol, "15m")
    if df is None or len(df) < 55:
        raise RuntimeError(f"Insufficient completed 15m candles to chart {symbol}")
    df = df.tail(80).copy().reset_index(drop=True)
    close = df["close"]
    ema20 = ema(close, 20)
    ema50 = ema(close, 50)
    rsi_values = rsi(close)
    macd_line = ema(close, 12) - ema(close, 26)
    macd_hist = macd_line - ema(macd_line, 9)
    fig, (price_ax, rsi_ax, macd_ax) = plt.subplots(
        3, 1, figsize=(13, 9), sharex=True,
        gridspec_kw={"height_ratios": [3.2, 1, 1]},
    )
    x_values = list(range(len(df)))
    for x, candle in enumerate(df.itertuples(index=False)):
        up = candle.close >= candle.open
        body_color = "#16a34a" if up else "#dc2626"
        price_ax.vlines(x, candle.low, candle.high, color=body_color, linewidth=1)
        lower = min(candle.open, candle.close)
        height = max(abs(candle.close - candle.open), max(candle.close, 1) * 0.00002)
        price_ax.add_patch(Rectangle((x - 0.32, lower), 0.64, height,
                                     facecolor=body_color, edgecolor=body_color))
    price_ax.plot(x_values, ema20, label="EMA 20", linewidth=1.1)
    price_ax.plot(x_values, ema50, label="EMA 50", linewidth=1.1)
    levels = [("Entry", row["entry_reference"], "#2563eb"),
              ("Stop Loss", row["stop_loss"], "#dc2626"),
              ("TP1", row["tp1"], "#16a34a"),
              ("TP2", row["tp2"], "#15803d"),
              ("TP3", row["tp3"], "#166534")]
    for label, value, color in levels:
        price_ax.axhline(value, color=color, linestyle="--", linewidth=1, label=f"{label}: {value:g}")
    price_ax.set_title(f'{symbol} | {row["side"]} | 15m closed candles | score {row["score_9"]}/9\n'
                       f'Entry {row["entry_reference"]}  SL {row["stop_loss"]}  '
                       f'TP1 {row["tp1"]}  TP2 {row["tp2"]}  TP3 {row["tp3"]}')
    price_ax.set_ylabel("Price")
    price_ax.grid(alpha=0.2)
    price_ax.legend(loc="upper left", fontsize=7, ncol=2)
    rsi_ax.plot(x_values, rsi_values, label="RSI 14", linewidth=1)
    rsi_ax.axhline(70, linestyle="--", linewidth=0.7)
    rsi_ax.axhline(30, linestyle="--", linewidth=0.7)
    rsi_ax.set_ylim(0, 100)
    rsi_ax.set_ylabel("RSI")
    rsi_ax.grid(alpha=0.2)
    macd_ax.bar(x_values, macd_hist, width=0.65)
    macd_ax.axhline(0, linewidth=0.7)
    macd_ax.set_ylabel("MACD hist")
    macd_ax.grid(alpha=0.2)
    step = max(1, len(df) // 8)
    price_ax.set_xticks(x_values[::step])
    time_labels = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True).dt.strftime("%m-%d %H:%M")
    price_ax.set_xticklabels(time_labels.iloc[::step], rotation=25)
    fig.text(0.01, 0.01, "Live market-data signal • Not a probability or guarantee • Verify current OKX price", fontsize=8)
    fig.tight_layout(rect=(0, 0.025, 1, 1))
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    safe_symbol = symbol.replace("/", "_")
    path = Path(output_dir) / (safe_symbol + "_" + str(row["side"]) + ".png")
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return str(path)



def build_signal_email_html(rows, scan_time, scan_status, analysis_errors):
    """Create compact mobile-friendly signal cards with inline chart images."""
    cards = []
    for index, row in enumerate(rows):
        is_long = row["side"] == "LONG"
        accent = "#16a34a" if is_long else "#dc2626"
        side_label = "LONG ▲" if is_long else "SHORT ▼"
        trends = " · ".join(
            f'{tf}: {row["trend_" + tf]}'
            for tf in ("15m", "1h", "4h")
        )
        chart_html = ""
        if row.get("chart_file") and Path(row["chart_file"]).is_file():
            cid = f"chart_{index}@okxscanner"
            row["_chart_cid"] = cid
            chart_html = (
                '<p style="font-weight:bold;margin-bottom:6px">CHART ANALYSIS</p>'
                f'<img src="cid:{cid}" alt="Signal chart" '
                'style="width:100%;max-width:720px;height:auto;border-radius:10px">'
            )
        cards.append(
            '<section style="background:#fff;border:1px solid #e5e7eb;border-radius:14px;'
            'padding:16px;margin:0 0 16px">'
            f'<div style="font-size:23px;font-weight:800;color:{accent}">{side_label}</div>'
            f'<div style="font-size:19px;font-weight:700;margin:4px 0 12px">{html.escape(row["symbol"])}</div>'
            f'<div style="background:#f3f4f6;padding:9px;border-radius:8px;margin-bottom:10px">'
            f'<b>Signal score: {row["score_9"]}/9</b> '
            '<span style="font-size:11px;color:#6b7280">(not a win probability)</span></div>'
            '<table style="width:100%;border-collapse:collapse;font-size:14px">'
            f'<tr><td style="padding:7px;border-bottom:1px solid #eee">Entry</td><td align="right"><b>{row["entry_reference"]:g}</b></td></tr>'
            f'<tr><td style="padding:7px;border-bottom:1px solid #eee;color:#dc2626">Stop Loss</td><td align="right"><b>{row["stop_loss"]:g}</b></td></tr>'
            f'<tr><td style="padding:7px;border-bottom:1px solid #eee;color:#16a34a">TP1</td><td align="right"><b>{row["tp1"]:g}</b></td></tr>'
            f'<tr><td style="padding:7px;border-bottom:1px solid #eee;color:#16a34a">TP2</td><td align="right"><b>{row["tp2"]:g}</b></td></tr>'
            f'<tr><td style="padding:7px">TP3</td><td align="right"><b>{row["tp3"]:g}</b></td></tr></table>'
            f'<p style="font-size:12px;color:#4b5563"><b>Trend:</b> {html.escape(trends)}</p>'
            f'<p style="font-size:12px;color:#4b5563"><b>RSI:</b> {row["rsi_15m"]} · '
            f'<b>Volume:</b> {row["volume_ratio_15m"]}x · <b>ATR:</b> {row.get("atr_percent", "n/a")}%</p>'
            f'<p style="font-size:12px;color:#4b5563"><b>Funding:</b> {row.get("funding_rate", "n/a")} · '
            f'<b>OI:</b> {row.get("oi_change_pct", "n/a")}% ({html.escape(row.get("oi_trend", "n/a"))}) · '
            f'<b>24h volume:</b> {row.get("quote_volume_24h", "n/a")} USDT</p>'
            f'<p style="font-size:12px;color:#4b5563"><b>News status:</b> {html.escape(row.get("news_status", NEWS_STATUS))} · '
            f'<b>News risk score:</b> {row.get("news_score", 0)} (keyword-based)</p>'
            f'<p style="font-size:13px;line-height:1.5"><b>Why:</b> {html.escape(row.get("reasons", ""))}</p>'
            f'<p style="font-size:12px;line-height:1.4"><b>Relevant headlines:</b> {html.escape(row.get("news_headlines", "No directly matched headline"))}</p>'
            f'{chart_html}</section>'
        )
    warning = ""
    if scan_status != "COMPLETE" or analysis_errors:
        warning = ('<p style="padding:10px;background:#fff7ed;color:#9a3412;border-radius:8px">'
                   'PARTIAL SCAN — some data or chart checks failed. Do not treat as a complete scan.</p>')
    if not rows:
        warning += ('<p style="padding:12px;background:#f3f4f6;border-radius:8px">'
                    '<b>NO VALID SETUP</b><br>No setup passed all filters in this scan.</p>')
    return (
        '<html><body style="margin:0;padding:16px;background:#f3f4f6;font-family:Arial,sans-serif;color:#111827">'
        '<main style="max-width:760px;margin:auto"><header style="padding:12px 2px">'
        '<div style="font-size:22px;font-weight:800">FUTURES SIGNAL ALERT</div>'
        f'<div style="font-size:12px;color:#6b7280">{html.escape(scan_time)} UTC</div></header>'
        f'{warning}{"".join(cards)}'
        '<footer style="font-size:12px;line-height:1.5;color:#6b7280">'
        '<b>LIVE MARKET DATA · MANUAL EXECUTION.</b> No orders are placed by this system. Prices are reference levels, not guaranteed fills. '
        'Experimental signals; no profit or accuracy guarantee. Verify live prices and risk.</footer></main></body></html>'
    )


def send_email_alert(subject, body, attachments=(), html_body=None, inline_charts=()):
    """Send a plain-text alert and PNG chart attachments using GitHub Secrets."""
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
    if html_body:
        message.add_alternative(html_body, subtype="html")
        html_part = message.get_payload()[-1]
        for chart_path, content_id in inline_charts:
            path = Path(chart_path)
            if path.is_file():
                html_part.add_related(
                    path.read_bytes(), maintype="image", subtype="png",
                    cid=f"<{content_id}>", filename=path.name, disposition="inline",
                )
    for attachment_path in attachments:
        path = Path(attachment_path)
        if path.is_file():
            message.add_attachment(path.read_bytes(), maintype="image", subtype="png", filename=path.name)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
        server.login(smtp_user, smtp_password)
        server.send_message(message)
    print(f"Email alert sent to {alert_to}")


def main():
    load_oi_history()
    global NEWS_ITEMS, NEWS_STATUS
    print("OKX USDT perpetual live-market multi-timeframe signal scanner starting. MANUAL EXECUTION ONLY.")
    print(f"Market-data endpoint: {BASE}")
    try:
        instruments = get_json("/api/v5/public/instruments", {"instType": "SWAP"}).get("data", [])
        tickers = get_json("/api/v5/market/tickers", {"instType": "SWAP"}).get("data", [])
        if not instruments or not tickers:
            raise RuntimeError("OKX returned an empty instruments or tickers response")
    except Exception as exc:
        message = f"Market-data bootstrap failed: {type(exc).__name__}: {exc}"
        scan_time = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        Path("scan_summary.txt").write_text(
            f"Scan time UTC: {scan_time}\n"
            "Scan status: FAILED\n"
            f"{message}\n"
            "No market conclusion is available; this is not a NO TRADE result.\n"
            "LIVE MARKET DATA — MANUAL EXECUTION ONLY; this system never places orders.\n",
            encoding="utf-8",
        )
        try:
            send_email_alert("OKX Live Market Signal Scanner: FAILED", message)
        except Exception as alert_exc:
            print(f"Failure email alert failed: {alert_exc}")
        raise SystemExit(message)

    allowed = {
        item["instId"] for item in instruments
        if item.get("state") == "live"
        and item.get("instId", "").endswith("-USDT-SWAP")
        and item.get("settleCcy") == "USDT"
    }
    liquid = []
    for item in tickers:
        symbol = item.get("instId")
        if symbol in allowed:
            try:
                volume = ticker_quote_volume_usdt(item)
            except (TypeError, ValueError):
                continue
            if volume >= MIN_QUOTE_VOLUME:
                liquid.append((symbol, volume))

    print(
        f"Live USDT perpetuals discovered: {len(allowed)}; "
        f"symbols above {MIN_QUOTE_VOLUME:,} USDT 24h quote volume: {len(liquid)}"
    )

    try:
        try:
            NEWS_ITEMS, news_feed_errors = load_news()
            NEWS_STATUS = "PARTIAL" if news_feed_errors else "AVAILABLE"
            print(f"Recent crypto headlines loaded: {len(NEWS_ITEMS)}; feed errors: {len(news_feed_errors)}")
        except Exception as news_exc:
            NEWS_ITEMS = []
            NEWS_STATUS = "UNAVAILABLE"
            news_feed_errors = [f"{type(news_exc).__name__}: {news_exc}"]
            print("NEWS UNAVAILABLE; continuing with all other mandatory checks: " + "; ".join(news_feed_errors))
        market_bias = get_btc_market_bias()
        print(f"BTC 1h/4h market bias: {market_bias}")
    except Exception as exc:
        message = f"BTC market-regime check failed: {type(exc).__name__}: {exc}"
        Path("scan_summary.txt").write_text(f"Scan status: FAILED\n{message}\nNo signal sent because broad-market context is unavailable.\nLIVE MARKET DATA — MANUAL EXECUTION ONLY.\n", encoding="utf-8")
        try:
            send_email_alert("OKX Live Market Signal Scanner: FAILED", message)
        except Exception as alert_exc:
            print(f"Failure email alert failed: {alert_exc}")
        raise SystemExit(message)

    results = []
    analysis_errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(analyze_symbol, symbol, volume, market_bias) for symbol, volume in liquid]
        for future in concurrent.futures.as_completed(futures):
            item = future.result()
            if item and "_error" in item:
                analysis_errors.append(item)
            elif item:
                results.append(item)
    # Save the current OI snapshots gathered during analysis for the next scheduled run.
    for symbol, (oi_usd, price) in OI_CURRENT.items():
        if oi_usd > 0 and price > 0:
            save_oi_snapshot(symbol, oi_usd, price)
    candidate_count = len(results)
    results.sort(key=lambda row: (row["score_9"], row["volume_ratio_15m"], row["quote_volume_24h"]), reverse=True)
    # Do not claim a market-wide best pick if any symbol failed analysis.
    if analysis_errors:
        results = []
    else:
        results = results[:1]
    chart_paths = []
    for row in results:
        try:
            chart_path = create_signal_chart(row["symbol"], row)
            row["chart_file"] = chart_path
            chart_paths.append(chart_path)
        except Exception as exc:
            message = f"Chart generation failed: {type(exc).__name__}: {exc}"
            print(str(row["symbol"]) + ": " + message)
            row["chart_file"] = ""
            row["chart_status"] = "UNAVAILABLE"
        else:
            row["chart_status"] = "AVAILABLE"
    # Chart rendering is optional: never invent chart data or suppress a valid data-backed signal.
    scan_status = "PARTIAL" if analysis_errors or not liquid or NEWS_STATUS != "AVAILABLE" or any(not r.get("chart_file") for r in results) else "COMPLETE"

    fields = [
        "time_utc", "symbol", "side", "score_9", "entry_reference", "stop_loss",
        "tp1", "tp2", "tp3", "risk_reward_tp1", "rsi_15m", "rsi_1h", "rsi_4h",
        "ema20_15m", "ema50_15m", "ema20_1h", "ema50_1h", "ema20_4h", "ema50_4h",
        "macd_15m", "macd_signal_15m", "macd_histogram_15m", "macd_histogram_1h", "macd_histogram_4h", "volume_ratio_15m",
        "funding_rate", "open_interest", "trend_15m", "trend_1h", "trend_4h",
        "btc_market_bias", "atr_percent", "open_interest_usd", "oi_change_pct", "oi_trend", "news_score", "news_status", "news_headlines", "quote_volume_24h", "reasons", "mode", "chart_file", "chart_status",
    ]
    with open("signals.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    scan_time = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    # Publish a small, public-safe JSON payload for the mobile dashboard.
    dashboard_dir = Path("web")
    chart_dir = dashboard_dir / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    # Remove old charts so a NO TRADE or FAILED scan cannot leave a stale chart visible.
    for old_chart in chart_dir.glob("*.png"):
        old_chart.unlink()
    dashboard_signals = []
    for row in results:
        public_row = {key: value for key, value in row.items() if not key.startswith("_")}
        chart_file = row.get("chart_file", "")
        if chart_file and Path(chart_file).is_file():
            published_chart = chart_dir / Path(chart_file).name
            shutil.copy2(chart_file, published_chart)
            public_row["chart_url"] = "./charts/" + published_chart.name
        else:
            public_row["chart_url"] = ""
        dashboard_signals.append(public_row)
    dashboard_payload = {
        "scan_status": scan_status,
        "scan_time_utc": scan_time,
        "news_status": NEWS_STATUS,
        "news_feed_status": NEWS_FEED_STATUS,
        "btc_market_bias": market_bias,
        "symbols_scanned": len(liquid),
        "scanned_coins": [{"symbol": symbol, "quote_volume_24h": round(volume, 2)} for symbol, volume in sorted(liquid, key=lambda item: item[1], reverse=True)],
        "candidate_count": candidate_count,
        "analysis_error_count": len(analysis_errors),
        "signals": dashboard_signals,
        "news_items": [
            {key: item.get(key) for key in ("source", "title", "link", "published_utc", "positive", "negative", "high_risk")}
            for item in NEWS_ITEMS[:30]
        ],
        "news_updated_at_utc": scan_time if NEWS_STATUS in ("AVAILABLE", "PARTIAL") else None,
        "mode": "LIVE MARKET DATA — MANUAL EXECUTION; no orders are placed"
    }
    (dashboard_dir / "data").mkdir(parents=True, exist_ok=True)
    (dashboard_dir / "data" / "latest.json").write_text(
        json.dumps(dashboard_payload, indent=2), encoding="utf-8"
    )
    with open("scan_summary.txt", "w", encoding="utf-8") as file:
        file.write(f"Scan time UTC: {scan_time}\n")
        file.write(f"USDT perpetual symbols discovered: {len(allowed)}\n")
        file.write(f"Symbols above 24h quote volume threshold: {len(liquid)}\n")
        file.write(f"Qualified candidates before top-pick filter: {candidate_count}\n")
        file.write(f"Selected signals (maximum one): {len(results)}\n")
        file.write(f"BTC 1h/4h market bias: {market_bias}\n")
        file.write(f"Scan status: {scan_status}\n")
        file.write(f"Per-symbol analysis errors: {len(analysis_errors)}\n")
        if analysis_errors or not liquid:
            file.write("WARNING: This scan is incomplete; missing symbols or an empty market universe may contain valid setups. Do not treat this as a clean NO TRADE result.\n")
        if not liquid:
            file.write("ERROR: No eligible symbols passed the market-universe filter.\n")
        for error in analysis_errors[:20]:
            file.write(f'ERROR {error["_symbol"]}: {error["_error"]}\n')
        file.write("Timeframes: closed 15m candle + 1h and 4h trend alignment\n")
        file.write("Filters: BTC 1h/4h regime, symbol 15m/1h/4h alignment, RSI band, >=1.5x volume, score >=8/9\n")
        file.write("Indicators: EMA20/50, MACD, RSI, volume, true-range ATR, funding rate, open interest\n")
        file.write("News: CoinDesk/Cointelegraph/The Block recent RSS headlines with keyword-based risk filter; not AI sentiment.\n")
        file.write("OI trend: current OI/price compared with the prior scheduled-run snapshot.\n")
        file.write("Experimental rule-based scanner; not a validated predictive AI system.\n")
        file.write("No orders are placed by this system. Verify each signal against the current OKX order book and your own risk limits before entering.\n")
        if not results and not analysis_errors and liquid:
            file.write("NO TRADE: no setup met all filters.\n")
        for row in results[:20]:
            file.write(
                f'{row["symbol"]} {row["side"]} score={row["score_9"]}/9 '
                f'entry_ref={row["entry_reference"]} SL={row["stop_loss"]} '
                f'TP1={row["tp1"]} trends={row["trend_15m"]}/{row["trend_1h"]}/{row["trend_4h"]}\n'
            )

    email_lines = [
        f"Scan time UTC: {scan_time}",
        f"Qualified candidates before top-pick filter: {candidate_count}",
        f"Selected highest-ranked signal: {len(results)} (maximum one)",
        f"BTC 1h/4h market bias: {market_bias}",
        f"Recent news headlines loaded: {len(NEWS_ITEMS)}; status: {NEWS_STATUS} (keyword risk filter; not AI sentiment)",
        f"Signal charts generated and attached: {len(chart_paths)} (all generated charts are also in the GitHub Actions artifact).",
        "LIVE MARKET DATA — MANUAL EXECUTION ONLY; no orders have been placed by this system.",
        "Experimental research output; verify manually. No win-rate guarantee.",
        "News: CoinDesk, Cointelegraph and The Block RSS; keyword risk scoring only, not AI sentiment or a guarantee of complete coverage.",
        f"News status: {NEWS_STATUS}. If unavailable, all other mandatory market and risk checks remain active.",
        "Open interest: compared with prior 15-minute scheduled snapshot; first run waits for baseline.",
        f"Scan status: {scan_status}; per-symbol analysis errors: {len(analysis_errors)}.",
        "",
    ]
    if analysis_errors or not liquid:
        email_lines.append("WARNING: Incomplete market scan. No market-wide best signal is claimed.")
    if NEWS_STATUS != "AVAILABLE":
        email_lines.append("NEWS UNAVAILABLE: headline check could not be completed; this is disclosed and is not treated as a positive news check.")
    if not liquid:
        email_lines.append("ERROR: No eligible symbols passed the market-universe filter.")
    for error in analysis_errors[:10]:
        email_lines.append(f'ERROR {error["_symbol"]}: {error["_error"]}')
    for row in results[:15]:
        email_lines.append(
            f'{row["symbol"]} {row["side"]} | score {row["score_9"]}/9 | '
            f'Entry ref {row["entry_reference"]} | SL {row["stop_loss"]} | '
            f'TP1 {row["tp1"]} | TP2 {row["tp2"]} | TP3 {row["tp3"]} | '
            f'15m/1h/4h {row["trend_15m"]}/{row["trend_1h"]}/{row["trend_4h"]}'
        )
    if not results and not analysis_errors and liquid:
        email_lines.append("NO TRADE: no setup met strict filters, or BTC market bias was neutral.")

    for row in results:
        row["news_summary"] = row.get("news_headlines", "")
    html_body = build_signal_email_html(results, scan_time, scan_status, analysis_errors)
    inline_charts = [
        (row["chart_file"], row["_chart_cid"])
        for row in results if row.get("chart_file") and row.get("_chart_cid")
    ]
    if results or scan_status != "COMPLETE":
        try:
            send_email_alert(
                f"OKX Signal Alert: {len(results)} setup(s) | {scan_status}",
                "\n".join(email_lines),
                attachments=chart_paths,
                html_body=html_body,
                inline_charts=inline_charts,
            )
        except Exception as exc:
            print(f"Email alert failed: {exc}")
    else:
        print("No valid setup: no email sent, to avoid repeated NO TRADE emails.")

    print(f"Scan {scan_status.lower()}. Candidate signals: {len(results)}; analysis errors: {len(analysis_errors)}")
    print(Path("scan_summary.txt").read_text(encoding="utf-8"))
    if (analysis_errors or not liquid) and not results:
        raise SystemExit("No reliable scan conclusion: market data was incomplete or no eligible symbols were available.")


if __name__ == "__main__":
    main()
