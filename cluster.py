"""Run the private Compose installation without storing access keys in source."""
import argparse
import os
from pathlib import Path
import secrets
import subprocess

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["up","down","ps","logs"])
    args = parser.parse_args()
    env = dict(os.environ)
    env.setdefault("TRADECORE_TOKEN", secrets.token_hex(32))
    commands = {"up":["up","--build","--detach","--wait","--wait-timeout","120"],
                "down":["down"],"ps":["ps"],"logs":["logs","--tail","40"]}
    subprocess.run(["docker","compose",*commands[args.action]], cwd=Path(__file__).parent,
                   check=True, env=env)
    if args.action == "up":
        print("TradeCore cluster at http://127.0.0.1:"+env.get("TC_PORT","8765"))
