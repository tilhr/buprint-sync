"""Local filament inventory CLI. Run python buprint.py --help."""
import argparse
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

import inventory as inv
from files import database_copy, new_file
from reports import export_stock, load_rows, usage
from studio_bridge import SyncError, require

READ_ONLY = {"doctor", "list", "review", "history", "usage", "export", "guide"}


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=Path("buprint.sqlite"), help="local inventory file")
    p.add_argument("--dry-run", action="store_true", help="validate a database change and roll it back")
    commands = p.add_subparsers(dest="command", required=True)
    for name in ("init", "doctor", "list", "migrate"):
        commands.add_parser(name)
    add = commands.add_parser("add")
    add.add_argument("--id")
    for field in ("brand", "material", "color", "initial-g", "remaining-g"):
        add.add_argument("--" + field, required=True)
    add.add_argument("--source", choices=inv.SOURCES, default="listed")
    for name in ("import", "export", "backup", "restore"):
        commands.add_parser(name).add_argument("file", type=Path)
    c = commands.add_parser("ingest")
    c.add_argument("capture")
    c.add_argument("first", type=Path)
    c.add_argument("second", type=Path)
    c.add_argument("--count", type=int, required=True)
    c.add_argument("--observed", help="ISO timestamp with timezone, default now")
    for name in ("review", "guide", "approve"):
        c = commands.add_parser(name)
        c.add_argument("capture")
        if name == "approve":
            c.add_argument("position", type=int)
            c.add_argument("id")
    c = commands.add_parser("record")
    c.add_argument("id")
    c.add_argument("grams")
    c.add_argument("--kind", choices=inv.KINDS, required=True)
    c.add_argument("--source", choices=inv.SOURCES, required=True)
    c.add_argument("--observed")
    c = commands.add_parser("undo")
    c.add_argument("event", type=int)
    c.add_argument("--reason", required=True)
    c = commands.add_parser("history")
    c.add_argument("id", nargs="?")
    c = commands.add_parser("usage")
    c.add_argument("--low-stock-g")
    c.add_argument("--out", type=Path)
    commands.add_parser("threshold").add_argument("grams")
    return p


def read_capture(path):
    require(path.stat().st_size <= 500000, "Capture exceeds size limit.")
    return path.read_text(encoding="utf-8-sig")


def dispatch(db, a):
    cmd = a.command
    if cmd == "doctor":
        ok = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        require(ok and not db.execute("PRAGMA foreign_key_check").fetchall(), "Database integrity check failed.")
        return {"integrity": "ok", "schema": inv.safety_schema(db), "sqlite": sqlite3.sqlite_version}
    if cmd == "add":
        row = {k: getattr(a, k, None) for k in inv.FIELDS}
        row["id"] = a.id or inv.new_id()
        return {"id": inv.add_spool(db, row)}
    if cmd == "import":
        rows = load_rows(a.file)
        for row in rows:
            inv.add_spool(db, row)
        return {"imported": len(rows)}
    if cmd == "migrate":
        return {"schema": inv.migrate(db)}
    if cmd == "ingest":
        return {"capture": inv.ingest(db, a.capture, read_capture(a.first), read_capture(a.second), a.count, a.observed)}
    if cmd in ("review", "guide"):
        return inv.review_capture(db, a.capture)
    if cmd == "approve":
        return {"event": inv.approve(db, a.capture, a.position, a.id)}
    if cmd == "record":
        return {"event": inv.record(db, a.id, a.grams, a.source, a.kind, a.observed)}
    if cmd == "undo":
        return {"reversed": inv.undo(db, a.event, a.reason)}
    if cmd == "list":
        return inv.stock(db)
    if cmd == "history":
        sql = """SELECT e.*,v.recorded AS reversed_at,v.reason AS reversal_reason
                 FROM event e LEFT JOIN void v ON v.event=e.id"""
        query = db.execute(sql + " WHERE spool=? ORDER BY e.id", (a.id,)) if a.id else db.execute(sql + " ORDER BY e.id")
        return [dict(row) for row in query]
    if cmd == "export":
        return export_stock(db, a.file)
    if cmd == "threshold":
        value = inv.grams(a.grams)
        db.execute("INSERT OR REPLACE INTO setting VALUES('low_stock_g',?)", (value,))
        return {"low_stock_g": value}
    if cmd == "usage":
        report = usage(db, a.low_stock_g)
        if a.out:
            with new_file(a.out) as stage:
                stage.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    raise ValueError("Unknown command.")


def execute(a):
    cmd = a.command
    require(not a.dry_run or cmd in {"add", "import", "migrate", "ingest", "record", "approve", "threshold", "undo", "guide"},
            "Dry run is available for database changes and guided review.")
    if cmd == "init":
        inv.initialize(a.db)
        return {"schema": inv.VERSION}
    if cmd in ("backup", "restore"):
        source, target = (a.db, a.file) if cmd == "backup" else (a.file, a.db)
        database_copy(source, target)
        return {"file": str(target)}
    with inv.session(a.db, write=cmd not in READ_ONLY, dry=a.dry_run, upgrade=cmd == "migrate") as db:
        result = dispatch(db, a)
    if cmd == "guide":
        require(sys.stdin.isatty(), "Guided review requires an interactive terminal.")
        approvals = []
        for row in result:
            if not row["candidates"] or row["approved_id"]:
                continue
            print(json.dumps(row), file=sys.stderr)
            print("Verify the physical label. Type its exact ID to approve, or Enter to skip.", file=sys.stderr)
            sid = input().strip()
            if sid:
                approvals.append((row["position"], sid))
        with inv.session(a.db, dry=a.dry_run) as db:
            result = [inv.approve(db, a.capture, pos, sid) for pos, sid in approvals]
    return result


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        data = execute(a)
    except (SyncError, ValueError, OSError, sqlite3.Error, EOFError, zipfile.BadZipFile) as exc:
        if isinstance(exc, FileExistsError):
            message = "Destination already exists. Choose a new filename."
        elif isinstance(exc, sqlite3.IntegrityError):
            message = "Duplicate identity or conflicting database record. Transaction rolled back."
        elif isinstance(exc, (SyncError, ValueError)) and not isinstance(exc, (UnicodeError, json.JSONDecodeError)):
            message = str(exc)
        else:
            message = f"Operation failed ({type(exc).__name__}). Check inputs, schema and local paths."
        print(json.dumps({"schema_version": 1, "ok": False, "error": message}), file=sys.stderr)
        return 1
    print(json.dumps({"schema_version": 1, "ok": True, "dry_run": a.dry_run, "data": data}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
