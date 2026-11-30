[CmdletBinding(DefaultParameterSetName="Database")]
param(
    [Parameter(Mandatory=$true,ParameterSetName="Workbook")][string]$Master,
    [Parameter(Mandatory=$true,ParameterSetName="Database")][string]$Database,
    [Parameter(Mandatory=$true)][ValidateRange(1,1000)][int]$ExpectedCount,
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'private-ui-runs')
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
if ($PSCmdlet.ParameterSetName -eq "Workbook") {
    $masterPath = (Resolve-Path -LiteralPath $Master).ProviderPath
} else {
    $databasePath = (Resolve-Path -LiteralPath $Database).ProviderPath
}
function Get-InventoryText {
    $windows = @(Get-Process -Name 'bambu-studio' | Where-Object { $_.MainWindowHandle -ne 0 })
    if ($windows.Count -ne 1) { throw 'Expected exactly one Bambu Studio window.' }
    $root = [System.Windows.Automation.AutomationElement]::FromHandle($windows[0].MainWindowHandle)
    $condition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Document)
    $docs = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)
    # Do not use $matches: PowerShell's case-insensitive automatic $Matches
    # variable is overwritten by a successful -match expression.
    $inventoryDocuments = [System.Collections.Generic.List[string]]::new()
    $documentIndex = 0
    foreach ($doc in $docs) {
        $documentIndex++
        $stage = 'visibility'
        try {
            if ($doc.Current.IsOffscreen) { continue }
            $stage = 'text pattern'
            $pattern = $null
            if (-not $doc.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$pattern)) { continue }
            $stage = 'document text'
            $content = $pattern.DocumentRange.GetText(50001)
            $stage = 'inventory identification'
            if ([regex]::IsMatch($content, '(?m)^\s*\+ Add Filament\s*$') -and
                [regex]::IsMatch($content, '(?m)^\s*Remain\s*[^\r\n]*$') -and
                [regex]::IsMatch($content, '(?m)^\s*Operation\s*$')) {
                if ($content.Length -gt 50000) { throw 'Inventory document too large.' }
                $stage = 'inventory collection'
                $inventoryDocuments.Add($content)
            }
        } catch {
            # Report only the stage and exception type, never UI contents.
            throw ('Unable to inspect document {0} at stage {1}: {2}' -f $documentIndex, $stage, $_.Exception.GetType().Name)
        }
    }
    if ($inventoryDocuments.Count -ne 1) { throw 'Expected exactly one visible Filament Manager inventory document.' }
    return $inventoryDocuments[0]
}
Write-Host 'buprint Sync - read-only Studio capture'
Write-Host 'Read-only capture. Group OFF recommended (or all groups expanded), All tab, no filters, single page only.'
Write-Host 'Confirm page 1 is the ONLY page and count includes depleted spools. Do not change Studio during capture.'
if ((Read-Host "Type CAPTURE to confirm $ExpectedCount records") -cne 'CAPTURE') { throw 'Capture declined.' }
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('buprint-ui-' + [guid]::NewGuid().ToString('N'))
try {
    New-Item -ItemType Directory -Path $tmp | Out-Null
    $first = Join-Path $tmp 'first.txt'; $second = Join-Path $tmp 'second.txt'
    [System.IO.File]::WriteAllText($first,(Get-InventoryText),[System.Text.UTF8Encoding]::new($false))
    Start-Sleep -Milliseconds 800
    [System.IO.File]::WriteAllText($second,(Get-InventoryText),[System.Text.UTF8Encoding]::new($false))
    if ($PSCmdlet.ParameterSetName -eq "Workbook") {
        & py -3 (Join-Path $PSScriptRoot 'studio_bridge.py') --master $masterPath --first $first --second $second --expected-count $ExpectedCount --out $OutputDirectory
    } else {
        $captureId = [guid]::NewGuid().ToString('N')
        & py -3 (Join-Path $PSScriptRoot 'buprint.py') --db $databasePath ingest $captureId $first $second --count $ExpectedCount
    }
    if ($LASTEXITCODE -ne 0) { throw 'Capture validation failed. No accepted output.' }
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
}
