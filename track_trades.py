"""Persist and evaluate scanner signals against completed Binance USDⓈ-M Futures 15m candles.

Touches are observations, not verified exchange fills. If SL and TP occur in one
candle, the tracker conservatively assumes SL first because OHLC cannot reveal order.
"""
import datetime as dt
import hashlib
import json
import re
import shutil
from pathlib import Path

import pandas as pd
import scanner

LATEST = Path("web/data/latest.json")
HISTORY = Path("web/data/trade-history.json")
CHARTS = Path("web/charts/history")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def iso_ms(value):
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return int(parsed.timestamp() * 1000)
    except Exception:
        return 0


def load_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def fetch_closed_candles(symbol, start_time_ms=0):
    """Fetch every completed 15m candle after the last recorded check.

    Binance returns at most 1,500 klines per request. Paginate by candle open
    time so a long workflow outage cannot silently skip TP/SL touches.
    """
    now_ms = int(dt.datetime.now(dt.timezone.utc).timestamp() * 1000)
    cursor = max(0, int(start_time_ms or 0))
    rows = []
    while cursor < now_ms:
        raw = scanner.get_json(
            "/fapi/v1/klines",
            {"symbol": symbol, "interval": "15m", "startTime": str(cursor),
             "endTime": str(now_ms), "limit": "1500"},
        )
        if not raw:
            break
        for item in raw:
            if len(item) < 8 or int(item[6]) >= now_ms:
                continue
            if int(item[0]) < cursor:
                continue
            rows.append({
                "ts": int(item[0]), "open": float(item[1]), "high": float(item[2]),
                "low": float(item[3]), "close": float(item[4]), "volume": float(item[5]),
                "vol_ccy": float(item[5]), "vol_quote": float(item[7]), "confirm": "1"
            })
        next_cursor = int(raw[-1][0]) + 900000
        if next_cursor <= cursor:
            raise RuntimeError("Binance kline pagination did not advance")
        cursor = next_cursor
        if len(raw) < 1500:
            break
    columns = ["ts", "open", "high", "low", "close", "volume", "vol_ccy", "vol_quote", "confirm"]
    return pd.DataFrame(rows, columns=columns).drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


def price_touched(side, candle, level, kind):
    if level is None:
        return False
    level = float(level)
    if side == "LONG":
        return float(candle["low"]) <= level if kind == "SL" else float(candle["high"]) >= level
    return float(candle["high"]) >= level if kind == "SL" else float(candle["low"]) <= level


def evaluate_trade(trade, frame):
    if frame.empty or trade.get("status") not in ("OPEN", "TP1_HIT", "TP2_HIT"):
        return
    last_checked = int(trade.get("last_checked_ms") or iso_ms(trade.get("opened_at_utc")))
    targets = [trade.get("tp1"), trade.get("tp2"), trade.get("tp3")]
    hits = trade.setdefault("target_hits", [])
    for candle in frame.to_dict("records"):
        ts = int(candle["ts"])
        if ts <= last_checked:
            continue
        sl_hit = price_touched(trade["side"], candle, trade.get("stop_loss"), "SL")
        next_targets = [i for i, target in enumerate(targets, 1) if target is not None and str(i) not in hits]
        target_hits_now = [
            i for i in next_targets
            if price_touched(trade["side"], candle, targets[i - 1], "TP")
        ]
        if sl_hit:
            trade["status"] = "SL_HIT" if not hits else "SL_AFTER_" + hits[-1]
            trade["exit_reference"] = trade.get("stop_loss")
            trade["same_candle_sl_tp_ambiguous"] = bool(target_hits_now)
            trade["outcome_note"] = (
                "Stop assumed first: this candle also touched a target, but OHLC data cannot show intrabar order."
                if target_hits_now else "Stop-loss level touched by a completed Binance 15m candle."
            )
            trade["closed_at_utc"] = dt.datetime.fromtimestamp((ts + 900000) / 1000, dt.timezone.utc).isoformat(timespec="seconds")
            trade["last_checked_ms"] = ts
            trade["last_checked_at_utc"] = dt.datetime.fromtimestamp((ts + 900000) / 1000, dt.timezone.utc).isoformat(timespec="seconds")
            break
        for i in target_hits_now:
            hits.append(str(i))
            trade["status"] = "TP" + str(i) + "_HIT"
            trade["last_target_touched"] = i
            trade.setdefault("target_hit_times", {})[str(i)] = dt.datetime.fromtimestamp((ts + 900000) / 1000, dt.timezone.utc).isoformat(timespec="seconds")
            trade["outcome_note"] = "TP" + str(i) + " level touched by a completed 15m candle; actual fill is not verified."
        trade["last_checked_ms"] = ts
        trade["last_checked_at_utc"] = dt.datetime.fromtimestamp((ts + 900000) / 1000, dt.timezone.utc).isoformat(timespec="seconds")
        if "1" in hits and trade.get("tp2") is None and trade.get("tp3") is None:
            trade["status"] = "TP1_HIT"
            trade["exit_reference"] = trade.get("tp1")
            trade["closed_at_utc"] = dt.datetime.fromtimestamp((ts + 900000) / 1000, dt.timezone.utc).isoformat(timespec="seconds")
            break
        if "3" in hits:
            trade["status"] = "TP3_HIT"
            trade["exit_reference"] = trade.get("tp3")
            trade["closed_at_utc"] = dt.datetime.fromtimestamp((ts + 900000) / 1000, dt.timezone.utc).isoformat(timespec="seconds")
            break


