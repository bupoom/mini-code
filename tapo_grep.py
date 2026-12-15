#!/usr/bin/env python3
"""
tapo_watch.py — Monitor Tapo P110M power usage in real time in the terminal (similar to kubectl ... -w)

Install:
    pip install tapo rich

Usage:
    export TAPO_EMAIL="you@example.com"
    export TAPO_PASSWORD="your-password"
    python3 tapo_watch.py                 # Use default IP
    python3 tapo_watch.py 192.168.1.115   # Or specify an IP address

Exit: Press Ctrl+C
"""

import asyncio
import os
import sys
from collections import deque
from datetime import datetime

from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from tapo import ApiClient

IP = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TAPO_IP", "192.168.1.115")
EMAIL = os.environ.get("TAPO_EMAIL")
PASSWORD = os.environ.get("TAPO_PASSWORD")

POWER_INTERVAL = float(os.environ.get("TAPO_INTERVAL", "2"))
USAGE_EVERY = 15
HISTORY = 60

BARS = "▁▂▃▄▅▆▇█"


def sparkline(values):
    if not values:
        return ""
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    return "".join(BARS[int((v - lo) / span * (len(BARS) - 1))] for v in values)


def fmt_energy(wh):
    if wh is None:
        return "-"
    return f"{wh / 1000:.3f} kWh" if wh >= 1000 else f"{wh:.0f} Wh"


def render(state):
    t = Table.grid(padding=(0, 2))
    t.add_column(style="bold cyan", justify="right")
    t.add_column()

    p = state["power"]
    power_txt = Text(f"{p:.1f} W" if p is not None else "-", style="bold green")
    t.add_row("Current Power", power_txt)
    t.add_row("Recent Trend", Text(sparkline(state["history"]), style="green"))
    if state["history"]:
        h = state["history"]
        t.add_row("Min / Max", f"{min(h):.1f} W / {max(h):.1f} W")
    t.add_row("Today", fmt_energy(state["today"]))
    t.add_row("This Month", fmt_energy(state["month"]))
    t.add_row("Last Updated", state["updated"] or "-")

    parts = [t]
    if state["error"]:
        parts.append(Text(f"\n⚠ {state['error']} (Retrying...)", style="bold red"))

    return Panel(
        Group(*parts),
        title=f"Tapo @ {IP}",
        subtitle=f"Every {POWER_INTERVAL:g}s · Ctrl+C to exit",
        border_style="blue",
    )


async def connect(client):
    return await client.p110(IP)


async def watch():
    client = ApiClient(EMAIL, PASSWORD)
    state = {
        "power": None, "today": None, "month": None,
        "history": deque(maxlen=HISTORY), "updated": None, "error": None,
    }
    plug = None
    tick = 0

    with Live(render(state), refresh_per_second=4, screen=False) as live:
        while True:
            try:
                if plug is None:
                    plug = await connect(client)

                power = (await plug.get_current_power()).to_dict()
                state["power"] = float(power.get("current_power", 0))
                state["history"].append(state["power"])

                if tick % USAGE_EVERY == 0:
                    usage = (await plug.get_energy_usage()).to_dict()
                    state["today"] = usage.get("today_energy")
                    state["month"] = usage.get("month_energy")

                state["updated"] = datetime.now().strftime("%H:%M:%S")
                state["error"] = None
                tick += 1
            except Exception as e:  # Network drop / session expired -> reconnect next tick
                state["error"] = f"{type(e).__name__}: {e}"
                plug = None

            live.update(render(state))
            await asyncio.sleep(POWER_INTERVAL)


def main():
    if not EMAIL or not PASSWORD:
        sys.exit("Please set TAPO_EMAIL and TAPO_PASSWORD first (e.g., export TAPO_EMAIL=...)")
    try:
        asyncio.run(watch())
    except KeyboardInterrupt:
        print("\nExited")


if __name__ == "__main__":
    main()