[CmdletBinding()]
param([switch]$Json)

$ErrorActionPreference = 'Stop'
$computer = Get-CimInstance Win32_ComputerSystem
$os = Get-CimInstance Win32_OperatingSystem
$report = [ordered]@{
    model = $computer.Model
    processor = @(Get-CimInstance Win32_Processor | ForEach-Object Name)
    ramGiB = [Math]::Round($computer.TotalPhysicalMemory / 1GB, 2)
    availableRamGiB = [Math]::Round($os.FreePhysicalMemory / 1MB, 2)
    graphics = @(Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion)
    nvidiaSmi = [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
    workspaceDriveFreeGiB = [Math]::Round((Get-Item $PSScriptRoot).PSDrive.Free / 1GB, 2)
    python = if (Get-Command python -ErrorAction SilentlyContinue) { python --version }
}
if ($Json) { $report | ConvertTo-Json -Depth 3 }
else { [PSCustomObject]$report | Format-List }
