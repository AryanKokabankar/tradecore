# TradeCore v3 | Native recovery exercise

2026-12-20 | 5,000 steps across TCX, NVA and ORB | seeds 728 and 729

| Measurement | Observed |
|---|---:|
| Submitted orders accepted | 1,824 |
| Submitted orders rejected by validation | 1,541 |
| Resting orders cancelled | 635 |
| Market updates | 1,000 |
| Committed journal entries including 20 seed updates | 3,479 |
| Personal fills reconciled | 1,245 |
| Total exercise loop time | 6.872 s |
| Startup and full replay | 873.6 ms |

All three pre-shutdown snapshots matched both the restored C++ snapshots and an independent replay through the Python matching engine. A separate ledger calculated signed inventory and cash from fill counterparties and reconciled positions and marked P&L.

Run python stress.py to repeat. This single sequential local run includes three native C++ workers over loopback TCP, SQLite commits, validation and book checks. Replay includes process startup. It excludes HTTP and WebSocket traffic. The restart here is orderly. The unit suite separately forces a process exit with an uncommitted write.
