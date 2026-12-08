# Release acceptance

The development branch contains preview implementations of the 0.4–0.8 roadmap. The milestones track qualification. The original private 0.3.2 archive remains the recovery source for the private prototype. The public v0.3.2-public tag recovers the sanitized implementation.

| Evidence | Result or required action |
| --- | --- |
| Original archive | Verified all nine manifest entries and reproduced all 25 original offline tests against the operator's original workbook on Linux. |
| Original live acceptance | The maintainer reported a successful Windows inventory capture. Its private contents and machine configuration are excluded. |
| Public regression | 17 synthetic test methods passed on Linux with report dependencies installed. Coverage includes duplicate notes, conflicting claims, rollback after process exit, concurrent approval, interchange, reversal and restore. PDF text extraction independently confirmed the synthetic spool ID, remaining grams and capacity. |
| Portable install | Built the wheel locally, installed it without an index into an empty Linux virtual environment and ran init, add, ingest, approve, usage, backup, restore and doctor from outside the source directory. |
| Private replay | The public workbook bridge reproduced the supplied export on vendor, series, RGB, remaining and original grams. Input hashes were unchanged. |
| Local Windows capture | Pending on the exact public build. Record Windows, Studio, Python and PowerShell versions, commit and layout. |
| Release integrity | Build the source distribution twice from the same commit with `python tools/package.py NEW.zip` in a Git checkout. Compare SHA-256. Verify clean extraction, a fresh virtual environment, checksum and optional dependency advisories before a stable release. |

## Packaged source smoke test

The package job builds the committed source twice and compares the ZIPs, then
runs `python tools/check_packaged_replay.py preview.zip`. The smoke test extracts
the ZIP into a fresh directory and runs its bundled CLI and example against a
separate, disposable database. It checks that dry-run leaves the database
unchanged, that approval adds exactly one event and moves the intended spool
from 500 g to 425 g, and that the two other capture rows stay unresolved.
Expected estimated usage is 75 g. This tests the portable source package on
Linux, not the live Windows/Studio adapter, printer hardware, or report extra.

## Operator test on Windows

1. Download the development source and extract it to a **new local folder**. Open Windows PowerShell 5.1 in that folder. Run `py -3 -m unittest -v`. The optional report test skips unless its packages are installed.
2. In a private working directory, initialize a new database. Register a physically checked spool with its exact visible brand, series, RGB and capacity. Use a measured or listed opening balance. Record the source commit and versions locally.
3. In Studio, select All, clear filters, choose one page and count all visible spools. Include depleted spools. Run the database capture command from the README. Record the returned capture reference. Review the capture. The count must match and the database balance must still equal the opening balance.
4. Run a dry-run approval of the labeled spool, recheck stock, then approve it once. Verify the estimated balance, history event and duplicate-approval rejection. Restart Studio, switch between grouped and flat views and repeat a capture. Confirm the physical ID survives a new row position. For a note-ID test, enter the ID yourself using Studio and check it after a normal sync and restart.
5. Run one deliberately wrong expected count. Expect a refusal and no new accepted capture. Run a backup, restore to a fresh database, and compare `list`, `history` and `doctor`. For the workbook path, compare `Get-FileHash -Algorithm SHA256` before and after capture.
6. Inspect network activity for the launcher and Python process separately from Studio. Record the observation method and interval. Record grouped subtotals only for grouped mode. Share versions, pass/fail and redacted diagnostics. Keep all real inventories, identifiers, screenshots, paths and documents private.

Publish v1.0 only after live Windows acceptance, cross-platform CI, dependency and privacy review, clean install, data integrity and backup restoration checks succeed. Capture from a service account or a headless session has no compatibility claim.
