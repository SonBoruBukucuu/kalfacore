import unittest
from raw_total import raw_total


class Checks(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(raw_total(75049, 648), 75697)

    def test_zero(self):
        self.assertEqual(raw_total(0, 0), 0)

    def test_large(self):
        self.assertEqual(raw_total(10**40, 9), 10**40+9)

    def test_bad(self):
        for args in ((-1, 0), (5, -1), (False, 0), (2, True), (3.0, 1), (1, None)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                raw_total(*args)
