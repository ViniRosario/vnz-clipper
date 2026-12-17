"""Ações do postador usadas pela linha de comando e pelo app: postar, registro e status (o plano de horários fica
em auto.py)."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clipper.trava import trava

from . import buffer
from .corte import Corte
from .redes import instagram_buffer, tiktok_buffer, youtube_buffer

REDES = {"tiktok": tiktok_buffer, "instagram": instagram_buffer, "youtube": youtube_buffer}
BAHIA = timezone(timedelta(hours=-3))   # horário da Bahia (sem horário de verão)
TRAVA = Path.home() / "vnz-cortes" / "postagem.lock"
ESPERA = 2 * 60 * 20                    # até 20 min (a trava tenta 2x por segundo): é o tempo de subir vários vídeos


def pasta_cortes() -> Path:
    p = os.getenv("PASTA_CORTES", "").strip().strip('"')
    if not p:
        raise RuntimeError("Falta PASTA_CORTES no .env.")
    return Path(p)


# ---- registro do que já foi agendado (postados.json na pasta dos cortes), pra nunca postar duas vezes
def _arq_registro() -> Path:
    return pasta_cortes() / "postados.json"


def ler_registro() -> dict:
    arq = _arq_registro()
    return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}


def salvar_registro(reg: dict) -> None:
    _arq_registro().write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


def chave(video: Path) -> str:
    return f"{video.parent.name}/{video.name}"


def trava_postagem():
    """Uma postagem por vez, entre app, terminal e rodada agendada: sem isto, dois pegavam o mesmo corte ou horário."""
    return trava(TRAVA, ESPERA, "tem outra postagem em andamento há mais de 20 min")


def postar_em_todas(video: Path, quando: datetime | dict | None, redes: list[str]) -> dict:
    with trava_postagem():
        return postar_sem_trava(video, quando, redes)


def postar_sem_trava(video: Path, quando: datetime | dict | None, redes: list[str]) -> dict:
    """Agenda o vídeo em cada rede que ainda não tem. quando: um horário pra todas, ou {rede: horário} (a postagem
    automática sorteia um minuto diferente por rede). Devolve {rede: "ok id" | "já agendado" | "ERRO ..."}."""
    corte = Corte.do_arquivo(video)
    reg = ler_registro()
    feito = reg.setdefault(chave(video), {})
    res = {}
    for nome in redes:
        if nome in feito:
            res[nome] = f"já agendado antes ({feito[nome]['id']})"
            continue
        q = quando.get(nome) if isinstance(quando, dict) else quando
        try:
            pid = REDES[nome].postar(corte, q)
            feito[nome] = {"id": pid, "quando": (q or datetime.now(BAHIA)).isoformat(timespec="minutes")}
            salvar_registro(reg)
            res[nome] = f"ok ({pid})"
        except Exception as e:  # uma rede falhar não impede as outras
            res[nome] = f"ERRO: {e}"
    return res


def status(ultimos: int = 15) -> list[dict]:
    """Situação no Buffer de cada post registrado: agendado / enviando / publicado / erro, com o link."""
    out = []
    for video, redes in sorted(ler_registro().items())[-ultimos:]:
        item = {"video": video, "redes": {}}
        for nome, r in redes.items():
            try:
                p = buffer.ver_post(r["id"])
                item["redes"][nome] = {"status": p["status"], "quando": r["quando"],
                                       "link": p.get("externalLink") or ""}
            except Exception as e:
                item["redes"][nome] = {"status": "?", "quando": r["quando"], "link": "", "erro": str(e)}
        out.append(item)
    return out
