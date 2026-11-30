"""SQLite inventory and operator-reviewed observations. All masses are whole grams."""
import hashlib
import json
import re
import sqlite3
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from files import new_file
from studio_bridge import parse_inventory, require

APP_ID = 0x42555052
VERSION = 2
DDL = (
    "CREATE TABLE spool(id TEXT PRIMARY KEY, brand TEXT NOT NULL, material TEXT NOT NULL, color TEXT NOT NULL, initial_g INTEGER NOT NULL CHECK(initial_g>0))",
    "CREATE TABLE capture(id TEXT PRIMARY KEY, digest TEXT NOT NULL, observed TEXT NOT NULL, rows_json TEXT NOT NULL)",
    """CREATE TABLE event(id INTEGER PRIMARY KEY, spool TEXT NOT NULL REFERENCES spool(id),
        observed TEXT NOT NULL, recorded TEXT NOT NULL, grams INTEGER NOT NULL CHECK(grams>=0),
        kind TEXT NOT NULL, source TEXT NOT NULL, capture TEXT REFERENCES capture(id), position INTEGER)""",
    """CREATE TABLE void(event INTEGER PRIMARY KEY REFERENCES event(id), recorded TEXT NOT NULL, reason TEXT NOT NULL)""",
)
SETTINGS = "CREATE TABLE setting(name TEXT PRIMARY KEY, value INTEGER NOT NULL CHECK(value>=0))"
ACTIVE = "SELECT e.* FROM event e LEFT JOIN void v ON v.event=e.id WHERE v.event IS NULL"
FIELDS = ("id", "brand", "material", "color", "initial_g", "remaining_g", "source")
SOURCES = ("measured", "estimated", "listed")
KINDS = ("reading", "refill", "correction")
MAX_ROWS = 1000


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def fresh_time(previous):
    """Wait one clock tick when an older Windows clock repeats a timestamp."""
    stamp = now()
    if previous is None or stamp > previous:
        return stamp
    deadline = time.monotonic() + 0.25
    while stamp == previous and time.monotonic() < deadline:
        time.sleep(0.002)
        stamp = now()
    require(stamp > previous, "Local clock did not advance. Check the system clock and retry.")
    return stamp


