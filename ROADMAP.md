# Milestones

| Qualification issue | Development implementation | Acceptance evidence |
| --- | --- | --- |
| [0.4](https://github.com/tilhr/buprint-sync/issues/1) | Persistent spool IDs, operator-approved mappings and correction history | Duplicates, ambiguous claims and conflicting attributes fail closed. Verify a labeled spool through restart on Windows. |
| [0.5](https://github.com/tilhr/buprint-sync/issues/2) | Canonical SQLite inventory, portable import/export, versioned XLSX and PDF reports | Round-trip data, interrupt a write, back up and restore, and reject incompatible schemas. |
| [0.6](https://github.com/tilhr/buprint-sync/issues/3) | Consumption history and low stock reports | Cover depletion, refills, corrections, replacement and incomplete observations. |
| [0.7](https://github.com/tilhr/buprint-sync/issues/4) | Guided CLI, dry runs, diagnostics and install guide | New user completes a synthetic workflow on a clean installation. Evaluate GUI after user feedback. |
| [0.8](https://github.com/tilhr/buprint-sync/issues/5) | Documented local automation contracts | Confirm JSON schema, exit codes and safe unattended reporting. Capture requires a desktop operator. |
| [1.0](https://github.com/tilhr/buprint-sync/issues/6) | Stable release | Record exact tested versions, live Windows checks, regression results, data integrity review, security review, backup restore and package checksums. |

The 0.4–0.8 features are available together on the development branch. The v1.0 release remains pending. A milestone closes after its acceptance evidence is available. Planned interfaces may change before 1.0.
