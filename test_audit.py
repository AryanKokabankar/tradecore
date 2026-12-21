import csv
from io import StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from audit import reconcile
from exchange import Exchange


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.sqlite3"
        self.ex = Exchange(self.path, seed=4)
        self.addCleanup(lambda: self.ex.close())
        self.order = dict(action="order", symbol="NVA", side="buy", size=5, requestId="retry")

    def test_retry_after_restart(self):
        receipt = self.ex.execute(self.order)
        self.ex.close()
        self.ex = Exchange(self.path)
        self.assertEqual(self.ex.execute(self.order), receipt)
        self.assertEqual(self.ex.state("NVA")["position"], 5)
        self.assertEqual(self.ex.state()["seq"], 5)
        with self.assertRaisesRegex(ValueError, "different order"):
            self.ex.execute(dict(self.order, symbol="ORB"))

    def test_notional_on_marketable_sell(self):
        with self.assertRaisesRegex(ValueError, "notional"):
            self.ex.execute(dict(self.order, symbol="ORB", side="sell", price=1, size=200))

    def test_reconciliation(self):
        self.ex.execute(self.order)
        self.ex.execute(dict(action="order", symbol="ORB", side="sell", size=4))
        self.ex.execute()
        self.ex.execute(dict(action="order", symbol="NVA", side="sell", size=2))
        portfolio = self.ex.state()["portfolio"]
        self.ex.close()
        output = StringIO()
        count, ledger = reconcile(self.path, csv.writer(output))
        self.assertEqual(count, 8)
        self.assertEqual(len(output.getvalue().splitlines()), 3)
        for row in portfolio:
            check = ledger[row["symbol"]]
            self.assertEqual(check["position"], row["position"])
            self.assertEqual(check["pnl"], row["pnl"])

    def test_detect_gap(self):
        self.ex.close()
        db = sqlite3.connect(self.path)
        with db:
            db.execute("DELETE FROM events WHERE seq=2")
        db.close()
        with self.assertRaisesRegex(ValueError, "Missing event 2"):
            reconcile(self.path)
