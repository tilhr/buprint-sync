from contextlib import closing
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from inventory import *
from studio_bridge import SyncError
from test_bridge import FLAT

ROW = dict(id="FL-90-01", brand="Example Works", material="PETG", color="336677", initial_g=750, remaining_g=500, source="measured")


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "inventory.db"
        initialize(self.path)
        with session(self.path) as db:
            add_spool(db, ROW)

    def test_approval_reversal_and_retry(self):
        with session(self.path) as db:
            ingest(db, "sample", FLAT, FLAT, 3)
            ingest(db, "sample", FLAT, FLAT, 3)
            event = approve(db, "sample", 1, ROW["id"])
            self.assertEqual(stock(db)[0]["remaining_g"], 425)
            with self.assertRaises(SyncError):
                approve(db, "sample", 1, ROW["id"])
            undo(db, event, "wrong physical spool")
            self.assertEqual(stock(db)[0]["remaining_g"], 500)
            approve(db, "sample", 1, ROW["id"])
            self.assertEqual(db.execute("SELECT count(*) FROM void").fetchone()[0], 1)

    def test_coarse_clock_preserves_event_order(self):
        a, b = "2026-01-01T00:00:00.000000+00:00", "2026-01-01T00:00:00.015625+00:00"
        with patch("inventory.now", side_effect=[a, a, b]):
            self.assertEqual(fresh_time(a), b)
        with patch("inventory.now", return_value=a), self.assertRaises(SyncError):
            fresh_time(b)

    def test_capture_failures(self):
        with session(self.path) as db:
            ingest(db, "stable", FLAT, FLAT, 3)
            other = FLAT.replace("425 g", "401 g")
            for left, right, count in ((other, other, 3), (FLAT, other, 3), (FLAT, FLAT, 4)):
                with self.assertRaises(SyncError):
                    ingest(db, "stable", left, right, count)
            duplicate = FLAT.replace("#553366", "#553366\nFL-90-01")
            ingest(db, "duplicate", duplicate, duplicate, 3)
            self.assertEqual(review_capture(db, "duplicate")[0]["status"], "tag_conflict")
            for field, value in (("material", "PLA"), ("brand", "Other"), ("color", "111111"), ("initial_g", 600)):
                db.execute("UPDATE spool SET " + field + "=? WHERE id=?", (value, ROW["id"]))
                with self.assertRaises(SyncError):
                    approve(db, "stable", 1, ROW["id"])
                db.execute("UPDATE spool SET " + field + "=? WHERE id=?", (ROW[field], ROW["id"]))

    def test_ambiguous_requires_explicit_choice(self):
        with session(self.path) as db:
            add_spool(db, {**ROW, "id": "FL-90-02"})
            text = FLAT.replace("FL-90-01", "")
            ingest(db, "amb", text, text, 3)
            self.assertEqual(review_capture(db, "amb")[0]["status"], "ambiguous")
            self.assertEqual(db.execute("SELECT count(*) FROM event").fetchone()[0], 2)
            approve(db, "amb", 1, "FL-90-02")

    def test_rollback_schema_and_existing_files(self):
        with self.assertRaises(FileExistsError):
            initialize(self.path)
        with self.assertRaises(sqlite3.IntegrityError), session(self.path) as db:
            add_spool(db, {**ROW, "id": "FL-90-02"})
            add_spool(db, ROW)
        with session(self.path, dry=True) as db:
            add_spool(db, {**ROW, "id": "FL-90-03"})
        with session(self.path, write=False) as db:
            self.assertEqual(len(stock(db)), 1)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE setting")
            db.execute("PRAGMA user_version=1")
        with session(self.path, upgrade=True) as db:
            migrate(db)
        with session(self.path, write=False) as db:
            self.assertEqual(safety_schema(db), 2)
