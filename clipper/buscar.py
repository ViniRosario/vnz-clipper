"""BUSCAR: lista os vídeos dos canais, guarda no banco e diz quais são os novos e os melhores do acervo.

Tudo pelo yt-dlp, sem chave de API e sem baixar vídeo. A lista traz as views de todos; likes, comentários e heatmap
só abrindo cada um (~5 s), então a cada rodada abre mais alguns dos mais vistos e guarda.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from .banco import Banco, id_da_url

AMBIENTE = Path.home() / "vnz-cortes" / "ambiente" / "Scripts"      # o yt-dlp da skill
CAMPOS = "%(.{id,title,view_count,duration,timestamp,live_status,url})j"
DUR_MIN = {"live": 180, "video": 180, "clipe": 15}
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


def _abas(canal: str) -> list[tuple[str, str, list]]:
    canal = canal.rstrip("/")
    if "twitch.tv" in canal:
        return [("clipe", f"{canal}/clips?filter=clips&range=all", ["--playlist-end", str(CLIPES)])]
    # sem lang=pt aqui: com os títulos em português o yt-dlp lê "2,9 mi de visualizações" como 29 e perde a data
    datas = ["--extractor-args", "youtubetab:approximate_date"]
    return [("live", f"{canal}/streams", datas), ("video", f"{canal}/videos", datas)]


def listar(canais: list[str], log, rodar: Ytdlp) -> list[dict]:
    videos, erros = {}, []
    for canal in canais:
        for tipo, url, extra in _abas(canal):
            codigo, saida, erro = rodar(["--flat-playlist", "--print", CAMPOS, *extra, url])
            linhas = [json.loads(x) for x in saida.splitlines() if x.startswith("{")]
            if codigo and not linhas:
                erros.append(_erro(erro))
                log(f"não consegui listar {url}: {erros[-1]}")
                continue
            for v in linhas:
                if v.get("live_status") in ("is_live", "is_upcoming", "post_live"):
                    continue
                if (v.get("duration") or 0) < DUR_MIN[tipo] or FORA.search(v.get("title") or ""):
                    continue
                quando = v.get("timestamp")
                link = v.get("url") or f"https://www.youtube.com/watch?v={v['id']}"
                videos[id_da_url(link)] = {
                    "id": id_da_url(link), "tipo": tipo, "url": link, "titulo": (v.get("title") or "").strip(),
                    "views": v.get("view_count") or 0, "duracao": v["duration"],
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


def atualizar(cfg: dict, banco: Banco, hoje: date, log=print, rodar: Ytdlp = ytdlp) -> None:
    videos = listar(cfg["canais"], log, rodar)
    banco.salvar_lista(videos)
    log(f"{len(videos)} vídeos, lives e clipes na lista")
    fechados = [v for v in novos(banco, cfg, hoje) if not v["aberto_em"]]
    fechados += [v for v in acervo(banco, cfg, hoje) if not v["aberto_em"] and v["tipo"] != "clipe"][:cfg["acervo_abrir"]]
    if fechados:
        log(f"abrindo {len(fechados)} vídeos pra pegar likes, comentários e momentos mais repetidos…")
    for v in fechados:
        if not _abrir(banco, v, log, rodar):
            break


def eh_novo(v: dict, cfg: dict, hoje: date) -> bool:
    limite = (hoje - timedelta(days=cfg["dias_novo"])).isoformat()
    return v["tipo"] != "clipe" and (v["publicado"] or "") >= limite


def novos(banco: Banco, cfg: dict, hoje: date) -> list[dict]:
    """Publicados há poucos dias e ainda não processados, mais recente primeiro."""
    return sorted((v for v in banco.videos("novo") if eh_novo(v, cfg, hoje)),
                  key=lambda v: (v["publicado"], v["views"]), reverse=True)


def acervo(banco: Banco, cfg: dict, hoje: date) -> list[dict]:
    """O resto do canal, do melhor pro pior (chave 'pontos').

    Views viram posição dentro do tipo (0 a 60): uma live, um vídeo e um clipe da Twitch têm públicos de tamanhos
    muito diferentes. Somam: likes e comentários por view (até 20), ter heatmap (10) e bater com o tema (40).
    """
    todos = banco.videos("novo")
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
