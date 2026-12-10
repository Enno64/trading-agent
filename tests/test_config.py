import unittest

from depot.config import isin_is_valid, load_limits, load_universe


class ConfigTest(unittest.TestCase):
    def test_isin_check_digit(self):
        self.assertTrue(isin_is_valid("US0378331005"))
        self.assertTrue(isin_is_valid("IE00B4L5Y983"))
        self.assertFalse(isin_is_valid("US0378331006"))   # wrong check digit
        self.assertFalse(isin_is_valid("us0378331005"))
        self.assertFalse(isin_is_valid("US037833100"))
        self.assertFalse(isin_is_valid(None))

    def test_repository_config_loads(self):
        limits = load_limits()
        universe = load_universe()            # also checks every ISIN and the single benchmark
        self.assertGreater(limits.halt_drawdown, limits.reduce_only_drawdown)
        self.assertEqual(sum(i.benchmark for i in universe.values()), 1)


if __name__ == "__main__":
    unittest.main()
