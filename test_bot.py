import unittest
from datetime import datetime, timezone

from bot import fx_market_open, qty_for


class TestBotHelpers(unittest.TestCase):
    def test_market_hours(self):
        # Sunday 27 Dec 2026 20:55 UTC = 15:55 NY: still closed.
        self.assertFalse(fx_market_open(
            datetime(2026, 12, 27, 20, 55, tzinfo=timezone.utc)))
        # Sunday 22:30 UTC = 17:30 NY: open.
        self.assertTrue(fx_market_open(
            datetime(2026, 12, 27, 22, 30, tzinfo=timezone.utc)))
        # New Year closure: 1 Jan 2027 15:00 UTC.
        self.assertFalse(fx_market_open(
            datetime(2027, 1, 1, 15, 0, tzinfo=timezone.utc)))
        # Monday 4 Jan 2027 15:00 UTC = 10:00 NY: open.
        self.assertTrue(fx_market_open(
            datetime(2027, 1, 4, 15, 0, tzinfo=timezone.utc)))
        # Daily rollover halt: Tuesday 22:00 UTC = 17:00 NY.
        self.assertFalse(fx_market_open(
            datetime(2026, 12, 29, 22, 0, tzinfo=timezone.utc)))

    def test_qty_for(self):
        self.assertAlmostEqual(qty_for("EUR-USD", 1070.0, 1.07), 1000.0)
        self.assertAlmostEqual(qty_for("USD-CAD", 1430.0, 1.43), 1430.0)


if __name__ == "__main__":
    unittest.main()
