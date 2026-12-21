"""Rebuild each book from a stopped simulator's journal and reconcile an independent ledger."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from contextlib import closing
from exchange import SYMBOLS, Venue


def reconcile(path, writer=None):
    venues = {symbol: Venue(symbol) for symbol in SYMBOLS}
    orders = {}
    ledger = {symbol: dict(position=0, cash=0, fills=0) for symbol in SYMBOLS}
    requests = set()
    expected_seq = 1
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        for seq, payload in db.execute("SELECT seq, payload FROM events ORDER BY seq"):
            if seq != expected_seq:
                raise ValueError(f"Missing event {expected_seq}")
            expected_seq += 1
            cmd = json.loads(payload)
            action = cmd["action"]
            if action == "batch":
                events = cmd["ticks"]
            elif action in ("halt", "resume"):
                events = dict.fromkeys(SYMBOLS, cmd)
            elif action in ("order", "cancel", "tick"):
                events = {cmd.get("symbol", "TCX"): cmd}
            else:
                raise ValueError(f"Unexpected action at event {seq}")
            for symbol, event in events.items():
                venue = venues[symbol]
                account = ledger[symbol]
                before = venue.trades
                result = venue.apply(event)
                if action == "order":
                    key = cmd.get("requestId")
                    if key is not None:
                        if key in requests:
                            raise ValueError(f"Duplicate request at event {seq}")
                        requests.add(key)
                    orders[result["id"]] = (symbol, cmd["side"])
                # Identify user trades from order acknowledgements, independent of
                # the matching engine's account flags and position updates.
                count = venue.trades - before
                if count > len(venue.tape):
                    raise ValueError(f"Trade history truncated at event {seq}")
                if not count:
                    continue
                for fill in list(venue.tape)[-count:]:
                    ids = [oid for oid in (fill["maker"], fill["taker"]) if oid in orders]
                    if not ids:
                        continue
                    if len(ids) != 1 or orders[ids[0]][0] != symbol:
                        raise ValueError(f"Invalid participants at event {seq}")
                    oid = ids[0]
                    side = orders[oid][1]
                    qty = fill["quantity"] if side == "buy" else -fill["quantity"]
                    account["position"] += qty
                    account["cash"] -= qty * fill["price"]
                    account["fills"] += 1
                    if writer:
                        stamp = datetime.fromtimestamp(fill["time"], timezone.utc).isoformat()
                        writer.writerow([seq, stamp, symbol, oid, side, fill["quantity"],
                                         fill["price"], account["position"], account["cash"]])
                if (account["position"], account["cash"]) != (venue.position, venue.cash):
                    raise ValueError(f"Ledger mismatch at event {seq} for {symbol}")
    for symbol, venue in venues.items():
        item = ledger[symbol]
        item["pnl"] = item["cash"] + item["position"] * venue.reference
        if item["pnl"] != venue.summary()["pnl"]:
            raise ValueError(f"Unreconciled P&L for {symbol}")
    return expected_seq - 1, ledger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=Path(__file__).with_name("simulation.sqlite3"))
    parser.add_argument("--csv", type=Path, help="New destination for the fill ledger")
    args = parser.parse_args()
    if args.csv:
        with args.csv.open("x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["sequence","utc","symbol","order_id","side","quantity",
                             "price_cents","position","cash_cents"])
            n, ledger = reconcile(args.db, writer)
    else:
        n, ledger = reconcile(args.db)
    print(f"Reconciled {n:,} journal events")
    for symbol, item in ledger.items():
        print(f"{symbol}  {item['fills']} fills  position {item['position']:+}  "
              f"cash {item['cash']/100:+.2f}  P&L {item['pnl']/100:+.2f} USD")


if __name__ == "__main__":
    main()