def timestamp(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValueError("Use an ISO 8601 timestamp with a UTC offset.") from None
    require(stamp.utcoffset() is not None, "Timestamp requires a UTC offset.")
    return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds")


def grams(value):
    require(isinstance(value, (int, str)) and not isinstance(value, bool)
            and re.fullmatch(r"[0-9]{1,9}", str(value)), "Expected whole grams between 0 and 999999999.")
    return int(value)


def label(value):
    require(isinstance(value, str) and 0 < len(value.strip()) <= 120
            and value.strip().isprintable(), "Invalid or empty text field.")
    return value.strip()


def safety_schema(db):
    actual = {row[0]: row[1] for row in db.execute(
        "SELECT name, sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'")}
    version = db.execute("PRAGMA user_version").fetchone()[0]
    require(db.execute("PRAGMA application_id").fetchone()[0] == APP_ID and version in (1, VERSION),
            "Unknown database or schema version.")
    expected = {sql.split("(")[0].split()[-1]: sql for sql in DDL}
    if version == 2:
        expected["setting"] = SETTINGS
    require(actual == expected, "Unexpected database schema.")
    return version


def initialize(path):
    with new_file(path) as stage:
        stage.touch(mode=0o600)
        with session(stage, new=True) as db:
            for statement in DDL:
                db.execute(statement)
            db.execute(f"PRAGMA application_id={APP_ID}")
            db.execute("PRAGMA user_version=1")
            migrate(db)


def migrate(db):
    if safety_schema(db) == 1:
        db.execute(SETTINGS)
        db.execute("PRAGMA user_version=2")
    return VERSION


@contextmanager
def session(path, *, write=True, dry=False, new=False, upgrade=False):
    mode = "rw" if write else "ro"
    uri = Path(path).absolute().as_uri() + "?mode=" + mode
    db = sqlite3.connect(uri, uri=True, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if not new:
            version = safety_schema(db)
            require(version == VERSION or upgrade, "Back up, then run migrate.")
        yield db
        if dry:
            db.rollback()
        else:
            db.commit()
    finally:
        db.close()


def new_id():
    return f"FL-99-{uuid.uuid4().int}"


def add_spool(db, row):
    require(set(row) == set(FIELDS), "Inventory column names must match the documented schema.")
    sid = row["id"]
    require(isinstance(sid, str) and re.fullmatch(r"FL-[0-9]{2,40}-[0-9]{2,40}", sid), "Invalid physical spool ID.")
    brand, material = label(row["brand"]), label(row["material"])
    color = label(row["color"]).upper()
    require(re.fullmatch(r"[A-F0-9]{6}", color), "Color must be a six-digit RGB value.")
    initial, rem = grams(row["initial_g"]), grams(row["remaining_g"])
    require(0 < initial and rem <= initial and row["source"] in SOURCES, "Invalid initial stock or source.")
    db.execute("INSERT INTO spool VALUES(?,?,?,?,?)", (sid, brand, material, color, initial))
    stamp = now()
    db.execute("INSERT INTO event(spool,observed,recorded,grams,kind,source) VALUES(?,?,?,?,?,?)",
               (sid, stamp, stamp, rem, "opening", row["source"]))
    return sid


def active_events(db, sid):
    return list(db.execute(ACTIVE + " AND e.spool=? ORDER BY e.observed,e.id", (sid,)))


def record(db, sid, value, source, kind, observed=None, capture=None, position=None):
    require(kind in KINDS and source in SOURCES, "Unknown observation kind or source.")
    spool = db.execute("SELECT * FROM spool WHERE id=?", (sid,)).fetchone()
    require(spool is not None, "Unknown physical spool.")
    amount = grams(value)
    require(amount <= spool["initial_g"], "Remaining weight exceeds the spool capacity.")
    previous = active_events(db, sid)[-1]
    stamp = timestamp(observed) if observed else fresh_time(previous["observed"])
    require(stamp > previous["observed"], "Observation predates or repeats the latest stock reading.")
    require(stamp <= now(), "Future observation time.")
    if kind == "reading":
        require(amount <= previous["grams"], "Stock increased. Record a refill or correction explicitly.")
    if kind == "refill":
        require(amount > previous["grams"], "Refill must increase stock.")
    return db.execute("""INSERT INTO event(spool,observed,recorded,grams,kind,source,capture,position)
                       VALUES(?,?,?,?,?,?,?,?)""", (sid, stamp, now(), amount, kind, source, capture, position)).lastrowid


def undo(db, event_id, reason):
    item = db.execute(ACTIVE + " AND e.id=?", (event_id,)).fetchone()
    require(item is not None and item["kind"] != "opening", "Only active non-opening observations can be reversed.")
    require(active_events(db, item["spool"])[-1]["id"] == event_id,
            "Reverse later observations on this spool first.")
    db.execute("INSERT INTO void VALUES(?,?,?)", (event_id, now(), label(reason)))
    return event_id


def ingest(db, capture_id, first, second, expected, observed=None):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", capture_id), "Invalid capture reference.")
    require(0 < expected <= MAX_ROWS and max(len(first), len(second)) <= 50000, "Invalid capture size or count.")
    rows, groups = parse_inventory(first)
    require((rows, groups) == parse_inventory(second), "The two captures disagree.")
    require(len(rows) == expected, "Capture does not match the confirmed count.")
    payload = json.dumps(rows, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    existing = db.execute("SELECT * FROM capture WHERE id=?", (capture_id,)).fetchone()
    if existing:
        require(existing["digest"] == digest and (not observed or timestamp(observed) == existing["observed"]),
                "Capture reference already has different evidence.")
        return capture_id
    if observed:
        stamp = timestamp(observed)
    else:
        latest = db.execute("SELECT max(value) FROM (SELECT max(observed) AS value FROM event "
                            "UNION ALL SELECT max(observed) FROM capture)").fetchone()[0]
        stamp = fresh_time(latest)
    require(stamp <= now(), "Future capture time.")
    db.execute("INSERT INTO capture VALUES(?,?,?,?)", (capture_id, digest, stamp, payload))
    return capture_id


def review_capture(db, capture_id):
    capture = db.execute("SELECT * FROM capture WHERE id=?", (capture_id,)).fetchone()
    require(capture is not None, "Unknown capture.")
    rows = json.loads(capture["rows_json"])
    spools = list(db.execute("SELECT * FROM spool ORDER BY id"))
    tags = Counter(t for row in rows for t in (row["note"] or "").split("; ") if t)
    mapped = {r["position"]: r for r in db.execute(ACTIVE + " AND e.capture=?", (capture_id,))}
    result = []
    for pos, row in enumerate(rows, 1):
        candidates = [s["id"] for s in spools if
                      s["brand"].casefold() == row["filamentVendor"].casefold() and
                      s["material"].casefold() == row["filamentName"].casefold() and
                      s["color"] == row["color"] and s["initial_g"] == row["totalNetWeight"]]
        tag = row["note"]
        state = "review"
        if tag and (tags[tag] != 1 or tag not in candidates):
            candidates, state = [], "tag_conflict"
        elif tag:
            candidates = [tag]
        if state == "review":
            state = "ambiguous" if len(candidates) > 1 else "candidate" if candidates else "unmatched"
        if pos in mapped:
            state = "approved"
        result.append({"position": pos, "brand": row["filamentVendor"], "material": row["filamentName"],
                       "color": row["color"], "remaining_g": row["netWeight"], "note_id": tag,
                       "status": state, "candidates": candidates,
                       "approved_id": mapped[pos]["spool"] if pos in mapped else None})
    return result


def approve(db, capture_id, position, sid):
    rows = review_capture(db, capture_id)
    require(1 <= position <= len(rows), "Position is outside this capture.")
    row = rows[position - 1]
    require(row["approved_id"] is None and sid in row["candidates"], "Conflicting spool or existing approval.")
    require(all(r["approved_id"] != sid for r in rows), "Physical spool already linked in this capture.")
    require(all(r["position"] == position or sid not in (r["note_id"] or "").split("; ") for r in rows),
            "Another row carries this spool label.")
    stamp = db.execute("SELECT observed FROM capture WHERE id=?", (capture_id,)).fetchone()[0]
    return record(db, sid, row["remaining_g"], "estimated", "reading", stamp, capture_id, position)


def stock(db):
    result = []
    for spool in db.execute("SELECT * FROM spool ORDER BY id"):
        last = active_events(db, spool["id"])[-1]
        result.append({**dict(spool), "remaining_g": last["grams"], "source": last["source"]})
    return result
