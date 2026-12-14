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
import threading
import time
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

from vnz_postador import acoes, auto, buffer  # noqa: E402
from vnz_postador.corte import Corte  # noqa: E402

import escolha_ia  # noqa: E402
from tarefas import TAREFAS, VNZ_CMD, ErroSkill, Tarefa, enfileirar, rodar_skill  # noqa: E402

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
    regras = auto.ler_regras()
    return {"pasta": str(pasta()), "hoje": date.today().isoformat(), "skill": VNZ_CMD.exists(),
            "claude": escolha_ia.achar_claude() is not None,
            "buffer": bool(os.getenv("BUFFER_ACCESS_TOKEN", "").strip()),
            "horarios": regras["horarios"], "auto": regras["automatico"]}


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
    if orig.status != "aguardando":   # 2º clique / outra aba: não monta a mesma live duas vezes ao mesmo tempo
        raise HTTPException(409, "Esses momentos já foram mandados pra montagem. Acompanhe na lista de tarefas.")
    nome = orig.resultado["nome"]
    orig.status, orig.etapa = "ok", f"{len(p.momentos)} corte(s) mandados pra montagem"
    estilo = "classico" if p.estilo == "classico" else "tweet"
    return enfileirar(Tarefa("fazer", f"{len(p.momentos)} corte(s): {orig.titulo}"),
                      _montar(nome, orig.titulo, p.momentos, estilo)).resumo()


def _montar(nome: str, live: str, momentos: list[dict], estilo: str, so: str = ""):
    """Tarefa que roda o fazer. Se o download de algum trecho falhar (o YouTube às vezes recusa), os outros cortes
    saem e a tarefa guarda quais faltaram pro botão "Refazer os que faltaram"."""

    def trabalho(t: Tarefa):
        t.etapa = "montando os cortes"
        t.resultado.update({"nome": nome, "live": live, "momentos": momentos, "estilo": estilo})
        # grava a lista na hora de rodar (não ao enfileirar): outra montagem da mesma live na fila não troca os números
        (TRABALHO / nome / "escolhidos.json").write_text(json.dumps(momentos, ensure_ascii=False, indent=2),
                                                        encoding="utf-8")
        try:
            rodar_skill(t, "fazer", nome, "--estilo", estilo, *(["--so", so] if so else []))
        except ErroSkill as e:
            m = re.search(r"--so ([\d,]+)", e.saida)
            if e.codigo != 4 or not m:
                raise
            t.resultado["faltaram"] = m.group(1)
            n = len(m.group(1).split(","))
            raise RuntimeError(f"{n} corte(s) não baixaram (o YouTube recusou o trecho); os outros estão prontos. "
                               "Espere uns minutos e clique em \"Refazer os que faltaram\".") from None
        t.etapa = "pronto"

    return trabalho


@app.post("/api/tarefas/{tid}/refazer")
def refazer(tid: int):
    """Monta só os cortes que faltaram numa montagem (fazer --so), sem repetir os que já saíram."""
    orig = TAREFAS.get(tid)
    r = orig.resultado if orig else {}
    if not r.get("faltaram"):
        raise HTTPException(404, "Essa tarefa não tem corte faltando.")
    if r.get("refeita"):
        raise HTTPException(409, "Já mandei refazer. Acompanhe na lista de tarefas.")
    r["refeita"] = True
    n = len(r["faltaram"].split(","))
    return enfileirar(Tarefa("fazer", f"refazer {n} corte(s): {r['live']}"),
                      _montar(r["nome"], r["live"], r["momentos"], r["estilo"], r["faltaram"])).resumo()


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
    """Os cortes pendentes do dia vão pros próximos horários livres, com as mesmas regras anti-spam do automático."""
    regras = auto.ler_regras()
    if p.horarios:
        regras["horarios"] = p.horarios
    dia = date.fromisoformat(p.dia)
    plano, sem_vaga = auto.planejar(regras=regras, dia=dia)
    if not plano and not sem_vaga:
        raise HTTPException(400, "Nada pendente nesse dia.")
    if not plano:
        raise HTTPException(400, f"Sem horário livre até daqui a {regras['dias_a_frente']} dia(s): "
                                 f"já tem {regras['max_por_dia']} post(s) por dia agendados. Tente amanhã.")

    def trabalho(t: Tarefa):
        plano, sem_vaga = auto.planejar(regras=regras, dia=dia)   # de novo: pode ter mudado enquanto esperava
        erros = auto.executar(plano, log=t.escrever)
        for v in sem_vaga:
            t.escrever(f"{v.name}: sem horário livre nos próximos dias, fica pra depois")
        if erros:
            raise RuntimeError("Falhou: " + "; ".join(erros))
        t.etapa = f"{len(plano)} agendado(s)" + (f", {len(sem_vaga)} sem vaga ainda" if sem_vaga else "")

    return enfileirar(Tarefa("postar", f"agendar os pendentes de {p.dia}"), trabalho, fila="postagem").resumo()


