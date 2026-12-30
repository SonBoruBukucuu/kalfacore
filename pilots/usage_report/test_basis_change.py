import unittest
from basis_change import basis_change


class Checks(unittest.TestCase):
    def test_savings(self):
        self.assertEqual(basis_change(100, 75), 2500)
        self.assertEqual(basis_change(3, 2), 3333)

    def test_increase(self):
        self.assertEqual(basis_change(3, 4), -3334)

    def test_zero(self):
        self.assertIsNone(basis_change(0, 0))
        self.assertIsNone(basis_change(0, 5))
        self.assertEqual(basis_change(1, 0), 10000)

    def test_large(self):
        self.assertEqual(basis_change(10**40, 10**40-1), 0)

    def test_bad(self):
        for args in ((-1, 0), (5, -1), (False, 0), (0, True), (3.0, 1), (0, None)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                basis_change(*args)
