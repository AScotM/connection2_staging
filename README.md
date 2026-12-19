# Connection2 2.0.0

Connection2 reads Linux TCP socket tables and displays local and peer endpoints,
state, queues, socket UID and visible process owners. It uses the Python standard
library and reads procfs directly. No daemon or installation step is required.

## Quick start

Use Python 3.9 or newer on Linux with procfs mounted. Run these commands from
the directory containing main.py.

```bash
python3 main.py
python3 main.py --once
python3 main.py --help
```

The default table refreshes every four seconds. Press Ctrl+C to stop.
Redirected tables contain no terminal control sequences. Use --once for scripts
or --count to limit the number of samples.

## Investigate a service

List listening sockets, then inspect HTTPS connections and sample the receive
and transmit queues of a particular process.

```bash
python3 main.py --once --state LISTEN
python3 main.py --port 443 --state ESTABLISHED --interval 2
python3 main.py --process httpd --count 5
python3 main.py --pid 1234 --once
```

The LOCAL and PEER columns include decimal ports. IPv6 addresses use brackets.
RX-Q and TX-Q are the kernel's receive and transmit queue values, decoded from
hexadecimal. For connected sockets they indicate queued data. A listener's
RX-Q can represent pending connections. These values do not measure throughput.

## Options

| Option | Behavior |
| --- | --- |
| --once | Print one snapshot and exit |
| --watch | Refresh continuously, including for JSON or CSV |
| -i, --interval N | Sleep N seconds after each sample, greater than 0 and up to 86400 |
| --count N | Take N samples and exit |
| -4 or -6 | Select one IP family |
| -s, --state STATE | Match a state such as LISTEN, ESTABLISHED or TIME_WAIT. Repeat for alternatives |
| -a, --address IP | Match a numeric IP on either side |
| -p, --port PORT | Match a port on either side, from 0 through 65535 |
| --uid UID | Match the numeric socket UID |
| --pid PID | Match a visible holder of the socket |
| --process TEXT | Match part of the kernel process name, ignoring case |
| --no-process | Skip descriptor scans to reduce work on busy hosts |
| --format table, json or csv | Choose output format |
| --version | Print version and exit |

Filters combine with AND. The address and port may match different sides.
When both PID and process name are supplied, one holder must match both.
The display includes all visible holders of each matching socket.

## Export snapshots

```bash
python3 main.py --format json > snapshot.json
python3 main.py --format csv > sockets.csv
python3 main.py -6 --format json --count 10 -i 1 > ipv6.jsonl
python3 main.py --no-process --format csv --watch > session.csv
```

JSON and CSV default to a single sample. JSON writes one object per line with a
timestamp, total, state counts, changes, warnings and connections. Each connection
includes the socket inode and an array of owners. CSV writes one header per
invocation and one row per socket, with owners encoded as JSON in one field.
Empty CSV samples produce no data rows. Use JSON for sample summaries.
Diagnostics go to standard error. Exit codes are 0 for success or Ctrl+C,
1 for an I/O failure and 2 for invalid arguments.

## What the monitor can see

- The monitor reads /proc/net/tcp and /proc/net/tcp6 in its own network namespace.
  If tcp6 is absent, the default view continues with IPv4. An explicit -6 reports
  the missing file.
- Process lookup matches socket inodes against /proc/PID/fd links and reads
  /proc/PID/comm. Permissions, process exit and sockets without a live descriptor
  can leave the owner column empty, shown as a dash. Process filters exclude
  unresolved sockets. A kernel name can be truncated.
- Watch mode compares consecutive filtered snapshots by family, endpoints and
  inode. The first snapshot establishes a baseline. Later counts show newly
  visible sockets, disappeared sockets and changes in state. A socket entering
  TIME_WAIT may lose its inode and appear as a replacement. Short connections
  can occur entirely between samples. A filter or owner change may also change
  membership in the view.
- Malformed rows generate a warning. A partial sample breaks the comparison
  baseline to avoid reporting false disappearances.

## Tests

```bash
python3 -m unittest -v
```

The suite covers parsing, owner lookup, filters, snapshot comparisons, rendering
and exports. Live tests open temporary loopback sockets and check the CLI from
a subprocess. The IPv6 test skips when IPv6 loopback is unavailable.

## Project layout

- main.py handles arguments and the sampling loop.
- monitor/parser.py decodes procfs records.
- monitor/owners.py resolves visible process holders.
- monitor/core.py applies filters and compares snapshots.
- monitor/output.py formats tables, JSON and CSV.

## License

GNU General Public License version 3. See LICENSE.
