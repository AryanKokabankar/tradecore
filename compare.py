"""Compare two standalone engines. No file I/O in the measured matching loops."""
from datetime import date
from itertools import zip_longest
from pathlib import Path
import platform
import random
import statistics
import subprocess
import tempfile
import time
from tradecore import Book

ROOT = Path(__file__).resolve().parent
N, REPEATS = 50000, 5


def workload(n=N):
    rng = random.Random(42)
    commands = []
    for i in range(n):
        if i and rng.random() < .1:
            commands.append(("C", str(rng.randrange(max(0, i - 100), i)), 0, 0))
        else:
            commands.append((rng.choice("BS"), str(i), rng.randint(1, 100),
                             0 if rng.random() < .1 else rng.randint(990, 1010)))
    return commands


def run_python(commands, trace=None):
    book = Book()
    times = []
    fills = 0
    start = time.perf_counter()
    for op, oid, qty, price in commands:
        before = time.perf_counter_ns()
        if op == "C":
            cancelled = book.cancel(oid)
            if trace is not None:
                trace.append(f"C {cancelled}")
        else:
            r = book.submit(oid, "buy" if op == "B" else "sell", qty, price or None)
            fills += len(r.fills)
            if trace is not None:
                trace.append(f"R {r.resting} {r.expired}")
                for f in r.fills:
                    trace.append(f"F {f.maker} {f.taker} {f.price} {f.quantity}")
            del r
        times.append(time.perf_counter_ns()-before)
    elapsed = time.perf_counter()-start
    if trace is not None:
        trace.extend(f"L {book.cancel(oid)}" for op, oid, _, _ in commands if op != "C")
    times.sort()
    return [int(len(commands)/elapsed), fills,
            *(times[(p*len(times)-1)//100] for p in (50, 95, 99))]


def compare(commands, repeats=REPEATS):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source, trace, exe = folder/"orders.txt", folder/"trace.txt", folder/"compare.exe"
        source.write_text("".join(f"{op} {oid} {q} {p}\n" for op, oid, q, p in commands))
        subprocess.run(["g++", "-std=c++17", "-O3", "-Wall", "-Wextra",
                        ROOT/"compare.cpp", "-o", exe], check=True)
        out = subprocess.check_output([exe, source, trace, str(repeats)], text=True)
        native = [list(map(int, line.split())) for line in out.splitlines()]
        expected = []
        run_python(commands, expected)
        for i, (a, b) in enumerate(zip_longest(expected, trace.read_text().splitlines()), 1):
            if a != b:
                raise AssertionError(f"Trace mismatch on line {i}: Python {a}, C++ {b}")
        python = [run_python(commands) for _ in range(repeats)]
        if len(native) != repeats or any(row[1] != python[0][1] for row in native + python):
            raise AssertionError("Timing pass fill counts diverged")
        return python, native, len(expected)


def main():
    commands = workload()
    py, cpp, checks = compare(commands)
    compiler = subprocess.check_output(["g++", "-dumpfullversion"], text=True).strip()
    cancels = sum(op == "C" for op, *_ in commands)
    lines = ["# Matching engine benchmark", "",
             f"{date.today()} | {platform.system()} {platform.machine()} | Python {platform.python_version()} | GCC {compiler}, C++17 -O3", "",
             f"Seed 42 produced {N:,} commands ({cancels:,} cancellation attempts) and {py[0][1]:,} fills. All {checks:,} output records matched, including counterparties, prices, quantities, expiration, cancellations and final resting sizes.", "",
             "| Engine | Commands/s | p50 (us) | p95 (us) | p99 (us) |",
             "|---|---:|---:|---:|---:|"]
    for name, rows in (("Python", py), ("C++", cpp)):
        speed, _, *latencies = [statistics.median(col) for col in zip(*rows)]
        lines.append(f"| {name} | {speed:,} | " + " | ".join(f"{t/1000:.2f}" for t in latencies) + " |")
    lines += ["", f"Run python compare.py with g++ on PATH. Each column is the median of {REPEATS} passes after one trace pass per implementation. Each pass starts with an empty book. Timer overhead is included. Loading, trace output, SQLite, web transport and risk checks are excluded.",
              "", "Submissions have equal side probability, sizes 1-100, a 10% market probability and limit prices of 990-1010 ticks. Cancellations target a random recent ID, including inactive IDs. The native engine uses ordered maps and linked queues. Python uses sorted price arrays and insertion-ordered dictionaries. These numbers compare these two implementations on one synthetic workload. They do not predict end-to-end latency.", "",
              "## Raw passes", "", "Columns are commands/s, fills, p50 ns, p95 ns, p99 ns.", ""]
    for name, runs in (("Python", py), ("C++", cpp)):
        lines.extend(f"- {name} {i}: " + ", ".join(map(str, row)) for i, row in enumerate(runs, 1))
    report = "\n".join(lines)+"\n"
    (ROOT/"BENCHMARKS.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
