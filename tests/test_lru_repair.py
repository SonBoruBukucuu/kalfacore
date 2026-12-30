"""Regression evidence: exact local model repair, checked against an independent oracle."""
from collections import OrderedDict
import random
import unittest


# Qwen3-Coder repair output (code fence removed; no behavioral changes).
class LRUCache:
    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("Capacity must be positive")
        self.capacity = capacity
        self.cache = OrderedDict()

    def get(self, key: int) -> int:
        if key not in self.cache:
            return -1
        # Move to end to mark as recently used
        self.cache.move_to_end(key)
        return self.cache[key]

    def put(self, key: int, value: int) -> None:
        if key in self.cache:
            # Update existing key
            self.cache.move_to_end(key)
        elif len(self.cache) >= self.capacity:
            # Remove least recently used (first item)
            self.cache.popitem(last=False)

        self.cache[key] = value


class RepairTests(unittest.TestCase):
    def test_invalid_capacity(self):
        for cap in (-1, 0):
            with self.assertRaises(ValueError):
                LRUCache(cap)

    def test_random_oracle(self):
        rng = random.Random(42)
        for capacity in (1, 2, 5, 20, 50):
            model = LRUCache(capacity)
            reference = []  # deliberately slow independent oracle: least recent first
            for _ in range(2000):
                key = rng.randrange(100)
                pos = next((i for i, pair in enumerate(reference) if pair[0] == key), None)
                if rng.random() < .5:
                    expected = -1
                    if pos is not None:
                        pair = reference.pop(pos)
                        expected = pair[1]
                        reference.append(pair)
                    self.assertEqual(model.get(key), expected)
                else:
                    value = rng.randrange(1000)
                    if pos is not None:
                        reference.pop(pos)
                    elif len(reference) == capacity:
                        reference.pop(0)
                    reference.append((key, value))
                    model.put(key, value)
                self.assertEqual(list(model.cache.items()), reference)
