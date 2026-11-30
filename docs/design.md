# Design references

Bambu Studio's Filament Manager already represents inventory. Upstream issue 11478 and pull request 11483 propose a local JSON export. The pull request was open when reviewed on November 30, 2026. Revisit it before extending the accessibility parser. An eventual native format should feed the same review engine behind an input adapter. [Upstream issue](https://github.com/bambulab/BambuStudio/issues/11478) · [Export proposal](https://github.com/bambulab/BambuStudio/pull/11483)

An upstream usability report describes the difficulty of telling similar spools apart. A stable physical ID plus explicit approval can preserve that distinction when UI order changes. [Studio issue 11646](https://github.com/bambulab/BambuStudio/issues/11646)

Windows UI Automation exposes text only when the application supplies an appropriate provider. That makes TextPattern a documented read mechanism, with a layout contract dependent on the installed Studio build. [Microsoft TextPattern overview](https://learn.microsoft.com/en-us/dotnet/framework/ui-automation/ui-automation-textpattern-overview)

Spoolman already manages filament, vendors and physical spools and offers a REST API. The opportunity here is a file-based review workflow and portable records for those who do not run a service. File interchange could support an explicit Spoolman adapter later. No Spoolman runtime or source is required. [Spoolman](https://github.com/Donkie/Spoolman)

The command line and guided review cover the initial use case without a GUI framework or background process. Consider a local graphical frontend if user testing shows the capture-review-approval sequence remains a barrier.
