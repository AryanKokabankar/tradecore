import random
import unittest
from tradecore import Book, Fill, Result


class MatchingTests(unittest.TestCase):
    def test_priority(self):
        b = Book()
        for oid, p in [("a", 10), ("b", 11), ("c", 11)]:
            b.submit(oid, "buy", 4, p)
        self.assertEqual(b.submit("d", "sell", 6, 9).fills,
                         (Fill("b", "d", 11, 4), Fill("c", "d", 11, 2)))
        self.assertEqual(b.depth("buy"), [(11, 2), (10, 4)])
        self.assertEqual(b.cancel("c"), 2)
        self.assertEqual(b.cancel("c"), 0)

    def test_sweep(self):
        b = Book()
        for p in [12, 10, 11]:
            b.submit(str(p), "sell", 2, p)
        result = b.submit("a", "buy", 7, 11)
        self.assertEqual([f.price for f in result.fills], [10, 11])
        self.assertEqual(result.resting, 3)
        self.assertEqual(b.depth("sell"), [(12, 2)])
        self.assertEqual(b.submit("b", "buy", 4).expired, 2)
        self.assertEqual(b.submit("c", "buy", 1), Result((), 0, 1))

    def test_rejection_is_atomic(self):
        b = Book(5)
        b.submit("a", "sell", 2, 10)
        for q, p in [(6, 10), (1, 1.5), (True, 10), (0, 10), (1, -1)]:
            with self.assertRaises(ValueError):
                b.submit("b", "buy", q, p)
        self.assertEqual(b.cancel("a"), 2)
        with self.assertRaises(ValueError):
            b.submit("a", "buy", 1)

    def test_random_flow(self):
        rng = random.Random(42)
        b = Book()
        balance = 0
        for i in range(2000):
            if i and rng.random() < .2:
                balance -= b.cancel(str(rng.randrange(i)))
            else:
                q = rng.randint(1, 20)
                side = rng.choice(["buy", "sell"])
                p = None if rng.random() < .15 else rng.randint(95, 105)
                r = b.submit(str(i), side, q, p)
                traded = sum(f.quantity for f in r.fills)
                self.assertEqual(q, traded + r.resting + r.expired)
                balance += r.resting - traded
            bids, asks = b.depth("buy"), b.depth("sell")
            self.assertEqual(balance, sum(q for _, q in bids + asks))
            if bids and asks:
                self.assertLess(bids[0][0], asks[0][0])
