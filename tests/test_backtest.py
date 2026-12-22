import unittest

import pandas as pd

from backtest import add_indicators, resample_ohlcv


class BacktestTests(unittest.TestCase):
    def test_indicators_and_higher_timeframe_resample(self):
        times = pd.date_range("2026-01-01", periods=400, freq="15min", tz="UTC")
        close = [100 + i * 0.05 for i in range(400)]
        frame = pd.DataFrame({
            "open_time": times,
            "open": [x - 0.02 for x in close],
            "high": [x + 0.2 for x in close],
            "low": [x - 0.2 for x in close],
            "close": close,
            "volume": [1000 + (i % 20) * 10 for i in range(400)],
        })
        result = add_indicators(frame)
        self.assertIn("trend", result.columns)
        self.assertIn("atr", result.columns)
        hourly = resample_ohlcv(frame, "1h")
        self.assertGreater(len(hourly), 80)
        self.assertIn("ema50", hourly.columns)


if __name__ == "__main__":
    unittest.main()
