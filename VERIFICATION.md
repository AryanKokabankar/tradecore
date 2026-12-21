# TradeCore v3 verification

## Native path

The Windows build used Python 3.11, aiohttp and MinGW g++ 14.2. The gateway started one C++ process per instrument. Tests compared receipts, executions and depth against the reference engine after 600 mixed operations. Additional tests covered the loss of a process during a market update, reconnection failure, a retry after replay, global halt and loading a journal in both directions between Python and C++.

The [native recovery run](RECOVERY.md) used three workers and an on-disk disposable database. It did not use the user's saved portfolio.

## Docker deployment

Built and ran a gateway plus three Linux C++ worker containers on a single Docker Desktop host. The gateway was published to loopback on a test port. The browser executed a simulated 10-unit TCX market buy, displayed model prices, switched from a call to a put, selected a different strike and showed all three network services.

- Restarting the NVA container caused a temporary service-unavailable response. On reconnection, the journal sequence advanced and the previously observed 10-unit TCX position was preserved. The recovery counter increased from zero to one.
- A resting ORB sell of four units was committed. After restarting the gateway, submitting the same request ID returned the original order ID and left just one resting order.
- The isolated test stack was shut down after validation. This exercise covers restart and replay on one machine, with no high-availability guarantee.

## Model and API checks

Tests cover a 100 spot, 100 strike, 365-day case with 20% volatility, 5% rate and zero dividend yield. The call and put prices were approximately 10.45058 and 5.57353. Other tests check dividend-adjusted put-call parity, analytic Greeks against centered finite differences, zero time, zero volatility, invalid parameters, and the selected instrument's reference price via the HTTP endpoint.

## Measurement boundaries

The C++ speedup in BENCHMARKS.md applies to the standalone harness only. Dashboard timings include TCP service and storage overhead. These tests provide correctness and recovery evidence. They do not establish a live throughput advantage over the in-process implementation.
