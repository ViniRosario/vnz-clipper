"""Postador do VNZ Cortes: agenda os cortes da skill no TikTok, Instagram e YouTube pelo Buffer.

  python -m vnz_postador canais                      confere a chave e mostra os canais conectados no Buffer
  python -m vnz_postador auto [--simular]            agenda a fila (cortes prontos dos últimos dias) nos próximos
                                                     horários livres, com as regras anti-spam do config.yaml
  python -m vnz_postador agendar [--dia AAAA-MM-DD] [--simular]   o mesmo, só com os cortes de um dia
  python -m vnz_postador postar VIDEO.mp4 [--quando "AAAA-MM-DD HH:MM"]   um vídeo só (sem --quando: agora)
  python -m vnz_postador status                      situação dos posts agendados (agendado / publicado / erro)
  python -m vnz_postador youtube-login [--conta NOME]   login do Google pro YouTube direto (youtube_via: direto);
                                                     grava o refresh token no .env. Uma vez por canal.
"""
import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

from . import RAIZ, acoes, auto, buffer, youtube_api
from .corte import Corte
from .redes import youtube


def mostrar(res: dict) -> bool:
    for nome, r in res.items():
        print(f"   {nome}: {r}")
    return not any(r.startswith("ERRO") for r in res.values())


def cmd_canais(_a) -> None:
    print("Organização:", buffer.organizacao_id())
    for c in buffer.canais():
        avisos = (" [DESCONECTADO]" if c.get("isDisconnected") else "") + (" [fila pausada]" if c.get("isQueuePaused") else "")
        print(f"  {c['service']:<10} {c.get('displayName') or c.get('name')}  id={c['id']}{avisos}")
    faltando = [s for s in acoes.REDES if not any(str(c["service"]).lower() == s for c in buffer.canais())
                and not (s == "youtube" and youtube.via() == "direto")]
    if youtube.via() == "direto":
        print("YouTube: direto pela API do YouTube (youtube_via: direto), não pelo Buffer.")
    if faltando:
        print("Falta conectar no Buffer:", ", ".join(faltando))


def cmd_postar(a) -> None:
    quando = datetime.strptime(a.quando, "%Y-%m-%d %H:%M").replace(tzinfo=acoes.BAHIA) if a.quando else None
    print(Path(a.video).name)
    sys.exit(0 if mostrar(acoes.postar_em_todas(Path(a.video), quando, a.redes.split(","))) else 1)


def cmd_teste(a) -> None:
    quando = datetime.strptime(a.quando, "%Y-%m-%d %H:%M").replace(tzinfo=acoes.BAHIA) if a.quando else None
    print(f"{Path(a.video).name} -> teste em {a.conta}")
    sys.exit(0 if mostrar(acoes.postar_teste(Path(a.video), a.conta, a.redes.split(","), quando)) else 1)


def cmd_agendar(a) -> None:
    """agendar (um dia) e auto (a fila toda) usam o mesmo plano: próximos horários livres, regras anti-spam."""
    regras = auto.ler_regras()
    if getattr(a, "horarios", None):
        regras["horarios"] = a.horarios
    if getattr(a, "redes", None):
        regras["redes"] = [r for r in a.redes.split(",") if r in acoes.REDES]
    dia = (date.fromisoformat(a.dia) if a.dia else date.today()) if a.cmd == "agendar" else None
    if a.simular:
        (plano, sem_vaga), erros = auto.planejar(regras=regras, dia=dia), []
    else:
        plano, sem_vaga, erros = auto.agendar(regras=regras, dia=dia)
    if not plano and not sem_vaga:
        print("Nada pendente" + (f" em {acoes.pasta_cortes() / dia.isoformat()}." if dia else " na fila."))
        return
    for video in sem_vaga:
        print(f"{video.name}: sem horário livre até daqui a {regras['dias_a_frente']} dia(s); fica pra depois.")
    if a.simular:
        for item in plano:
            c = Corte.do_arquivo(item["video"])
            print(f"{item['video'].name}: " + ", ".join(f"{r} {t:%d/%m %H:%M}" for r, t in item["quando"].items()))
            print(f"   YouTube: {c.titulo}\n   TikTok/Reels: {c.legenda}")
    sys.exit(1 if erros else 0)


def cmd_youtube_login(a) -> None:
    canal = youtube_api.login(RAIZ / ".env", a.conta)
    print(f"Pronto: {youtube_api.nome_env(a.conta)} gravado no .env, canal {canal}.")
    if youtube.via() != "direto":
        print("Pra postar por ele, ponha youtube_via: direto no config.yaml.")


def cmd_status(_a) -> None:
    itens = acoes.status()
    if not itens:
        print("Nada agendado ainda.")
    for item in itens:
        print(item["video"])
        for nome, r in item["redes"].items():
            print(f"   {nome:<10} {r['status']:<10} {r['quando']}  {r.get('link') or r.get('erro', '')}")


def main() -> None:
    load_dotenv(RAIZ / ".env")
    p = argparse.ArgumentParser(prog="vnz_postador", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("canais").set_defaults(f=cmd_canais)
    s = sub.add_parser("postar")
    s.add_argument("video")
    s.add_argument("--quando", help='"AAAA-MM-DD HH:MM" no horário da Bahia')
    s.add_argument("--redes", default="tiktok,instagram,youtube")
    s.set_defaults(f=cmd_postar)
    s = sub.add_parser("teste", help="post de teste num canal separado (não conta como postado)")
    s.add_argument("video")
    s.add_argument("--conta", required=True, help="o canal de teste no Buffer (nome ou id)")
    s.add_argument("--quando", help='"AAAA-MM-DD HH:MM" no horário da Bahia (padrão: agora)')
    s.add_argument("--redes", default="youtube")
    s.set_defaults(f=cmd_teste)
    s = sub.add_parser("agendar")
    s.add_argument("--dia", help="AAAA-MM-DD (padrão: hoje)")
    s.add_argument("--horarios", help="ex.: 12:00,18:00,21:00 (padrão: o do config.yaml)")
    s.add_argument("--redes", help="ex.: tiktok,youtube (padrão: as do config.yaml)")
    s.add_argument("--simular", action="store_true", help="só mostra o que seria agendado, sem postar")
    s.set_defaults(f=cmd_agendar)
    s = sub.add_parser("auto")
    s.add_argument("--simular", action="store_true", help="só mostra o que seria agendado, sem postar")
    s.set_defaults(f=cmd_agendar, dia=None)
    sub.add_parser("status").set_defaults(f=cmd_status)
    s = sub.add_parser("youtube-login", help="login do Google pro YouTube direto (grava o token no .env)")
    s.add_argument("--conta", default="", help="a conta do preset (publicacao.contas.youtube); vazio = a padrão")
    s.set_defaults(f=cmd_youtube_login)
    a = p.parse_args()
    try:
        a.f(a)
    except (buffer.ErroBuffer, RuntimeError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
