#!/usr/bin/env python3
"""Connection2 command-line interface."""

import argparse
import math
import sys
import time
from datetime import datetime
from ipaddress import ip_address

from monitor import __version__
from monitor.core import changes, sample
from monitor.output import display
from monitor.parser import STATES


def arguments(argv=None):
    parser = argparse.ArgumentParser(description="Monitor Linux TCP sockets through procfs.")
    parser.add_argument("--version", action="version", version=f"Connection2 {__version__}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="print a single snapshot")
    mode.add_argument("--watch", action="store_true", help="repeat snapshots")
    parser.add_argument("-i", "--interval", type=float, default=4, help="seconds between samples")
    parser.add_argument("--count", type=int, help="stop after N samples (implies watch)")
    parser.add_argument("--format", choices=["table", "json", "csv"], default="table")

    family = parser.add_mutually_exclusive_group()
    family.add_argument("-4", dest="family", action="store_const", const=4, help="IPv4 only")
    family.add_argument("-6", dest="family", action="store_const", const=6, help="IPv6 only")
    parser.add_argument("-s", "--state", action="append", type=str.upper,
                        choices=sorted(STATES.values()), help="match any given state (repeatable)")
    parser.add_argument("-a", "--address", type=ip_address, help="exact local or peer IP")
    parser.add_argument("-p", "--port", type=int, help="local or peer port")
    parser.add_argument("--uid", type=int, help="socket UID")
    parser.add_argument("--pid", type=int, help="visible process ID")
    parser.add_argument("--process", help="case-insensitive substring of process name")
    parser.add_argument("--no-process", action="store_true", help="skip descriptor lookup")
    args = parser.parse_args(argv)

    if not math.isfinite(args.interval) or not 0 < args.interval <= 86400:
        parser.error("interval must be positive and at most 86400 seconds")
    if args.count is not None and (args.count < 1 or args.once):
        parser.error("--count requires a positive number and cannot accompany --once")
    if args.port is not None and not 0 <= args.port <= 65535:
        parser.error("port must be in the range 0..65535")
    if args.uid is not None and args.uid < 0:
        parser.error("UID must be nonnegative")
    if args.pid is not None and args.pid < 1:
        parser.error("PID must be positive")
    if args.no_process and (args.pid is not None or args.process):
        parser.error("process filters require descriptor lookup")
    if args.address is not None:
        if args.family and args.address.version != args.family:
            parser.error("address and IP family disagree")
        args.address = str(args.address)

    # Preserve the original interactive display. Exports finish after one sample.
    if not args.once and (args.count or args.format == "table"):
        args.watch = True
    return args


def run(args):
    previous = None
    number = 0
    while True:
        timestamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
        rows, owners, warnings = sample(args)
        for warning in warnings:
            print(warning, file=sys.stderr)

        delta = None
        if previous is not None and not warnings:
            delta = changes(previous, rows)
        display(args, rows, owners, warnings, timestamp, delta, number == 0)
        number += 1
        if not args.watch or number == args.count:
            return

        # A partial sample would create misleading disappearance counts.
        previous = None if warnings else rows
        time.sleep(args.interval)


def main():
    try:
        run(arguments())
    except KeyboardInterrupt:
        print("\nMonitoring stopped.", file=sys.stderr)
    except BrokenPipeError:
        sys.stdout = None  # Avoid a second flush when the reader exits.
    except OSError as error:
        print(f"Connection2: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
