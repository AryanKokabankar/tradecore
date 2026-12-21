# TradeCore v3

A local paper trading simulator with three C++17 matching services, a Python risk and accounting gateway, a live options calculator and a replayable SQLite journal. TCX, NVA and ORB are fictional. There are no brokerage connections.

[Native recovery report](RECOVERY.md) · [System checks](VERIFICATION.md) · [Standalone matcher comparison](BENCHMARKS.md)

## Start the application

**Windows:** double-click **start.cmd** in the project folder. It uses Python 3.11, aiohttp and a C++17 g++ compiler on PATH. The first native launch compiles worker.cpp into build/. A source change rebuilds it on the next launch. On a fresh machine install the dependency first.

~~~sh
python -m pip install -r requirements.txt
python server.py --open
~~~

Open http://127.0.0.1:8765/ if the browser does not open. Keep the terminal running. Ctrl+C stops the gateway and local workers. Closing a browser alone leaves the market running.

| Run mode | Command | Storage |
|---|---|---|
| Native, three local processes | python server.py --open | simulation.sqlite3 |
| Temporary native demo | python server.py --db :memory: --open | Lost when stopped |
| Reference implementation | python server.py --engine python --open | simulation.sqlite3 |
| Four-container deployment | python cluster.py up | Docker journal volume |

Only run one instance per journal and port. The default and reference engines can read the same journal sequentially. The native executable is built locally and excluded from the source archive.

### Docker Compose

Start Docker Desktop in Linux container mode, then run **python cluster.py up**. Wait for the gateway health check. Open http://127.0.0.1:8765/. The first build needs internet access for the Python base image, compiler and aiohttp. The wrapper generates a worker token for the deployment. A subsequent up can recreate services. The journal persists in its named volume.

~~~sh
python cluster.py ps
python cluster.py logs
python cluster.py down
~~~

The gateway is the only published endpoint. Workers run on a private Docker network. The development protocol uses a session token over plain TCP. Keep it on trusted isolated networks. The application is for one local user. There is no multi-user authentication. All browser tabs share one account.

## Three-minute demo

1. In **Trading**, buy 10 TCX at market. Check My fills, then sell 5 ORB. Portfolio separates the long and short positions. P&L is signed cash plus marked inventory. Gross exposure sums absolute marked positions.
2. Enter a small NVA buy far below the best bid. Check position reservations and cancel the remaining order. A click on a depth row copies the price into the limit field.
3. Try buying 200 ORB at $310. The $62,000 request exceeds the order cap. **Halt trading** cancels resting orders on all instruments and blocks submissions. Market updates continue and positions remain open. Resume before placing another order.
4. In **Options lab**, switch to a put and pick a strike from the model table. Compare the teal model curve with the gold expiry curve. Change volatility, days remaining and dividends. Click At the money to reset the strike to the current reference price.
5. In **Engine**, inspect the three services, per-worker batch counts, latest round-trip times and gateway commit p95. Local mode shows PIDs. Docker mode shows network services.
6. For a persistent session, stop and restart the server. Check the saved portfolio. With the local server stopped, run **python audit.py --csv fills.csv** using an unused output name to reconstruct a UTC ledger from simulation.sqlite3.

## Architecture

~~~text
 Browser  <---- HTTP + WebSockets ---->  Python gateway
                                         |  risk, accounting, model pricing
                                         |  SQLite journal + retry receipts
                                         |
                           +-------------+-------------+
                           |             |             |
                          TCP           TCP           TCP
                           |             |             |
                       TCX C++       NVA C++       ORB C++
                       one book      one book      one book
~~~

**Matching.** book.hpp maintains price levels in ordered maps, linked FIFO queues and an ID index. worker.cpp owns a fresh book per authenticated session. native.py sends sequenced batches and checks replies. Resting orders execute at their own price. Partial fills preserve time priority. Unfilled market quantity expires. tradecore.py remains the Python reference for replay and differential tests.

**Distribution.** Each instrument has one authoritative in-memory matching worker. The gateway dispatches the instruments in each quote refresh and account-wide halt concurrently and waits for all participating workers. Commands for a single instrument go to its assigned service. Per-book mutation is sequential. The Python gateway serializes portfolio transactions, so adding workers does not make independent user commands fully parallel.

**Recovery.** The gateway records actual generated quote inputs and user commands inside a transaction. A write is acknowledged only after commit. On worker transport failure, the gateway rolls back uncommitted changes, discards speculative sessions, reconnects and reconstructs all books from committed events. If recovery fails, it rejects state reads and retries on the next update. An interrupted command can fail and must not be assumed to have filled. Order request IDs survive replay. Retrying the same payload with its original ID returns the saved receipt. A fresh click generates a new ID.

**Limits.** Each order permits 1–250 whole units, up to $25,000 in checked notional. Market checks use the highest opposing price. Sell limits account for better resting bids. Per-symbol inventory is capped at 1,000 units in either direction including pending orders. A market order against an existing personal quote on the opposite side is blocked. Price and cash calculations use integer cents.

**Data flow.** The simulator refreshes synthetic quotes every two seconds and seeds new journals with 300 batches. The dashboard receives current state plus incremental trades over WebSockets. It retains up to 2,400 chart trades, 100 recent market trades and 100 personal fills per selected instrument. Session commit p95 covers the last 300 accepted updates after lock acquisition, including worker calls and SQLite commits. It excludes browser and HTTP latency.

## Options model

pricing.py calculates hypothetical European calls and puts on the selected simulated reference price, which can differ from the last trade. It uses Black–Scholes–Merton with a continuous dividend yield, continuous rate and an actual-days/365 year fraction. Inputs for rate, volatility and yield are annual percentages. The time horizon stays fixed as the simulated spot moves.

- Premium, break-even and loss are per underlying unit. The payoff chart subtracts the current premium from scenario model values and from terminal intrinsic values. It excludes fees and financing of the premium.
- Delta and gamma measure sensitivity to the underlying. Theta is per calendar day. Vega and rho are per one percentage point of volatility and rate, respectively.
- At zero time the model returns intrinsic value. At zero volatility it returns the discounted deterministic payoff. These boundary cases show unavailable Greeks.
- The Options lab provides pricing and scenarios only. There are no option orders, exercise, expiry settlement or portfolio option holdings.

Example endpoint: http://127.0.0.1:8765/options?symbol=TCX&kind=call&strike=185&days=30&vol=25&rate=4&yield=0

Formula reference: [Black–Scholes formulas and Greeks](https://wws.macroption.com/black-scholes-formula/).

## Reproduce the checks

~~~sh
python -m unittest -v
python stress.py
python compare.py
~~~

The native tests require g++ and skip when it is absent. stress.py runs 5,000 steps on a temporary SQLite journal, rebuilds native workers, compares Python state and reconciles fills. It updates RECOVERY.md. compare.py compiles an independent harness and updates BENCHMARKS.md. Its raw in-memory throughput excludes TCP, data conversion, risk checks and the database.

**Limitations.** This is a single-gateway simulator. The gateway and journal are single points of failure. Recovery pauses writes and replays the whole journal. Storage and receipt memory grow with use. The current protocol sends full depth after each worker batch. The distributed setup was tested on one Docker host. For active SQLite journals, avoid syncing open database files between computers.
