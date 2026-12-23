import datetime as dt
import unittest

import pandas as pd

from scanner import parse_news_datetime


class NewsTimestampTests(unittest.TestCase):
    def test_rss_rfc822_timestamp_is_normalized_to_utc(self):
        value = parse_news_datetime("Tue, 23 Dec 2026 10:00:00 +0000")
        self.assertEqual(value, dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.timezone.utc))

    def test_atom_iso_timestamp_is_normalized_to_utc(self):
        value = parse_news_datetime("2026-12-23T12:00:00+02:00")
        self.assertEqual(value, dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.timezone.utc))

    def test_naive_timestamp_is_explicitly_treated_as_utc(self):
        value = parse_news_datetime("2026-12-23T10:00:00")
        self.assertEqual(value, dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.timezone.utc))

    def test_invalid_or_missing_timestamp_is_unknown(self):
        self.assertIsNone(parse_news_datetime(""))
        self.assertIsNone(parse_news_datetime("not a timestamp"))


if __name__ == "__main__":
    unittest.main()
