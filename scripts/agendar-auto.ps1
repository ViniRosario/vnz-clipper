# Agenda a rodada do modo automático todo dia no Agendador de Tarefas do Windows (não precisa de admin).
# Só roda de verdade com "modo: automatico" (aba Automático do app); no manual ela abre, vê o modo e sai.
# Uso (na raiz do repo):
#   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1                todo dia às 09:00
#   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Hora 07:30    outro horário (troca o que existir)
#   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Remover       para de rodar sozinho
param(
    [ValidatePattern('^([01]\d|2[0-3]):[0-5]\d$')] [string]$Hora = "09:00",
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

$tarefa = @{
    TaskName    = $Nome
    Description = "Modo automático do VNZ Clipper: acha, escolhe, monta e agenda os cortes do dia."
    Action      = New-ScheduledTaskAction -Execute $python -Argument "-m clipper.auto --agendado" -WorkingDirectory $raiz
    Trigger     = New-ScheduledTaskTrigger -Daily -At $Hora
    # PC desligado na hora: roda quando ligar. Na bateria também. Mais de 4 h é porque travou.
    Settings    = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4)
}
Register-ScheduledTask @tarefa -Force | Out-Null
Write-Host "OK: o modo automático roda todo dia às $Hora."
Write-Host "O que aconteceu em cada dia fica em $HOME\vnz-cortes\logs"
