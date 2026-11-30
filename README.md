# buprint Sync

Read the filament inventory visible in Bambu Studio, check it against a local inventory, and review which records belong to the same physical spool. Independent community software by Tyler Rodgers and contributors. MIT licensed.

## Development preview

The Windows capture adapter reads the English Filament Manager twice using UI Automation. The Python engine checks that the parsed records agree, compares the count with the operator's count and verifies subtotals when groups are expanded. Identical spools stay separate. Candidate matches are suggestions for physical review. Bambu Studio manages its own network connections. The bridge works without another cloud account, a printer connection or a hosted service.

```mermaid
flowchart TD
  S["Visible Studio inventory"] --> A["Windows capture adapter"]
  A --> P["Two-read validation"]
  P --> R["Local reconciliation"]
  M["Inventory workbook"] --> R
  R --> O["CSV review and JSON snapshot"]
```

## Try it locally

Download the repository or clone it with Git. From the checkout, use Python 3.10 or newer. The bridge and its test suite use Python's standard library.

```sh
python -m unittest -v
python -c "from pathlib import Path; from studio_bridge import parse_inventory; r, _ = parse_inventory(Path('examples/flat.txt').read_text(encoding='utf-8')); print(len(r), sum(s['netWeight'] for s in r))"
```

The invented inventory has three spools with 590 g remaining. The examples cover one depleted spool and two visually identical spools.

## Capture on Windows

Open one Bambu Studio window in a signed-in interactive desktop session. Select **Filament Manager → All**, clear filters, show every record on a single page, then turn grouping off or expand every group. Count the rows, including depleted spools. Leave the view unchanged. In Windows PowerShell 5.1 with the Python launcher installed, run from the checkout:

```powershell
$count = [int](Read-Host 'Visible spool count')
$master = Read-Host 'Local path to your inventory workbook'
.\Capture-Studio-r1.ps1 -Master $master -ExpectedCount $count -OutputDirectory "$env:LOCALAPPDATA\buprint\captures"
```

Type `CAPTURE` to proceed. Each accepted run writes a new directory containing a summary, snapshot, inventory CSV and reconciliation CSV. The legacy workbook reader expects a sheet named **Spool Inventory** with the headers listed in `test_bridge.py`. The workbook is opened for reading. Windows execution must comply with the machine's existing script policy.

## Compatibility and evidence

The maintainer reported a successful private live capture. Public tests use invented records. A new execution on Windows with the public source and an identified Studio build is a release gate. Multiple pages, translated labels and changed UI layouts can prevent capture. Row numbers identify a position in one snapshot. A physical label or operator decision is needed to establish spool identity.

See [roadmap](ROADMAP.md), [changes](CHANGELOG.md), [contributing](CONTRIBUTING.md) and [security](SECURITY.md). The project is independent of Bambu Lab.
