import unittest
from direction import direction


class Checks(unittest.TestCase):
    def test_lower(self):
        self.assertEqual(direction(0, 1, 2, True), 'lower')

    def test_higher(self):
        self.assertEqual(direction(-1, 0, -3, True), 'higher')

    def test_mixed(self):
        self.assertEqual(direction(100, -1, 0, True), 'mixed')

    def test_equal_unverified(self):
        self.assertEqual(direction(0, 0, 0, True), 'equal')
        self.assertEqual(direction(1, 2, 3, False), 'unverified')

    def test_bad(self):
        for args in ((True, 2, 0, True), (0, 1.0, 2, False), (0, 1, None, True), (0, 1, 2, 1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                direction(*args)
