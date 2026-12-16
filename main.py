"""LSL Bench • Test local simulations or live LSL signals."""
import argparse
import json
import multiprocessing as mp
import sys
import threading
import time
from pathlib import Path

from lslbench import summary
from lslbench.bench import execute
from lslbench.lessons import LESSONS, lesson
from lslbench.server import run_id, serve
from lslbench.settings import BASE, read_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--summary", nargs="+", type=Path, metavar="RESULTS",
                       help="Combine completed results folders into a printable summary")
    modes.add_argument("--run", action="store_true", help="Run the configuration without a browser")
    modes.add_argument("--list-streams", action="store_true", help="List fixed-rate numeric LSL streams")
    modes.add_argument("--timed-broadcast", action="store_true",
                       help="Publish a LAN probe with send timestamps for Live LSL")
    modes.add_argument("--broadcast", action="store_true", help="Broadcast simulated signals to another computer on the LAN")
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--lesson", choices=LESSONS, help="Load one guided simulation")
    profiles.add_argument("--config", type=Path, default=BASE / "config.json")
    parser.add_argument("--port", type=int, default=0, help="Local HTTP port (0 selects an available port)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser automatically")
    parser.add_argument("--out", type=Path, help="Results directory (must be empty with --run)")
    args = parser.parse_args()
    if args.list_streams:
        from lslbench.reception import discover
        print(json.dumps(discover(2), indent=2, ensure_ascii=False))
        return 0
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else BASE
    try:
        if args.summary:
            target = args.out or base / "results" / run_id()
            target.mkdir(exist_ok=True, parents=True)
            content = summary.standalone([summary.load_run(path) for path in args.summary])
            with (target / "summary.html").open("x", encoding="utf-8") as file:
                file.write(content)
            print(target / "summary.html")
            return 0
        cfg = lesson(args.lesson) if args.lesson else read_config(args.config)
        if args.broadcast or args.timed_broadcast:
            from lslbench.lan import broadcast
            broadcast(cfg, timed=args.timed_broadcast)
            return 0
        if not args.run:
            serve(cfg, args.out or base / "results", args.port, not args.no_browser)
            return 0
        target = args.out or base / "results" / run_id()
        last = 0

        def update(i, total, fraction, message):
            nonlocal last
            if time.monotonic() - last >= 1 or fraction in (0, 1):
                print(f"[{i}/{total}] {message}", flush=True)
                last = time.monotonic()

        data = execute(cfg, target, threading.Event(), update)
        decision = data.get("decision", data["status"])
        print(f"{decision} | original settings {data['status']} | {len(data['retests'])} runs after changes | {target / 'report.html'}")
        return {"pass": 0, "recovered": 0, "fail": 1, "unknown": 3, "cancelled": 130}[decision]
    except KeyboardInterrupt:
        return 130
    except (ValueError, RuntimeError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    mp.freeze_support()
    sys.exit(main())
