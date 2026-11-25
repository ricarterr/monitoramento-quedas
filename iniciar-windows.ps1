param(
    [string]$Source,
    [switch]$Preview
)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$worker = Join-Path $project 'ai-worker'
$venv = Join-Path $project '.venv'
$python = Join-Path $venv 'Scripts/python.exe'
$requirements = Join-Path $worker 'requirements.txt'
$marker = Join-Path $venv '.mvp-requirements'

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    throw 'FFmpeg ausente no PATH. No Windows, instale com: winget install --id Gyan.FFmpeg -e. Depois, reabra o PowerShell.'
}

if (-not (Test-Path -LiteralPath $python)) {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        $installed = (& $launcher.Source -0p | Out-String)
        foreach ($version in '3.11', '3.12', '3.10') {
            $escaped = [regex]::Escape($version)
            if ($installed -match "(?m)^\s*-(?:V:(?:PythonCore/)?)?$escaped(?:-(?:32|64|arm64))?\s") {
                & $launcher.Source "-$version" -m venv $venv
                if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o ambiente com Python $version." }
                break
            }
        }
    }
    if (-not (Test-Path -LiteralPath $python)) {
        & python -c "import sys; sys.exit(not ((3,10) <= sys.version_info[:2] <= (3,12)))"
        if ($LASTEXITCODE -ne 0) { throw 'Instale Python 3.10, 3.11 ou 3.12.' }
        & python -m venv $venv
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao criar o ambiente Python.' }
    }
}

$signature = 'torch2.6.0-tv0.21.0-' + (Get-FileHash -LiteralPath $requirements).Hash
$saved = if (Test-Path -LiteralPath $marker) { Get-Content -LiteralPath $marker -Raw }
if ($signature -ne $saved) {
    & $python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0 torchvision==0.21.0
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar PyTorch para CPU.' }
    & $python -m pip install -r $requirements
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar as dependências do detector.' }
    Set-Content -LiteralPath $marker -Value $signature -NoNewline
}

$config = Join-Path $project '.env'
$overrides = @{}
if (Test-Path -LiteralPath $config) {
    foreach ($line in (Get-Content -LiteralPath $config -Encoding UTF8)) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') {
            $key = $Matches[1]
            $value = $Matches[2].Trim()
            if ($value.Length -ge 2 -and $value[0] -eq $value[-1] -and $value[0] -in "'", '"') {
                $value = $value.Substring(1, $value.Length - 2)
            }
            $overrides[$key] = $value
        }
    }
}

if ($PSBoundParameters.ContainsKey('Source')) { $overrides['SOURCE'] = $Source }
if (!$overrides['SOURCE'] -or $overrides['SOURCE'] -eq 'rtsp://mediamtx:8554/cam-sub') {
    $overrides['SOURCE'] = '0'
}
if ($overrides['SOURCE'] -notmatch '^(\d+$|[A-Za-z][A-Za-z0-9+.-]*://)') {
    $overrides['SOURCE'] = (Resolve-Path -LiteralPath $overrides['SOURCE']).Path
}

$overrides['INCIDENT_DIR'] = Join-Path $project 'artifacts'
$overrides['YOLO_CONFIG_DIR'] = Join-Path $project 'models'
if (!$overrides['OPENCV_FFMPEG_CAPTURE_OPTIONS']) { $overrides['OPENCV_FFMPEG_CAPTURE_OPTIONS'] = 'rtsp_transport;tcp' }
if ($Preview) { $overrides['MONITOR_PREVIEW'] = '1' }
$overrides['PYTHONUNBUFFERED'] = '1'
$models = $overrides['YOLO_CONFIG_DIR']
New-Item -ItemType Directory -Path $models -Force | Out-Null

$start = [System.Diagnostics.ProcessStartInfo]::new()
$start.FileName = $python
$start.Arguments = '"' + (Join-Path $worker 'main.py') + '"'
$start.WorkingDirectory = $models
$start.UseShellExecute = $false
foreach ($key in $overrides.Keys) { $start.EnvironmentVariables[$key] = $overrides[$key] }
$process = [System.Diagnostics.Process]::Start($start)
try {
    $process.WaitForExit()
    exit $process.ExitCode
} finally {
    $process.Dispose()
}
