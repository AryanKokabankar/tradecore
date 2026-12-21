import subprocess
import sys
from pathlib import Path
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from exchange import Exchange


class VenueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / "test.sqlite3")
        self.ex = Exchange(self.path, seed=2)
        self.addCleanup(lambda: self.ex.close())

    def order(self, side, size, price=None):
        return self.ex.execute(dict(action="order", side=side, size=size, price=price))

    def test_restart(self):
        self.order("buy", 10)
        self.ex.execute()
        self.order("sell", 50, 25000)
        before = self.ex.state()
        self.ex.close()
        self.ex = Exchange(self.path)
        self.assertEqual(before, self.ex.state())
        self.ex.execute(dict(action="cancel", id=before["orders"][0]["id"]))
        self.assertFalse(self.ex.state()["orders"])

    def test_process_exit(self):
        self.ex.close()
        script = """
import os, sys
from exchange import Exchange
ex = Exchange(sys.argv[1])
ex.execute(dict(action='order', side='buy', size=5))
ex.db.execute("INSERT INTO events VALUES(4,'incomplete')")
os._exit(17)
"""
        child = subprocess.run([sys.executable, "-B", "-c", script, self.path],
                               cwd=Path(__file__).parent, timeout=10)
        self.assertEqual(child.returncode, 17)
        self.ex = Exchange(self.path)
        self.assertEqual(self.ex.state()["seq"], 3)
        self.assertEqual(self.ex.state()["position"], 5)

    def test_resting_fill_after_restart(self):
        self.order("buy", 10, 10000)
        self.ex.close()
        self.ex = Exchange(self.path)
        with patch("exchange.quote", return_value=dict(action="tick", time=2000000000,
                   ref=9999, sizes=[200]*18, side="buy", size=5)):
            self.ex.execute()
        self.assertEqual(self.ex.state()["position"], 10)
        self.assertEqual(self.ex.state()["pnl"], -10)
        self.assertFalse(self.ex.state()["orders"])

    def test_halt(self):
        self.order("buy", 2, 10)
        self.ex.execute(dict(action="halt"))
        self.ex.close()
        self.ex = Exchange(self.path)
        self.assertFalse(self.ex.state()["orders"])
        with self.assertRaises(ValueError):
            self.order("buy", 1)
        self.ex.execute(dict(action="resume"))
        self.order("buy", 1)

    def test_limits(self):
        self.order("buy", 100, 10)
        for args in [("sell", 1, 9), ("buy", 251), ("buy", 200), ("sell", 1)]:
            with self.assertRaises(ValueError):
                self.order(*args)

    def test_concurrent_position_limit(self):
        def place(_):
            try:
                self.order("sell", 100, 20000)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(place, range(16))), 10)

    def test_mark_and_cash(self):
        state = self.ex.state()
        self.order("buy", 5)
        self.assertEqual(self.ex.state()["pnl"], -5)
        self.order("sell", 5)
        self.assertEqual(self.ex.state()["pnl"], -10)
        self.assertEqual(self.ex.state()["position"], 0)

    def test_rollback(self):
        state = self.ex.state()
        with patch.object(self.ex.venue, "apply", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                self.order("buy", 5)
        self.assertEqual(state, self.ex.state())
        self.order("sell", 1)
