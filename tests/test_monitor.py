import csv
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from main import arguments, run
from monitor.core import changes, sample
from monitor.output import table
from monitor.owners import Owner, find_owners
from monitor.parser import endpoint, parse_row, read_tables

LINE = "0: 0100007F:01BB 00000000:0000 0A 000000A0:00000002 00:0 0 1000 0 42"
ROW = parse_row(LINE, 4)
ROOT = Path(__file__).resolve().parents[1]


def capture(options, rows, owners=None):
    output = io.StringIO()
    with patch("main.sample", return_value=(rows, owners or {}, [])):
        with redirect_stdout(output), patch("main.time.sleep"):
            run(arguments(options))
    return output.getvalue()


class ParserTests(unittest.TestCase):
    def test_ipv4_and_queues(self):
        with patch("monitor.parser.sys.byteorder", "little"):
            row = parse_row(LINE, 4)
        self.assertEqual((row.local_address, row.local_port), ("127.0.0.1", 443))
        self.assertEqual((row.tx_queue, row.rx_queue), (160, 2))
        self.assertEqual((row.uid, row.inode, row.state), (1000, 42, "LISTEN"))

    def test_ipv6_word_order(self):
        with patch("monitor.parser.sys.byteorder", "little"):
            value = "B80D0120000000000000000001000000:0050"
            self.assertEqual(endpoint(value, 6), ("2001:db8::1", 80))

    def test_big_endian(self):
        with patch("monitor.parser.sys.byteorder", "big"):
            self.assertEqual(endpoint("7F000001:0000", 4), ("127.0.0.1", 0))

    def test_unknown_state(self):
        self.assertEqual(parse_row(LINE.replace(" 0A ", " FE "), 4).state, "FE")

    def test_bad_rows_do_not_hide_good_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bad = LINE.replace("01BB", "ZZZZ")
            (root / "tcp").write_text(f"sl local_address\nshort\n{bad}\n{LINE}\n")
            rows, warnings = read_tables(root=root)
            self.assertEqual(rows, [ROW])
            self.assertIn("skipped 2", warnings[0])
            with self.assertRaises(FileNotFoundError):
                read_tables(6, root)

    def test_missing_table(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileNotFoundError):
                read_tables(root=Path(folder))


class MonitorTests(unittest.TestCase):
    def test_shared_socket(self):
        with tempfile.TemporaryDirectory() as folder:
            for pid in ("21", "10"):
                process = Path(folder) / pid
                (process / "fd").mkdir(parents=True)
                (process / "comm").write_text("worker\x1b\n")
                for fd in ("3", "7"):
                    (process / "fd" / fd).symlink_to("socket:[42]")
            owners = find_owners([ROW], Path(folder))
            self.assertEqual(owners[42], [Owner(10, "worker?"), Owner(21, "worker?")])

    def test_state_change_and_queue_growth(self):
        updated = replace(ROW, state="ESTABLISHED")
        result = changes([ROW, ROW], [updated, replace(ROW, rx_queue=7)])
        self.assertEqual(result, {"appeared": 0, "disappeared": 0, "state_changes": 1})

    def test_reused_port(self):
        result = changes([ROW], [replace(ROW, inode=102)])
        self.assertEqual(result, {"appeared": 1, "disappeared": 1, "state_changes": 0})

    def test_same_owner_must_match_both_filters(self):
        owners = {42: [Owner(1, "first"), Owner(2, "second")]}
        with patch("monitor.core.read_tables", return_value=([ROW], [])):
            with patch("monitor.core.find_owners", return_value=owners):
                args = arguments(["--pid", "2", "--process", "FIRST"])
                self.assertEqual(sample(args)[0], [])
                args.pid = 1
                self.assertEqual(sample(args)[0], [ROW])

    def test_endpoint_and_state_filters(self):
        args = arguments(["-p", "0", "-a", "0.0.0.0", "--uid", "1000",
                          "-s", "listen", "-s", "time_wait", "--no-process"])
        with patch("monitor.core.read_tables", return_value=([ROW, replace(ROW, uid=1)], [])):
            self.assertEqual(sample(args)[0], [ROW])

    def test_invalid_options(self):
        for options in ("-i nan", "-i 0", "--count 0", "-p 65536", "-4 -6",
                        "--pid 0", "--no-process --pid 3", "-6 -a 127.0.0.1"):
            with self.subTest(options=options), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    arguments(options.split())

    def test_empty_snapshot(self):
        self.assertIn("No matching", capture(["--once"], []))

    def test_json_stream(self):
        output = capture(["--format", "json", "--count", "2"], [ROW])
        first, second = map(json.loads, output.splitlines())
        self.assertIsNone(first["changes"])
        self.assertEqual(second["states"], {"LISTEN": 1})
        self.assertEqual(second["changes"]["appeared"], 0)

    def test_csv_stream(self):
        output = capture(["--format", "csv", "--count", "2"], [ROW],
                         {42: [Owner(5, "a,b")]})
        records = list(csv.DictReader(io.StringIO(output)))
        self.assertEqual(len(records), 2)
        self.assertEqual(json.loads(records[1]["owners"])[0]["name"], "a,b")

    def test_narrow_output(self):
        lines = list(table([ROW], {}, 35, True))
        self.assertTrue(all(len(line) <= 35 for line in lines))
        self.assertIn("RX-Q=2", " ".join(lines))

    def test_redirected_watch(self):
        self.assertNotIn("\x1b", capture(["--count", "2"], [ROW]))


@unittest.skipUnless(sys.platform.startswith("linux"), "needs Linux procfs")
class LiveTests(unittest.TestCase):
    def check_loopback(self, family, address, flag):
        with socket.socket(family) as listener:
            listener.bind((address, 0))
            listener.listen()
            port = listener.getsockname()[1]
            with socket.create_connection((address, port)) as client:
                with listener.accept()[0]:
                    command = [sys.executable, "main.py", flag, "--format", "json",
                               "--port", str(port), "--pid", str(os.getpid())]
                    data = json.loads(subprocess.check_output(command, cwd=ROOT, timeout=10))
                    self.assertEqual(data["states"], {"LISTEN": 1, "ESTABLISHED": 2})
                    for row in data["connections"]:
                        self.assertEqual(row["local_address"], address)
                        self.assertIn(os.getpid(), [o["pid"] for o in row["owners"]])

    def test_ipv4(self):
        self.check_loopback(socket.AF_INET, "127.0.0.1", "-4")

    @unittest.skipUnless(socket.has_ipv6 and Path("/proc/net/tcp6").exists(), "no IPv6")
    def test_ipv6(self):
        try:
            with socket.socket(socket.AF_INET6) as probe:
                probe.bind(("::1", 0))
        except OSError:
            self.skipTest("IPv6 loopback unavailable")
        self.check_loopback(socket.AF_INET6, "::1", "-6")
