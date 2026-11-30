import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from studio_bridge import SyncError, parse_inventory, run

ROOT = Path(__file__).resolve().parent
FLAT = (ROOT / "examples/flat.txt").read_text(encoding="utf-8")
GROUPED = (ROOT / "examples/grouped.txt").read_text(encoding="utf-8")


def demo_master(path):
    """Create the XML parts used by the legacy workbook reader."""
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    sheet = ET.Element("worksheet", xmlns=ns)
    data = ET.SubElement(sheet, "sheetData")
    rows = [
        ["Spool ID", "Brand", "Material", "Color", "Initial g (listed)", "Remaining g", "Filament code"],
        ["FL-90-01", "Example Works", "PETG", "Lagoon", "750", "450", "88001"],
        ["FL-90-02", "Example Works", "PLA", "Plum", "500", "500", ""],
    ]
    for index, values in enumerate(rows, 1):
        row = ET.SubElement(data, "row")
        for letter, value in zip("ABCDEFG", values):
            cell = ET.SubElement(row, "c", r=f"{letter}{index}", t="inlineStr")
            ET.SubElement(ET.SubElement(cell, "is"), "t").text = value
    with zipfile.ZipFile(path, "x") as archive:
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Spool Inventory" r:id="r1"/></sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="r1" Target="worksheets/a.xml"/></Relationships>')
        archive.writestr("xl/worksheets/a.xml", ET.tostring(sheet))


class BridgeTests(unittest.TestCase):
    def test_layouts(self):
        rows, groups = parse_inventory(GROUPED)
        self.assertEqual(parse_inventory(FLAT), (rows, []))
        self.assertEqual([g["count"] for g in groups], [1, 2])
        self.assertEqual([r["netWeight"] for r in rows], [425, 0, 165])
        self.assertEqual(len({r["id"] for r in rows}), 3)
        self.assertEqual(rows[0]["colorCode"], "88001")

    def test_note_redaction(self):
        rows, _ = parse_inventory(FLAT.replace("FL-90-01", "private words FL-90-01"))
        self.assertEqual(rows[0]["note"], "FL-90-01")
        self.assertNotIn("private words", repr(rows))

    def test_rejects_malformed(self):
        for sample in (
            "wrong document", FLAT.replace("425 g\n/", ""), FLAT.replace("425 g", "751 g"),
            FLAT.replace("#336677", ""), GROUPED.replace("425 g", "426 g", 1),
            GROUPED.replace("▾", "▸", 1), FLAT.replace("Example Works PLA", "▾\nExample Works PLA", 1),
            FLAT.replace("‹\n1\n›", "‹ 1 2 ›"), FLAT.replace("‹\n1\n›", "‹ 2 ›"),
            FLAT + "unknown", FLAT + "2 / page", FLAT.replace("‹\n1\n›", ""),
        ):
            with self.subTest(sample=sample), self.assertRaises(SyncError):
                parse_inventory(sample)

    def test_pagination(self):
        for suffix in (" 50/page", " 50 / page", "\n50\n/ page"):
            self.assertEqual(len(parse_inventory(FLAT.rstrip() + suffix)[0]), 3)
        with self.assertRaises(SyncError) as error:
            parse_inventory(FLAT + "private words")
        self.assertNotIn("private words", str(error.exception))

    def test_reconciliation(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            master = base / "synthetic.xlsx"
            demo_master(master)
            digest = hashlib.sha256(master.read_bytes()).digest()
            for sample in (FLAT, GROUPED):
                summary, dest = run(master, sample, sample, 3, base / "out", fixture=True)
                self.assertEqual(summary["studio_remaining_g"], 590)
                self.assertEqual(summary["review_status_counts"], {"NOTE_ID_CANDIDATE": 1, "MULTIPLE_CLOUD_CLAIMS": 2})
                self.assertIsNone(summary["two_text_reads_agree"])
                spool = json.loads((dest / "snapshot.json").read_text())["spools"][0]
                self.assertIn("ui_row", spool)
                self.assertNotIn("id", spool)
            for second, count in ((FLAT.replace("165 g", "164 g"), 3), (FLAT, 4)):
                with self.assertRaises(SyncError):
                    run(master, FLAT, second, count, base / "invalid")
            self.assertFalse((base / "invalid").exists())
            self.assertEqual(hashlib.sha256(master.read_bytes()).digest(), digest)
