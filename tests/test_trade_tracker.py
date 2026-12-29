import unittest

import pandas as pd

from track_trades import evaluate_trade


def candle(ts, high, low):
    return {"ts": ts, "open": 100.0, "high": high, "low": low, "close": 100.0,
            "volume": 1.0, "vol_ccy": 1.0, "vol_quote": 1.0, "confirm": "1"}


def trade(side="LONG"):
    if side == "LONG":
        return {"side": "LONG", "status": "OPEN", "last_checked_ms": 0,
                "stop_loss": 95.0, "tp1": 105.0, "tp2": 110.0, "tp3": 115.0,
                "target_hits": []}
    return {"side": "SHORT", "status": "OPEN", "last_checked_ms": 0,
            "stop_loss": 105.0, "tp1": 95.0, "tp2": 90.0, "tp3": 85.0,
            "target_hits": []}


class TradeOutcomeTests(unittest.TestCase):
    def test_long_tp1_touch_is_recorded_at_candle_close(self):
        item = trade()
        evaluate_trade(item, pd.DataFrame([candle(900000, 106.0, 99.0)]))
        self.assertEqual(item["status"], "TP1_HIT")
        self.assertEqual(item["target_hits"], ["1"])
        self.assertEqual(item["target_hit_times"]["1"], "1970-01-01T00:30:00+00:00")

    def test_short_tp2_touch_records_all_crossed_targets(self):
        item = trade("SHORT")
        evaluate_trade(item, pd.DataFrame([candle(900000, 100.0, 89.0)]))
        self.assertEqual(item["status"], "TP2_HIT")
        self.assertEqual(item["target_hits"], ["1", "2"])

    def test_stop_is_assumed_first_when_same_candle_hits_stop_and_target(self):
        item = trade()
        evaluate_trade(item, pd.DataFrame([candle(900000, 106.0, 94.0)]))
        self.assertEqual(item["status"], "SL_HIT")
        self.assertTrue(item["same_candle_sl_tp_ambiguous"])
        self.assertEqual(item["target_hits"], [])

    def test_single_2r_target_closes_signal(self):
        item = {"side": "LONG", "status": "OPEN", "last_checked_ms": 0,
                "stop_loss": 95.0, "tp1": 110.0, "tp2": None, "tp3": None,
                "target_hits": []}
        evaluate_trade(item, pd.DataFrame([candle(900000, 111.0, 99.0)]))
        self.assertEqual(item["status"], "TP1_HIT")
        self.assertEqual(item["exit_reference"], 110.0)
        self.assertEqual(item["closed_at_utc"], "1970-01-01T00:30:00+00:00")

    def test_tp3_closes_trade_at_candle_close(self):
        item = trade()
        evaluate_trade(item, pd.DataFrame([candle(900000, 116.0, 99.0)]))
        self.assertEqual(item["status"], "TP3_HIT")
        self.assertEqual(item["closed_at_utc"], "1970-01-01T00:30:00+00:00")


if __name__ == "__main__":
    unittest.main()
