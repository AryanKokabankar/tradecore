"""Local-only web server. One writer, independent WebSocket subscribers."""
import argparse
import os
import logging
from native import WorkerError
from pricing import analytics
import asyncio
from contextlib import suppress
from pathlib import Path
import webbrowser

from aiohttp import web

from exchange import Exchange, SYMBOLS

ROOT = Path(__file__).resolve().parent
ASSETS = {"/options.js": "options.js", "/": "index.html", "/style.css": "style.css", "/app.js": "app.js"}


def make_app(exchange, host, interval=2):
    listeners = {}
    origin = "http://" + host

    @web.middleware
    async def local(request, handler):
        if request.headers.get("Host") != host:
            raise web.HTTPForbidden()
        if request.path in ("/command", "/stream") and request.headers.get("Origin") != origin:
            raise web.HTTPForbidden()
        try:
            return await handler(request)
        except WorkerError:
            return web.json_response({"error": "Worker unavailable. Check orders after recovery."}, status=503)

    async def assets(request):
        return web.FileResponse(ROOT / ASSETS[request.path], headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
            f"connect-src 'self' ws://{host}; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})

    def instrument(request):
        symbol = request.query.get("symbol", "TCX")
        if symbol not in SYMBOLS:
            raise web.HTTPBadRequest(text="Unknown instrument")
        return symbol

    async def snapshot(request):
        state = await asyncio.to_thread(exchange.state, instrument(request), metrics=True)
        return web.json_response(state, headers={"Cache-Control": "no-store"})

    async def options(request):
        symbol = instrument(request)
        spot = await asyncio.to_thread(exchange.spot, symbol)
        try:
            data = analytics(symbol, spot, request.query)
        except (ValueError, OverflowError) as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response(data, headers={"Cache-Control": "no-store"})

    async def transact(cmd=None):
        try:
            return await asyncio.to_thread(exchange.execute, cmd)
        finally:
            for event in listeners.values():
                event.set()

    async def command(request):
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            cmd = await request.json()
            if not isinstance(cmd, dict):
                raise ValueError("Expected a command.")
            result = await transact(cmd)
            return web.json_response(result or {"ok": True})
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)

    async def stream(request):
        symbol = instrument(request)
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=1024)
        await ws.prepare(request)
        ready = listeners[ws] = asyncio.Event()
        ready.set()

        async def publish():
            cursor = None
            try:
                while not ws.closed:
                    await ready.wait()
                    ready.clear()
                    data = await asyncio.to_thread(exchange.state, symbol, cursor=cursor, metrics=True)
                    await asyncio.wait_for(ws.send_json(data), timeout=5)
                    cursor = data["cursor"]
            except (ConnectionError, TimeoutError, WorkerError):
                await ws.close()

        publisher = asyncio.create_task(publish())
        try:
            async for _ in ws:
                await ws.close(code=1008, message=b"read-only stream")
        finally:
            listeners.pop(ws, None)
            publisher.cancel()
            with suppress(asyncio.CancelledError):
                await publisher
        return ws

    async def feed():
        while True:
            await asyncio.sleep(interval)
            try:
                await transact()
            except WorkerError as exc:
                logging.warning("Market feed retrying: %s", exc)

    async def background(app):
        task = asyncio.create_task(feed())
        yield
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def shutdown(app):
        for ws in list(listeners):
            await ws.close(code=1001, message=b"server stopping")

    app = web.Application(middlewares=[local], client_max_size=1024)
    for path in ASSETS:
        app.router.add_get(path, assets)
    app.router.add_get("/options", options)
    app.router.add_get("/state", snapshot)
    app.router.add_get("/stream", stream)
    app.router.add_post("/command", command)
    app.cleanup_ctx.append(background)
    app.on_shutdown.append(shutdown)
    return app


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--db", default=str(ROOT / "simulation.sqlite3"))
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--engine", choices=["native","python","cluster"], default="native")
    args = parser.parse_args()
    host = f"127.0.0.1:{args.port}"
    endpoints = None
    if args.engine == "cluster":
        endpoints = {s:os.environ[f"TRADECORE_{s}"] for s in SYMBOLS}
    exchange = Exchange(args.db, native=args.engine != "python", endpoints=endpoints)

    def started(message):
        print(f"TradeCore ({args.engine}) at http://{host}  |  Ctrl+C to stop", flush=True)
        if args.open:
            webbrowser.open("http://" + host)

    try:
        web.run_app(make_app(exchange, host), host=os.environ.get("TRADECORE_BIND","127.0.0.1"), port=args.port,
                    print=started, access_log=None)
    finally:
        exchange.close()


if __name__ == "__main__":
    run()
