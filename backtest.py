"""Historical 15m replay of the Binance liquidity-sweep / MSS / retest rules.

This is a research simulation, not a full exchange execution replay. It uses
completed OHLCV bars, conservative stop-first handling for same-bar SL/TP,
and explicit fee/slippage assumptions. Historical funding/OI/news are excluded.
"""
import csv
import datetime as dt
import json
import math
from pathlib import Path

import pandas as pd

from scanner import (
    get_json, market_structure_bias, find_sweep_mss_retest,
    ticker_quote_volume_usdt, true_range_atr, ema, rsi,
)

LIMIT = 1500
LOOKBACK_DAYS = 30
MAX_SYMBOLS = 10
MIN_QUOTE_VOLUME = 10_000_000
FEE_PER_SIDE = 0.0005
SLIPPAGE_PER_SIDE = 0.0002


def history_candles(symbol, interval="15m", days=LOOKBACK_DAYS):
    end_ms = int(dt.datetime.now(dt.timezone.utc).timestamp() * 1000)
    start_ms = end_ms - days * 86400000
    rows, cursor = [], start_ms
    while cursor < end_ms:
        batch = get_json("/fapi/v1/klines", {
            "symbol": symbol, "interval": interval, "limit": str(LIMIT),
            "startTime": str(cursor), "endTime": str(end_ms)
        })
        if not batch:
            break
        rows.extend(batch)
        newest = max(int(item[0]) for item in batch)
        next_cursor = newest + (300000 if interval == "5m" else 900000 if interval == "15m" else 3600000 if interval == "1h" else 14400000 if interval == "4h" else 86400000)
        if next_cursor <= cursor:
            break
        cursor = next_cursor
        if len(batch) < 2:
            break
    if not rows:
        return None
    frame = pd.DataFrame([{
        "open_time": int(x[0]), "open": float(x[1]), "high": float(x[2]),
        "low": float(x[3]), "close": float(x[4]), "volume": float(x[5]),
        "quote_volume": float(x[7]), "close_time": int(x[6])
    } for x in rows if len(x) >= 8])
    frame = frame.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
    frame = frame[frame["close_time"] < end_ms].reset_index(drop=True)
    return frame if len(frame) >= 300 else None


def add_indicators(frame):
    out = frame.copy()
    out["ema20"] = ema(out["close"], 20)
    out["ema50"] = ema(out["close"], 50)
    out["rsi"] = rsi(out["close"])
    out["atr"] = true_range_atr(out)
    out["vol_ratio"] = out["volume"] / out["volume"].shift(1).rolling(20).mean()
    out["trend"] = "NEUTRAL"
    out.loc[out["close"] > out["ema20"], "trend"] = "BULLISH"
    out.loc[out["close"] < out["ema20"], "trend"] = "BEARISH"
    return out


