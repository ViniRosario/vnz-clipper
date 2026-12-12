"""Ações do postador usadas pela linha de comando e pelo app: agendar, postar, registro e status."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import buffer
from .corte import Corte
from .redes import instagram_buffer, tiktok_buffer, youtube_buffer

REDES = {"tiktok": tiktok_buffer, "instagram": instagram_buffer, "youtube": youtube_buffer}
BAHIA = timezone(timedelta(hours=-3))   # horário da Bahia (sem horário de verão)
HORARIOS_PADRAO = "12:00,18:00,21:00"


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


def postar_em_todas(video: Path, quando: datetime | None, redes: list[str]) -> dict:
    """Agenda o vídeo em cada rede que ainda não tem. Devolve {rede: "ok id" | "já agendado" | "ERRO ..."}."""
    corte = Corte.do_arquivo(video)
    reg = ler_registro()
    feito = reg.setdefault(chave(video), {})
    res = {}
    for nome in redes:
        if nome in feito:
            res[nome] = f"já agendado antes ({feito[nome]['id']})"
            continue
        try:
            pid = REDES[nome].postar(corte, quando)
            feito[nome] = {"id": pid, "quando": (quando or datetime.now(BAHIA)).isoformat(timespec="minutes")}
            salvar_registro(reg)
            res[nome] = f"ok ({pid})"
        except Exception as e:  # uma rede falhar não impede as outras
            res[nome] = f"ERRO: {e}"
    return res


def planejar_dia(dia: date, horarios: str = HORARIOS_PADRAO, redes: list[str] | None = None) -> list[dict]:
    """Quais cortes do dia ainda faltam agendar e em qual horário livre cada um vai."""
    redes = redes or list(REDES)
    pasta = pasta_cortes() / dia.isoformat()
    videos = sorted(v for v in pasta.glob("*.mp4") if not v.stem.endswith("_ig")) if pasta.exists() else []
    reg = ler_registro()
    pendentes = [v for v in videos if not all(r in reg.get(chave(v), {}) for r in redes)]
    agora = datetime.now(BAHIA) + timedelta(minutes=10)
    slots = [datetime.combine(dia, datetime.strptime(h.strip(), "%H:%M").time(), BAHIA)
             for h in horarios.split(",") if h.strip()]
    usados = {datetime.fromisoformat(r["quando"]) for v in reg.values() for r in v.values()}
    livres = [h for h in slots if h > agora and h not in usados]
    plano = []
    for video in pendentes:
        quando = next((datetime.fromisoformat(r["quando"]) for r in reg.get(chave(video), {}).values()), None)
        if quando is None and livres:
            quando = livres.pop(0)
        plano.append({"video": video, "quando": quando})
    return plano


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
