import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from aiohttp.test_utils import TestClient, TestServer
from server import make_app
from exchange import Exchange, SYMBOLS, quote
import random


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = str(Path(tmp.name) / "market.sqlite3")
        self.engine = Exchange(self.db, seed=3)
        self.addCleanup(lambda: self.engine.close())

    def test_independent_books_and_global_halt(self):
        for symbol in SYMBOLS:
            self.engine.execute(dict(action="order", symbol=symbol, side="buy", price=5, size=3))
        self.engine.execute(dict(action="order", symbol="NVA", side="buy", size=4))
        self.engine.execute(dict(action="halt"))
        self.engine.close()
        self.engine = Exchange(self.db)
        for symbol in SYMBOLS:
            state = self.engine.state(symbol)
            self.assertTrue(state["halted"])
            self.assertEqual(state["orders"], [])
            self.assertEqual(state["position"], 4 if symbol == "NVA" else 0)
        self.engine.execute(dict(action="resume"))
        self.assertFalse(self.engine.state("ORB")["halted"])

    def test_legacy_database(self):
        self.engine.close()
        with sqlite3.connect(self.db) as db:
            db.execute("DELETE FROM events")
            events = [quote(18420, random.Random(1), 100),
                      dict(action="order", time=101, side="buy", size=10, price=100)]
            db.executemany("INSERT INTO events VALUES (?,?)",
                           [(n, json.dumps(e)) for n, e in enumerate(events, 1)])
        db.close()
        self.engine = Exchange(self.db)
        self.assertEqual(self.engine.state()["orders"][0]["id"], "T000002")
        self.assertTrue(self.engine.state("NVA")["tape"])
        self.assertEqual(self.engine.state()["seq"], 3)


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = Exchange(":memory:", seed=3)
        self.addCleanup(self.engine.close)
        self.origin = "http://127.0.0.1:8765"
        self.headers = {"Host": "127.0.0.1:8765", "Origin": self.origin}
        self.client = TestClient(TestServer(make_app(self.engine, self.headers["Host"], interval=60)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_deltas_and_resync(self):
        async with self.client.session.ws_connect(self.client.make_url("/stream?symbol=ORB"),
                                                  headers=self.headers) as ws:
            first = await ws.receive_json(timeout=3)
            self.assertFalse(first["delta"])
            self.assertEqual(first["symbol"], "ORB")
            reply = await self.client.post("/command", headers=self.headers,
                json=dict(action="order", side="sell", size=5, symbol="ORB"))
            self.assertEqual(reply.status, 200)
            delta = await ws.receive_json(timeout=3)
            self.assertTrue(delta["delta"])
            self.assertEqual(delta["position"], -5)
            self.assertEqual(delta["metrics"]["samples"], 1)
            snapshot = await self.client.get("/state?symbol=ORB", headers=self.headers)
            self.assertEqual(first["tape"]+delta["tape"], (await snapshot.json())["tape"])
            await self.client.post("/command", headers=self.headers, json=dict(action="halt"))
            halt = await ws.receive_json(timeout=3)
            self.assertEqual(halt["tape"], [])
            self.assertTrue(halt["halted"])

    async def test_reject_unknown_symbol_and_outside_origin(self):
        bad = await self.client.post("/command", headers=self.headers,
                                     json={"action":"halt","symbol":"BAD"})
        self.assertEqual(bad.status, 400)
        blocked = await self.client.get("/stream", headers={**self.headers,"Origin":"http://example.org"})
        self.assertEqual(blocked.status, 403)
        self.assertFalse(self.engine.state()["halted"])

    async def test_model_endpoint_uses_selected_reference(self):
        response = await self.client.get("/options?symbol=NVA&kind=put&strike=75",
                                         headers=self.headers)
        data = await response.json()
        self.assertEqual(data["spot"], self.engine.spot("NVA"))
        self.assertEqual(data["kind"], "put")
        self.assertEqual(data["chain"][5]["put"], data["quote"]["price"])
        self.assertGreater(len(data["curve"]), 80)
        invalid = await self.client.get("/options?vol=Infinity", headers=self.headers)
        self.assertEqual(invalid.status, 400)
