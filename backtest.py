"""Approximate 30-day historical test of the scanner's multi-timeframe price/volume core.

Historical OI and historical news are not available in this test. The report says so
explicitly; this is not a full replay of every live scanner filter.
"""
import csv
import datetime as dt
import json
import math
from pathlib import Path

import pandas as pd

from scanner import BASE, get_json, ema, rsi, true_range_atr, ticker_quote_volume_usdt

LIMIT = 300
LOOKBACK_BARS = 2880  # about 30 days of 15-minute candles
MAX_SYMBOLS = 5
FEE_PER_SIDE = 0.0005
SLIPPAGE_PER_SIDE = 0.0002


def history_candles(symbol, bar="15m", wanted=LOOKBACK_BARS):
    rows = []
    after = None
    for _ in range(math.ceil(wanted / LIMIT) + 2):
        params = {"instId": symbol, "bar": bar, "limit": str(LIMIT)}
        if after is not None:
            params["after"] = str(after)
        batch = get_json("/api/v5/market/history-candles", params).get("data", [])
        if not batch:
            break
        rows.extend(batch)
        oldest = min(int(item[0]) for item in batch)
        if after == oldest or len(batch) < 2:
            break
        after = oldest
        if len(rows) >= wanted:
            break
    if not rows:
        return None
    frame = pd.DataFrame(rows, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "volume_base", "quote_volume", "confirm"
    ])
    for col in ("open", "high", "low", "close", "volume"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame[frame["confirm"].astype(str) == "1"].dropna()
    frame = frame.drop_duplicates("open_time").sort_values("open_time").tail(wanted).reset_index(drop=True)
    if len(frame) < 300:
        return None
    frame["open_time"] = pd.to_datetime(frame["open_time"].astype("int64"), unit="ms", utc=True)
    return frame


def add_indicators(frame):
    out = frame.copy()
    out["ema20"] = ema(out["close"], 20)
    out["ema50"] = ema(out["close"], 50)
    out["rsi"] = rsi(out["close"])
    macd = ema(out["close"], 12) - ema(out["close"], 26)
    out["macd_hist"] = macd - ema(macd, 9)
    out["atr"] = true_range_atr(out)
    out["vol_ratio"] = out["volume"] / out["volume"].shift(1).rolling(20).mean()
    out["trend"] = "NEUTRAL"
    out.loc[(out["close"] > out["ema20"]) & (out["ema20"] > out["ema50"]), "trend"] = "BULLISH"
    out.loc[(out["close"] < out["ema20"]) & (out["ema20"] < out["ema50"]), "trend"] = "BEARISH"
    return out


def resample_ohlcv(frame, rule):
    indexed = frame.set_index("open_time")
    out = indexed.resample(rule, label="right", closed="left").agg({
        "open": "first", "high": "max", "low": "min",
        "close": "last", "volume": "sum"
    }).dropna().reset_index()
    return add_indicators(out)


def run_symbol_test(symbol, btc_15m):
    data = history_candles(symbol)
    if data is None:
        return []
    data = add_indicators(data)
    hourly = resample_ohlcv(data, "1h")
    four_hour = resample_ohlcv(data, "4h")
    btc_hour = resample_ohlcv(btc_15m, "1h")
    btc_four = resample_ohlcv(btc_15m, "4h")
    for frame in (hourly, four_hour, btc_hour, btc_four):
        frame.set_index("open_time", inplace=True)
    trades = []
    i = 220
    while i < len(data) - 30:
        row = data.iloc[i]
        ts = row["open_time"]
        h = hourly.loc[hourly.index <= ts]
        q = four_hour.loc[four_hour.index <= ts]
        bh = btc_hour.loc[btc_hour.index <= ts]
        bq = btc_four.loc[btc_four.index <= ts]
        if min(len(h), len(q), len(bh), len(bq)) < 55:
            i += 1
            continue
        hrow, qrow, bhr, bqr = h.iloc[-1], q.iloc[-1], bh.iloc[-1], bq.iloc[-1]
        bias = bhr["trend"] if bhr["trend"] == bqr["trend"] else "NEUTRAL"
        side = None
        if (row["trend"] == hrow["trend"] == qrow["trend"] == bias == "BULLISH"
                and 52 <= row["rsi"] <= 67 and row["macd_hist"] > 0 and row["vol_ratio"] >= 1.5):
            side = "LONG"
        elif (row["trend"] == hrow["trend"] == qrow["trend"] == bias == "BEARISH"
                and 33 <= row["rsi"] <= 48 and row["macd_hist"] < 0 and row["vol_ratio"] >= 1.5):
            side = "SHORT"
        if not side or not math.isfinite(float(row["atr"])) or row["atr"] <= 0:
            i += 1
            continue
        entry_i = i + 1
        entry = float(data.iloc[entry_i]["open"])
        risk = 1.5 * float(row["atr"])
        if side == "LONG":
            stop, target = entry - risk, entry + risk
        else:
            stop, target = entry + risk, entry - risk
        exit_price, outcome, exit_i = float(data.iloc[min(entry_i + 24, len(data)-1)]["close"]), "TIME_EXIT", min(entry_i + 24, len(data)-1)
        for j in range(entry_i, min(entry_i + 25, len(data))):
            candle = data.iloc[j]
            if side == "LONG":
                hit_stop = candle["low"] <= stop
                hit_target = candle["high"] >= target
            else:
                hit_stop = candle["high"] >= stop
                hit_target = candle["low"] <= target
            # Conservative: if both are hit in the same candle, count the stop first.
            if hit_stop:
                exit_price, outcome, exit_i = stop, "LOSS", j
                break
            if hit_target:
                exit_price, outcome, exit_i = target, "WIN", j
                break
        gross = (exit_price / entry - 1) if side == "LONG" else (entry / exit_price - 1)
        net = gross - 2 * (FEE_PER_SIDE + SLIPPAGE_PER_SIDE)
        trades.append({
            "symbol": symbol, "side": side, "entry_time": str(data.iloc[entry_i]["open_time"]),
            "entry": entry, "exit": exit_price, "outcome": outcome,
            "net_return_pct": round(net * 100, 4), "bars_held": exit_i-entry_i
        })
        i = exit_i + 1
    return trades


def main():
    instruments = get_json("/api/v5/public/instruments", {"instType": "SWAP"}).get("data", [])
    tickers = get_json("/api/v5/market/tickers", {"instType": "SWAP"}).get("data", [])
    live = {x["instId"] for x in instruments if x.get("state") == "live"
            and x.get("instId", "").endswith("-USDT-SWAP") and x.get("settleCcy") == "USDT"}
    universe = sorted(
        ((x["instId"], ticker_quote_volume_usdt(x)) for x in tickers if x.get("instId") in live),
        key=lambda x: x[1], reverse=True
    )[:MAX_SYMBOLS]
    btc = history_candles("BTC-USDT-SWAP")
    if btc is None:
        raise SystemExit("Cannot backtest: insufficient BTC historical candles.")
    all_trades = []
    for symbol, _volume in universe:
        try:
            all_trades.extend(run_symbol_test(symbol, btc))
        except Exception as exc:
            print(f"Backtest skipped {symbol}: {type(exc).__name__}: {exc}")
    # Evaluate the portfolio in chronological order, not symbol-by-symbol order.
    all_trades.sort(key=lambda trade: trade["entry_time"])
    Path("backtest").mkdir(exist_ok=True)
    with open("backtest/trades.csv", "w", newline="", encoding="utf-8") as f:
        fields = ["symbol","side","entry_time","entry","exit","outcome","net_return_pct","bars_held"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_trades)
    returns = [t["net_return_pct"] / 100 for t in all_trades]
    positive = [x for x in returns if x > 0]
    negative = [x for x in returns if x < 0]
    wins, losses = len(positive), len(negative)
    breakeven = len(returns) - wins - losses
    equity, peak, max_dd = 1.0, 1.0, 0.0
    max_losing_streak = losing_streak = winning_streak = 0
    max_winning_streak = 0
    for ret in returns:
        equity *= (1 + ret)
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak if peak else 0)
        if ret < 0:
            losing_streak += 1
            winning_streak = 0
        elif ret > 0:
            winning_streak += 1
            losing_streak = 0
        else:
            losing_streak = winning_streak = 0
        max_losing_streak = max(max_losing_streak, losing_streak)
        max_winning_streak = max(max_winning_streak, winning_streak)
    per_symbol = {}
    for symbol in sorted({t["symbol"] for t in all_trades}):
        subset = [t["net_return_pct"] for t in all_trades if t["symbol"] == symbol]
        per_symbol[symbol] = {
            "trades": len(subset),
            "net_positive": sum(x > 0 for x in subset),
            "net_negative": sum(x < 0 for x in subset),
            "mean_net_return_pct": round(sum(subset) / len(subset), 4) if subset else None
        }
    report = {
        "report_type": "HISTORICAL_BACKTEST_SIMULATION",
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "symbols": [x[0] for x in universe],
        "lookback": "up to 30 days of completed 15m candles",
        "first_trade_utc": all_trades[0]["entry_time"] if all_trades else None,
        "last_trade_utc": all_trades[-1]["entry_time"] if all_trades else None,
        "trades": len(all_trades),
        "wins": wins,
        "losses": losses,
        "breakeven": breakeven,
        "win_rate_pct": round(100 * wins / len(all_trades), 2) if all_trades else None,
        "win_rate_definition": "share of trades with positive net return after modeled fees and slippage; TIME_EXIT trades are classified by net result",
        "profit_factor_net": round(sum(positive) / abs(sum(negative)), 3) if negative else (None if not positive else "infinite_no_losses"),
        "average_net_trade_pct": round(sum(returns) * 100 / len(returns), 4) if returns else None,
        "average_net_win_pct": round(sum(positive) * 100 / len(positive), 4) if positive else None,
        "average_net_loss_pct": round(sum(negative) * 100 / len(negative), 4) if negative else None,
        "max_consecutive_net_losses": max_losing_streak,
        "max_consecutive_net_wins": max_winning_streak,
        "net_compounded_return_pct": round((equity - 1) * 100, 2),
        "return_method": "Illustrative sequential compounding in chronological trade order; overlapping symbol positions are not capital-netted and this is not a realizable portfolio equity curve.",
        "max_drawdown_pct": round(max_dd * 100, 2),
        "fees_per_side_pct": FEE_PER_SIDE * 100,
        "slippage_per_side_pct": SLIPPAGE_PER_SIDE * 100,
        "execution_assumptions": [
            "Signal evaluated on a completed 15m candle; entry assumed at the next 15m candle open.",
            "One target and one stop are used for the simplified test; live TP1/TP2/TP3 management is not replayed.",
            "If stop and target are both touched in one candle, stop is counted first.",
            "Modeled fees and slippage are charged on entry and exit."
        ],
        "symbols_breakdown": per_symbol,
        "limitations": [
            "Approximate price/volume core test, not an exact replay of the live scanner.",
            "Historical funding, open-interest trend and news are not included.",
            "Small symbol sample and short lookback; results do not predict future performance.",
            "Sequential compounding is illustrative; concurrent trades and portfolio capital allocation are not modeled.",
            "The live scanner requires an OI baseline and news checks that this historical proxy cannot reproduce."
        ]
    }
    Path("backtest/report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
