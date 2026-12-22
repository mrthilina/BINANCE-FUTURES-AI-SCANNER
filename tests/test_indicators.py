import unittest

import pandas as pd

from scanner import BASE, ema, rsi, true_range_atr


class IndicatorTests(unittest.TestCase):
    def test_api_base_is_never_empty(self):
        self.assertTrue(BASE.startswith("https://"))

    def test_ema_tracks_constant_series(self):
        values = pd.Series([7.0] * 60)
        self.assertAlmostEqual(float(ema(values, 20).iloc[-1]), 7.0)

    def test_rsi_is_100_for_uninterrupted_gains(self):
        values = pd.Series([float(x) for x in range(1, 61)])
        self.assertAlmostEqual(float(rsi(values).iloc[-1]), 100.0)

    def test_rsi_is_zero_for_uninterrupted_losses(self):
        values = pd.Series([float(x) for x in range(60, 0, -1)])
        self.assertAlmostEqual(float(rsi(values).iloc[-1]), 0.0)

    def test_rsi_is_neutral_for_flat_market(self):
        values = pd.Series([10.0] * 60)
        self.assertAlmostEqual(float(rsi(values).iloc[-1]), 50.0)

    def test_atr_is_finite_and_positive(self):
        frame = pd.DataFrame({
            "high": [11.0 + i for i in range(60)],
            "low": [9.0 + i for i in range(60)],
            "close": [10.0 + i for i in range(60)],
        })
        value = float(true_range_atr(frame).iloc[-1])
        self.assertTrue(pd.notna(value))
        self.assertGreater(value, 0.0)


if __name__ == "__main__":
    unittest.main()
