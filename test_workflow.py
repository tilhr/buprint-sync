from contextlib import closing
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from buprint import main
from files import database_copy, new_file
from inventory import add_spool, initialize, record, session, stock, undo
from reports import export_stock, load_rows, usage
from studio_bridge import SyncError
from test_inventory import ROW

ROOT = Path(__file__).resolve().parent


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "stock.sqlite"
        initialize(self.db)
        with session(self.db) as db:
            add_spool(db, ROW)

    def cli(self, *args, ok=True):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(["--db", str(self.db), *map(str, args)])
        self.assertEqual(rc, 0 if ok else 1, err.getvalue())
        return json.loads((out if ok else err).getvalue())

    def test_usage_history_and_threshold(self):
        with session(self.db) as db:
            record(db, ROW["id"], 400, "estimated", "reading")
            record(db, ROW["id"], 650, "measured", "refill")
            record(db, ROW["id"], 600, "measured", "correction")
            event = record(db, ROW["id"], 550, "measured", "reading")
            result = usage(db, 600)
            self.assertEqual(result["by_material_g"], {"PETG": 150})
            self.assertEqual(result["by_color_g"], {"336677": 150})
            self.assertEqual(sum(result["by_observation_day_g"].values()), 150)
            self.assertTrue(result["spools"][0]["low_stock"])
            with self.assertRaises(SyncError):
                record(db, ROW["id"], 590, "estimated", "reading")
            undo(db, event, "reweighed")
            self.assertEqual(usage(db)["estimated_consumed_g"], 100)
        self.cli("threshold", 600)
        self.assertTrue(self.cli("usage")["data"]["spools"][0]["low_stock"])
        self.assertEqual(self.cli("history", ROW["id"])["data"][-1]["reversal_reason"], "reweighed")

    def test_interchange_round_trip(self):
        with session(self.db) as db:
            for i, name in enumerate(["=brand()", "'quote", "青", "+mix"]):
                add_spool(db, {**ROW, "id": "FL-91-0" + str(i), "brand": name})
            for ext in ("csv", "json"):
                dest = self.root / ("stock." + ext)
                export_stock(db, dest)
                data = load_rows(dest)
                new = self.root / ("roundtrip-" + ext + ".db")
                initialize(new)
                with session(new) as other:
                    for row in data:
                        add_spool(other, row)
                    self.assertEqual(stock(db), stock(other))
                with self.assertRaises(FileExistsError):
                    export_stock(db, dest)

    def test_backup_restore_and_invalid_schema(self):
        copy = self.root / "backup.db"
        restored = self.root / "recovered.db"
        self.cli("backup", copy)
        database_copy(copy, restored)
        with session(restored, write=False) as db:
            self.assertEqual(stock(db), [ROW])
        self.cli("restore", copy, ok=False)
        with closing(sqlite3.connect(copy)) as db, db:
            db.execute("PRAGMA user_version=99")
        bad = self.root / "invalid.db"
        with self.assertRaises(SyncError):
            database_copy(copy, bad)
        self.assertFalse(bad.exists())

    def test_failure_mid_output_or_transaction(self):
        dest = self.root / "failed"
        with self.assertRaises(OSError), new_file(dest) as stage:
            stage.write_bytes(b"partial")
            raise OSError("interrupted")
        self.assertFalse(dest.exists())
        code = """import os,sys
from inventory import session,add_spool
from test_inventory import ROW
with session(sys.argv[1]) as db:
    add_spool(db,dict(ROW,id='FL-98-01'))
    os._exit(7)
"""
        child = subprocess.run([sys.executable, "-c", code, str(self.db)], cwd=ROOT)
        self.assertEqual(child.returncode, 7)
        self.assertEqual(self.cli("list")["data"], [ROW])

    def test_concurrent_approval(self):
        sample = ROOT / "examples/flat.txt"
        self.cli("ingest", "sample", sample, sample, "--count", 3)
        def worker(_):
            c = subprocess.run([sys.executable, str(ROOT / "buprint.py"), "--db", str(self.db),
                                "approve", "sample", "1", ROW["id"]], capture_output=True)
            return c.returncode
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(worker, (1, 2))), [0, 1])
        self.assertEqual(len(self.cli("history")["data"]), 2)

    def test_offline_workflow_and_file_boundary(self):
        before = set(self.root.iterdir())
        sample = ROOT / "examples/flat.txt"
        with patch("socket.socket", side_effect=AssertionError("network attempted")), patch("socket.getaddrinfo", side_effect=AssertionError("DNS attempted")):
            self.cli("ingest", "one", sample, sample, "--count", 3)
            self.cli("--dry-run", "approve", "one", 1, ROW["id"])
            self.assertEqual(self.cli("list")["data"][0]["remaining_g"], 500)
            self.cli("approve", "one", 1, ROW["id"])
            self.assertEqual(self.cli("usage")["data"]["estimated_consumed_g"], 75)
            self.cli("doctor")
        self.assertEqual(set(self.root.iterdir()), before)

    def test_reports(self):
        try:
            import openpyxl
            import reportlab
        except ImportError:
            self.skipTest("install reports extra")
        with session(self.db) as db:
            add_spool(db, {**ROW, "id": "FL-91-22", "brand": "=sheet"})
            sheet, pdf = self.root / "snapshot.xlsx", self.root / "snapshot.pdf"
            export_stock(db, sheet)
            export_stock(db, pdf)
        book = openpyxl.load_workbook(sheet)
        self.assertEqual(book.active["B3"].data_type, "s")
        self.assertEqual(book.active["F3"].value, 500)
        book.close()
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        self.assertTrue(pdf.read_bytes().rstrip().endswith(b"%%EOF"))
