import unittest

from strategy import (GROSS_CAP, ORDER_CAP, PAIRS, pair_signal,
                      plan_orders, target_weights)


class TestForex(unittest.TestCase):
    def test_warmup_flat(self):
        self.assertEqual(pair_signal([1.1] * 5), 0.0)

    def test_uptrend_positive(self):
        mids = [1.10 + 0.0004 * i for i in range(48)]
        self.assertGreater(pair_signal(mids), 0.3)

    def test_caps(self):
        hist = {p: [1.0 + 0.001 * i for i in range(48)] for p in PAIRS}
        w = target_weights(hist, 100000, 100000)
        self.assertLessEqual(sum(abs(x) for x in w.values()),
                             GROSS_CAP + 1e-9)

    def test_brake_flattens(self):
        hist = {p: [1.0 + 0.001 * i for i in range(48)] for p in PAIRS}
        w = target_weights(hist, 90000, 100000)
        self.assertTrue(all(x == 0.0 for x in w.values()))

    def test_deadband_and_order_cap(self):
        plan = plan_orders(100000, {}, {PAIRS[0]: 0.005, PAIRS[1]: 0.5})
        self.assertEqual(len(plan), 1)
        self.assertLessEqual(abs(plan[0][1]), ORDER_CAP * 100000)


if __name__ == "__main__":
    unittest.main()
