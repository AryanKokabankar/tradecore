"""Single-instrument, single-writer limit order book. Prices are integer ticks."""
from bisect import insort
from dataclasses import dataclass


@dataclass(frozen=True)
class Fill:
    maker: str
    taker: str
    price: int
    quantity: int


@dataclass(frozen=True)
class Result:
    fills: tuple[Fill, ...]
    resting: int
    expired: int


class Book:
    def __init__(self, max_quantity=10000):
        if type(max_quantity) is not int or max_quantity <= 0:
            raise ValueError("invalid size limit")
        self.max_quantity = max_quantity
        # Negative bid keys keep the best price first on both sides.
        self._prices = {"buy": [], "sell": []}
        self._queues = {"buy": {}, "sell": {}}
        self._active = {}
        self._seen = set()

    def submit(self, oid, side, quantity, price=None):
        """None means market. Unfilled market quantity expires immediately."""
        if not isinstance(oid, str) or not oid.strip() or oid in self._seen:
            raise ValueError("missing or duplicate order ID")
        if side not in ("buy", "sell"):
            raise ValueError("invalid side")
        if type(quantity) is not int or not 0 < quantity <= self.max_quantity:
            raise ValueError("invalid or excessive quantity")
        if price is not None and (type(price) is not int or price <= 0):
            raise ValueError("price must be positive integer ticks")
        self._seen.add(oid)
        opposite = "sell" if side == "buy" else "buy"
        prices = self._prices[opposite]
        fills = []
        while quantity and prices:
            key = prices[0]
            if price is not None and (price if side == "buy" else -price) < key:
                break
            queue = self._queues[opposite][key]
            maker = next(iter(queue))
            size = min(quantity, queue[maker])
            fills.append(Fill(maker, oid, abs(key), size))
            quantity -= size
            queue[maker] -= size
            if not queue[maker]:
                self.cancel(maker)

        if quantity and price is not None:
            key = -price if side == "buy" else price
            if key not in self._queues[side]:
                insort(self._prices[side], key)
                self._queues[side][key] = {}
            self._queues[side][key][oid] = quantity
            self._active[oid] = (side, key)
            return Result(tuple(fills), quantity, 0)
        return Result(tuple(fills), 0, quantity)

    def cancel(self, oid):
        """Return the remaining quantity removed, or zero if already inactive."""
        if oid not in self._active:
            return 0
        side, key = self._active.pop(oid)
        queue = self._queues[side][key]
        size = queue.pop(oid)
        if not queue:
            del self._queues[side][key]
            self._prices[side].remove(key)
        return size

    def compact_history(self):
        """Drop inactive IDs only when the caller guarantees unique IDs by construction."""
        self._seen = set(self._active)

    def depth(self, side):
        return [(abs(k), sum(self._queues[side][k].values()))
                for k in self._prices[side]]


if __name__ == "__main__":
    book = Book()
    book.submit("A", "sell", 40, 1000)
    book.submit("B", "sell", 30, 1000)
    book.submit("C", "sell", 25, 1001)
    print("Asks before trade:", book.depth("sell"))
    for fill in book.submit("D", "buy", 55, 1001).fills:
        print(fill)
    print("Asks after trade:", book.depth("sell"))
    print("Cancelled units from B:", book.cancel("B"))
    print("Market sweep:", book.submit("E", "buy", 30))
