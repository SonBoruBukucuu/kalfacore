import unittest
from uncached import uncached


class Checks(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(uncached(75049, 69795), 5254)

    def test_empty_and_full(self):
        self.assertEqual(uncached(0, 0), 0)
        self.assertEqual(uncached(9, 9), 0)

    def test_large(self):
        self.assertEqual(uncached(10**40, 10**40-3), 3)

    def test_bad(self):
        for args in ((1, 2), (-1, 0), (5, -1), (True, 0), (2, False), (3.0, 1), (1, None)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                uncached(*args)
