"""Find visible processes holding descriptors for selected sockets."""

import os
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple


class Owner(NamedTuple):
    pid: int
    name: str


def find_owners(rows, root=Path("/proc")):
    targets = {f"socket:[{row.inode}]": row.inode for row in rows if row.inode}
    owners = defaultdict(list)
    if not targets:
        return owners

    for process in root.iterdir():
        if not process.name.isdecimal():
            continue

        # A process can hold several descriptors for the same socket.
        matches = set()
        try:
            for descriptor in (process / "fd").iterdir():
                try:
                    link = os.readlink(descriptor)
                except OSError:
                    continue  # The descriptor may already be closed.
                if link in targets:
                    matches.add(targets[link])
            if not matches:
                continue
            name = (process / "comm").read_text(errors="replace").rstrip("\n")
        except OSError:
            # Processes exit during scans and procfs can restrict access.
            continue

        safe_name = "".join(c if c.isprintable() else "?" for c in name)
        owner = Owner(int(process.name), safe_name)
        for inode in matches:
            owners[inode].append(owner)

    for holders in owners.values():
        holders.sort()
    return owners