# =============================================================== postagem automática
# Com o app aberto, de 10 em 10 min: corte pronto (e revisado: passou a carência) vai pro próximo horário livre.
AUTO = {"ultima": None, "resultado": "", "erro": "", "pausado_ate": 0.0, "na_fila": False}
PAUSA_SE_ERRO = 3600     # o Buffer recusou: espera 1 h antes de tentar de novo (não fica reenviando vídeo)


def _rodar_auto(t: Tarefa):
    try:
        t.etapa = "agendando no Buffer"
        plano, sem_vaga = auto.planejar()
        erros = auto.executar(plano, log=t.escrever)
        AUTO["ultima"] = datetime.now(acoes.BAHIA).isoformat(timespec="minutes")
        if erros:
            AUTO["erro"], AUTO["pausado_ate"] = "; ".join(erros), time.time() + PAUSA_SE_ERRO
            raise RuntimeError("Falhou: " + "; ".join(erros))
        AUTO["erro"] = ""
        AUTO["resultado"] = f"{len(plano)} corte(s) agendado(s)" + (f", {len(sem_vaga)} esperando vaga" if sem_vaga else "")
        t.etapa = AUTO["resultado"]
    finally:
        AUTO["na_fila"] = False


def _enfileirar_auto(motivo: str) -> Tarefa | None:
    if AUTO["na_fila"]:
        return None
    AUTO["na_fila"] = True
    return enfileirar(Tarefa("postar", motivo), _rodar_auto, fila="postagem")


def _piloto():
    time.sleep(60)
    while True:
        try:
            regras = auto.ler_regras()
            if regras["automatico"] and time.time() >= AUTO["pausado_ate"] and auto.planejar(regras=regras)[0]:
                _enfileirar_auto("postagem automática")
        except Exception as e:  # pasta fora do ar, postagem.json quebrado...: mostra no app e tenta na próxima
            AUTO["erro"] = f"{e.__class__.__name__}: {e}"
        time.sleep(600)


threading.Thread(target=_piloto, daemon=True).start()


def _item(v: Path) -> dict:
    return {"dia": v.parent.name, "arquivo": v.name}


@app.get("/api/auto")
def ver_auto():
    regras = auto.ler_regras()
    plano, sem_vaga = auto.planejar(regras=regras)
    pausa = datetime.fromtimestamp(AUTO["pausado_ate"], acoes.BAHIA).isoformat(timespec="minutes") \
        if AUTO["pausado_ate"] > time.time() else None
    return {"regras": regras, "estado": {**AUTO, "pausado_ate": pausa}, "aviso": auto.aviso(regras),
            "plano": [{**_item(i["video"]), "quando": {r: f"{q:%d/%m %H:%M}" for r, q in i["quando"].items()}}
                      for i in plano],
            "sem_vaga": [_item(v) for v in sem_vaga]}


@app.put("/api/auto")
def salvar_auto(novas: dict):
    if novas.get("automatico") and not os.getenv("BUFFER_ACCESS_TOKEN", "").strip():
        raise HTTPException(400, "Falta a chave do Buffer (BUFFER_ACCESS_TOKEN no .env) pra postar sozinho.")
    try:
        return auto.salvar_regras(novas)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/auto/agora")
def auto_agora():
    """Roda a fila agora (mesmo com o automático desligado) e tira a pausa de erro."""
    if not auto.planejar()[0]:
        raise HTTPException(400, "Nada pra agendar agora: a fila está vazia ou sem horário livre.")
    AUTO["pausado_ate"] = 0.0
    t = _enfileirar_auto("agendar a fila agora")
    if not t:
        raise HTTPException(409, "Já tem uma postagem automática na fila.")
    return t.resumo()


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
