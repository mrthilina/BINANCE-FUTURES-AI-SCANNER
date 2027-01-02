"""Binance USDⓈ-M Futures liquidity-sweep / MSS / retest scanner.

Public market data only. No API key, account access, or order placement.
"""
import concurrent.futures
import csv
import datetime as dt
import html
import json
import math
import os
from email.utils import parsedate_to_datetime
from pathlib import Path
import re
import shutil
import xml.etree.ElementTree as ET

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = (os.getenv("BINANCE_FUTURES_API_BASE") or "https://fapi.binance.com").rstrip("/")
TIMEOUT = 15
MAX_WORKERS = 8
LIMIT = 120
MIN_QUOTE_VOLUME = float(os.getenv("MIN_QUOTE_VOLUME_USDT", "10000000"))
TIMEFRAMES = ("5m", "15m")
INTERVAL_MS = {"5m": 300000, "15m": 900000, "1h": 3600000, "4h": 14400000, "1d": 86400000}
session = requests.Session()
session.headers.update({"User-Agent": "BinanceUSD-M-LiquidityStructureScanner/1.0"})
retry = Retry(total=3, connect=3, read=2, backoff_factor=0.5,
              status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset(["GET"]))
adapter = HTTPAdapter(max_retries=retry, pool_connections=MAX_WORKERS, pool_maxsize=MAX_WORKERS)
session.mount("https://", adapter)

NEWS_FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "The Block": "https://www.theblock.co/rss.xml",
}
NEWS_ITEMS = []
NEWS_STATUS = "NOT_CHECKED"
NEWS_FEED_STATUS = {}
HIGH_RISK_NEWS = ("hack", "exploit", "breach", "bankruptcy", "insolvency",
                  "exchange suspends", "withdrawals halted", "stablecoin depeg")


def get_json(path, params=None):
    """GET a Binance USDⓈ-M Futures public REST endpoint."""
    response = session.get(BASE + path, params=params, timeout=TIMEOUT)
    if response.status_code == 451:
        raise RuntimeError("Binance USDⓈ-M Futures returned HTTP 451 from this runner region. Server-side market data is unavailable here; no proxy or VPN bypass is attempted.")
    if response.status_code in (403, 418, 429):
        raise RuntimeError(f"Binance USDⓈ-M Futures rejected this request with HTTP {response.status_code}: {response.text[:240]}")
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") not in (None, 0, "0"):
        raise RuntimeError(f"Binance API error {payload.get('code')}: {payload.get('msg', 'unknown')}")
    return payload


def parse_news_datetime(value):
    if not value:
        return None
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
    global NEWS_FEED_STATUS
    found, errors, statuses = [], [], {}
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    atom = "{http://www.w3.org/2005/Atom}"
    for source, url in NEWS_FEEDS.items():
        try:
            response = session.get(url, timeout=TIMEOUT)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            entries = root.findall(".//item")
            is_atom = False
            if not entries:
                entries = root.findall(".//" + atom + "entry")
                is_atom = True
            count = 0
            for entry in entries[:50]:
                title = (entry.findtext("title") or entry.findtext(atom + "title") or "").strip()
                desc = (entry.findtext("description") or entry.findtext(atom + "summary") or "").strip()
                published = (entry.findtext("pubDate") or entry.findtext(atom + "updated") or entry.findtext(atom + "published") or "").strip()
                link = (entry.findtext("link") or "").strip()
                if not link and is_atom:
                    node = entry.find(atom + "link")
                    link = node.attrib.get("href", "") if node is not None else ""
                if not title:
                    continue
                stamp = parse_news_datetime(published)
                if stamp and stamp < cutoff:
                    continue
                blob = re.sub(r"\\s+", " ", re.sub(r"<[^>]+>", " ", title + " " + desc)).strip()
                lower = blob.lower()
                found.append({"source": source, "title": title[:300], "text": blob[:1200],
                              "link": link, "published_utc": stamp.isoformat(timespec="seconds") if stamp else None,
                              "high_risk": any(x in lower for x in HIGH_RISK_NEWS)})
                count += 1
            statuses[source] = "AVAILABLE" if count else "NO_RECENT_HEADLINES"
        except Exception as exc:
            statuses[source] = "UNAVAILABLE"
            errors.append(f"{source}: {type(exc).__name__}: {exc}")
    NEWS_FEED_STATUS = statuses
    if not found:
        raise RuntimeError("No recent headlines available: " + "; ".join(errors))
    unique, seen = [], set()
    for item in found:
        key = re.sub(r"[^a-z0-9]", "", item["title"].lower())[:100]
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique, errors


