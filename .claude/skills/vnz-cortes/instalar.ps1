# Instalador do VNZ Cortes (Windows). Rode no PowerShell:
#   powershell -ExecutionPolicy Bypass -File "$HOME\.claude\skills\vnz-cortes\instalar.ps1"
$ErrorActionPreference = "Stop"
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $aqui "scripts\vnz.py"

function Achar-Python {
    foreach ($c in @("py -3.12", "py -3.11", "py -3", "python")) {
        $partes = $c.Split(" ")
        try {
            $v = & $partes[0] @($partes[1..9] | Where-Object { $_ }) -c "import sys;print(sys.version_info>=(3,10))" 2>$null
            if ($v -eq "True") { return ,$partes }
        } catch {}
    }
    return $null
}

$py = Achar-Python
if (-not $py) {
    Write-Host "Instalando o Python 3.12 (uma vez só)..."
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
    $py = Achar-Python
    if (-not $py) { Write-Host "Feche e abra o PowerShell e rode este instalador de novo."; exit 1 }
}
& $py[0] @($py[1..9] | Where-Object { $_ }) $script instalar
