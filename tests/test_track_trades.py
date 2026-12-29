"""Regression tests for complete Binance candle pagination in trade history."""
import datetime as dt
import unittest
from unittest.mock import patch

import track_trades


def kline(open_time):
    return [
        open_time, "100", "101", "99", "100.5", "10",
        open_time + 899999, "1000", 20, "5", "500", "0"
    ]


class FetchClosedCandlesTests(unittest.TestCase):
    @patch("track_trades.scanner.get_json")
    def test_paginates_beyond_binance_1500_candle_limit(self, get_json):
        now_ms = int(dt.datetime.now(dt.timezone.utc).timestamp() * 1000)
        start = now_ms - 1501 * 900000
        first_page = [kline(start + i * 900000) for i in range(1500)]
        second_page = [kline(start + 1500 * 900000)]
        get_json.side_effect = [first_page, second_page]

        frame = track_trades.fetch_closed_candles("BTCUSDT", start)

        self.assertEqual(len(frame), 1501)
        self.assertEqual(int(frame.iloc[0]["ts"]), start)
        self.assertEqual(int(frame.iloc[-1]["ts"]), start + 1500 * 900000)
        self.assertEqual(get_json.call_count, 2)
        second_params = get_json.call_args_list[1].args[1]
        self.assertEqual(int(second_params["startTime"]), start + 1500 * 900000)

    @patch("track_trades.scanner.get_json", return_value=[])
    def test_empty_history_returns_empty_frame_with_expected_columns(self, get_json):
        frame = track_trades.fetch_closed_candles("BTCUSDT", 1)
        self.assertTrue(frame.empty)
        self.assertIn("ts", frame.columns)
        self.assertIn("close", frame.columns)


if __name__ == "__main__":
    unittest.main()
