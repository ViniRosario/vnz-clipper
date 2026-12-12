"""Postador do VNZ Cortes: agenda os cortes da skill no TikTok, Instagram e YouTube pelo Buffer.

  python -m vnz_postador canais                      confere a chave e mostra os canais conectados no Buffer
  python -m vnz_postador agendar [--dia AAAA-MM-DD] [--simular]   agenda os cortes do dia (padrão 12h, 18h, 21h)
  python -m vnz_postador postar VIDEO.mp4 [--quando "AAAA-MM-DD HH:MM"]   um vídeo só (sem --quando: agora)
  python -m vnz_postador status                      situação dos posts agendados (agendado / publicado / erro)
"""
import argparse
import os
import sys
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

from . import acoes, buffer
from .corte import Corte

RAIZ = Path(__file__).resolve().parents[2]


def mostrar(res: dict) -> bool:
    for nome, r in res.items():
        print(f"   {nome}: {r}")
    return not any(r.startswith("ERRO") for r in res.values())


def cmd_canais(_a) -> None:
    print("Organização:", buffer.organizacao_id())
    for c in buffer.canais():
        avisos = (" [DESCONECTADO]" if c.get("isDisconnected") else "") + (" [fila pausada]" if c.get("isQueuePaused") else "")
        print(f"  {c['service']:<10} {c.get('displayName') or c.get('name')}  id={c['id']}{avisos}")
    faltando = [s for s in acoes.REDES if not any(str(c["service"]).lower() == s for c in buffer.canais())]
    if faltando:
        print("Falta conectar no Buffer:", ", ".join(faltando))


def cmd_postar(a) -> None:
    quando = datetime.strptime(a.quando, "%Y-%m-%d %H:%M").replace(tzinfo=acoes.BAHIA) if a.quando else None
    print(Path(a.video).name)
    sys.exit(0 if mostrar(acoes.postar_em_todas(Path(a.video), quando, a.redes.split(","))) else 1)


def cmd_agendar(a) -> None:
    dia = date.fromisoformat(a.dia) if a.dia else date.today()
    plano = acoes.planejar_dia(dia, a.horarios, a.redes.split(","))
    if not plano:
        print(f"Nada pendente em {acoes.pasta_cortes() / dia.isoformat()}.")
        return
    ok = True
    for item in plano:
        video, quando = item["video"], item["quando"]
        if quando is None:
            print(f"{video.name}: sem horário livre nesse dia (use --dia de amanhã ou postar --quando).")
            ok = False
            continue
        print(f"{video.name} -> {quando:%d/%m %H:%M}")
        if a.simular:
            c = Corte.do_arquivo(video)
            print(f"   YouTube: {c.titulo}\n   TikTok/Reels: {c.legenda}")
            continue
        ok &= mostrar(acoes.postar_em_todas(video, quando, a.redes.split(",")))
    sys.exit(0 if ok else 1)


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
    s = sub.add_parser("agendar")
    s.add_argument("--dia", help="AAAA-MM-DD (padrão: hoje)")
    s.add_argument("--horarios", default=os.getenv("HORARIOS_POSTAGEM", acoes.HORARIOS_PADRAO))
    s.add_argument("--redes", default="tiktok,instagram,youtube")
    s.add_argument("--simular", action="store_true", help="só mostra o que seria agendado, sem postar")
    s.set_defaults(f=cmd_agendar)
    sub.add_parser("status").set_defaults(f=cmd_status)
    a = p.parse_args()
    try:
        a.f(a)
    except (buffer.ErroBuffer, RuntimeError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
