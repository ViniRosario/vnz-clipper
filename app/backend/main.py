"""API local do VNZ Clipper + interface. Rodar com app\\abrir.cmd (ou: uvicorn main:app, dentro de app/backend).

Só escuta em 127.0.0.1: o app é pra usar no próprio PC.
"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")
sys.path.insert(0, str(RAIZ / "postador"))

from vnz_postador import acoes, buffer  # noqa: E402
from vnz_postador.corte import Corte  # noqa: E402

import escolha_ia  # noqa: E402
from tarefas import TAREFAS, VNZ_CMD, Tarefa, enfileirar, rodar_skill  # noqa: E402

TRABALHO = Path.home() / "vnz-cortes" / "trabalho"
FRONT = RAIZ / "app" / "frontend"
CAMPOS_HIST = ["views_tiktok", "views_shorts", "views_reels", "retencao_%", "ig_taxa_pulo", "ig_compartilhamentos",
               "tt_pct_completo", "tt_origem_paravoce", "yt_visualizado_vs_deslizado", "yt_views_engajadas", "obs"]

app = FastAPI(title="VNZ Clipper")


def pasta() -> Path:
    return acoes.pasta_cortes()


def arquivo_corte(dia: str, arquivo: str) -> Path:
    """Caminho do .mp4 dentro da pasta dos cortes (barra nome com '..' ou barra)."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia) or "/" in arquivo or "\\" in arquivo or ".." in arquivo:
        raise HTTPException(400, "caminho inválido")
    p = pasta() / dia / arquivo
    if not p.exists():
        raise HTTPException(404, "corte não encontrado")
    return p


# =============================================================== estado geral
@app.get("/api/estado")
def estado():
    return {"pasta": str(pasta()), "hoje": date.today().isoformat(), "skill": VNZ_CMD.exists(),
            "claude": escolha_ia.achar_claude() is not None,
            "buffer": bool(os.getenv("BUFFER_ACCESS_TOKEN", "").strip()),
            "horarios": os.getenv("HORARIOS_POSTAGEM", acoes.HORARIOS_PADRAO)}


