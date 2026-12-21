"""One fail-stop TCP session per instrument. SQLite at the gateway is authoritative."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time

from tradecore import Fill, Result

ROOT = Path(__file__).resolve().parent


class WorkerError(RuntimeError):
    pass


def build():
    target = ROOT / "build" / ("matcher.exe" if os.name == "nt" else "matcher")
    sources = [ROOT / "worker.cpp", ROOT / "book.hpp"]
    if target.exists() and target.stat().st_mtime >= max(p.stat().st_mtime for p in sources):
        return target
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        out = Path(tmp) / target.name
        args = ["g++", "-O3", "-std=c++17", "-Wall", "-Wextra", str(sources[0]), "-o", str(out)]
        if os.name == "nt":
            args += ["-static", "-lws2_32"]
        subprocess.run(args, check=True)
        out.replace(target)
    return target


class RemoteBook:
    def __init__(self, symbol, endpoint=None):
        self.proc = self.sock = self.reader = None
        self.symbol = symbol
        self.seq = 0
        self.rtt = 0
        self.levels = {"buy": [], "sell": []}
        try:
            if endpoint:
                token = os.environ["TRADECORE_TOKEN"]
                host, port = endpoint.rsplit(":", 1)
            else:
                token = secrets.token_hex(24)
                self.proc = subprocess.Popen([build(), symbol, "local"], stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, env={**os.environ, "TRADECORE_TOKEN":token},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                host, port = "127.0.0.1", self.proc.stdout.readline().strip()
            self.sock = socket.create_connection((host, int(port)), timeout=3)
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.reader = self.sock.makefile("rb")
            self.sock.sendall(f"TC3 {symbol} {token}\n".encode())
            if self.reader.readline(128) != f"READY {symbol}\n".encode():
                raise WorkerError("Handshake failed")
        except Exception as exc:
            self.close()
            raise WorkerError(f"Cannot start {symbol} worker: {exc}") from exc

    def close(self):
        if self.reader:
            self.reader.close()
        if self.sock:
            self.sock.close()
        if self.proc:
            self.proc.stdout.close()
            try:
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def batch(self, ops):
        self.seq += 1
        line = f"{self.seq} {len(ops)} " + " ".join(ops) + "\n"
        start = time.perf_counter_ns()
        try:
            self.sock.sendall(line.encode("ascii"))
            data = json.loads(self.reader.readline(2**22))
            if data["seq"] != self.seq or len(data["results"]) != len(ops):
                raise ValueError("Out of sequence")
            self.levels = {side:[tuple(row) for row in data[side]] for side in ("buy","sell")}
            results = [v if isinstance(v,int) else Result(tuple(Fill(*f) for f in v[2]), v[0], v[1])
                       for v in data["results"]]
            self.rtt = round((time.perf_counter_ns()-start)/1e6, 3)
            return results
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            raise WorkerError(f"{self.symbol} worker lost its session") from exc

    @staticmethod
    def order(oid, side, size, price):
        return f"{'B' if side=='buy' else 'S'} {oid} {size} {price or 0}"

    def submit(self, oid, side, size, price=None):
        return self.batch([self.order(oid, side, size, price)])[0]

    def cancel(self, oid):
        return self.batch(["C "+oid])[0]

    def depth(self, side):
        return self.levels[side]

    def refresh(self, previous, orders):
        ops = ["C "+oid for oid in previous] + ["H"]
        ops.extend(self.order(*order) for order in orders)
        return self.batch(ops)[-len(orders):]

    def status(self):
        return {"symbol": self.symbol, "batches": self.seq, "roundTripMs": self.rtt,
                "pid": self.proc.pid if self.proc else None}


if __name__ == "__main__":
    print(build())
