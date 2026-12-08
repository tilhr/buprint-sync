"""Run the documented synthetic replay against an extracted source ZIP."""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile


SPOOL = "FL-90-01"
EXAMPLE = "examples/flat.txt"
DB = "buprint.sqlite"
PREFIX = "buprint-sync/"
MAX_SOURCE_BYTES = 16 * 1024 * 1024
SAFE_COMPONENT = re.compile(r"[A-Za-z0-9_.-]+\Z")


def require(condition, description):
    if not condition:
        raise ValueError(description)


def extract_source(archive_path, folder):
    """Extract only ordinary, uniquely named members under the source root."""
    with ZipFile(archive_path) as archive:
        members = archive.infolist()
        require(0 < len(members) <= 128, "unexpected source archive member count")
        require(sum(info.file_size for info in members) <= MAX_SOURCE_BYTES,
                "source archive exceeds smoke-test size limit")
        paths = set()
        for info in members:
            path = info.filename.split("/")
            require(
                len(path) > 1 and path[0] == PREFIX[:-1]
                and all(SAFE_COMPONENT.fullmatch(part) and part not in (".", "..")
                        for part in path),
                "unexpected archive path",
            )
            mode = stat.S_IFMT(info.external_attr >> 16)
            require(not info.is_dir() and mode in (0, stat.S_IFREG),
                    "archive includes a non-regular member")
            require(info.filename.casefold() not in paths, "duplicate archive member")
            paths.add(info.filename.casefold())
            target = folder.joinpath(*path)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as file:
                file.write(archive.read(info))
    source = folder / PREFIX
    for name in ("buprint.py", "README.md", "pyproject.toml", EXAMPLE):
        require((source / name).is_file(), f"source ZIP is missing {name}")
    return source


def replay(source, work):
    home = work / "unused-home"
    home.mkdir()
    # Avoid inherited Python module search paths and live home/configuration.
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR") if key in os.environ}
    env.update({"HOME": str(home), "USERPROFILE": str(home),
                "XDG_CONFIG_HOME": str(home), "XDG_DATA_HOME": str(home)})

    def cli(*args, dry_run=False):
        switches = ["--dry-run"] if dry_run else []
        process = subprocess.run(
            [sys.executable, "-E", "-B", str(source / "buprint.py"), *switches, *args],
            cwd=work, env=env, capture_output=True, encoding="utf-8", timeout=15,
            check=False,
        )
        require(process.returncode == 0, f"{args[0]} returned exit {process.returncode}")
        result = json.loads(process.stdout)
        require(isinstance(result, dict) and result.get("schema_version") == 1
                and result.get("ok") is True and result.get("dry_run") is dry_run,
                f"{args[0]} did not satisfy the documented CLI response contract")
        return result["data"]

    cli("init")
    cli("add", "--id", SPOOL, "--brand", "Example Works", "--material", "PETG",
        "--color", "336677", "--initial-g", "750", "--remaining-g", "500",
        "--source", "measured")
    sample = str(source / EXAMPLE)
    cli("ingest", "demo", sample, sample, "--count", "3")
    initial = cli("list")
    require(len(initial) == 1 and initial[0]["id"] == SPOOL
            and initial[0]["remaining_g"] == 500, "ingest changed or created stock")
    review = cli("review", "demo")
    require([row["position"] for row in review] == [1, 2, 3]
            and sum(row["remaining_g"] for row in review) == 590
            and all(row["approved_id"] is None for row in review),
            "packaged fixture is not the documented unresolved three-row review")
    history = cli("history")

    def snapshot():
        return {file.relative_to(work).as_posix(): file.read_bytes()
                for file in work.rglob("*") if file.is_file()}

    before = snapshot()
    require(set(before) == {DB}, "the synthetic replay created unexpected files")
    cli("approve", "demo", "1", SPOOL, dry_run=True)
    require(snapshot() == before, "dry-run changed the synthetic database or files")
    require(cli("list") == initial and cli("review", "demo") == review
            and cli("history") == history, "dry-run changed inventory or review state")

    approval = cli("approve", "demo", "1", SPOOL)
    require(cli("list") == [{**initial[0], "remaining_g": 425, "source": "estimated"}],
            "approval did not update exactly the documented spool")
    resolved = cli("review", "demo")
    require(len(resolved) == 3 and resolved[0]["approved_id"] == SPOOL
            and resolved[0]["status"] == "approved" and resolved[1:] == review[1:],
            "approval incorrectly changed other capture rows")
    events = cli("history")
    require(len(events) == len(history) + 1 and events[:-1] == history,
            "approval did not add exactly one event and preserve history")
    event = events[-1]
    require((event["id"], event["spool"], event["capture"], event["position"], event["grams"])
            == (approval["event"], SPOOL, "demo", 1, 425),
            "new event is not bound to the intended spool and capture row")
    usage = cli("usage")
    require(usage["estimated_consumed_g"] == 75 and usage["remaining_g"] == 425,
            "estimated usage does not match the documented replay")
    require(set(snapshot()) == {DB}, "approval created unexpected files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="buprint-package-") as temp:
            root = Path(temp)
            source = extract_source(args.archive, root / "extracted")
            work = root / "synthetic-inventory"
            work.mkdir()
            replay(source, work)
    except (BadZipFile, OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        # The CLI has no real data here; do not print subprocess output or host paths.
        description = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(f"Packaged synthetic replay failed: {description}", file=sys.stderr)
        return 1
    print("Packaged synthetic replay passed: dry-run left the database unchanged; "
          "one approval moved 500 g to 425 g, recorded 75 g estimated use, "
          "and left two rows unresolved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
