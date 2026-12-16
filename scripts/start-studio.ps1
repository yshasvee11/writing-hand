[CmdletBinding()]
param([ValidateRange(1, 65535)] [int] $Port = 8765, [switch] $Lightweight)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$originalRewrite = $env:WRITING_HAND_REWRITE_COMMAND
$originalDiffBrush = $env:WRITING_HAND_DIFFBRUSH_COMMAND
$originalSession = $env:WRITING_HAND_SESSION_COMMAND
$originalOcr = $env:WRITING_HAND_OCR_COMMAND
$originalEruku = $env:WRITING_HAND_ERUKU_COMMAND
$originalPort = $env:WRITING_HAND_PORT
Push-Location -LiteralPath $projectRoot
try {
    $appPython = Join-Path $projectRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $appPython)) {
        & python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Creating the studio Python environment failed.' }
    }
    & $appPython -c 'from importlib.util import find_spec; import sys; sys.exit(int(any(find_spec(n) is None for n in sys.argv[1:])))' flask PIL waitress rapidocr_onnxruntime pypdfium2 pypdf reportlab cryptography
    if ($LASTEXITCODE -ne 0) {
        & $appPython -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw 'Installing studio dependencies failed.' }
    }
    $tinyPython = Join-Path $projectRoot 'outputs/tinystyler/venv/Scripts/python.exe'
    $brushPython = Join-Path $projectRoot 'outputs/diffbrush-venv/Scripts/python.exe'
    $env:WRITING_HAND_PORT = "$Port"
    if ($Lightweight) {
        $env:WRITING_HAND_REWRITE_COMMAND = $null
        $env:WRITING_HAND_DIFFBRUSH_COMMAND = $null
        $env:WRITING_HAND_SESSION_COMMAND = $null
        $env:WRITING_HAND_OCR_COMMAND = $null
        $env:WRITING_HAND_ERUKU_COMMAND = $null
    } else {
        if (-not $env:WRITING_HAND_OCR_COMMAND -and (Test-Path $tinyPython) -and (Test-Path "weights/trocr/pytorch_model.bin")) {
            $env:WRITING_HAND_OCR_COMMAND = ConvertTo-Json -Compress -InputObject @($tinyPython, (Join-Path $projectRoot "scripts/trocr.py"))
        }
        if (-not $env:WRITING_HAND_REWRITE_COMMAND -and (Test-Path $tinyPython) -and
            (Test-Path 'weights/tinystyler/generator/tinystyler_model_weights.pt') -and
            (Test-Path 'weights/tinystyler/encoder/pytorch_model.bin')) {
            $env:WRITING_HAND_REWRITE_COMMAND = ConvertTo-Json -Compress -InputObject @(
                $tinyPython, (Join-Path $projectRoot 'scripts/tinystyler.py')
            )
        }
        if (-not $env:WRITING_HAND_DIFFBRUSH_COMMAND -and (Test-Path $brushPython) -and
            (Test-Path 'weights/diffbrush/DiffBrush-ckpt.pt') -and
            (Test-Path 'weights/diffbrush/vae/config.json') -and
            (Test-Path 'outputs/diffbrush-upstream/models/unet.py')) {
            $env:WRITING_HAND_DIFFBRUSH_COMMAND = ConvertTo-Json -Compress -InputObject @(
                $brushPython, (Join-Path $projectRoot 'scripts/diffbrush/render_line.py'), '--steps', '15'
            )
        }
    }
    $sessionPython = Join-Path $projectRoot 'outputs/cvl/env/Scripts/python.exe'
    if (-not $Lightweight -and -not $originalSession -and -not $originalDiffBrush -and
        -not $originalEruku -and -not $originalOcr -and $env:WRITING_HAND_DIFFBRUSH_COMMAND -and
        $env:WRITING_HAND_OCR_COMMAND -and (Test-Path $sessionPython)) {
        $env:WRITING_HAND_SESSION_COMMAND = ConvertTo-Json -Compress -InputObject @(
            $sessionPython, (Join-Path $projectRoot 'scripts/diffbrush/session.py')
        )
    }
    & $appPython app.py
    exit $LASTEXITCODE
} finally {
    $env:WRITING_HAND_REWRITE_COMMAND = $originalRewrite
    $env:WRITING_HAND_SESSION_COMMAND = $originalSession
    $env:WRITING_HAND_DIFFBRUSH_COMMAND = $originalDiffBrush
    $env:WRITING_HAND_OCR_COMMAND = $originalOcr
    $env:WRITING_HAND_ERUKU_COMMAND = $originalEruku
    $env:WRITING_HAND_PORT = $originalPort
    Pop-Location
}