def ema(series, span):
    return series.ewm(span=span, adjust=False).mean()


def rsi(close, period=14):
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    result = 100 - 100 / (1 + rs)
    result = result.mask((loss == 0) & (gain > 0), 100.0)
    result = result.mask((gain == 0) & (loss > 0), 0.0)
    return result.mask((gain == 0) & (loss == 0), 50.0)


def true_range_atr(df, period=14):
    previous = df["close"].shift(1)
    ranges = pd.concat([df["high"] - df["low"], (df["high"] - previous).abs(),
                        (df["low"] - previous).abs()], axis=1)
    return ranges.max(axis=1).ewm(alpha=1 / period, adjust=False).mean()


def ticker_quote_volume_usdt(ticker):
    """Binance 24h ticker quoteVolume is already denominated in USDT."""
    return float(ticker.get("quoteVolume", 0) or 0)


def get_candles(symbol, interval, limit=LIMIT):
    if interval not in INTERVAL_MS:
        raise ValueError(f"Unsupported Binance interval: {interval}")
    raw = get_json("/fapi/v1/klines", {"symbol": symbol, "interval": interval, "limit": str(min(1500, limit))})
    if not isinstance(raw, list) or not raw:
        return None
    now_ms = int(dt.datetime.now(dt.timezone.utc).timestamp() * 1000)
    rows = []
    for item in raw:
        if len(item) < 8 or int(item[6]) >= now_ms:
            continue
        rows.append({"open_time": int(item[0]), "open": float(item[1]), "high": float(item[2]),
                     "low": float(item[3]), "close": float(item[4]), "volume": float(item[5]),
                     "quote_volume": float(item[7]), "close_time": int(item[6])})
    if not rows:
        return None
    frame = pd.DataFrame(rows).sort_values("open_time").reset_index(drop=True)
    minimum = 55 if interval in ("5m", "15m") else 30 if interval in ("1h", "4h") else 2
    return frame if len(frame) >= minimum else None


def market_structure_bias(frame, swing=2):
    """HH+HL = bullish; LH+LL = bearish; otherwise neutral."""
    if frame is None or len(frame) < 30:
        return "NEUTRAL"
    highs, lows = [], []
    start = max(swing, len(frame) - 100)
    for i in range(start, len(frame) - swing):
        high = float(frame["high"].iloc[i])
        low = float(frame["low"].iloc[i])
        if high >= float(frame["high"].iloc[i-swing:i+swing+1].max()):
            highs.append((i, high))
        if low <= float(frame["low"].iloc[i-swing:i+swing+1].min()):
            lows.append((i, low))
    if len(highs) < 2 or len(lows) < 2:
        return "NEUTRAL"
    higher_high = highs[-1][1] > highs[-2][1]
    higher_low = lows[-1][1] > lows[-2][1]
    lower_high = highs[-1][1] < highs[-2][1]
    lower_low = lows[-1][1] < lows[-2][1]
    if higher_high and higher_low:
        return "BULLISH"
    if lower_high and lower_low:
        return "BEARISH"
    return "NEUTRAL"


def timeframe_state(frame):
    bias = market_structure_bias(frame)
    last = float(frame["close"].iloc[-1]) if frame is not None and len(frame) else float("nan")
    e20 = float(ema(frame["close"], 20).iloc[-1]) if frame is not None and len(frame) else float("nan")
    e50 = float(ema(frame["close"], 50).iloc[-1]) if frame is not None and len(frame) else float("nan")
    return bias, last, e20, e50


def market_context(symbol, price):
    premium = get_json("/fapi/v1/premiumIndex", {"symbol": symbol})
    oi = get_json("/fapi/v1/openInterest", {"symbol": symbol})
    funding = float(premium.get("lastFundingRate", 0) or 0)
    open_interest = float(oi.get("openInterest", 0) or 0)
    return funding, open_interest, open_interest * price


