# Operating a local inventory

## Physical IDs and review

Create a private working folder on a local disk and run `buprint init`. Select another database with `buprint --db PATH COMMAND`. The default is `buprint.sqlite` in the current directory. Register a labeled spool with `add`. Omit `--id` for a generated ID or choose an unused FL identifier such as `FL-90-01`. Record the exact brand and series displayed in Studio, six-digit RGB color and original grams. Use one ID per physical spool. Replacements get a new ID. A refill is a separate event on an existing spool.

Optionally place the physical FL identifier in Studio's note using Studio's own interface. The adapter only reads. A matching note can narrow a suggestion. Conflicting, unknown, multiple or repeated note IDs require correction and a fresh capture. A color match on its own cannot identify a physical spool. A generic or conflicting brand, material, color or capacity requires investigation.

Register opening balances first, take a new capture, then run `review CAPTURE` to inspect candidates. Use `guide CAPTURE` for interactive approval, or `approve CAPTURE POSITION PHYSICAL_ID` after checking the physical label. A missing spool stays in stock. A new capture always needs its own approvals. If an old capture predates the opening balance, take a fresh capture. Entering a capture or approving a candidate never changes Studio.

## Corrections and history

```sh
buprint record FL-90-01 390 --source measured --kind reading
buprint history FL-90-01
buprint usage --low-stock-g 150
buprint threshold 125
```

The stock view reports the latest active remaining weight and its source. Studio supplies estimates. A scale supplies measured weight. Use `listed` for a manufacturer's or operator's opening balance. The count of consumed grams is an estimate of the decrease between consecutive active observations, grouped by material, color and UTC day of observation. Dates describe when the difference was observed. Changing measurement methods can change that estimate. Unobserved days and unapproved rows contribute no inferred usage.

An increased balance needs an explicit `refill` or `correction`. Neither adjustment counts as consumption. Reverse a mistaken observation or approval with `undo EVENT --reason "reason"`. If newer events depend on it, reverse those first, then re-enter the correct sequence. History retains the voided event, reason and reversal time. Use `record --observed` with an ISO timestamp and UTC offset for dated readings after the opening balance.

## Inventories, reports and recovery

```sh
buprint export inventory-001.json
buprint export inventory-001.csv
buprint export inventory-001.xlsx
buprint export inventory-001.pdf
buprint backup inventory-backup-001.sqlite
buprint --db recovered.sqlite restore inventory-backup-001.sqlite
buprint --db recovered.sqlite doctor
```

Choose a fresh filename for every export, backup or restore. Use a date or revision in the filename. PDF spells out unsupported non-ASCII glyphs as Unicode escapes. Excel retains Unicode. JSON and CSV carry the current spool records. Each row has id, brand, material, color, initial_g, remaining_g and source. JSON uses an outer object with schema_version 1 and a spools array. CSV uses those columns in that order, UTF-8 and spreadsheet-safe text escaping.

Use `--dry-run import FILE` to validate, then `import FILE` to add the inventory. Duplicate IDs abort the whole transaction. Interchange begins a new history with the imported opening balances. Use the SQLite backup to preserve captures, approvals, reversals, observations and thresholds. Back up before upgrades and run `migrate` for supported earlier schemas. Open the restored copy via `--db` before switching your normal command or scheduler to it. Retain the original.

The legacy workbook bridge reads the **Spool Inventory** sheet and the headers Spool ID, Brand, Material, Color, Initial g (listed), Remaining g and Filament code. It produces private candidate reports. Physical mappings are always explicit. Existing workbook metadata such as purchase notes stays in the original workbook. Generated XLSX files are inventory reports.
