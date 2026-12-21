"""Reproducible multi-book recovery exercise using a disposable on-disk journal."""
from datetime import date
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from audit import reconcile
from exchange import Exchange, SYMBOLS


def exercise(db, steps=5000):
    rng = random.Random(728)
    ex = Exchange(db, seed=20, native=True)
    cancels = accepted = rejected = ticks = 0
    started = perf_counter()
    try:
        with patch("exchange.random", random.Random(729)):
            for i in range(steps):
                symbol = rng.choice(list(SYMBOLS))
                book = ex.venues[symbol]
                if i % 5 == 0:
                    ex.execute()
                    ticks += 1
                elif book.orders and rng.random() < .18:
                    oid = rng.choice(list(book.orders))
                    ex.execute(dict(action="cancel", symbol=symbol, id=oid))
                    cancels += 1
                else:
                    side = rng.choice(["buy", "sell"])
                    size = rng.randint(1, 125)
                    price = None if rng.random() < .3 else book.reference + rng.randint(-45, 45)
                    cmd = dict(action="order", symbol=symbol, side=side, size=size,
                               price=price, requestId=f"run-{i}")
                    try:
                        receipt = ex.execute(cmd)
                    except ValueError:
                        rejected += 1
                        continue
                    accepted += 1
                    if size != sum(receipt[k] for k in ("filled", "resting", "expired")):
                        raise RuntimeError("Quantity mismatch")
                for v in ex.venues.values():
                    bids, asks = v.book.depth("buy"), v.book.depth("sell")
                    if bids and asks and bids[0][0] >= asks[0][0]:
                        raise RuntimeError("Crossed order book")
        elapsed = perf_counter() - started
        before = {s: ex.state(s) for s in SYMBOLS}
    finally:
        ex.close()

    start = perf_counter()
    restored = Exchange(db, native=True)
    try:
        replay = perf_counter() - start
        if before != {s: restored.state(s) for s in SYMBOLS}:
            raise RuntimeError("Replay mismatch")
    finally:
        restored.close()
    reference = Exchange(db)
    try:
        if before != {s: reference.state(s) for s in SYMBOLS}:
            raise RuntimeError("Python and native replay disagree")
    finally:
        reference.close()
    events, ledger = reconcile(db)
    for symbol, account in ledger.items():
        if any(before[symbol][key] != account[key] for key in ("position", "pnl")):
            raise RuntimeError("Reconciliation mismatch")
    return f"""# TradeCore v3 | Native recovery exercise

{date.today()} | {steps:,} steps across TCX, NVA and ORB | seeds 728 and 729

| Measurement | Observed |
|---|---:|
| Submitted orders accepted | {accepted:,} |
| Submitted orders rejected by validation | {rejected:,} |
| Resting orders cancelled | {cancels:,} |
| Market updates | {ticks:,} |
| Committed journal entries including 20 seed updates | {events:,} |
| Personal fills reconciled | {sum(r['fills'] for r in ledger.values()):,} |
| Total exercise loop time | {elapsed:.3f} s |
| Startup and full replay | {replay*1000:.1f} ms |

All three pre-shutdown snapshots matched both the restored C++ snapshots and an independent replay through the Python matching engine. A separate ledger calculated signed inventory and cash from fill counterparties and reconciled positions and marked P&L.

Run python stress.py to repeat. This single sequential local run includes three native C++ workers over loopback TCP, SQLite commits, validation and book checks. Replay includes process startup. It excludes HTTP and WebSocket traffic. The restart here is orderly. The unit suite separately forces a process exit with an uncommitted write.
"""


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        report = exercise(Path(temp) / "run.sqlite3")
    print(report)
    Path(__file__).with_name("RECOVERY.md").write_text(report, encoding="utf-8")
