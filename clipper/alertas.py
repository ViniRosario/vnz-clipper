"""Alertas da operação contínua: ficam em ~/vnz-cortes/alertas.json (o app mostra), aparecem como notificação do
Windows e, com ALERTA_WEBHOOK no .env, vão pra um webhook (Discord, Slack ou outro que aceite JSON).

O mesmo problema (mesma chave) não avisa de novo a cada volta: só depois de REPETIR_H horas, ou depois de ser
resolvido (resolver(chave), quando a etapa volta a dar certo) e acontecer de novo.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

ARQUIVO = Path.home() / "vnz-cortes" / "alertas.json"
REPETIR_H = 6
GUARDAR = 200

# notificação nativa do Windows pelo PowerShell (sem instalar nada). O texto vai por variável de ambiente, nunca
# colado no comando: assim nenhum título de vídeo vira código.
_TOAST = r"""
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(
    [Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
$null = $t.Item(0).AppendChild($x.CreateTextNode($env:VNZ_TITULO))
$null = $t.Item(1).AppendChild($x.CreateTextNode($env:VNZ_TEXTO))
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show(
    [Windows.UI.Notifications.ToastNotification]::new($x))
"""


def notificar_windows(titulo: str, texto: str) -> None:
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _TOAST], timeout=30,
                   capture_output=True, env={**os.environ, "VNZ_TITULO": titulo[:120], "VNZ_TEXTO": texto[:400]},
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def enviar_webhook(titulo: str, texto: str) -> None:
    url = os.getenv("ALERTA_WEBHOOK", "").strip()
    if not url:
        return
    import requests
    msg = f"**VNZ Clipper: {titulo}**\n{texto}"
    requests.post(url, json={"content": msg[:1900], "text": msg[:3000]}, timeout=15)   # Discord lê content, Slack text


def ler(arquivo: Path | None = None) -> list[dict]:
    try:
        return json.loads((arquivo or ARQUIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar(alertas: list[dict], arquivo: Path | None = None) -> None:
    arq = arquivo or ARQUIVO
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(alertas[-GUARDAR:], ensure_ascii=False, indent=2), encoding="utf-8")


def alertar(chave: str, titulo: str, texto: str, nivel: str = "erro", agora: datetime | None = None,
            arquivo: Path | None = None, notificar=None, webhook=None) -> bool:
    """Guarda e avisa. False se o mesmo problema já foi avisado há pouco (aí só conta mais uma vez)."""
    agora = agora or datetime.now()
    alertas = ler(arquivo)
    aberto = next((a for a in reversed(alertas) if a["chave"] == chave and not a.get("resolvido")), None)
    if aberto and agora - datetime.fromisoformat(aberto["ultimo"]) < timedelta(hours=REPETIR_H):
        aberto["vezes"] = aberto.get("vezes", 1) + 1
        aberto["texto"] = texto[:1000]
        _salvar(alertas, arquivo)
        return False
    if aberto:
        aberto["resolvido"] = True      # avisado de novo: o antigo dá lugar ao novo
    alertas.append({"id": f"{agora:%Y%m%d%H%M%S}-{len(alertas)}", "chave": chave, "titulo": titulo,
                    "texto": texto[:1000], "nivel": nivel, "quando": agora.isoformat(timespec="seconds"),
                    "ultimo": agora.isoformat(timespec="seconds"), "vezes": 1, "visto": False, "resolvido": False})
    _salvar(alertas, arquivo)
    for avisar in (notificar or notificar_windows, webhook or enviar_webhook):
        try:
            avisar(titulo, texto)
        except Exception:               # aviso que não sai não pode derrubar a volta
            pass
    return True


def resolver(chave: str, arquivo: Path | None = None) -> None:
    """O problema passou (a etapa deu certo): se acontecer de novo, avisa na hora."""
    alertas = ler(arquivo)
    mudou = False
    for a in alertas:
        if a["chave"] == chave and not a.get("resolvido"):
            a["resolvido"] = mudou = True
    if mudou:
        _salvar(alertas, arquivo)


def marcar_vistos(arquivo: Path | None = None) -> None:
    alertas = ler(arquivo)
    for a in alertas:
        a["visto"] = True
    _salvar(alertas, arquivo)


def abertos(arquivo: Path | None = None) -> list[dict]:
    """Os que ainda valem (não resolvidos), mais novo primeiro."""
    return [a for a in reversed(ler(arquivo)) if not a.get("resolvido")]
