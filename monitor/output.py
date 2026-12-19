"""Render snapshots for a terminal, a pipe or a file."""

import csv
import json
import shutil
import sys
import textwrap
from collections import Counter
from dataclasses import asdict, fields

from .parser import Connection


def record(row, owners):
    data = asdict(row)
    data["owners"] = [owner._asdict() for owner in owners.get(row.inode, [])]
    return data


def write_csv(rows, owners, timestamp, header):
    names = ["timestamp"] + [field.name for field in fields(Connection)] + ["owners"]
    writer = csv.DictWriter(sys.stdout, fieldnames=names, lineterminator="\n")
    if header:
        writer.writeheader()
    for row in rows:
        data = record(row, owners)
        data["timestamp"] = timestamp
        data["owners"] = json.dumps(data["owners"])
        writer.writerow(data)


def endpoint(address, port):
    if ":" in address:
        return f"[{address}]:{port}"
    return f"{address}:{port}"


def table(rows, owners, width, show_process):
    if not rows:
        yield "No matching TCP sockets."
        return

    headings = ["TCP", "STATE", "LOCAL", "PEER", "RX-Q", "TX-Q", "UID"]
    if show_process:
        headings.append("PID/NAME")
    body = []
    for row in rows:
        cells = [
            f"v{row.family}", row.state,
            endpoint(row.local_address, row.local_port),
            endpoint(row.peer_address, row.peer_port),
            str(row.rx_queue), str(row.tx_queue), str(row.uid),
        ]
        if show_process:
            holders = owners.get(row.inode, [])
            cells.append(", ".join(f"{o.pid}/{o.name}" for o in holders) or "-")
        body.append(cells)

    sizes = [len(label) for label in headings]
    for cells in body:
        for index, cell in enumerate(cells):
            sizes[index] = max(sizes[index], len(cell))

    if width and sum(sizes) + 2 * (len(sizes) - 1) > width:
        # Keep long IPv6 endpoints visible on narrow terminals.
        for cells in body:
            yield from textwrap.wrap("  ".join(cells[:4]), width)
            details = [f"{k}={v}" for k, v in zip(headings[4:], cells[4:])]
            yield from textwrap.wrap("  ".join(details), width, initial_indent="  ")
        return

    def aligned(cells):
        return "  ".join(value.ljust(size) for value, size in zip(cells, sizes)).rstrip()

    yield aligned(headings)
    for cells in body:
        yield aligned(cells)


def display(args, rows, owners, warnings, timestamp, delta, first):
    counts = dict(sorted(Counter(row.state for row in rows).items()))
    if args.format == "json":
        print(json.dumps({
            "timestamp": timestamp,
            "total": len(rows),
            "states": counts,
            "changes": delta,
            "warnings": warnings,
            "connections": [record(row, owners) for row in rows],
        }))
    elif args.format == "csv":
        write_csv(rows, owners, timestamp, first)
    else:
        width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None
        if width and args.watch:
            print("\033[2J\033[H", end="")
        elif not first:
            print()
        print(f"{timestamp}  TCP sockets: {len(rows)}")
        if counts:
            print("  ".join(f"{key}={value}" for key, value in counts.items()))
        if delta is not None:
            print("  ".join(f"{key}={value}" for key, value in delta.items()))
        for line in table(rows, owners, width, not args.no_process):
            print(line)
    sys.stdout.flush()
