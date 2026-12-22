import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from scanner import BASE, create_signal_chart, ema, rsi, ticker_quote_volume_usdt, true_range_atr


class IndicatorTests(unittest.TestCase):
    def test_api_base_is_never_empty(self):
        self.assertTrue(BASE.startswith("https://"))

    def test_okx_derivatives_volume_converts_base_to_usdt(self):
        ticker = {"volCcy24h": "12.5", "last": "2000"}
        self.assertAlmostEqual(ticker_quote_volume_usdt(ticker), 25000.0)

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

    def test_signal_chart_is_created_with_trade_levels(self):
        close = [100.0 + i * 0.15 for i in range(60)]
        frame = pd.DataFrame({
            "open_time": [str(1700000000000 + i * 900000) for i in range(60)],
            "open": [value - 0.1 for value in close],
            "high": [value + 0.4 for value in close],
            "low": [value - 0.4 for value in close],
            "close": close,
            "volume": [1000.0 + i for i in range(60)],
        })
        row = {
            "side": "LONG", "score_9": 8, "entry_reference": 108.85,
            "stop_loss": 107.5, "tp1": 110.2, "tp2": 111.55, "tp3": 112.9,
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("scanner.get_candles", return_value=frame):
                chart_path = create_signal_chart("TEST-USDT-SWAP", row, temp_dir)
            self.assertTrue(Path(chart_path).is_file())
            self.assertGreater(Path(chart_path).stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
