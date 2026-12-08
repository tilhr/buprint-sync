# Security and privacy

The capture adapter reads an existing interactive session. It uses Windows UI Automation TextPattern and writes two short-lived text files in the user temp directory. A crash may leave them behind. Use a private local directory on a trusted machine for all inputs and outputs. Network-backed or synchronized folders can transfer data independently of this utility.

Studio retains its own network behavior. The inventory utility has no cloud client. Reports can disclose stock, physical labels and timestamps. Keep workstation paths, screenshots, raw transcripts, inventory files and credentials out of public reports.

[Report a security vulnerability privately on GitHub](https://github.com/tilhr/buprint-sync/security/advisories/new). Do not post secrets, personal data or real inventory records in a public issue. Give the affected version, impact and a synthetic example. Public issues are appropriate for ordinary layout compatibility problems.

The inventory engine uses parameterized SQLite operations with foreign keys, an application ID, explicit schema checks and transactions. Imports, restores and exports target local files. An interrupted write to SQLite rolls back or recovers through its own journal. A process termination can leave a temporary staging directory. Backups use SQLite's backup API and are checked before publication. Keep the database on trusted local storage. The application does not encrypt private data at rest.

The core uses Python, SQLite and Windows system components. The optional report writers are openpyxl (MIT) and ReportLab (BSD), installed separately. They generate documents from validated stock records. Legacy workbook parsing reads bounded ZIP/XML parts, rejects document type declarations and does not fetch workbook relationships. Keep the Python runtime, SQLite, and optional package environment patched. CI installs are a separate network-enabled build activity. The release gate includes checking exact transitive versions against a current advisory database.
