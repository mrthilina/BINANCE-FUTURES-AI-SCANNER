import unittest

import pandas as pd

from scanner import find_sweep_mss_retest


class LiquidityStrategyTests(unittest.TestCase):
    def make_frame(self, side):
        rows = []
        for i in range(80):
            rows.append({
                "open_time": i * 300000,
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.5,
                "volume": 10.0,
                "quote_volume": 1000.0,
            })
        if side == "LONG":
            rows[72].update({"open": 100.2, "high": 101.0, "low": 98.8, "close": 100.4})
            rows[74].update({"open": 100.5, "high": 103.2, "low": 100.2, "close": 103.0})
            rows[79].update({"open": 101.2, "high": 103.0, "low": 100.9, "close": 102.5})
        else:
            rows[72].update({"open": 99.8, "high": 101.2, "low": 99.0, "close": 99.5})
            rows[74].update({"open": 99.5, "high": 99.8, "low": 96.8, "close": 97.0})
            rows[79].update({"open": 98.8, "high": 101.1, "low": 96.9, "close": 97.5})
        return pd.DataFrame(rows)

    def test_long_requires_sweep_mss_and_retest_and_sets_two_r(self):
        frame = self.make_frame("LONG")
        signal = find_sweep_mss_retest(frame, {"PDL": 100.0, "asia_complete": True}, "5m")
        self.assertIsNotNone(signal)
        self.assertEqual(signal["side"], "LONG")
        self.assertLess(signal["stop"], signal["sweep_wick"])
        self.assertAlmostEqual(signal["target"] - signal["entry"], 2 * (signal["entry"] - signal["stop"]), places=8)
        self.assertEqual(signal["risk_reward"], "1:2")

    def test_short_requires_sweep_mss_and_retest_and_sets_two_r(self):
        frame = self.make_frame("SHORT")
        signal = find_sweep_mss_retest(frame, {"PDH": 100.0, "asia_complete": True}, "15m")
        self.assertIsNotNone(signal)
        self.assertEqual(signal["side"], "SHORT")
        self.assertGreater(signal["stop"], signal["sweep_wick"])
        self.assertAlmostEqual(signal["entry"] - signal["target"], 2 * (signal["stop"] - signal["entry"]), places=8)
        self.assertEqual(signal["risk_reward"], "1:2")

    def test_prefers_most_recent_valid_sweep(self):
        frame = self.make_frame("LONG")
        # Keep ordinary candles above the liquidity level so only intended wicks sweep it.
        frame.loc[:, "low"] = 100.1
        frame.loc[72, ["open", "high", "low", "close"]] = [100.2, 101.0, 98.8, 100.4]
        # Add a second, later sweep followed by its own MSS before the same retest.
        frame.loc[75, ["open", "high", "low", "close"]] = [100.2, 101.0, 98.9, 100.3]
        frame.loc[77, ["open", "high", "low", "close"]] = [101.0, 102.5, 100.8, 102.2]
        signal = find_sweep_mss_retest(frame, {"PDL": 100.0, "asia_complete": True}, "5m")
        self.assertIsNotNone(signal)
        self.assertEqual(signal["side"], "LONG")
        self.assertEqual(signal["sweep_index"], 75)

    def test_metadata_is_never_treated_as_a_price_level(self):
        frame = self.make_frame("LONG")
        # Metadata alone is not a liquidity level, even if a boolean casts to a number.
        signal = find_sweep_mss_retest(frame, {"asia_complete": True}, "5m")
        self.assertIsNone(signal)

    def test_incomplete_asia_session_levels_are_ignored(self):
        frame = self.make_frame("LONG")
        signal = find_sweep_mss_retest(frame, {"ASIA_LOW": 100.0, "asia_complete": False}, "5m")
        self.assertIsNone(signal)


if __name__ == "__main__":
    unittest.main()
