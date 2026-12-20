<!-- provenloom-banner:start -->
<picture>
  <source media="(max-width: 520px) and (prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/tilhr/buprint-sync/main/assets/readme-banner/v2-thin/calibration-grid/compact-dark.svg">
  <source media="(max-width: 520px)" srcset="https://raw.githubusercontent.com/tilhr/buprint-sync/main/assets/readme-banner/v2-thin/calibration-grid/compact-light.svg">
  <source media="(max-width: 760px) and (prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/tilhr/buprint-sync/main/assets/readme-banner/v2-thin/calibration-grid/medium-dark.svg">
  <source media="(max-width: 760px)" srcset="https://raw.githubusercontent.com/tilhr/buprint-sync/main/assets/readme-banner/v2-thin/calibration-grid/medium-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/tilhr/buprint-sync/main/assets/readme-banner/v2-thin/calibration-grid/wide-dark.svg">
  <img width="100%" alt="buprint Sync decorative banner." src="https://raw.githubusercontent.com/tilhr/buprint-sync/main/assets/readme-banner/v2-thin/calibration-grid/wide-light.svg">
</picture>
<!-- provenloom-banner:end -->

# buprint Sync

A local filament inventory for people who want to know which physical spool a slicer record belongs to and how much filament remains. The inventory lives in a SQLite file you control. You can use it with physical measurements alone, or reconcile it against the spools visible in Bambu Studio.

**Start with the offline replay.** Download `buprint-sync-source.zip` and `SHA256SUMS.txt` from the [current development preview](https://github.com/tilhr/buprint-sync/releases/tag/v0.8.0-dev.1), verify the ZIP against the published checksum, then extract it. An [older bridge preview](https://github.com/tilhr/buprint-sync/releases/tag/v0.3.2-public) remains available for comparison. Independent community project under the MIT License.

## Reproduce an offline review

**Expected result:** One spool is approved, estimated use is **75 g**, and two rows stay unresolved. This is bundled synthetic data, not a live capture or a measurement of real filament depletion.

From the extracted source folder or a clean checkout, use Python 3.10 or later in a fresh copy with no existing inventory database. The following commands create a local demo inventory, use an invented Studio transcript, and approve one synthetic spool. The `ingest` command takes two files because live capture reads the view twice. Passing the same example twice is a synthetic replay.

```sh
python buprint.py init
python buprint.py add --id FL-90-01 --brand "Example Works" --material PETG --color 336677 --initial-g 750 --remaining-g 500 --source measured
python buprint.py ingest demo examples/flat.txt examples/flat.txt --count 3
python buprint.py review demo
python buprint.py --dry-run approve demo 1 FL-90-01
python buprint.py approve demo 1 FL-90-01
python buprint.py usage
```

The capture has three rows and 590 g of filament. Only one physical spool is registered. After approval, the registered spool has **425 g** remaining. The two demo PLA spools deliberately share a color. Capture observations do not create inventory or change stock by themselves. The dry run leaves the database unchanged; explicit approval records the estimated change.

## How data moves

```mermaid
flowchart TD
  S["Studio Filament Manager"] --> U["Windows capture adapter"]
  U --> V["Two-read validation"]
  V --> Q["Snapshot review"]
  L["Physical spool label"] --> Q
  Q -->|Operator approval| D["Local SQLite history"]
  M["Manual weighing or inventory import"] --> D
  D --> R["Stock, usage and document exports"]
```

A spool ID belongs to one physical spool. A row position belongs to one named capture. Approvals record both, and the original decision remains in history after a reversal. Studio's own syncing and network access are independent of buprint.

## Windows capture

The read-only adapter captures observations for review; it does not establish physical spool identity or authorize stock changes. Public qualification of live capture is still pending for specific Windows and Bambu Studio combinations. Passing the offline Windows CI job is not a live Studio qualification.

Open one Studio window. Select **Filament Manager → All**, clear filters, display every spool on one page, and turn off grouping or expand every group. Independently count the rows, including depleted spools. Use an interactive Windows PowerShell 5.1 session with the Python launcher, and keep the Studio view steady.

```powershell
py -3 buprint.py init
$count = [int](Read-Host 'Visible spool count')
.\Capture-Studio-r1.ps1 -Database .\buprint.sqlite -ExpectedCount $count
```

Skip initialization when the inventory already exists. Type `CAPTURE` at the prompt. A successful database capture returns a capture reference. Review it with `py -3 buprint.py guide CAPTURE_REFERENCE`. Register and label the physical spools before taking the capture. For workbook-only reconciliation, pass `-Master` and a local `-OutputDirectory` instead of `-Database`.

## Installation and compatibility

| Component | Requirement | Evidence |
| --- | --- | --- |
| Portable inventory CLI | Python 3.10+, standard-library SQLite, local filesystem supporting hard links | Offline Linux, Windows and macOS regression matrix; extracted ZIP replay and installed CLI checks on Linux |
| Live adapter | Interactive Windows desktop, PowerShell 5.1, Python launcher, supported English single-page Studio layout | Operator-specific capture is separate from the offline suite. Public qualification is pending. |
| Excel and PDF generation | Optional Python packages in the reports extra | Synthetic export, workbook read-back and PDF checks on Linux |
| Automation | Local command invocation and JSON output | Offline CLI tests. Live capture requires operator confirmation. |

Run from the checkout without installing anything, or install into a virtual environment with `python -m pip install .` for the `buprint` command. Install `python -m pip install ".[reports]"` to generate Excel and PDF documents. Package installation can download dependencies. Normal inventory operations run locally. Keep the source checkout for the PowerShell adapter and examples. Use `python -m unittest -v` to run the regression suite.

[Operator guide](docs/guide.md) · [Automation contract](docs/automation.md) · [Roadmap](ROADMAP.md) · [Release acceptance](docs/acceptance.md) · [Design references](docs/design.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)