def _pivot_levels(frame, before_index, kind, lookback=40, swing=2):
    start = max(swing, before_index - lookback)
    found = []
    col = "high" if kind == "high" else "low"
    for i in range(start, before_index - swing):
        value = float(frame[col].iloc[i])
        window = frame[col].iloc[i-swing:i+swing+1]
        is_pivot = value >= float(window.max()) if kind == "high" else value <= float(window.min())
        if is_pivot:
            found.append((i, value))
    return found


def session_levels(symbol, hourly=None):
    daily = get_candles(symbol, "1d", 10)
    if hourly is None:
        hourly = get_candles(symbol, "1h", 36)
    if daily is None or len(daily) < 2 or hourly is None:
        return None
    previous_day = daily.iloc[-1]
    pdh, pdl = float(previous_day["high"]), float(previous_day["low"])
    now = dt.datetime.now(dt.timezone.utc)
    day_start = dt.datetime(now.year, now.month, now.day, tzinfo=dt.timezone.utc)
    day_start_ms = int(day_start.timestamp() * 1000)
    asia_end_ms = day_start_ms + 8 * 3600000
    asia = hourly[(hourly["open_time"] >= day_start_ms) & (hourly["open_time"] < asia_end_ms)]
    asia_high = float(asia["high"].max()) if len(asia) else None
    asia_low = float(asia["low"].min()) if len(asia) else None
    return {"PDH": pdh, "PDL": pdl, "ASIA_HIGH": asia_high, "ASIA_LOW": asia_low,
            "asia_complete": now.hour >= 8}


def find_sweep_mss_retest(frame, levels, timeframe):
    """Return only a fully completed sweep -> structure break -> retest sequence."""
    if frame is None or len(frame) < 60 or not levels:
        return None
    asia_complete = bool(levels.get("asia_complete"))
    # Only actual price levels may be tested; metadata must never become a price.
    allowed_levels = ("PDH", "PDL", "ASIA_HIGH", "ASIA_LOW")
    levels = {k: v for k, v in levels.items()
              if k in allowed_levels and (asia_complete or k not in ("ASIA_HIGH", "ASIA_LOW"))}
    if not levels:
        return None
    last = len(frame) - 1
    atr = float(true_range_atr(frame).iloc[-1])
    if not math.isfinite(atr) or atr <= 0:
        return None
    # Retest must be one of the latest two completed candles; no stale setups.
    for retest_i in (last, last - 1):
        retest = frame.iloc[retest_i]
        for sweep_i in range(retest_i - 2, max(20, retest_i - 10) - 1, -1):
            sweep = frame.iloc[sweep_i]
            # Identify the prior opposing swing before the sweep.
            prior_highs = _pivot_levels(frame, sweep_i, "high", lookback=35)
            prior_lows = _pivot_levels(frame, sweep_i, "low", lookback=35)
            break_high = prior_highs[-1][1] if prior_highs else None
            break_low = prior_lows[-1][1] if prior_lows else None
            for level_name, level_value in levels.items():
                if level_value is None or not math.isfinite(float(level_value)):
                    continue
                level = float(level_value)
                bullish_sweep = float(sweep["low"]) < level and float(sweep["close"]) > level
                bearish_sweep = float(sweep["high"]) > level and float(sweep["close"]) < level
                if bullish_sweep and break_high is not None:
                    shift_i = next((i for i in range(sweep_i + 1, retest_i)
                                    if float(frame["close"].iloc[i]) > break_high), None)
                    if shift_i is None:
                        continue
                    shift_level = break_high
                    retest_ok = float(retest["low"]) <= shift_level * 1.001 and float(retest["close"]) > shift_level and float(retest["close"]) > float(retest["open"])
                    if not retest_ok:
                        continue
                    wick = float(sweep["low"])
                    entry = float(retest["close"])
                    stop = wick - max(atr * 0.10, entry * 0.0002)
                    risk = entry - stop
                    if risk <= 0:
                        continue
                    return {"side": "LONG", "timeframe": timeframe, "level_name": level_name,
                            "level_price": level, "sweep_wick": wick, "shift_level": shift_level,
                            "sweep_time": int(sweep["open_time"]) // 1000,
                            "shift_time": int(frame["open_time"].iloc[shift_i]) // 1000,
                            "retest_time": int(retest["open_time"]) // 1000,
                            "entry": entry, "stop": stop, "target": entry + 2 * risk,
                            "risk_reward": "1:2", "atr": atr, "sweep_index": sweep_i,
                            "shift_index": shift_i, "retest_index": retest_i}
                if bearish_sweep and break_low is not None:
                    shift_i = next((i for i in range(sweep_i + 1, retest_i)
                                    if float(frame["close"].iloc[i]) < break_low), None)
                    if shift_i is None:
                        continue
                    shift_level = break_low
                    retest_ok = float(retest["high"]) >= shift_level * 0.999 and float(retest["close"]) < shift_level and float(retest["close"]) < float(retest["open"])
                    if not retest_ok:
                        continue
                    wick = float(sweep["high"])
                    entry = float(retest["close"])
                    stop = wick + max(atr * 0.10, entry * 0.0002)
                    risk = stop - entry
                    if risk <= 0:
                        continue
                    return {"side": "SHORT", "timeframe": timeframe, "level_name": level_name,
                            "level_price": level, "sweep_wick": wick, "shift_level": shift_level,
                            "sweep_time": int(sweep["open_time"]) // 1000,
                            "shift_time": int(frame["open_time"].iloc[shift_i]) // 1000,
                            "retest_time": int(retest["open_time"]) // 1000,
                            "entry": entry, "stop": stop, "target": entry - 2 * risk,
                            "risk_reward": "1:2", "atr": atr, "sweep_index": sweep_i,
                            "shift_index": shift_i, "retest_index": retest_i}
    return None


