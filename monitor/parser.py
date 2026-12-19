"""Decode the kernel's TCP tables without invoking external programs."""

import sys
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path

STATES = {
    "01": "ESTABLISHED",
    "02": "SYN_SENT",
    "03": "SYN_RECV",
    "04": "FIN_WAIT1",
    "05": "FIN_WAIT2",
    "06": "TIME_WAIT",
    "07": "CLOSE",
    "08": "CLOSE_WAIT",
    "09": "LAST_ACK",
    "0A": "LISTEN",
    "0B": "CLOSING",
    "0C": "NEW_SYN_RECV",
    "0D": "BOUND_INACTIVE",
}


@dataclass(frozen=True)
class Connection:
    family: int
    local_address: str
    local_port: int
    peer_address: str
    peer_port: int
    state: str
    tx_queue: int
    rx_queue: int
    uid: int
    inode: int

    def identity(self):
        # Queue sizes and states can change while a socket stays open.
        return (self.family, self.local_address, self.local_port,
                self.peer_address, self.peer_port, self.inode)


def endpoint(value, family):
    address, port = value.split(":")
    expected = 8 if family == 4 else 32
    if len(address) != expected or len(port) != 4:
        raise ValueError("Invalid endpoint width")
    bytes.fromhex(address + port)

    # procfs prints each 32-bit word in host order, including for IPv6.
    packed = bytearray()
    for offset in range(0, expected, 8):
        word = int(address[offset:offset + 8], 16)
        packed.extend(word.to_bytes(4, sys.byteorder))
    return str(ip_address(bytes(packed))), int(port, 16)


def parse_row(line, family):
    fields = line.split()
    if len(fields) < 10:
        raise ValueError("Incomplete TCP record")

    local, local_port = endpoint(fields[1], family)
    peer, peer_port = endpoint(fields[2], family)
    code = fields[3].upper()
    if len(code) != 2:
        raise ValueError("Invalid state")
    bytes.fromhex(code)
    tx, rx = fields[4].split(":")
    tx_queue, rx_queue = int(tx, 16), int(rx, 16)
    uid, inode = int(fields[7]), int(fields[9])
    if min(tx_queue, rx_queue, uid, inode) < 0:
        raise ValueError("Negative counter or identifier")

    return Connection(family, local, local_port, peer, peer_port,
                      STATES.get(code, code), tx_queue, rx_queue, uid, inode)


def read_tables(family=None, root=Path("/proc/net")):
    rows = []
    warnings = []
    for version in (4, 6):
        if family and family != version:
            continue
        path = root / ("tcp" if version == 4 else "tcp6")
        try:
            with path.open(encoding="ascii", errors="replace") as stream:
                if "local_address" not in next(stream, ""):
                    raise OSError(f"Missing TCP table header in {path}")
                skipped = 0
                for line in stream:
                    try:
                        rows.append(parse_row(line, version))
                    except ValueError:
                        skipped += 1
                if skipped:
                    warnings.append(f"{path}: skipped {skipped} malformed rows")
        except FileNotFoundError:
            if family or version == 4:
                raise
            # IPv6 may be disabled in this kernel.
    return rows, warnings
