# Agenda o modo automático no Agendador de Tarefas do Windows (não precisa de admin).
# Só roda de verdade com "modo: automatico" (aba Automático do app); no manual ela abre, vê o modo e sai.
# Uso (na raiz do repo):
#   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1                uma volta a cada volta_min (30 min)
#   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Minutos 60    outro intervalo
#   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Hora 09:00    do jeito antigo: uma rodada por dia
#   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Remover       para de rodar sozinho
param(
    [ValidateRange(10, 720)] [int]$Minutos = 0,
    [ValidatePattern('^([01]\d|2[0-3]):[0-5]\d$')] [string]$Hora = "",
    [switch]$Remover,
    [string]$Nome = "VNZ Clipper"      # o app procura por este nome (TAREFA em clipper\auto.py)
)
$ErrorActionPreference = "Stop"

if ($Remover) {
    Unregister-ScheduledTask -TaskName $Nome -Confirm:$false
    Write-Host "OK: o modo automático não roda mais sozinho."
    exit
}

$raiz = (Resolve-Path "$PSScriptRoot\..").Path
$python = "$raiz\app\backend\.venv\Scripts\pythonw.exe"      # pythonw: sem abrir janela
if (-not (Test-Path $python)) { throw "Abra o app uma vez (app\abrir.cmd) pra ele instalar o que precisa e rode de novo." }

if ($Hora) {
    $acao = New-ScheduledTaskAction -Execute $python -Argument "-m clipper.auto --agendado" -WorkingDirectory $raiz
    $gatilho = New-ScheduledTaskTrigger -Daily -At $Hora
    $limite = New-TimeSpan -Hours 4                          # mais de 4 h é porque travou
    $texto = "todo dia às $Hora"
} else {
    if (-not $Minutos) {                                     # o volta_min do config.yaml
        $Minutos = 30
        $cfg = "$raiz\config.yaml"
        if ((Test-Path $cfg) -and ((Get-Content $cfg -Raw) -match '(?m)^volta_min:\s*(\d+)')) { $Minutos = [int]$Matches[1] }
    }
    $acao = New-ScheduledTaskAction -Execute $python -Argument "-m clipper.worker --agendado" -WorkingDirectory $raiz
    $gatilho = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $Minutos)
    $limite = New-TimeSpan -Hours 3                          # uma volta longa (vários cortes) cabe; travada não
    $texto = "a cada $Minutos min"
}

$tarefa = @{
    TaskName    = $Nome
    Description = "Modo automático do VNZ Clipper: acha, escolhe, monta e agenda os cortes sozinho."
    Action      = $acao
    Trigger     = $gatilho
    # PC desligado na hora: roda quando ligar. Na bateria também. Uma volta ainda rodando: a próxima é pulada.
    Settings    = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                    -MultipleInstances IgnoreNew -ExecutionTimeLimit $limite
}
Register-ScheduledTask @tarefa -Force | Out-Null
Write-Host "OK: o modo automático roda sozinho $texto."
Write-Host "O que aconteceu fica em $HOME\vnz-cortes\logs (eventos-AAAA-MM.jsonl tem o resumo por etapa e preset)."
