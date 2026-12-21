"""Single-account simulated venue. All money and prices are integer cents."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from native import RemoteBook, WorkerError
from dataclasses import asdict
import json
import random
import sqlite3
import threading
import time

from tradecore import Book

MAX_ORDER = 250
MAX_POSITION = 1000
MAX_NOTIONAL = 2_500_000
LEVELS = 9
STEP = 3
SYMBOLS = {"TCX": 18420, "NVA": 7420, "ORB": 31255}


class Venue:
    def __init__(self, symbol="TCX", book=None):
        self.symbol = symbol
        self.book = book or Book()
        self.orders = {}
        self.quotes = []
        self.position = self.cash = 0
        self.reference = SYMBOLS[symbol]
        self.trades = 0
        self.halted = False
        self.tape = deque(maxlen=2400)
        self.personal = deque(maxlen=100)
        self.volume = 0
        self.seq = 0

    def validate(self, cmd):
        action = cmd.get("action")
        if action == "cancel":
            if not isinstance(cmd.get("id"), str) or cmd["id"] not in self.orders:
                raise ValueError("Order has already closed.")
            return
        if action in ("halt", "resume"):
            return
        if action != "order":
            raise ValueError("Unknown action.")
        if self.halted:
            raise ValueError("Trading halted. Resume before placing orders.")
        side, size, price = cmd.get("side"), cmd.get("size"), cmd.get("price")
        if side not in ("buy", "sell"):
            raise ValueError("Choose a side.")
        if type(size) is not int or not 1 <= size <= MAX_ORDER:
            raise ValueError(f"Size must be 1 to {MAX_ORDER} whole units.")
        if price is not None and (type(price) is not int or not 1 <= price <= 100_000_000):
            raise ValueError("Enter a positive price in cents, up to $1,000,000.")
        pending = 0
        for order in self.orders.values():
            if order["side"] == side:
                pending += order["size"]
            elif price is None or (price >= order["price"] if side == "buy" else price <= order["price"]):
                raise ValueError("Would cross your own order. Cancel it first.")
        signed = self.position if side == "buy" else -self.position
        if signed + pending + size > MAX_POSITION:
            raise ValueError("Position limit exceeded, including resting orders.")
        if price is None:
            levels = self.book.depth("sell" if side == "buy" else "buy")
            price = max((p for p, _ in levels), default=self.reference)
        elif side == "sell":
            # A low sell limit can execute at a much higher resting bid.
            bids = self.book.depth("buy")
            if bids:
                price = max(price, bids[0][0])
        if size * price > MAX_NOTIONAL:
            raise ValueError("Order exceeds the $25,000 notional limit.")

    def _match(self, oid, side, size, price=None, mine=False):
        result = self.book.submit(oid, side, size, price)
        return self._account(oid, side, size, price, result, mine)

    def _account(self, oid, side, size, price, result, mine=False):
        for fill in result.fills:
            own = self.orders.get(fill.maker)
            user_side = side if mine else own["side"] if own else None
            if own:
                own["size"] -= fill.quantity
                if not own["size"]:
                    del self.orders[fill.maker]
            entry = dict(time=self.now, side=side, mine=user_side, **asdict(fill))
            self.trades += 1
            self.tape.append(entry)
            self.volume += fill.quantity
            if user_side:
                delta = fill.quantity if user_side == "buy" else -fill.quantity
                self.position += delta
                self.cash -= delta * fill.price
                self.personal.append(entry)
        if mine and result.resting:
            self.orders[oid] = dict(id=oid, time=self.now, side=side, price=price,
                                    size=result.resting, original=size)
        return result

    def _tick(self, event):
        # Replace only simulated quotes. User orders retain time priority.
        previous, self.quotes = self.quotes, []
        self.reference = event["ref"]
        orders = []
        for i, quantity in enumerate(event["sizes"]):
            oid = f"Q{self.seq}.{i}"
            side = "buy" if i % 2 == 0 else "sell"
            distance = 1 + (i // 2) * STEP
            price = self.reference + (distance if side == "sell" else -distance)
            orders.append((oid, side, quantity, price))
            self.quotes.append(oid)
        orders.append((f"M{self.seq}", event["side"], event["size"], None))
        if isinstance(self.book, RemoteBook):
            results = self.book.refresh(previous, orders)
            for order, result in zip(orders, results, strict=True):
                self._account(*order, result)
        else:
            for oid in previous:
                self.book.cancel(oid)
            self.book.compact_history()
            for order in orders:
                self._match(*order)

    def apply(self, event):
        self.seq += 1
        self.now = event["time"]
        action = event["action"]
        if action == "tick":
            self._tick(event)
            return
        if action == "order":
            prefix = "T" if self.symbol == "TCX" else self.symbol
            oid = f"{prefix}{self.seq:06d}"
            result = self._match(oid, event["side"], event["size"], event.get("price"), True)
            return dict(id=oid, filled=sum(f.quantity for f in result.fills),
                        resting=result.resting, expired=result.expired)
        if action == "cancel":
            self.book.cancel(event["id"])
            del self.orders[event["id"]]
        else:
            self.halted = action == "halt"
            if self.halted:
                if self.orders and isinstance(self.book, RemoteBook):
                    self.book.batch(["C " + oid for oid in self.orders])
                else:
                    for oid in self.orders:
                        self.book.cancel(oid)
                self.orders.clear()

    def summary(self):
        return dict(symbol=self.symbol, position=self.position,
                    last=self.tape[-1]["price"] if self.tape else self.reference,
                    pnl=self.cash + self.position * self.reference,
                    exposure=abs(self.position) * self.reference,
                    orders=len(self.orders), trades=self.trades)

    def snapshot(self, cursor=None):
        count = self.trades - cursor if cursor is not None else -1
        delta = 0 <= count <= len(self.tape)
        # Iterate from the newest fill so a quiet book costs O(1) to stream.
        if delta:
            from itertools import islice
            tape = list(islice(reversed(self.tape), count))[::-1]
        else:
            tape = list(self.tape)
        return dict(seq=self.seq, reference=self.reference, position=self.position,
                    pnl=self.cash + self.position * self.reference, halted=self.halted,
                    volume=self.volume, orders=list(self.orders.values()),
                    bids=self.book.depth("buy"), asks=self.book.depth("sell"),
                    symbol=self.symbol, cursor=self.trades, delta=delta,
                    tape=tape, personal=list(self.personal),
                    maxPosition=MAX_POSITION, maxOrder=MAX_ORDER, maxNotional=MAX_NOTIONAL)


def quote(ref, rng, timestamp):
    return dict(action="tick", time=timestamp, ref=max(100, ref + rng.randint(-11, 11)),
                side=rng.choice(("buy", "sell")), size=rng.randint(5, 85),
                sizes=[rng.randint(95, 640) for _ in range(LEVELS * 2)])


class Exchange:
    """Serialize commands, commit before returning, rebuild memory on a failed write."""
    def __init__(self, path, seed=300, *, native=False, endpoints=None):
        self.endpoints = endpoints or {}
        if self.endpoints and set(self.endpoints) != set(SYMBOLS):
            raise ValueError("Configure an endpoint for each symbol")
        self.pool = ThreadPoolExecutor(len(SYMBOLS)) if native or endpoints else None
        self.venues = {}
        self.recoveries = 0
        self.ready = False
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=1)
        self.db.execute("PRAGMA locking_mode=EXCLUSIVE")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        try:
            self._initialize(seed)
        except Exception:
            self.close()
            raise

    def _initialize(self, seed):
        self._replay()
        self.latencies = deque(maxlen=300)
        self.rejections = 0
        rng = random.Random(127)
        now = int(time.time())
        with self.db:
            if not self.seq and seed:
                for i in range(seed):
                    self._record(self._quotes(now - 2 * (seed - 1 - i), rng))
            elif self.seq:
                # Extend a single-instrument journal without modifying TCX history.
                missing = [s for s, v in self.venues.items() if s != "TCX" and not v.tape]
                if missing:
                    self._record(self._quotes(now, rng, missing))

    def _quotes(self, now, rng, symbols=SYMBOLS):
        return {"action": "batch", "ticks": {
            s: quote(self.venues[s].reference, rng, now) for s in symbols}}

    def _dispatch(self, events):
        if self.pool is None:
            for symbol, command in events.items():
                self.venues[symbol].apply(command)
            return
        futures = [self.pool.submit(self.venues[s].apply, e) for s, e in events.items()]
        # Never reset sockets while another partition may still be applying this batch.
        wait(futures)
        for task in futures:
            task.result()

    def _apply(self, event):
        self.seq += 1
        if event["action"] == "batch":
            self._dispatch(event["ticks"])
        elif event["action"] in ("halt", "resume"):
            self._dispatch(dict.fromkeys(self.venues, event))
        else:
            result = self.venues[event.get("symbol", "TCX")].apply(event)
            if event["action"] == "order" and event.get("requestId"):
                self.receipts[event["requestId"]] = (self._identity(event), result.copy())
            return result

    @staticmethod
    def _identity(cmd):
        return json.dumps([cmd.get("symbol", "TCX"), cmd.get("side"),
                           cmd.get("size"), cmd.get("price")])

    def _disconnect(self):
        for venue in self.venues.values():
            if isinstance(venue.book, RemoteBook):
                venue.book.close()
        self.venues = {}

    def _replay(self):
        self.ready = False
        self._disconnect()
        for symbol in SYMBOLS:
            book = RemoteBook(symbol, self.endpoints.get(symbol)) if self.pool else Book()
            self.venues[symbol] = Venue(symbol, book)
        self.venue = self.venues["TCX"]
        self.seq = 0
        self.receipts = {}
        for seq, payload in self.db.execute("SELECT seq,payload FROM events ORDER BY seq"):
            if seq != self.seq + 1:
                raise RuntimeError("Incomplete journal")
            self._apply(json.loads(payload))
        self.ready = True

    def _record(self, event):
        self.db.execute("INSERT INTO events VALUES(?,?)",
                        (self.seq + 1, json.dumps(event, separators=(",", ":"))))
        return self._apply(event)

    def execute(self, cmd=None):
        with self.lock:
            if not self.ready:
                self._replay()
                self.recoveries += 1
            start = time.perf_counter_ns()
            now = int(time.time())
            if cmd is None:
                event = self._quotes(now, random)
            else:
                symbol = cmd.get("symbol", "TCX")
                try:
                    if not isinstance(symbol, str) or symbol not in SYMBOLS:
                        raise ValueError("Unknown instrument.")
                    if "requestId" in cmd:
                        key = cmd["requestId"]
                        if cmd.get("action") != "order" or not isinstance(key, str) or not 1 <= len(key) <= 64:
                            raise ValueError("Invalid order request ID.")
                        if key in self.receipts:
                            identity, receipt = self.receipts[key]
                            if identity != self._identity(cmd):
                                raise ValueError("Request ID already used for a different order.")
                            return receipt.copy()
                    self.venues[symbol].validate(cmd)
                except ValueError:
                    self.rejections += 1
                    raise
                event = dict(cmd, time=now)
            try:
                with self.db:
                    result = self._record(event)
            except Exception:
                self._replay()
                self.recoveries += 1
                raise
            self.latencies.append(time.perf_counter_ns() - start)
            return result

    def spot(self, symbol):
        with self.lock:
            if not self.ready:
                raise WorkerError("Rebuilding books")
            return self.venues[symbol].reference / 100

    def state(self, symbol="TCX", *, cursor=None, metrics=False):
        with self.lock:
            if not self.ready:
                raise WorkerError("Rebuilding books")
            state = self.venues[symbol].snapshot(cursor)
            state["seq"] = self.seq
            state["portfolio"] = [v.summary() for v in self.venues.values()]
            if metrics:
                durations = sorted(self.latencies)
                state["metrics"] = dict(
                    engine="C++17" if self.pool else "Python",
                    workers=[v.book.status() for v in self.venues.values()] if self.pool else [],
                    recoveries=self.recoveries,
                    samples=len(durations), rejected=self.rejections,
                    p95ms=round(durations[(95 * len(durations) - 1) // 100] / 1e6, 3)
                    if durations else None)
            return json.loads(json.dumps(state))

    def close(self):
        with self.lock:
            self._disconnect()
            if self.pool:
                self.pool.shutdown()
            self.db.close()
