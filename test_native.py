import random
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from exchange import Exchange, SYMBOLS
from native import RemoteBook, WorkerError
from tradecore import Book


@unittest.skipUnless(shutil.which("g++"), "native matching tests require g++")
class LiveNativeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "native.sqlite3"
        self.ex = Exchange(self.path, seed=10, native=True)
        self.addCleanup(lambda: self.ex.close())

    def test_worker_protocol(self):
        b = RemoteBook("TCX")
        self.addCleanup(b.close)
        ref = Book()
        rng = random.Random(42)
        for i in range(600):
            if i and i % 8 == 0:
                oid = f"U{rng.randrange(i)}"
                self.assertEqual(b.cancel(oid),ref.cancel(oid))
            else:
                args = (f"U{i}", rng.choice(["buy","sell"]), rng.randint(1,100),
                        None if i%9==0 else rng.randint(995,1005))
                self.assertEqual(ref.submit(*args), b.submit(*args))
            for side in ("buy","sell"):
                self.assertEqual(ref.depth(side), b.depth(side))

    def test_worker_loss_and_retry(self):
        order = dict(action="order",side="buy",symbol="NVA",size=3,requestId="test")
        receipt = self.ex.execute(order)
        before = {s:self.ex.state(s) for s in SYMBOLS}
        worker = self.ex.venues["NVA"].book.proc
        worker.kill()
        worker.wait(timeout=5)
        with self.assertRaises(WorkerError):
            self.ex.execute()
        self.assertEqual(before, {s:self.ex.state(s) for s in SYMBOLS})
        self.assertEqual(receipt, self.ex.execute(order))
        self.assertEqual(self.ex.state(metrics=True)["metrics"]["recoveries"],1)
        self.ex.execute()
        self.assertEqual(self.ex.state("NVA")["position"],3)

    def test_python_native_journal_compatibility(self):
        for s in SYMBOLS:
            self.ex.execute(dict(action="order",side="buy",symbol=s,size=3))
            self.ex.execute(dict(action="order",side="sell",symbol=s,size=1,price=40000))
        self.ex.execute()
        self.ex.execute(dict(action="halt"))
        self.ex.execute(dict(action="resume"))
        self.ex.execute(dict(action="order",side="buy",size=5,price=100))
        before = {s:self.ex.state(s) for s in SYMBOLS}
        self.ex.close()
        self.ex = Exchange(self.path)
        self.assertEqual(before,{s:self.ex.state(s) for s in SYMBOLS})
        self.ex.execute(dict(action="cancel",id=before["TCX"]["orders"][0]["id"]))
        self.ex.execute()
        before = {s:self.ex.state(s) for s in SYMBOLS}
        self.ex.close()
        self.ex = Exchange(self.path, native=True)
        self.assertEqual(before,{s:self.ex.state(s) for s in SYMBOLS})

    def test_fail_closed_until_reconnect(self):
        before = self.ex.state()
        self.ex.venue.book.proc.kill()
        self.ex.venue.book.proc.wait(timeout=5)
        with patch.object(RemoteBook, "__init__", side_effect=WorkerError("no connection")):
            with self.assertRaises(WorkerError):
                self.ex.execute()
            with self.assertRaises(WorkerError):
                self.ex.state()
        self.ex.execute()
        self.assertEqual(self.ex.state()["seq"],before["seq"]+1)
