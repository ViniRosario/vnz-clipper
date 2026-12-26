"""BUSCAR: lista os vídeos das fontes do preset, guarda no banco e diz quais são os novos e os melhores do acervo.

Fontes: canais (YouTube e clipes da Twitch), links soltos e pastas do PC. Os links e os arquivos das pastas sempre
contam como "novo" (você pôs lá de propósito). Tudo pelo yt-dlp, sem chave de API e sem baixar vídeo. A lista traz as
views de todos; likes, comentários e heatmap só abrindo cada um (~5 s), então a cada rodada abre mais alguns dos mais
vistos e guarda. Arquivo de pasta é reconhecido pelo conteúdo (hash): o mesmo vídeo em duas pastas entra uma vez.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from .banco import Banco, id_da_url, na_vez

AMBIENTE = Path.home() / "vnz-cortes" / "ambiente" / "Scripts"      # o yt-dlp da skill
CAMPOS = "%(.{id,title,view_count,duration,timestamp,live_status,url})j"
DUR_MIN = {"live": 180, "video": 180, "clipe": 15, "link": 60, "arquivo": 60, "short": 1}
EXTENSOES = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
SEMPRE_NOVO = ("link", "arquivo")           # você pôs lá de propósito: não importa a data
COPIANDO_S = 60                             # arquivo mexido há menos que isso ainda pode estar sendo copiado
CLIPES = 300                                # quantos clipes da Twitch listar (os mais vistos)
FORA = re.compile(r"videoclipe|clipe oficial|official (music )?video|trailer|teaser", re.I)     # música e propaganda
BLOQUEADO = re.compile(r"confirm your age|age.restricted|members.only|join this channel|private video|"
                       r"video unavailable|has been removed|available in your country|no longer available", re.I)
TEMPORARIO = re.compile(r"not a bot|HTTP Error 429|too many requests|rate.limit|try again later|"
                        r"getaddrinfo|timed out|connection (reset|aborted|refused)", re.I)

Ytdlp = Callable[[list], tuple]             # recebe os argumentos, devolve (código, saída, erro)


def ytdlp(args: list) -> tuple[int, str, str]:
    cmd = [str(AMBIENTE / "python.exe"), "-m", "yt_dlp", "--no-warnings"]
    if (AMBIENTE / "deno.exe").exists():
        cmd += ["--js-runtimes", f"deno:{AMBIENTE / 'deno.exe'}"]
    r = subprocess.run(cmd + args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                       env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, r.stdout, r.stderr


def _erro(texto: str) -> str:
    linhas = [x for x in (texto or "").strip().splitlines() if x.strip()]
    return (linhas[-1] if linhas else "o yt-dlp não respondeu nada")[:250]


def _abas(canal: str, curto: bool = False) -> list[tuple[str, str, list]]:
    canal = canal.rstrip("/")
    if "twitch.tv" in canal:
        return [("clipe", f"{canal}/clips?filter=clips&range=all", ["--playlist-end", str(CLIPES)])]
    # sem lang=pt aqui: com os títulos em português o yt-dlp lê "2,9 mi de visualizações" como 29 e perde a data
    datas = ["--extractor-args", "youtubetab:approximate_date"]
    if curto:                                   # memes: Shorts e vídeos curtos; live não serve
        return [("short", f"{canal}/shorts", datas), ("video", f"{canal}/videos", datas)]
    return [("live", f"{canal}/streams", datas), ("video", f"{canal}/videos", datas)]


def eh_curto(cfg: dict | None) -> bool:
    return bool(cfg) and cfg.get("tratamento") == "curto"


def cabe(dur: float, tipo: str, cfg: dict | None = None) -> bool:
    """No tratamento curto o vídeo vai inteiro: precisa estar entre duracao_min e duracao_max do preset (a lista
    do Shorts às vezes vem sem duração: aí deixa passar e a skill confere). No longo, um mínimo por tipo."""
    if eh_curto(cfg):
        return not dur and tipo == "short" or cfg["duracao_min"] <= dur <= cfg["duracao_max"]
    return dur >= DUR_MIN[tipo]


def ffprobe() -> str:
    """O ffprobe que a skill instalou (static_ffmpeg); se não achar, o do sistema."""
    da_skill = AMBIENTE.parent / "Lib" / "site-packages" / "static_ffmpeg" / "bin" / "win32" / "ffprobe.exe"
    return str(da_skill) if da_skill.exists() else (shutil.which("ffprobe") or "ffprobe")


def duracao_arquivo(arq: Path) -> float:
    r = subprocess.run([ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(arq)],
                       capture_output=True, text=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def id_arquivo(arq: Path) -> str:
    """Pelo conteúdo (tamanho + começo + fim), não pelo nome: renomear ou copiar pra outra pasta não duplica."""
    h = hashlib.sha1(str(arq.stat().st_size).encode())
    with open(arq, "rb") as f:
        h.update(f.read(1 << 20))
        if arq.stat().st_size > 2 << 20:
            f.seek(-(1 << 20), os.SEEK_END)
            h.update(f.read(1 << 20))
    return f"arq-{h.hexdigest()[:16]}"


def listar_pastas(pastas: list[str], banco: Banco, log, duracao=None, cfg: dict | None = None) -> list[dict]:
    """Vídeos novos das pastas monitoradas. Os já conhecidos (mesmo conteúdo) ficam de fora."""
    duracao = duracao or duracao_arquivo
    out = {}
    for pasta in pastas:
        p = Path(os.path.expandvars(pasta)).expanduser()
        if not p.is_dir():
            log(f"a pasta {pasta} não existe (ou o HD não está ligado): pulei")
            continue
        for arq in sorted(p.rglob("*")):
            if arq.suffix.lower() not in EXTENSOES or not arq.is_file():
                continue
            if time.time() - arq.stat().st_mtime < COPIANDO_S:
                continue
            try:
                vid = id_arquivo(arq)
            except OSError:
                continue
            if vid in out or banco.video(vid):
                continue
            out[vid] = {"id": vid, "tipo": "arquivo", "url": str(arq.resolve()), "titulo": arq.stem, "views": 0,
                        "duracao": duracao(arq), "publicado": datetime.fromtimestamp(arq.stat().st_mtime).date().isoformat()}
    return [v for v in out.values() if cabe(v["duracao"], "arquivo", cfg)]


def listar_links(links: list[str], banco: Banco, log, rodar: Ytdlp, cfg: dict | None = None) -> list[dict]:
    """Links soltos que ainda não estão no banco (cada um é aberto uma vez só, pra saber título e duração)."""
    out = []
    for link in links:
        if banco.video(id_da_url(link)):
            continue
        codigo, saida, erro = rodar(["--dump-json", "--no-playlist", link])
        if codigo or not saida.strip():
            log(f"não consegui abrir o link {link}: {_erro(erro)}")
            continue
        i = json.loads(saida.splitlines()[0])
        if i.get("live_status") in ("is_live", "is_upcoming"):
            log(f"o link {link} ainda está ao vivo: tento de novo quando acabar")
            continue
        d = i.get("upload_date")
        out.append({"id": id_da_url(link), "tipo": "link", "url": link, "titulo": (i.get("title") or "").strip(),
                    "views": i.get("view_count") or 0, "duracao": i.get("duration") or 0,
                    "publicado": f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else None})
    return [v for v in out if cabe(v["duracao"], "link", cfg)]


def listar(canais: list[str], log, rodar: Ytdlp, cfg: dict | None = None) -> list[dict]:
    videos, erros = {}, []
    for canal in canais:
        for tipo, url, extra in _abas(canal, eh_curto(cfg)):
            codigo, saida, erro = rodar(["--flat-playlist", "--print", CAMPOS, *extra, url])
            linhas = [json.loads(x) for x in saida.splitlines() if x.startswith("{")]
            if codigo and not linhas:
                erros.append(_erro(erro))
                log(f"não consegui listar {url}: {erros[-1]}")
                continue
            for v in linhas:
                if v.get("live_status") in ("is_live", "is_upcoming", "post_live"):
                    continue
                if not cabe(v.get("duration") or 0, tipo, cfg) or FORA.search(v.get("title") or ""):
                    continue
                quando = v.get("timestamp")
                link = v.get("url") or f"https://www.youtube.com/watch?v={v['id']}"
                videos[id_da_url(link)] = {
                    "id": id_da_url(link), "tipo": tipo, "url": link, "titulo": (v.get("title") or "").strip(),
                    "views": v.get("view_count") or 0, "duracao": v.get("duration") or 0,
                    "publicado": datetime.fromtimestamp(quando, timezone.utc).date().isoformat() if quando else None}
    if not videos and erros:
        raise RuntimeError(f"não consegui listar nenhum canal: {erros[-1]}")
    return list(videos.values())


def _abrir(banco: Banco, v: dict, log, rodar: Ytdlp) -> bool:
    """Busca os detalhes do vídeo. False = o YouTube está recusando tudo agora: melhor parar de abrir."""
    codigo, saida, erro = rodar(["--dump-json", "--no-playlist", "--extractor-args", "youtube:lang=pt", v["url"]])
    if codigo:      # em português o motivo do erro também vem traduzido: pergunta de novo em inglês pra reconhecer
        codigo, saida, erro = rodar(["--dump-json", "--no-playlist", v["url"]])
    if codigo == 0 and saida.strip():
        i = json.loads(saida.splitlines()[0])
        d = i.get("upload_date")
        banco.salvar_detalhes(v["id"], titulo=i.get("title"), likes=i.get("like_count"),
                              comentarios=i.get("comment_count"), heatmap=i.get("heatmap"),
                              publicado=f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else None)
        return True
    if TEMPORARIO.search(erro):
        log(f"o YouTube está limitando (ou a internet caiu); abro o resto na próxima rodada ({_erro(erro)})")
        return False
    if BLOQUEADO.search(erro):
        banco.marcar(v["id"], "bloqueado", _erro(erro))
        log(f"pulei (pede login ou saiu do ar): {v['titulo']}")
    else:
        log(f"não consegui abrir {v['titulo']}: {_erro(erro)}")
    return True


def atualizar(cfg: dict, banco: Banco, hoje: date, log=print, rodar: Ytdlp = ytdlp,
              duracao=None, com_canais: bool = True) -> None:
    """com_canais=False (volta do worker fora da hora dos canais): só links e pastas, sem listar nem abrir vídeos
    dos canais (é o que demora e o que faz o YouTube limitar)."""
    preset = cfg.get("preset") or ""
    videos = listar(cfg["canais"], log, rodar, cfg) if cfg.get("canais") and com_canais else []
    soltos = (listar_links(cfg.get("links") or [], banco, log, rodar, cfg)
              + listar_pastas(cfg.get("pastas") or [], banco, log, duracao, cfg))
    if not videos and not soltos and not cfg.get("links") and not cfg.get("pastas") and not cfg.get("canais"):
        log("esse preset não tem nenhuma fonte (canais, links ou pastas)")
    banco.salvar_lista(videos + soltos, preset)
    if not com_canais:
        log("canais: fora da hora (só a cada buscar_cada_h)" + (f"; {len(soltos)} link(s)/arquivo(s) novo(s)"
                                                                 if soltos else ""))
        return
    log(f"{len(videos)} vídeos, lives e clipes na lista" + (f"; {len(soltos)} link(s)/arquivo(s) novo(s)" if soltos else ""))
    fechados = [v for v in novos(banco, cfg, hoje) if not v["aberto_em"]]
    fechados = [v for v in fechados if v["tipo"] not in SEMPRE_NOVO]      # esses já vieram com os detalhes
    fechados += [v for v in acervo(banco, cfg, hoje) if not v["aberto_em"] and v["tipo"] != "clipe"][:cfg["acervo_abrir"]]
    if fechados:
        log(f"abrindo {len(fechados)} vídeos pra pegar likes, comentários e momentos mais repetidos…")
    for v in fechados:
        if not _abrir(banco, v, log, rodar):
            break


def eh_novo(v: dict, cfg: dict, hoje: date) -> bool:
    if v["tipo"] in SEMPRE_NOVO:
        return True
    limite = (hoje - timedelta(days=cfg["dias_novo"])).isoformat()
    return (v["tipo"] != "clipe" or eh_curto(cfg)) and (v["publicado"] or "") >= limite


def da_fila(banco: Banco, cfg: dict) -> list[dict]:
    """Os vídeos ainda não processados deste preset que não estão esperando pra tentar de novo."""
    return [v for v in banco.videos("novo", cfg.get("preset") or None) if na_vez(v)]


def novos(banco: Banco, cfg: dict, hoje: date) -> list[dict]:
    """Links e arquivos das pastas primeiro (você pôs lá de propósito); depois os publicados há poucos dias, mais
    recente primeiro."""
    return sorted((v for v in da_fila(banco, cfg) if eh_novo(v, cfg, hoje)),
                  key=lambda v: (v["tipo"] in SEMPRE_NOVO, v["publicado"] or "", v["views"]), reverse=True)


def acervo(banco: Banco, cfg: dict, hoje: date) -> list[dict]:
    """O resto do canal, do melhor pro pior (chave 'pontos').

    Views viram posição dentro do tipo (0 a 60): uma live, um vídeo e um clipe da Twitch têm públicos de tamanhos
    muito diferentes. Somam: likes e comentários por view (até 20), ter heatmap (10) e bater com o tema (40).
    """
    todos = da_fila(banco, cfg)
    temas = [t.strip().lower() for t in cfg["tema"].split(",") if t.strip()]
    por_tipo: dict[str, list[int]] = {}
    for v in todos:
        por_tipo.setdefault(v["tipo"], []).append(v["views"])
    out = []
    for v in todos:
        if eh_novo(v, cfg, hoje):
            continue
        grupo, views = por_tipo[v["tipo"]], max(1, v["views"])
        pontos = 60 * sum(1 for x in grupo if x <= v["views"]) / len(grupo)
        if v["tipo"] == "clipe":
            pontos += 20            # não tem likes nem heatmap, mas já é o pico recortado por quem assistiu
        else:
            pontos += min(15, 100 * (v["likes"] or 0) / views) + min(5, 1000 * (v["comentarios"] or 0) / views)
            pontos += 10 if v["heatmap"] else 0
        if any(t in v["titulo"].lower() for t in temas):
            pontos += 40
        out.append({**v, "pontos": round(pontos, 1)})
    return sorted(out, key=lambda v: -v["pontos"])
