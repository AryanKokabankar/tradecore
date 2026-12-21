# Matching engine benchmark

2026-12-20 | Windows AMD64 | Python 3.11.0 | GCC 14.2.0, C++17 -O3

Seed 42 produced 50,000 commands (5,097 cancellation attempts) and 38,658 fills. All 133,561 output records matched, including counterparties, prices, quantities, expiration, cancellations and final resting sizes.

| Engine | Commands/s | p50 (us) | p95 (us) | p99 (us) |
|---|---:|---:|---:|---:|
| Python | 448,998 | 1.50 | 4.80 | 7.90 |
| C++ | 2,898,483 | 0.20 | 0.50 | 0.90 |

Run python compare.py with g++ on PATH. Each column is the median of 5 passes after one trace pass per implementation. Each pass starts with an empty book. Timer overhead is included. Loading, trace output, SQLite, web transport and risk checks are excluded.

Submissions have equal side probability, sizes 1-100, a 10% market probability and limit prices of 990-1010 ticks. Cancellations target a random recent ID, including inactive IDs. The native engine uses ordered maps and linked queues. Python uses sorted price arrays and insertion-ordered dictionaries. These numbers compare these two implementations on one synthetic workload. They do not predict end-to-end latency.

## Raw passes

Columns are commands/s, fills, p50 ns, p95 ns, p99 ns.

- Python 1: 448998, 38658, 1500, 4800, 7900
- Python 2: 434419, 38658, 1600, 5300, 8500
- Python 3: 508046, 38658, 1400, 4300, 6700
- Python 4: 416002, 38658, 1600, 5700, 9600
- Python 5: 470089, 38658, 1400, 4800, 7800
- C++ 1: 2643670, 38658, 200, 600, 1000
- C++ 2: 2385405, 38658, 300, 700, 1100
- C++ 3: 3021458, 38658, 200, 500, 800
- C++ 4: 3311828, 38658, 200, 400, 600
- C++ 5: 2898483, 38658, 200, 500, 900
