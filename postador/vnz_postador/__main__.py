"""Postador do VNZ Cortes: agenda os cortes da skill no TikTok, Instagram e YouTube pelo Buffer.

  python -m vnz_postador canais                      confere a chave e mostra os canais conectados no Buffer
  python -m vnz_postador agendar [--dia AAAA-MM-DD] [--simular]   agenda os cortes do dia (padrão 12h, 18h, 21h)
  python -m vnz_postador postar VIDEO.mp4 [--quando "AAAA-MM-DD HH:MM"]   um vídeo só (sem --quando: agora)
  python -m vnz_postador status                      situação dos posts agendados (agendado / publicado / erro)
"""
import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

from . import buffer
from .corte import Corte
from .redes import instagram_buffer, tiktok_buffer, youtube_buffer

REDES = {"tiktok": tiktok_buffer, "instagram": instagram_buffer, "youtube": youtube_buffer}
BAHIA = timezone(timedelta(hours=-3))   # horário da Bahia (sem horário de verão)
RAIZ = Path(__file__).resolve().parents[2]


def pasta_cortes() -> Path:
    p = os.getenv("PASTA_CORTES", "").strip().strip('"')
    if not p:
        sys.exit("Falta PASTA_CORTES no .env.")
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


def postar_em_todas(video: Path, quando: datetime | None, redes: list[str]) -> bool:
    """Agenda o vídeo em cada rede que ainda não tem. Devolve True se tudo deu certo."""
    corte = Corte.do_arquivo(video)
    reg = ler_registro()
    feito = reg.setdefault(chave(video), {})
    ok = True
    for nome in redes:
        if nome in feito:
            print(f"   {nome}: já agendado antes ({feito[nome]['id']})")
            continue
        try:
            pid = REDES[nome].postar(corte, quando)
            feito[nome] = {"id": pid, "quando": (quando or datetime.now(BAHIA)).isoformat(timespec="minutes")}
            salvar_registro(reg)
            print(f"   {nome}: ok ({pid})")
        except Exception as e:  # uma rede falhar não impede as outras
            ok = False
            print(f"   {nome}: ERRO -> {e}")
    return ok


def cmd_canais(_a) -> None:
    print("Organização:", buffer.organizacao_id())
    for c in buffer.canais():
        avisos = (" [DESCONECTADO]" if c.get("isDisconnected") else "") + (" [fila pausada]" if c.get("isQueuePaused") else "")
        print(f"  {c['service']:<10} {c.get('displayName') or c.get('name')}  id={c['id']}{avisos}")
    faltando = [s for s in REDES if not any(str(c["service"]).lower() == s for c in buffer.canais())]
    if faltando:
        print("Falta conectar no Buffer:", ", ".join(faltando))


def cmd_postar(a) -> None:
    quando = datetime.strptime(a.quando, "%Y-%m-%d %H:%M").replace(tzinfo=BAHIA) if a.quando else None
    print(Path(a.video).name)
    sys.exit(0 if postar_em_todas(Path(a.video), quando, a.redes.split(",")) else 1)


def cmd_agendar(a) -> None:
    dia = date.fromisoformat(a.dia) if a.dia else date.today()
    pasta = pasta_cortes() / dia.isoformat()
    videos = sorted(pasta.glob("*.mp4")) if pasta.exists() else []
    if not videos:
        sys.exit(f"Nenhum corte em {pasta}")
    reg = ler_registro()
    redes = a.redes.split(",")
    pendentes = [v for v in videos if not all(r in reg.get(chave(v), {}) for r in redes)]
    agora = datetime.now(BAHIA) + timedelta(minutes=10)
    horarios = [datetime.combine(dia, datetime.strptime(h, "%H:%M").time(), BAHIA) for h in a.horarios.split(",")]
    usados = {datetime.fromisoformat(r["quando"]) for v in reg.values() for r in v.values()}
    livres = [h for h in horarios if h > agora and h not in usados]
    ok = True
    for video in pendentes:
        quando = next((datetime.fromisoformat(r["quando"]) for r in reg.get(chave(video), {}).values()), None)
        if quando is None:
            if not livres:
                print(f"{video.name}: sem horário livre hoje (use --dia de amanhã ou postar --quando).")
                ok = False
                continue
            quando = livres.pop(0)
        print(f"{video.name} -> {quando:%d/%m %H:%M}")
        if a.simular:
            c = Corte.do_arquivo(video)
            print(f"   YouTube: {c.titulo}\n   TikTok/Reels: {c.legenda}")
            continue
        ok &= postar_em_todas(video, quando, redes)
    if not pendentes:
        print("Tudo desse dia já está agendado.")
    sys.exit(0 if ok else 1)


def cmd_status(_a) -> None:
    reg = ler_registro()
    if not reg:
        print("Nada agendado ainda.")
    for video, redes in sorted(reg.items())[-15:]:
        print(video)
        for nome, r in redes.items():
            try:
                p = buffer.ver_post(r["id"])
                extra = p.get("externalLink") or ""
                print(f"   {nome:<10} {p['status']:<10} {r['quando']}  {extra}")
            except Exception as e:
                print(f"   {nome:<10} (não consegui consultar: {e})")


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
    s.add_argument("--horarios", default=os.getenv("HORARIOS_POSTAGEM", "12:00,18:00,21:00"))
    s.add_argument("--redes", default="tiktok,instagram,youtube")
    s.add_argument("--simular", action="store_true", help="só mostra o que seria agendado, sem postar")
    s.set_defaults(f=cmd_agendar)
    sub.add_parser("status").set_defaults(f=cmd_status)
    a = p.parse_args()
    try:
        a.f(a)
    except buffer.ErroBuffer as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