def resample_ohlcv(frame, rule):
    indexed = frame.copy()
    indexed["open_time"] = pd.to_datetime(indexed["open_time"], unit="ms", utc=True)
    indexed = indexed.set_index("open_time")
    out = indexed.resample(rule, label="right", closed="left").agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum"
    }).dropna().reset_index()
    out["open_time"] = (out["open_time"].astype("int64") // 1_000_000).astype("int64")
    return add_indicators(out)


def historical_levels(data, hourly, daily, ts):
    daily_before = daily[daily["open_time"] <= ts]
    if len(daily_before) < 2:
        return None
    previous_day = daily_before.iloc[-1]
    date = dt.datetime.fromtimestamp(ts / 1000, dt.timezone.utc)
    day_start = dt.datetime(date.year, date.month, date.day, tzinfo=dt.timezone.utc)
    start_ms = int(day_start.timestamp() * 1000)
    end_ms = start_ms + 8 * 3600000
    asia = hourly[(hourly["open_time"] > start_ms) & (hourly["open_time"] <= end_ms) & (hourly["open_time"] <= ts)]
    return {
        "PDH": float(previous_day["high"]), "PDL": float(previous_day["low"]),
        "ASIA_HIGH": float(asia["high"].max()) if len(asia) else None,
        "ASIA_LOW": float(asia["low"].min()) if len(asia) else None,
        "asia_complete": date.hour >= 8,
    }


def run_symbol_test(symbol, data):
    if data is None or len(data) < 300:
        return []
    hourly_all = resample_ohlcv(data, "1h")
    four_hour_all = resample_ohlcv(data, "4h")
    daily_all = resample_ohlcv(data, "1d")
    trades, i = [], 120
    while i < len(data) - 30:
        ts = int(data.iloc[i]["open_time"])
        hourly = hourly_all[hourly_all["open_time"] <= ts]
        four_hour = four_hour_all[four_hour_all["open_time"] <= ts]
        if len(hourly) < 30 or len(four_hour) < 30:
            i += 1
            continue
        bias_1h = market_structure_bias(hourly)
        bias_4h = market_structure_bias(four_hour)
        if bias_1h not in ("BULLISH", "BEARISH") or bias_1h != bias_4h:
            i += 1
            continue
        levels = historical_levels(data, hourly_all, daily_all, ts)
        if not levels:
            i += 1
            continue
        prefix = data.iloc[:i + 1].reset_index(drop=True)
        setup = find_sweep_mss_retest(prefix, levels, "15m")
        if not setup or setup["side"] != ("LONG" if bias_1h == "BULLISH" else "SHORT"):
            i += 1
            continue
        entry_i = i + 1
        entry = float(data.iloc[entry_i]["open"])
        stop = float(setup["stop"])
        risk = entry - stop if setup["side"] == "LONG" else stop - entry
        if risk <= 0 or not math.isfinite(risk):
            i += 1
            continue
        target = entry + 2 * risk if setup["side"] == "LONG" else entry - 2 * risk
        exit_price = float(data.iloc[min(entry_i + 24, len(data) - 1)]["close"])
        exit_i, outcome = min(entry_i + 24, len(data) - 1), "TIME_EXIT"
        for j in range(entry_i, min(entry_i + 25, len(data))):
            candle = data.iloc[j]
            if setup["side"] == "LONG":
                hit_sl, hit_tp = float(candle["low"]) <= stop, float(candle["high"]) >= target
            else:
                hit_sl, hit_tp = float(candle["high"]) >= stop, float(candle["low"]) <= target
            if hit_sl:
                exit_price, exit_i, outcome = stop, j, "LOSS"
                break
            if hit_tp:
                exit_price, exit_i, outcome = target, j, "WIN"
                break
        gross = (exit_price / entry - 1) if setup["side"] == "LONG" else (entry / exit_price - 1)
        net = gross - 2 * (FEE_PER_SIDE + SLIPPAGE_PER_SIDE)
        trades.append({
            "symbol": symbol, "side": setup["side"],
            "entry_time_utc": dt.datetime.fromtimestamp(int(data.iloc[entry_i]["open_time"]) / 1000, dt.timezone.utc).isoformat(),
            "entry": entry, "stop_loss": stop, "target_2r": target, "exit": exit_price,
            "outcome": outcome, "net_return_pct": round(net * 100, 4),
            "bars_held": exit_i - entry_i, "timeframe": "15m",
        })
        i = exit_i + 1
    return trades


def main():
    Path("backtest").mkdir(exist_ok=True)
    try:
        exchange = get_json("/fapi/v1/exchangeInfo")
        tickers = get_json("/fapi/v1/ticker/24hr")
        active = {x["symbol"] for x in exchange.get("symbols", [])
                  if x.get("status") == "TRADING" and x.get("contractType") == "PERPETUAL"
                  and x.get("quoteAsset") == "USDT"}
        universe = sorted(
            ((x["symbol"], ticker_quote_volume_usdt(x)) for x in tickers
             if x.get("symbol") in active and ticker_quote_volume_usdt(x) >= MIN_QUOTE_VOLUME),
            key=lambda item: item[1], reverse=True
        )[:MAX_SYMBOLS]
        if not universe:
            raise RuntimeError("No Binance USDT perpetuals passed the historical-test liquidity filter.")
    except Exception as exc:
        report = {
            "report_type": "BINANCE_USDM_15M_SWEEP_MSS_RETEST_BACKTEST",
            "status": "FAILED",
            "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "exchange": "Binance USDⓈ-M Futures",
            "symbols": [], "symbols_tested": [], "lookback": f"up to {LOOKBACK_DAYS} days",
            "days_requested": LOOKBACK_DAYS, "timeframe": "15m only", "trades": 0,
            "error": type(exc).__name__ + ": " + str(exc),
            "limitations": ["No historical result is available because Binance market data could not be retrieved."]
        }
        Path("backtest/report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        with open("backtest/trades.csv", "w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerow(["symbol", "side", "entry_time_utc", "entry", "stop_loss", "target_2r", "exit", "outcome", "net_return_pct", "bars_held", "timeframe"])
        print(json.dumps(report, indent=2))
        return
    all_trades, errors = [], []
    for symbol, _volume in universe:
        try:
            frame = history_candles(symbol)
            if frame is None:
                errors.append({"symbol": symbol, "error": "Insufficient 15m history"})
                continue
            all_trades.extend(run_symbol_test(symbol, frame))
        except Exception as exc:
            errors.append({"symbol": symbol, "error": type(exc).__name__ + ": " + str(exc)[:180]})
    all_trades.sort(key=lambda trade: trade["entry_time_utc"])
    Path("backtest").mkdir(exist_ok=True)
    with open("backtest/trades.csv", "w", newline="", encoding="utf-8") as file:
        fields = ["symbol", "side", "entry_time_utc", "entry", "stop_loss", "target_2r", "exit", "outcome", "net_return_pct", "bars_held", "timeframe"]
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_trades)
    returns = [x["net_return_pct"] / 100 for x in all_trades]
    equity = peak = 1.0
    max_dd = 0.0
    for value in returns:
        equity *= 1 + value
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak if peak else 0)
    wins = sum(x > 0 for x in returns)
    losses = sum(x < 0 for x in returns)
    positive = sum(x for x in returns if x > 0)
    negative = sum(x for x in returns if x < 0)
    profit_factor = positive / abs(negative) if negative < 0 else ("infinite_no_losses" if positive > 0 else None)
    max_loss_streak = loss_streak = 0
    for value in returns:
        loss_streak = loss_streak + 1 if value < 0 else 0
        max_loss_streak = max(max_loss_streak, loss_streak)
    by_symbol = {}
    for symbol in sorted({trade["symbol"] for trade in all_trades}):
        values = [trade["net_return_pct"] for trade in all_trades if trade["symbol"] == symbol]
        by_symbol[symbol] = {
            "trades": len(values),
            "net_positive": sum(value > 0 for value in values),
            "net_negative": sum(value < 0 for value in values),
            "mean_net_return_pct": round(sum(values) / len(values), 4) if values else None
        }
    report = {
        "report_type": "BINANCE_USDM_15M_SWEEP_MSS_RETEST_BACKTEST",
        "status": "PARTIAL" if errors else "COMPLETE",
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "exchange": "Binance USDⓈ-M Futures",
        "symbols": [item[0] for item in universe],
        "symbols_tested": [item[0] for item in universe],
        "lookback": f"up to {LOOKBACK_DAYS} days of completed 15m candles",
        "days_requested": LOOKBACK_DAYS,
        "first_trade_utc": all_trades[0]["entry_time_utc"] if all_trades else None,
        "last_trade_utc": all_trades[-1]["entry_time_utc"] if all_trades else None,
        "timeframe": "15m only",
        "strategy": "PDH/PDL or Asia sweep → MSS/CHoCH → retest; 1H/4H structure alignment; stop beyond sweep wick; 2R target.",
        "trades": len(all_trades),
        "wins": wins,
        "losses": losses,
        "breakeven": len(all_trades) - wins - losses,
        "win_rate_pct": round(wins / len(all_trades) * 100, 2) if all_trades else None,
        "profit_factor_net": round(profit_factor, 3) if isinstance(profit_factor, (int, float)) else profit_factor,
        "average_net_trade_pct": round(sum(x["net_return_pct"] for x in all_trades) / len(all_trades), 4) if all_trades else None,
        "net_compounded_return_pct": round((equity - 1) * 100, 2),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "max_consecutive_net_losses": max_loss_streak,
        "fees_per_side_pct": FEE_PER_SIDE * 100,
        "slippage_per_side_pct": SLIPPAGE_PER_SIDE * 100,
        "execution_assumptions": [
            "Entry assumed at the next 15m candle open after the completed retest candle.",
            "One 2R target and the sweep-wick stop are used.",
            "If stop and target touch in one candle, stop is counted first.",
            "Estimated fees and fixed slippage are charged on entry and exit."
        ],
        "symbols_breakdown": by_symbol,
        "errors": errors,
        "limitations": [
            "15m replay only; 5m entries are not included.",
            "Historical funding, open interest, news and order-book spread are not replayed.",
            "OHLC candles cannot reveal intrabar order; stop is assumed first if stop and target touch in one candle.",
            "Entry uses next candle open after the retest close; fees and fixed slippage are estimates.",
            "Only the top 10 eligible symbols by current 24h quote volume are tested; this is not a full-universe historical portfolio.",
            "No guarantee of future performance; paper-trade and independently validate."
        ]
    }
    Path("backtest/report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
