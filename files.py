"""Atomic local outputs and backup validation."""
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def new_file(path):
    """Publish a complete file without replacing an existing destination."""
    path = Path(path)
    if path.exists() or path.is_symlink():
        raise FileExistsError("Destination already exists.")
    with tempfile.TemporaryDirectory(prefix=".buprint-", dir=path.parent) as folder:
        stage = Path(folder) / path.name
        yield stage
        stage.chmod(0o600)
        with stage.open("r+b") as stream:
            os.fsync(stream.fileno())
        # Atomic create-if-absent. Use a local filesystem supporting hard links.
        os.link(stage, path)


def database_copy(source, dest):
    from inventory import safety_schema
    from studio_bridge import require
    uri = Path(source).absolute().as_uri() + "?mode=ro"
    with new_file(dest) as stage:
        src = sqlite3.connect(uri, uri=True)
        try:
            target = sqlite3.connect(stage)
            try:
                src.backup(target)
                target.execute("PRAGMA trusted_schema=OFF")
                safety_schema(target)
                require(target.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
                        "Backup integrity check failed.")
                require(not target.execute("PRAGMA foreign_key_check").fetchall(), "Broken inventory references.")
            finally:
                target.close()
        finally:
            src.close()
