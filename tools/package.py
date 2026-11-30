"""Build a deterministic source distribution from the committed Git tree."""
import argparse
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from files import new_file


def package(dest):
    # Read commit blobs instead of dirty working files. Limit release contents
    # to named runtime, examples, docs and tests reviewed for distribution.
    runtime = {"buprint.py", "inventory.py", "studio_bridge.py", "offline_engine.py",
               "files.py", "reports.py", "Capture-Studio-r1.ps1", "pyproject.toml",
               "test_bridge.py", "test_inventory.py", "test_workflow.py",
               "README.md", "ROADMAP.md", "CHANGELOG.md", "SECURITY.md", "CONTRIBUTING.md",
               "LICENSE", "NOTICE", "THIRD_PARTY_LICENSE.txt",
               "docs/guide.md", "docs/automation.md", "docs/acceptance.md", "docs/design.md",
               "examples/flat.txt", "examples/grouped.txt"}
    git = ["git", "-C", str(ROOT)]
    rev = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    with new_file(dest) as stage:
        with zipfile.ZipFile(stage, "w") as archive:
            for name in sorted(runtime):
                blob = subprocess.check_output([*git, "show", rev + ":" + name])
                info = zipfile.ZipInfo("buprint-sync/" + name, date_time=(2026, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, blob, compress_type=zipfile.ZIP_STORED)
    return hashlib.sha256(dest.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(package(args.output) + "  " + args.output.name)
