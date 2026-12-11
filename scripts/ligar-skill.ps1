# Liga a skill do repo em %USERPROFILE%\.claude\skills\vnz-cortes (junction, não precisa de admin).
# Assim o Claude Code acha a skill em qualquer pasta, e você edita só no repo.
# Uso (na raiz do repo):  powershell -ExecutionPolicy Bypass -File scripts\ligar-skill.ps1

$origem  = Resolve-Path "$PSScriptRoot\..\.claude\skills\vnz-cortes"
$skills  = "$HOME\.claude\skills"
$destino = "$skills\vnz-cortes"

New-Item -ItemType Directory -Force -Path $skills | Out-Null

if (Test-Path $destino) {
    $item = Get-Item $destino -Force
    if ($item.LinkType) {
        Write-Host "Já existe um link em $destino -> $($item.Target). Removendo pra recriar."
        $item.Delete()
    } else {
        $bkp = "$destino.bkp-$(Get-Date -Format yyyyMMdd-HHmmss)"
        Write-Host "Pasta antiga encontrada. Movendo para $bkp"
        Move-Item $destino $bkp
    }
}

New-Item -ItemType Junction -Path $destino -Target $origem | Out-Null
Write-Host "OK: $destino -> $origem"
