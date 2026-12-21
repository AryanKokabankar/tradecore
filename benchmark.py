"""Time individual submissions on a reproducible, pre-generated workload."""
import random
import time
from tradecore import Book


def run(n=50000):
    rng = random.Random(42)
    orders = [(str(i), rng.choice(["buy", "sell"]), rng.randint(1, 100),
               None if rng.random() < .1 else rng.randint(990, 1010))
              for i in range(n)]
    book = Book()
    samples = []
    fills = 0
    start = time.perf_counter()
    for order in orders:
        before = time.perf_counter_ns()
        result = book.submit(*order)
        samples.append(time.perf_counter_ns() - before)
        fills += len(result.fills)
    elapsed = time.perf_counter() - start
    samples.sort()
    print(f"{n:,} submissions, {fills:,} fills, {n/elapsed:,.0f} submissions/s")
    for p in (50, 95, 99):
        print(f"p{p}: {samples[(n*p-1)//100]/1000:.2f} us")


if __name__ == "__main__":
    run()
