"""Select sockets and compare consecutive samples."""

from collections import Counter

from .owners import find_owners
from .parser import read_tables


def matches(row, args):
    if args.state and row.state not in args.state:
        return False
    if args.uid is not None and row.uid != args.uid:
        return False
    if args.port is not None and args.port not in (row.local_port, row.peer_port):
        return False
    if args.address and args.address not in (row.local_address, row.peer_address):
        return False
    return True


def sample(args):
    rows, warnings = read_tables(args.family)
    rows = [row for row in rows if matches(row, args)]
    owners = {} if args.no_process else find_owners(rows)

    if args.pid is not None or args.process:
        def wanted(owner):
            if args.pid is not None and args.pid != owner.pid:
                return False
            return not args.process or args.process.casefold() in owner.name.casefold()

        rows = [row for row in rows if any(wanted(o) for o in owners.get(row.inode, []))]

    rows.sort(key=lambda row: row.identity())
    return rows, owners, warnings


def changes(previous, current):
    """Count appearances, disappearances and state transitions in the view."""
    before = Counter(row.identity() for row in previous)
    after = Counter(row.identity() for row in current)
    old_states = Counter((row.identity(), row.state) for row in previous)
    new_states = Counter((row.identity(), row.state) for row in current)
    added = sum((after - before).values())
    removed = sum((before - after).values())
    changed = sum((new_states - old_states).values()) - added
    return {"appeared": added, "disappeared": removed, "state_changes": changed}