def main():
    latest = load_json(LATEST, {})
    history = load_json(HISTORY, {"updated_at_utc": None, "trades": []})
    trades = history.get("trades", [])
    if not isinstance(trades, list):
        trades = []
    # Keep only valid Binance USDⓈ-M USDT perpetual symbols in this journal.
    trades = [t for t in trades if re.fullmatch(r"[A-Z0-9]{2,20}USDT", str(t.get("symbol", "")))]

    signals = latest.get("signals", []) if isinstance(latest.get("signals"), list) else []
    signal = signals[0] if signals else None
    identity = None
    if signal and signal.get("side") in ("LONG", "SHORT") and signal.get("symbol"):
        identity = "|".join([str(signal["symbol"]), str(signal["side"]), str(signal.get("timeframe") or ""), str(signal.get("retest_time") or signal.get("time_utc") or ""), str(signal.get("entry_reference") or ""), str(signal.get("stop_loss") or "")])
    current_identity = history.get("current_signal_identity")
    if identity and identity != current_identity:
        seed = "|".join(str(signal.get(k, "")) for k in ("time_utc", "symbol", "side", "entry_reference", "stop_loss"))
        trade_id = hashlib.sha256(seed.encode()).hexdigest()[:16]
        record = dict(signal)
        record["signal_identity"] = identity
        opened_at = signal.get("time_utc") or latest.get("scan_time_utc") or utc_now()
        record.update({
            "id": trade_id,
            "opened_at_utc": opened_at,
            "last_checked_ms": iso_ms(opened_at),
            "last_checked_at_utc": opened_at,
            "status": "OPEN",
            "target_hits": [],
            "target_hit_times": {},
            "same_candle_sl_tp_ambiguous": False,
            "outcome_note": "Waiting for completed Binance 15m candles to touch a level.",
        })
        source_chart = record.get("chart_url", "")
        if source_chart.startswith("./"):
            source_path = Path("web") / source_chart[2:]
            if source_path.is_file():
                CHARTS.mkdir(parents=True, exist_ok=True)
                saved = CHARTS / (trade_id + ".png")
                shutil.copy2(source_path, saved)
                record["chart_url"] = "./charts/history/" + saved.name
        trades.append(record)
        history["current_signal_identity"] = identity
    elif not identity and latest.get("scan_status") == "COMPLETE":
        # A clean NO TRADE scan ends the previous signal episode.
        history["current_signal_identity"] = None

    # Fetch candles once per symbol, starting just after the oldest open trade's
    # last checked candle. This avoids duplicate API calls and preserves gaps
    # after long workflow outages.
    open_by_symbol = {}
    for trade in trades:
        if trade.get("status") in ("OPEN", "TP1_HIT", "TP2_HIT") and not trade.get("closed_at_utc"):
            open_by_symbol.setdefault(trade["symbol"], []).append(trade)

    for symbol, symbol_trades in open_by_symbol.items():
        try:
            earliest = min(
                int(t.get("last_checked_ms") or iso_ms(t.get("opened_at_utc")))
                for t in symbol_trades
            )
            frame = fetch_closed_candles(symbol, earliest + 1)
            for trade in symbol_trades:
                evaluate_trade(trade, frame)
                trade["tracking_status"] = "UPDATED"
                trade.pop("tracking_error", None)
        except Exception as exc:
            for trade in symbol_trades:
                trade["tracking_status"] = "TEMPORARILY_UNAVAILABLE"
                trade["tracking_error"] = type(exc).__name__ + ": " + str(exc)[:180]



    trades.sort(key=lambda item: item.get("opened_at_utc", ""), reverse=True)
    history = {
        "updated_at_utc": utc_now(),
        "current_signal_identity": history.get("current_signal_identity"),
        "tracking_note": "Candle level touches are estimates, not verified fills. Same-candle SL/TP is resolved conservatively as SL first.",
        "trades": trades[:300],
    }
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(history, indent=2), encoding="utf-8")
    print("Trade history records:", len(history["trades"]))


if __name__ == "__main__":
    main()