def analyze_symbol(symbol, quote_volume):
    frames = {tf: get_candles(symbol, tf) for tf in ("5m", "15m", "1h", "4h")}
    if any(value is None for value in frames.values()):
        raise RuntimeError("Incomplete completed-candle data")
    bias_1h = market_structure_bias(frames["1h"])
    bias_4h = market_structure_bias(frames["4h"])
    if bias_1h not in ("BULLISH", "BEARISH") or bias_1h != bias_4h:
        return None
    levels = session_levels(symbol, frames["1h"])
    if not levels:
        raise RuntimeError("PDH/PDL or Asia session data unavailable")
    candidates = []
    for tf in TIMEFRAMES:
        candidate = find_sweep_mss_retest(frames[tf], levels, tf)
        if candidate and candidate["side"] == ("LONG" if bias_1h == "BULLISH" else "SHORT"):
            candidate["symbol"] = symbol
            candidate["hourly_bias"] = bias_1h
            candidate["four_hour_bias"] = bias_4h
            candidate["quote_volume_24h"] = quote_volume
            candidate["funding_rate"] = None
            candidate["open_interest"] = None
            candidate["open_interest_usd"] = None
            candidates.append(candidate)
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x["retest_time"], x["timeframe"] == "15m"), reverse=True)
    best = candidates[0]
    try:
        funding, oi, oi_usd = market_context(symbol, best["entry"])
        best.update({"funding_rate": funding, "open_interest": oi, "open_interest_usd": oi_usd})
    except Exception as exc:
        best["positioning_status"] = "UNAVAILABLE: " + type(exc).__name__
    best["time_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    best["entry_reference"] = round(best["entry"], 12)
    best["stop_loss"] = round(best["stop"], 12)
    best["tp1"] = round(best["target"], 12)
    best["tp2"] = None
    best["tp3"] = None
    best["risk_reward_tp1"] = "1:2"
    best["trend_1h"] = bias_1h
    best["trend_4h"] = bias_4h
    best["trend_15m"] = market_structure_bias(frames["15m"])
    best["trend_5m"] = market_structure_bias(frames["5m"])
    best["rsi_15m"] = round(float(rsi(frames["15m"]["close"]).iloc[-1]), 2)
    best["volume_ratio_15m"] = round(float(frames["15m"]["quote_volume"].iloc[-1] /
        max(frames["15m"]["quote_volume"].iloc[-21:-1].mean(), 1e-12)), 2)
    best["score_9"] = 0  # no probability score is used by this strategy
    best["reasons"] = (f'{best["level_name"]} liquidity sweep; close reclaimed level; '
                       f'{best["timeframe"]} MSS/CHoCH and retest confirmed; 1H/4H structure aligned.')
    return best


def create_signal_chart(symbol, row, output_dir="chart_images"):
    timeframe = row.get("timeframe", "15m")
    df = get_candles(symbol, timeframe)
    if df is None or len(df) < 55:
        raise RuntimeError(f"Insufficient completed {timeframe} candles to chart {symbol}")
    df = df.tail(100).copy().reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(13, 7))
    for x, candle in enumerate(df.itertuples(index=False)):
        up = candle.close >= candle.open
        color = "#16a34a" if up else "#dc2626"
        ax.vlines(x, candle.low, candle.high, color=color, linewidth=1)
        lower = min(candle.open, candle.close)
        height = max(abs(candle.close - candle.open), max(candle.close, 1) * 0.00002)
        ax.add_patch(Rectangle((x - .32, lower), .64, height, facecolor=color, edgecolor=color))
    for label, key, color in (("Entry", "entry_reference", "#2563eb"),
                              ("Stop Loss", "stop_loss", "#dc2626"),
                              ("TP 2R", "tp1", "#16a34a"),
                              ("Liquidity", "level_price", "#d97706"),
                              ("MSS/CHoCH", "shift_level", "#7c3aed"),
                              ("Sweep wick", "sweep_wick", "#ea580c")):
        value = row.get(key)
        if value is not None:
            ax.axhline(float(value), linestyle="--", linewidth=1, label=f"{label}: {value:g}", color=color)
    ax.set_title(f'{symbol} | {row["side"]} | {timeframe} | Liquidity sweep → MSS → retest')
    ax.set_ylabel("USDT price")
    ax.grid(alpha=.2)
    ax.legend(loc="best", fontsize=8, ncol=2)
    step = max(1, len(df) // 8)
    labels = pd.to_datetime(pd.to_numeric(df["open_time"]), unit="ms", utc=True).dt.strftime("%m-%d %H:%M")
    ax.set_xticks(list(range(0, len(df), step)))
    ax.set_xticklabels(labels.iloc[::step], rotation=25)
    fig.text(.01, .01, "Binance USDⓈ-M Futures public data · reference levels only · no orders placed", fontsize=8)
    fig.tight_layout(rect=(0, .025, 1, 1))
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    out = Path(output_dir) / f'{symbol}_{row["side"]}_{timeframe}.png'
    fig.savefig(out, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return str(out)


def send_email_alert(subject, body, attachments=()):
    import smtplib
    from email.message import EmailMessage
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "")
    recipient = os.getenv("ALERT_TO")
    if not all((user, password, recipient)):
        print("Email skipped: SMTP_USER / SMTP_APP_PASSWORD / ALERT_TO secrets not configured.")
        return
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = user, recipient, subject
    message.set_content(body)
    for file in attachments:
        path = Path(file)
        if path.is_file():
            message.add_attachment(path.read_bytes(), maintype="image", subtype="png", filename=path.name)
    import smtplib
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
        server.login(user, password)
        server.send_message(message)


def main():
    global NEWS_ITEMS, NEWS_STATUS
    scan_time = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    output = Path("web/data/latest.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        exchange = get_json("/fapi/v1/exchangeInfo")
        tickers = get_json("/fapi/v1/ticker/24hr")
        active = {x["symbol"] for x in exchange.get("symbols", [])
                  if x.get("status") == "TRADING" and x.get("contractType") == "PERPETUAL"
                  and x.get("quoteAsset") == "USDT"}
        volumes = {x["symbol"]: ticker_quote_volume_usdt(x) for x in tickers if x.get("symbol") in active}
        universe = sorted(((s, v) for s, v in volumes.items() if v >= MIN_QUOTE_VOLUME),
                          key=lambda x: x[1], reverse=True)
        if not universe:
            raise RuntimeError("No active USDT perpetuals passed the minimum quote-volume filter")
    except Exception as exc:
        failed = {"scan_status": "FAILED", "scan_time_utc": scan_time, "source": "BINANCE_USDM_FUTURES",
                  "error": f"{type(exc).__name__}: {exc}", "symbols_scanned": 0, "scanned_coins": [],
                  "candidate_count": 0, "analysis_error_count": 1, "signals": [],
                  "mode": "Public market data only; manual execution; no orders placed."}
        output.write_text(json.dumps(failed, indent=2), encoding="utf-8")
        print(failed["error"])
        return

    try:
        NEWS_ITEMS, errors = load_news()
        NEWS_STATUS = "PARTIAL" if errors else "AVAILABLE"
    except Exception:
        NEWS_ITEMS, NEWS_STATUS = [], "UNAVAILABLE"

    results, errors = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_map = {pool.submit(analyze_symbol, symbol, volume): symbol for symbol, volume in universe}
        for future in concurrent.futures.as_completed(future_map):
            symbol = future_map[future]
            try:
                result = future.result()
                if result:
                    results.append(result)
            except Exception as exc:
                errors.append({"symbol": symbol, "error": f"{type(exc).__name__}: {str(exc)[:180]}"})
    # Never label a partial universe as the market-wide best signal.
    results.sort(key=lambda x: (x["retest_time"], x["timeframe"] == "15m"), reverse=True)
    selected = results[:1] if not errors else []
    chart_paths = []
    for signal in selected:
        try:
            chart = create_signal_chart(signal["symbol"], signal)
            signal["chart_file"] = chart
            chart_paths.append(chart)
        except Exception as exc:
            signal["chart_status"] = "UNAVAILABLE: " + type(exc).__name__
    for signal in selected:
        signal["chart_status"] = signal.get("chart_status", "AVAILABLE")
        signal["chart_url"] = "./charts/" + Path(signal.get("chart_file", "")).name if signal.get("chart_file") else ""
        signal["time"] = signal["retest_time"]
    chart_dir = Path("web/charts")
    chart_dir.mkdir(parents=True, exist_ok=True)
    for old in chart_dir.glob("*.png"):
        old.unlink()
    for chart in chart_paths:
        shutil.copy2(chart, chart_dir / Path(chart).name)

    payload = {
        "source": "BINANCE_USDM_FUTURES",
        "scan_status": "PARTIAL" if errors else "COMPLETE",
        "scan_time_utc": scan_time,
        "news_status": NEWS_STATUS,
        "news_feed_status": NEWS_FEED_STATUS,
        "symbols_scanned": len(universe),
        "scanned_coins": [{"symbol": symbol, "quote_volume_24h": round(volume, 2)} for symbol, volume in universe],
        "candidate_count": len(results),
        "analysis_error_count": len(errors),
        "analysis_errors": errors[:30],
        "signals": [{k: v for k, v in signal.items() if k not in ("chart_file", "entry", "stop", "target", "atr", "sweep_index", "shift_index", "retest_index")} for signal in selected],
        "news_items": [{"source": x["source"], "title": x["title"], "link": x["link"],
                        "published_utc": x["published_utc"], "high_risk": x["high_risk"]} for x in NEWS_ITEMS[:30]],
        "mode": "Binance USDⓈ-M Futures public market data; manual execution only; no orders placed.",
        "strategy": "PDH/PDL or Asia liquidity sweep → MSS/CHoCH → retest; 1H/4H market structure alignment; 5m/15m entry; 1:2 R:R."
    }
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    summary = [
        f"Scan time UTC: {scan_time}", "Exchange: Binance USDⓈ-M Futures",
        f"Eligible active USDT perpetuals: {len(universe)}",
        f"Qualified sweep/MSS/retest candidates: {len(results)}",
        f"Selected signals: {len(selected)} (maximum one)",
        f"Scan status: {payload['scan_status']}",
        f"Per-symbol analysis errors: {len(errors)}",
        "Entry: completed 5m/15m retest candle close; SL beyond sweep wick; TP exactly 2R.",
        "Higher timeframe filter: 1H and 4H market structure must agree.",
        "Asia range: UTC 00:00–08:00; PDH/PDL from the last fully closed daily candle.",
        "No exchange orders are placed. Signals are experimental and not a guarantee."
    ]
    Path("scan_summary.txt").write_text("\\n".join(summary) + "\\n", encoding="utf-8")
    if selected:
        signal = selected[0]
        body = "\\n".join(summary + [f'{signal["symbol"]} {signal["side"]} {signal["timeframe"]}',
            f'Entry {signal["entry_reference"]} | SL {signal["stop_loss"]} | TP 2R {signal["tp1"]}',
            signal["reasons"]])
        send_email_alert("Binance Futures signal: " + signal["symbol"] + " " + signal["side"], body, chart_paths)
    print("\\n".join(summary))


if __name__ == "__main__":
    main()
