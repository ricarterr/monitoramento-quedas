$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$venv = Join-Path $project '.venv-desktop'
$python = Join-Path $venv 'Scripts\python.exe'
$pythonw = Join-Path $venv 'Scripts\pythonw.exe'
$requirements = Join-Path $project 'requirements-desktop.txt'
$marker = Join-Path $venv '.monitor-deps'
$log = Join-Path $project 'monitor-instalacao.log'
try {
    $config = Join-Path $project '.env'
    if (Test-Path -LiteralPath $config) {
        foreach ($line in (Get-Content -LiteralPath $config -Encoding UTF8)) {
            if ($line -match '^\s*(MONITOR_HEARTBEAT_URL|FFMPEG_DIR)\s*=\s*(.*)$') {
                $name = $Matches[1]
                $value = $Matches[2].Trim().Trim('"', "'")
                if ($value) { Set-Item -Path "env:$name" -Value $value }
            }
        }
    }
    $ffmpegCandidates = @(
        $env:FFMPEG_DIR,
        $(if ($env:FFMPEG_DIR) { Join-Path $env:FFMPEG_DIR 'bin' }),
        'C:\Users\Jonnathan\Downloads\ffmpeg-2026-12-03-git-979c397ce7-full_build\bin',
        'C:\Users\Jonnathan\Downloads\ffmpeg-2026-12-03-git-979c397ce7-full_build'
    ) | Where-Object { $_ }
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
        foreach ($candidate in $ffmpegCandidates) {
            if (Test-Path -LiteralPath (Join-Path $candidate 'ffmpeg.exe')) {
                $env:PATH = "$candidate;$env:PATH"
                break
            }
        }
    }
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
        throw 'Instale o FFmpeg e deixe-o disponível no PATH (ou defina FFMPEG_DIR no .env) para gravar os incidentes.'
    }
    if (-not (Test-Path -LiteralPath $python)) {
        $venvCreated = $false
        foreach ($pyArgs in @(@('-3.12'), @('-3'), @())) {
            try {
                if ($pyArgs.Count -gt 0) {
                    & py @pyArgs -c "import sys, tkinter; assert sys.maxsize > 2**32" *> $log
                    if ($LASTEXITCODE -eq 0) {
                        & py @pyArgs -m venv $venv *>> $log
                        if ($LASTEXITCODE -eq 0) { $venvCreated = $true; break }
                    }
                } else {
                    & python -c "import sys, tkinter; assert sys.maxsize > 2**32" *>> $log
                    if ($LASTEXITCODE -eq 0) {
                        & python -m venv $venv *>> $log
                        if ($LASTEXITCODE -eq 0) { $venvCreated = $true; break }
                    }
                }
            } catch {
                continue
            }
        }
        if (-not $venvCreated) { throw 'Instale o Python 3.12+ (64 bits) com suporte ao Tkinter.' }
    }

    $hash = (Get-FileHash -LiteralPath $requirements).Hash
    if (!(Test-Path -LiteralPath $marker) -or (Get-Content -LiteralPath $marker -Raw) -ne $hash) {
        & $python -m ensurepip *> $log
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao preparar o instalador Python.' }
        $env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
        & $python -m pip install --no-input -r $requirements *>> $log
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar as dependências do monitor.' }
        Set-Content -LiteralPath $marker -Value $hash -NoNewline
    }

    $models = Join-Path $project 'models'
    New-Item -ItemType Directory -Path $models -Force | Out-Null
    $model = Join-Path $models 'pose_landmarker_lite.task'
    $expected = '59929E1D1EE95287735DDD833B19CF4AC46D29BC7AFDDBBF6753C459690D574A'
    if (!(Test-Path -LiteralPath $model) -or (Get-FileHash -LiteralPath $model).Hash -ne $expected) {
        $temporary = Join-Path $models ([IO.Path]::GetRandomFileName())
        try {
            Invoke-WebRequest -UseBasicParsing -Uri 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task' -OutFile $temporary
            if ((Get-FileHash -LiteralPath $temporary).Hash -ne $expected) { throw 'O download do modelo não passou na verificação de integridade.' }
            Move-Item -LiteralPath $temporary -Destination $model -Force
        } finally {
            if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
        }
    }
    $entry = Join-Path $project 'ai-worker\desktop.py'
    Start-Process -FilePath $pythonw -ArgumentList ('"' + $entry + '"') -WorkingDirectory $project -WindowStyle Normal
} catch {
    Add-Content -LiteralPath $log -Value $_.Exception.Message
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show("$($_.Exception.Message)`n`nDetalhes: $log", 'Monitor de quedas') | Out-Null
    exit 1
}
