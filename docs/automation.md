# Local automation contract, version 1

Invoke the installed `buprint` program or `python buprint.py`. Put global flags before the command. Use a full local database path when a scheduler has a different working directory.

| Invocation | Result |
| --- | --- |
| `--db PATH doctor` | SQLite integrity and foreign-key checks, schema and SQLite version |
| `--db PATH list` | Latest stock, source and capacity per physical ID |
| `--db PATH usage --low-stock-g 150` | Estimated consumption, current stock, breakdowns and low-stock flags |
| `--db PATH usage --out NEW_PATH` | Also saves the data payload to a new local JSON file |
| `--db PATH history [ID]` | Local audit log of observations, capture approvals and reversals |
| `--db PATH review CAPTURE` | Capture-local positions, eligible IDs, conflict status and recorded approvals |

A successful command emits one JSON object on stdout with schema_version, ok, dry_run and data. Data validation and operating errors return exit 1 with a JSON error on stderr. Invalid command syntax returns exit 2 with argparse usage on stderr. Help returns 0 and emits human-readable text. Treat unknown schema versions as unsupported. Parse field names independently of order. Commands that write files require a new destination.

A Windows scheduled task or Unix timer can invoke `buprint --db PATH usage` for a read-only summary. Capture and guided review require an active operator. The read-only summary can feed Barndoor or another self-hosted application by invoking that exact command, checking exit 0 and parsing stdout. Keep the database and output private. Do not forward complete stock or notes into shared chat logs. No service, listening port, hosted API or personal infrastructure is required.

You can call `ingest CAPTURE FIRST SECOND --count N --observed TIMESTAMP` to replay saved text. Capture references are caller-selected idempotency keys. Reusing a reference with different parsed records or a different specified timestamp fails. Two equal files can also be passed for synthetic replay; a successful intake does not authenticate the capture's origin.
