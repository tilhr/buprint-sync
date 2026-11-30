"""Portable interchange and human-readable reports."""
import csv
import json
import textwrap
from collections import Counter
from pathlib import Path

from files import new_file
from inventory import FIELDS, active_events, grams, stock
from offline_engine import safe_cell
from studio_bridge import require


def csv_text(value):
    if isinstance(value, str) and value.startswith("'"):
        return "'" + value
    return safe_cell(value)


def unquote_cell(value):
    if value.startswith("'") and csv_text(value[1:]) == value:
        return value[1:]
    return value


def load_rows(path):
    require(path.stat().st_size <= 32_000_000, "Inventory input exceeds 32 MB.")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".csv":
            reader = csv.DictReader(stream)
            require(reader.fieldnames == list(FIELDS), "Unexpected CSV header or column order.")
            rows = []
            for row in reader:
                require(None not in row and None not in row.values(), "Missing or extra CSV field.")
                rows.append({key: unquote_cell(v) for key, v in row.items()})
            return rows
        require(path.suffix.lower() == ".json", "Use a CSV or JSON inventory.")
        data = json.load(stream)
        require(isinstance(data, dict) and type(data.get("schema_version")) is int
                and data["schema_version"] == 1 and isinstance(data.get("spools"), list),
                "Unsupported inventory JSON.")
        require(all(isinstance(r, dict) for r in data["spools"]), "Invalid spool record.")
        return data["spools"]


def export_stock(db, dest):
    rows = stock(db)
    with new_file(dest) as stage:
        ext = dest.suffix.lower()
        if ext == ".json":
            stage.write_text(json.dumps({"schema_version": 1, "spools": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        elif ext == ".csv":
            with stage.open("x", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows({k: csv_text(v) for k, v in r.items()} for r in rows)
        elif ext == ".xlsx":
            excel(rows, stage)
        elif ext == ".pdf":
            pdf(rows, stage)
        else:
            raise ValueError("Use .csv, .json, .xlsx or .pdf.")
    return {"records": len(rows), "file": str(dest)}


def excel(rows, dest):
    try:
        from openpyxl import Workbook
    except ImportError:
        raise ValueError("Install the reports extra to export Excel.") from None
    book = Workbook()
    sheet = book.active
    sheet.title = "Inventory"
    for i, values in enumerate([FIELDS] + [[row[k] for k in FIELDS] for row in rows], 1):
        for j, value in enumerate(values, 1):
            cell = sheet.cell(i, j, value)
            if isinstance(value, str):
                cell.data_type = "s"
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    for col, width in zip("ABCDEFG", (46, 23, 24, 12, 15, 15, 15)):
        sheet.column_dimensions[col].width = width
    book.save(dest)


def pdf(rows, dest):
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen.canvas import Canvas
    except ImportError:
        raise ValueError("Install the reports extra to export PDF.") from None
    page = Canvas(str(dest), pagesize=A4, invariant=True)
    page.setTitle("Filament inventory")
    def heading():
        page.setFont("Helvetica-Bold", 16)
        page.drawString(44, 790, "Filament inventory")
        page.setFont("Helvetica", 10)
        page.drawString(44, 766, f"{len(rows)} spools   |   {sum(r['remaining_g'] for r in rows):,} g remaining")
        return 732
    y = heading()
    for row in rows:
        # Preserve unreadable glyphs explicitly when the built-in font lacks them.
        lines = [row["id"], f"{row['brand']} / {row['material']} / #{row['color']}",
                 f"{row['remaining_g']} of {row['initial_g']} g  ({row['source']})"]
        block = [part for line in lines for part in textwrap.wrap(line.encode("ascii", "backslashreplace").decode(), 81)]
        if y < 52 + 14 * len(block):
            page.showPage()
            y = heading()
        for line in block:
            page.drawString(44, y, line)
            y -= 14
        y -= 9
    page.save()


def usage(db, threshold=None):
    if threshold is None:
        setting = db.execute("SELECT value FROM setting WHERE name='low_stock_g'").fetchone()
        threshold = setting[0] if setting else 100
    threshold = grams(threshold)
    material, color, daily = Counter(), Counter(), Counter()
    spools = []
    for row in stock(db):
        events = active_events(db, row["id"])
        used = 0
        for previous, current in zip(events, events[1:]):
            if current["kind"] != "reading":
                continue
            delta = previous["grams"] - current["grams"]
            used += delta
            daily[current["observed"][:10]] += delta
        material[row["material"]] += used
        color[row["color"]] += used
        spools.append({**row, "estimated_consumed_g": used, "low_stock": row["remaining_g"] <= threshold})
    return {"low_stock_g": threshold, "remaining_g": sum(r["remaining_g"] for r in spools),
            "estimated_consumed_g": sum(material.values()), "by_material_g": dict(material),
            "by_color_g": dict(color), "by_observation_day_g": dict(sorted(daily.items())), "spools": spools}
