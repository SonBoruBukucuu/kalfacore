import unittest
from verified_pair import verified_pair


class Checks(unittest.TestCase):
    def test_true(self):
        self.assertIs(verified_pair(True, True, True), True)

    def test_each_gate(self):
        for args in ((False, True, True), (True, False, True), (True, True, False), (False, False, False)):
            self.assertIs(verified_pair(*args), False)

    def test_bad(self):
        for args in ((1, True, True), (True, 1, True), (False, False, 'yes'), (False, None, False)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                verified_pair(*args)