# =============================================================== novo corte
@app.get("/api/buscar")
async def buscar(termo: str = ""):
    args = ["cmd", "/c", str(VNZ_CMD), "buscar", "--json", "--quantas", "10"] + (["--termo", termo] if termo else [])
    r = await run_in_threadpool(subprocess.run, args, capture_output=True, timeout=180,
                                env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    saida = r.stdout.decode("utf-8", errors="replace")
    ini = saida.find("[")
    if r.returncode != 0 or ini < 0:
        raise HTTPException(502, "A busca falhou: " + saida.strip()[-300:])
    return json.loads(saida[ini:])


class PedidoNovo(BaseModel):
    link: str
    quantos: int = 3


@app.post("/api/novo")
def novo(p: PedidoNovo):
    if not re.match(r"https?://", p.link.strip()):
        raise HTTPException(400, "Cole o link completo do vídeo (https://...)")
    quantos = max(1, min(6, p.quantos))

    def trabalho(t: Tarefa):
        t.etapa = "baixando e transcrevendo"
        saida = rodar_skill(t, "preparar", p.link.strip())
        m = re.search(r"trabalho[\\/]([^\\/\r\n]+)[\\/]candidatos\.txt", saida)
        if not m:
            raise RuntimeError("Não achei a pasta de trabalho na saída do preparar.")
        nome = m.group(1)
        t.resultado["nome"] = nome
        info = json.loads((TRABALHO / nome / "info.json").read_text(encoding="utf-8"))
        t.titulo = info.get("titulo") or info.get("title") or t.titulo
        t.etapa = "o Claude está escolhendo os momentos"
        t.progresso = None
        momentos = escolha_ia.escolher_momentos(TRABALHO / nome, quantos, pasta(), log=t.escrever)
        t.resultado.update({"momentos": momentos, "quantos": quantos, "url": info.get("url")})
        t.etapa = "escolha os momentos"
        t.status = "aguardando"

    return enfileirar(Tarefa("novo", p.link.strip()), trabalho).resumo()


class PedidoFazer(BaseModel):
    momentos: list[dict]
    estilo: str = "tweet"


@app.post("/api/tarefas/{tid}/fazer")
def fazer(tid: int, p: PedidoFazer):
    orig = TAREFAS.get(tid)
    if not orig or "nome" not in orig.resultado:
        raise HTTPException(404, "tarefa não encontrada")
    if not p.momentos:
        raise HTTPException(400, "Escolha pelo menos um momento.")
    nome = orig.resultado["nome"]
    (TRABALHO / nome / "escolhidos.json").write_text(json.dumps(p.momentos, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
    orig.status, orig.etapa = "ok", f"{len(p.momentos)} corte(s) mandados pra montagem"

    def trabalho(t: Tarefa):
        t.etapa = "montando os cortes"
        rodar_skill(t, "fazer", nome, "--estilo", "tweet" if p.estilo != "classico" else "classico")
        t.etapa = "pronto"

    return enfileirar(Tarefa("fazer", f"{len(p.momentos)} corte(s): {orig.titulo}"), trabalho).resumo()


@app.get("/api/tarefas")
def listar_tarefas():
    return [t.resumo() for t in sorted(TAREFAS.values(), key=lambda t: -t.id)[:30]]


@app.get("/api/tarefas/{tid}")
def ver_tarefa(tid: int):
    t = TAREFAS.get(tid)
    if not t:
        raise HTTPException(404, "tarefa não encontrada")
    return t.resumo(com_log=True)


# =============================================================== cortes
@app.get("/api/dias")
def dias():
    if not pasta().exists():
        return []
    return sorted((p.name for p in pasta().iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)),
                  reverse=True)


@app.get("/api/cortes")
def cortes(dia: str):
    d = pasta() / dia
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia) or not d.exists():
        return []
    reg = acoes.ler_registro()
    out = []
    for mp4 in sorted(d.glob("*.mp4")):
        if mp4.stem.endswith("_ig"):     # versão do Instagram: vai junto com o corte principal
            continue
        c = Corte.do_arquivo(mp4)
        out.append({"dia": dia, "arquivo": mp4.name, "titulo": c.titulo, "legenda": c.legenda,
                    "pergunta": c.pergunta, "hashtags": " ".join(c.hashtags), "rodape": c.rodape,
                    "mb": round(mp4.stat().st_size / 1e6, 1), "postado": reg.get(acoes.chave(mp4), {}),
                    "arquivo_ig": c.video_ig.name if c.video_ig else ""})
    return out


@app.get("/midia/{dia}/{arquivo}")
def midia(dia: str, arquivo: str):
    return FileResponse(arquivo_corte(dia, arquivo), media_type="video/mp4")


class Textos(BaseModel):
    titulo: str
    legenda: str
    pergunta: str = ""
    hashtags: str = ""


@app.put("/api/cortes/{dia}/{arquivo}")
def salvar_textos(dia: str, arquivo: str, t: Textos):
    mp4 = arquivo_corte(dia, arquivo)
    c = Corte.do_arquivo(mp4)
    tags = " ".join(re.findall(r"#\w+", t.hashtags))
    txt = mp4.with_suffix(".txt")
    antigo = txt.read_text(encoding="utf-8-sig") if txt.exists() else ""
    topo = antigo.split("TÍTULO (YouTube", 1)[0] if "TÍTULO (YouTube" in antigo else ""   # bloco ARQUIVOS
    txt.write_text(
        f"{topo}TÍTULO (YouTube Shorts, até 100 letras):\n{t.titulo.strip()[:100]}\n\n"
        f"LEGENDA (TikTok / Reels):\n{t.legenda.strip()}\n\n"
        f"PERGUNTA PRA FIXAR NOS COMENTÁRIOS:\n{t.pergunta.strip()}\n\n"
        f"HASHTAGS:\n{tags}\n\n{c.rodape}\n", encoding="utf-8")
    return {"ok": True}


@app.post("/api/cortes/{dia}/{arquivo}/descartar")
def descartar(dia: str, arquivo: str):
    """Não apaga: move .mp4 e .txt pra pasta 'descartados' (dá pra recuperar)."""
    mp4 = arquivo_corte(dia, arquivo)
    if acoes.ler_registro().get(acoes.chave(mp4)):
        raise HTTPException(400, "Esse corte já foi postado/agendado.")
    destino = pasta() / "descartados" / dia
    destino.mkdir(parents=True, exist_ok=True)
    for arq in (mp4, mp4.with_suffix(".txt"), mp4.with_name(mp4.stem + "_ig.mp4")):
        if arq.exists():
            shutil.move(str(arq), str(destino / arq.name))
    return {"ok": True}


# =============================================================== postar / agendar
class PedidoPostar(BaseModel):
    dia: str
    arquivo: str
    quando: str | None = None      # "AAAA-MM-DDTHH:MM" no horário da Bahia; vazio = agora
    redes: list[str] = ["tiktok", "instagram", "youtube"]


@app.post("/api/postar")
def postar(p: PedidoPostar):
    mp4 = arquivo_corte(p.dia, p.arquivo)
    quando = datetime.fromisoformat(p.quando).replace(tzinfo=acoes.BAHIA) if p.quando else None

    def trabalho(t: Tarefa):
        t.etapa = "enviando pro Buffer"
        res = acoes.postar_em_todas(mp4, quando, [r for r in p.redes if r in acoes.REDES])
        for rede, r in res.items():
            t.escrever(f"{rede}: {r}")
        t.resultado["redes"] = res
        if any(r.startswith("ERRO") for r in res.values()):
            raise RuntimeError("; ".join(f"{k}: {v}" for k, v in res.items() if v.startswith("ERRO")))
        t.etapa = "agendado" if quando else "publicando em ~2 min"

    rotulo = f"{quando:%d/%m %H:%M}" if quando else "agora"
    return enfileirar(Tarefa("postar", f"{p.arquivo} ({rotulo})"), trabalho, fila="postagem").resumo()


class PedidoAgendarDia(BaseModel):
    dia: str
    horarios: str | None = None


@app.post("/api/agendar-dia")
def agendar_dia(p: PedidoAgendarDia):
    horarios = p.horarios or os.getenv("HORARIOS_POSTAGEM", acoes.HORARIOS_PADRAO)
    plano = acoes.planejar_dia(date.fromisoformat(p.dia), horarios)
    if not plano:
        raise HTTPException(400, "Nada pendente nesse dia.")

    def trabalho(t: Tarefa):
        erros = []
        for i, item in enumerate(plano, 1):
            video, quando = item["video"], item["quando"]
            t.etapa = f"{i}/{len(plano)}: {video.name}"
            if quando is None:
                t.escrever(f"{video.name}: sem horário livre nesse dia")
                erros.append(video.name)
                continue
            t.escrever(f"{video.name} -> {quando:%d/%m %H:%M}")
            for rede, r in acoes.postar_em_todas(video, quando, list(acoes.REDES)).items():
                t.escrever(f"   {rede}: {r}")
                if r.startswith("ERRO"):
                    erros.append(f"{video.name} ({rede})")
        if erros:
            raise RuntimeError("Falhou: " + ", ".join(erros))
        t.etapa = "tudo agendado"

    return enfileirar(Tarefa("postar", f"agendar o dia {p.dia} ({horarios})"), trabalho, fila="postagem").resumo()


@app.get("/api/postagens")
async def postagens():
    try:
        return await run_in_threadpool(acoes.status, 30)
    except buffer.ErroBuffer as e:
        raise HTTPException(502, str(e))


# =============================================================== histórico
def _arq_hist() -> Path:
    return pasta() / "historico.csv"


def _ler_hist() -> tuple[list[str], list[dict]]:
    if not _arq_hist().exists():
        return [], []
    with open(_arq_hist(), encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f, delimiter=";")
        return list(r.fieldnames or []), list(r)


@app.get("/api/historico")
def historico():
    _, linhas = _ler_hist()
    reg = acoes.ler_registro()
    for l in linhas:
        l["postado"] = reg.get(f"{l.get('data')}/{l.get('arquivo')}", {})
    return list(reversed(linhas))


class Metrica(BaseModel):
    data: str
    arquivo: str
    campo: str
    valor: str


@app.put("/api/historico")
def salvar_metrica(m: Metrica):
    if m.campo not in CAMPOS_HIST:
        raise HTTPException(400, "campo inválido")
    campos, linhas = _ler_hist()
    alvo = next((l for l in linhas if l.get("data") == m.data and l.get("arquivo") == m.arquivo), None)
    if not alvo:
        raise HTTPException(404, "linha não encontrada")
    alvo[m.campo] = m.valor.strip()
    if m.campo not in campos:            # historico.csv antigo, sem as colunas novas
        campos.insert(campos.index("obs") if "obs" in campos else len(campos), m.campo)
    with open(_arq_hist(), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    return {"ok": True}


# =============================================================== interface
@app.get("/logo.png", include_in_schema=False)
def logo():
    return FileResponse(RAIZ / ".claude" / "skills" / "vnz-cortes" / "marca" / "logo.png", media_type="image/png")


app.mount("/", StaticFiles(directory=FRONT, html=True), name="front")
