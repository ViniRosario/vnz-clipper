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
from types import SimpleNamespace
from typing import Literal
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")
sys.path[:0] = [str(RAIZ), str(RAIZ / "postador")]

from vnz_postador import acoes, auto, buffer, metricas  # noqa: E402
from vnz_postador.corte import Corte  # noqa: E402
from clipper.trava import JaRodando  # noqa: E402

import escolha_ia  # noqa: E402
from clipper import alertas, auto as modo_auto, config, painel, presets  # noqa: E402
from clipper.banco import Banco  # noqa: E402
from tarefas import TAREFAS, VNZ_CMD, ErroSkill, Tarefa, enfileirar, rodar_comando, rodar_skill  # noqa: E402

TRABALHO = Path.home() / "vnz-cortes" / "trabalho"
FRONT = RAIZ / "app" / "frontend"
CAMPOS_HIST = ["views_tiktok", "views_shorts", "views_reels", "retencao_%", "ig_taxa_pulo", "ig_compartilhamentos",
               "tt_pct_completo", "tt_origem_paravoce", "yt_visualizado_vs_deslizado", "yt_views_engajadas", "obs"]

app = FastAPI(title="VNZ Clipper")


@app.middleware("http")
async def so_deste_app(req: Request, seguir):
    """Um site aberto no navegador consegue mandar pedidos pra 127.0.0.1: sem isto, poderia aprovar ou postar corte."""
    host = req.headers.get("host", "")
    origem = req.headers.get("origin")
    if urlsplit(f"//{host}").hostname not in ("127.0.0.1", "localhost") or (origem and urlsplit(origem).netloc != host):
        return JSONResponse({"detail": "pedido de fora do app"}, status_code=403)
    return await seguir(req)


@app.exception_handler(config.ErroConfig)
async def config_quebrada(_req: Request, e: config.ErroConfig):
    return JSONResponse({"detail": str(e)}, status_code=400)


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
VERSAO = 7      # sobe junto com o VERSAO do app.js quando a tela passa a depender de rota nova: diferente = reabrir


@app.get("/api/estado")
def estado():
    cfg, _ = _config()
    return {"versao": VERSAO, "pasta": str(pasta()), "hoje": date.today().isoformat(), "skill": VNZ_CMD.exists(),
            "claude": escolha_ia.achar_claude() is not None,
            "buffer": bool(os.getenv("BUFFER_ACCESS_TOKEN", "").strip()),
            "horarios": cfg["horarios_postagem"], "auto": cfg["postagem_automatica"], "modo": cfg["modo"],
            "pendentes": len(_pendentes(acoes.ler_registro()))}


# =============================================================== novo corte
def _preset_da_skill() -> list[str]:
    """--preset do vnz com o preset ativo (nome do canal, @, hashtags, canais). Sem preset: nada, vale o config.json."""
    cfg, _ = _config()
    return ["--preset", str(presets.gravar_para_skill(cfg))] if cfg.get("preset") else []


@app.get("/api/buscar")
async def buscar(termo: str = ""):
    args = (["cmd", "/c", str(VNZ_CMD), "buscar", "--json", "--quantas", "10"] + (["--termo", termo] if termo else [])
            + _preset_da_skill())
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
    quantos: int | None = None                  # None = automático: todos os momentos bons que o Claude achar
    tipo: Literal["live", "meme"] = "live"     # live: acha os melhores momentos. meme: o vídeo vai inteiro


MEME = {"duracao_min": 1, "duracao_max": 180, "altura_min": 0}     # meme que você manda: até 3 min (limite do Shorts)
NAO_SERVE = 3                                                     # código de saída do `curto` da skill


def _preset_meme() -> Path:
    """preset.json só com os limites do meme: o resto (nome do canal, @, hashtags) continua do config.json da skill."""
    arq = presets.CASA / "presets" / "meme-manual.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(MEME), encoding="utf-8")
    return arq


@app.post("/api/novo")
def novo(p: PedidoNovo):
    if not re.match(r"https?://", p.link.strip()):
        raise HTTPException(400, "Cole o link completo do vídeo (https://...)")
    meme = p.tipo == "meme"
    QUANTOS_AUTO = 6        # pede até 8 (6 + 2 de folga); o Claude só devolve os de nota 85+
    quantos = 1 if meme else max(1, min(8, p.quantos)) if p.quantos else QUANTOS_AUTO

    def trabalho(t: Tarefa):
        if meme:      # baixa o vídeo inteiro e confere; o Claude só escreve título e post
            t.etapa = "baixando o meme"
            try:
                saida = rodar_skill(t, "curto", p.link.strip(), "--preset", str(_preset_meme()))
            except ErroSkill as e:
                motivo = re.search(r"NÃO SERVE: (.+)", e.saida or "")
                if e.codigo == NAO_SERVE and motivo:
                    raise RuntimeError(f"Esse vídeo não dá pra repostar como meme: {motivo.group(1).strip()}. "
                                       "Se for uma live ou um vídeo longo, use Cortar live.") from None
                raise
        else:
            t.etapa = "baixando e transcrevendo"
            # link que você mandou não passa por preset: qualquer tamanho, o Claude acha os melhores momentos.
            # (Preset é do modo automático.) Vale o config.json da skill.
            saida = rodar_skill(t, "preparar", p.link.strip())
        m = re.search(r"trabalho[\\/]([^\\/\r\n]+)[\\/]candidatos\.txt", saida)
        if not m:
            raise RuntimeError("Não achei a pasta de trabalho na saída do preparar.")
        nome = m.group(1)
        t.resultado["nome"] = nome
        info = json.loads((TRABALHO / nome / "info.json").read_text(encoding="utf-8"))
        t.titulo = info.get("titulo") or info.get("title") or t.titulo
        t.etapa = "o Claude está escrevendo o título" if meme else "o Claude está escolhendo os momentos"
        t.progresso = None
        momentos = escolha_ia.escolher_momentos(TRABALHO / nome, quantos, pasta(), log=t.escrever,
                                                nota_minima=0 if meme else None)
        if not momentos:
            raise RuntimeError("O Claude não devolveu nenhum " + ("título pro meme." if meme else "momento bom."))
        # automático: vêm marcados todos os que passaram na nota (o Claude já tirou os fracos)
        marcados = quantos if p.quantos or meme else len(momentos)
        t.resultado.update({"momentos": momentos, "quantos": marcados, "url": info.get("url"), "meme": meme})
        t.etapa = "escolha os momentos"
        t.status = "aguardando"

    return enfileirar(Tarefa("novo", ("meme: " if meme else "") + p.link.strip()), trabalho).resumo()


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
    estilo = p.estilo if p.estilo in ("tweet", "classico", "desfocado", "tela_cheia", "preto") else "tweet"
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


def _corte(mp4: Path, reg: dict) -> dict:
    c = Corte.do_arquivo(mp4)
    return {"dia": mp4.parent.name, "arquivo": mp4.name, "titulo": c.titulo, "legenda": c.legenda,
            "pergunta": c.pergunta, "hashtags": " ".join(c.hashtags), "rodape": c.rodape,
            "mb": round(mp4.stat().st_size / 1e6, 1), "postado": reg.get(acoes.chave(mp4), {}),
            "arquivo_ig": c.video_ig.name if c.video_ig else "", "ficha": c.ficha(), "pendente": c.pendente}


def _pendentes(reg: dict) -> list[Path]:
    """Cortes do modo automático esperando aprovação, do mais novo pro mais antigo."""
    if not pasta().exists():
        return []
    dias_ = sorted((p for p in pasta().glob("????-??-??") if p.is_dir()), reverse=True)
    return [mp4 for d in dias_ for ficha in sorted(d.glob("*.json"))
            if (mp4 := ficha.with_suffix(".mp4")).exists() and not reg.get(acoes.chave(mp4)) and Corte(mp4).pendente]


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
        out.append(_corte(mp4, reg))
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
    c.mudar_ficha(legenda=t.legenda.strip(), hashtags=tags)
    return {"ok": True}


@app.post("/api/cortes/{dia}/{arquivo}/aprovar")
def aprovar(dia: str, arquivo: str):
    """Libera um corte do modo automático pra ser postado. No modo Automático ele já vai pro próximo horário livre:
    "quando" diz qual (vazio = ninguém agendou, ou não tem vaga ainda)."""
    mp4 = arquivo_corte(dia, arquivo)
    Corte(mp4).mudar_ficha(aprovacao="aprovado")
    quando, sozinho = None, _quem_vai_sozinho()
    if sozinho:
        quando = next((min(i["quando"].values()) for i in auto.planejar(**sozinho)[0] if i["video"] == mp4), None)
    if quando:
        _enfileirar_auto("agendar o que foi aprovado", **sozinho)
    return {"ok": True, "quando": f"{quando:%d/%m %H:%M}" if quando else ""}


@app.post("/api/cortes/{dia}/{arquivo}/descartar")
def descartar(dia: str, arquivo: str):
    """Não apaga: move .mp4, .txt e .json pra pasta 'descartados' (dá pra recuperar)."""
    mp4 = arquivo_corte(dia, arquivo)
    if acoes.ler_registro().get(acoes.chave(mp4)):
        raise HTTPException(400, "Esse corte já foi postado/agendado.")
    id_auto = Corte(mp4).ficha().get("id")
    destino = pasta() / "descartados" / dia
    destino.mkdir(parents=True, exist_ok=True)
    for arq in (mp4, mp4.with_suffix(".txt"), mp4.with_suffix(".json"), mp4.with_name(mp4.stem + "_ig.mp4")):
        if arq.exists():
            shutil.move(str(arq), str(destino / arq.name))
    if id_auto:
        banco = Banco()
        try:
            banco.descartar(id_auto)
        finally:
            banco.fechar()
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
    Corte(mp4).mudar_ficha(aprovacao="aprovado")        # mandou postar este: é o mesmo que aprovar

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
        plano, sem_vaga, erros = auto.agendar(regras=regras, dia=dia, log=t.escrever)
        for v in sem_vaga:
            t.escrever(f"{v.name}: sem horário livre nos próximos dias, fica pra depois")
        if erros:
            raise RuntimeError("Falhou: " + "; ".join(erros))
        t.etapa = f"{len(plano)} agendado(s)" + (f", {len(sem_vaga)} sem vaga ainda" if sem_vaga else "")

    return enfileirar(Tarefa("postar", f"agendar os pendentes de {p.dia}"), trabalho, fila="postagem").resumo()


# =============================================================== postagem automática
# Com o app aberto, na hora que você aprova e de 10 em 10 min: o corte liberado vai pro próximo horário livre.
AUTO = {"ultima": None, "resultado": "", "erro": "", "pausado_ate": 0.0, "na_fila": False}
PAUSA_SE_ERRO = 3600     # o Buffer recusou: espera 1 h antes de tentar de novo (não fica reenviando vídeo)


def _quem_vai_sozinho() -> dict | None:
    """O que pode ser agendado sem você clicar: tudo (postagem automática ligada), só os cortes do modo automático, ou
    nada (None)."""
    cfg, _ = _config()
    if cfg["postagem_automatica"]:
        return {"so_do_auto": False}
    return {"so_do_auto": True} if cfg["modo"] == "automatico" else None


def _rodar_auto(t: Tarefa, so_do_auto: bool):
    AUTO["na_fila"] = False     # o que for aprovado daqui pra frente precisa de outra tarefa: esta já fez a lista dela
    t.etapa = "agendando no Buffer"
    plano, sem_vaga, erros = auto.agendar(so_do_auto=so_do_auto, log=t.escrever)
    AUTO["ultima"] = datetime.now(acoes.BAHIA).isoformat(timespec="minutes")
    if erros:
        AUTO["erro"], AUTO["pausado_ate"] = "; ".join(erros), time.time() + PAUSA_SE_ERRO
        raise RuntimeError("Falhou: " + "; ".join(erros))
    AUTO["erro"] = ""
    AUTO["resultado"] = f"{len(plano)} corte(s) agendado(s)" + (f", {len(sem_vaga)} esperando vaga" if sem_vaga else "")
    t.etapa = AUTO["resultado"]


def _enfileirar_auto(motivo: str, so_do_auto: bool = False) -> Tarefa | None:
    if AUTO["na_fila"]:
        return None
    AUTO["na_fila"] = True
    return enfileirar(Tarefa("postar", motivo), lambda t: _rodar_auto(t, so_do_auto), fila="postagem")


METRICAS = {"erro": ""}


def _medir(t: Tarefa | None = None, forcar: bool = False):
    """Puxa as views dos posts e ajusta o ritmo (metricas.py). Sozinho, uma vez por dia; pelo botão, na hora."""
    cfg, _ = _config()
    try:
        metricas.rodar(cfg, log=t.escrever if t else (lambda *_: None), forcar=forcar)
        METRICAS["erro"] = ""
    except JaRodando:
        pass
    except Exception as e:      # Buffer fora do ar, chave sem permissão de métricas...: mostra no Desempenho
        METRICAS["erro"] = f"{e.__class__.__name__}: {e}"
        if t:
            raise


def _piloto():
    time.sleep(60)
    while True:
        if "unittest" not in sys.modules:       # teste nunca fala com o Buffer
            _medir()
        try:
            sozinho = _quem_vai_sozinho()
            if sozinho and time.time() >= AUTO["pausado_ate"] and auto.planejar(**sozinho)[0]:
                _enfileirar_auto("postagem automática", **sozinho)
        except Exception as e:  # pasta fora do ar, postados.json quebrado...: mostra no app e tenta na próxima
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


# =============================================================== modo automático (clipper/)
def _config() -> tuple[dict, str]:
    """(config, erro). Com o config.yaml quebrado o app segue com o padrão e mostra o motivo, mas em modo manual e
    com aprovação: o padrão agora é automático, e config quebrada não pode virar postagem sozinha."""
    try:
        return config.ler(), ""
    except (config.ErroConfig, OSError) as e:
        return {**config.PADRAO, **config.SEGURO}, str(e)


def _rodada_em_andamento() -> bool:
    """Pedida aqui no app (mesmo que ainda na fila) ou iniciada por fora, pelo terminal."""
    return (any(t.tipo == "auto" and t.status in ("na fila", "rodando") for t in TAREFAS.values())
            or modo_auto.rodando())


def _situacao(c: dict, reg: dict) -> str:
    if c["status"] != "pronto":
        return "esperando montagem"
    if reg.get(c["arquivo"]):
        return "agendado"
    return "esperando aprovação" if Corte(pasta() / c["arquivo"]).pendente else "aprovado"


def _agendamento() -> dict:
    xml = modo_auto._xml_tarefa()
    return {"agendado_as": modo_auto.horario_agendado(xml), "agendado_cada": modo_auto.agendado_cada(xml)}


@app.post("/api/alertas/resolver")
def resolver_alertas():
    """O botão "Já vi" do app: some com os alertas abertos (se o problema continuar, a próxima volta avisa de novo)."""
    for a in alertas.abertos():
        alertas.resolver(a["chave"])
    return {"ok": True}


def _avisos(cfg: dict, erro: str, agenda: dict) -> list[str]:
    """O que impede o automático de funcionar, em frases curtas pro topo da tela Início."""
    out = []
    if erro:
        out.append(f"O config.yaml tem um erro ({erro}). Enquanto isso o app fica em manual e com aprovação.")
    if cfg["modo"] != "automatico":
        return out
    ps = painel.listar_presets()
    if not any(p.get("ativo") for p in ps):
        out.append("Nenhum preset ligado: o automático não tem de onde tirar vídeos. Ligue um em Configurar."
                   if ps else "Nenhum preset criado: o automático não tem de onde tirar vídeos. Crie um em Configurar.")
    if not os.getenv("BUFFER_ACCESS_TOKEN", "").strip():
        out.append("Falta a chave do Buffer (BUFFER_ACCESS_TOKEN no .env): os cortes ficam prontos, mas não são postados.")
    if not agenda.get("agendado_as") and not agenda.get("agendado_cada"):
        out.append("O Windows ainda não roda o automático sozinho: rode scripts\\agendar-auto.ps1 uma vez (veja o "
                   "README) ou use Rodar agora.")
    return out


@app.get("/api/automatico")
def ver_automatico():
    cfg, erro = _config()
    reg = acoes.ler_registro()
    banco = Banco()
    try:
        hoje, reserva = banco.do_dia(date.today().isoformat()), banco.cortes("reserva")
    finally:
        banco.fechar()

    def item(c: dict) -> dict:
        return {"titulo": c["titulo"], "nota": c["nota"], "origem": c["origem"], "video": c["video"]["titulo"],
                "url": c["video"]["url"], "inicio": c["inicio"], "postado": reg.get(c["arquivo"], {})}

    pendentes = _pendentes(reg)
    if not pendentes:       # o aviso "N cortes esperando" fica velho quando você já resolveu todos
        for a in alertas.abertos():
            if a["chave"].startswith("aprovar:"):
                alertas.resolver(a["chave"])
    agenda = _agendamento()
    return {"modo": cfg["modo"], "preset": cfg["preset"], "presets": cfg.get("presets") or [],
            "modo_aprovacao": cfg["modo_aprovacao"],
            "cortes_por_dia": cfg["cortes_por_dia"],
            "erro": erro, "rodando": _rodada_em_andamento(), **agenda,
            "avisos": _avisos(cfg, erro, agenda),
            "alertas": alertas.abertos()[:20],
            "pendentes": [_corte(mp4, reg) for mp4 in pendentes],
            "hoje": [{**item(c), "situacao": _situacao(c, reg)} for c in hoje],
            "reserva": [item(c) for c in reserva]}


class PedidoModo(BaseModel):
    modo: Literal["manual", "automatico"] | None = None
    modo_aprovacao: bool | None = None


@app.put("/api/automatico")
def mudar_automatico(p: PedidoModo):
    config.mudar(p.model_dump(exclude_none=True))
    return {"ok": True}


@app.post("/api/automatico/rodar")
def rodar_agora():
    """A mesma rodada do `python -m clipper.auto`, na fila da edição: não compete com uma montagem manual."""
    if _rodada_em_andamento():
        raise HTTPException(409, "Já tem uma rodada em andamento. Acompanhe em Tarefas.")

    etapas = {"BUSCAR": "buscando vídeos", "ESCOLHER": "escolhendo os momentos", "EDITAR": "montando os cortes",
              "POSTAR": "agendando os aprovados"}

    def trabalho(t: Tarefa):
        def escrever(linha: str) -> None:
            t.escrever(linha)
            if m := re.search(r"== (\w+) ==|(\[\d+/\d+\] .+)", linha):
                t.etapa = m.group(2) or etapas.get(m.group(1), t.etapa)

        try:
            rodar_comando(SimpleNamespace(escrever=escrever), [sys.executable, "-m", "clipper.auto"], "modo automático", cwd=RAIZ)
        except ErroSkill as e:
            if e.codigo == 1:
                raise RuntimeError("A rodada não terminou inteira. O motivo está no log; rodar de novo só completa o "
                                   "que falta.") from None
            raise
        t.etapa = "pronto"

    return enfileirar(Tarefa("auto", "rodada do modo automático"), trabalho).resumo()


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


# =============================================================== presets
class PedidoPreset(BaseModel):
    nome: str


class TextoPreset(BaseModel):
    texto: str


class ChavesPreset(BaseModel):
    """O que o formulário de preset do app troca. O resto (contas, cadência, ajustes finos) é no editor de texto."""
    model_config = {"extra": "forbid"}
    ativo: bool | None = None
    auto_publish: bool | None = None
    nome: str | None = None
    tratamento: Literal["longo", "curto"] | None = None
    canais: list[str] | None = None
    links: list[str] | None = None
    pastas: list[str] | None = None
    tema: str | None = None
    cortes_por_dia: int | None = None
    nota_minima: int | None = None
    nome_canal: str | None = None
    marca: str | None = None
    tom: str | None = None
    regras: str | None = None
    hashtags_base: str | None = None
    credito: str | None = None
    rodape: str | None = None
    layout: str | None = None
    legenda: bool | None = None
    titulo_na_tela: bool | None = None
    cortar_silencio: bool | None = None
    versao_ig: bool | None = None


def _gravar_preset(arq: Path, texto: str) -> None:
    """Grava e confere que os ativos continuam sem nome repetido; se não, volta o arquivo como era."""
    antes = arq.read_text(encoding="utf-8") if arq.exists() else None
    arq.write_text(texto, encoding="utf-8", newline="\n")
    try:
        presets.ativos(arq.parent)
    except config.ErroConfig:
        if antes is None:
            arq.unlink()
        else:
            arq.write_text(antes, encoding="utf-8", newline="\n")
        raise


@app.get("/api/presets")
def listar_presets():
    return {"presets": painel.listar_presets(), "pasta": str(presets.pasta())}


@app.get("/api/presets/{arquivo}")
def ver_preset(arquivo: str):
    arq = painel.arquivo_preset(arquivo)
    if not arq.exists():
        raise HTTPException(404, "Esse preset não existe.")
    texto = arq.read_text(encoding="utf-8")
    try:
        campos = presets.conferir(texto, arq.name)     # o que está escrito (caminhos como você pôs), com o padrão
    except config.ErroConfig:
        campos = None                                  # quebrado: só dá pra arrumar no texto
    return {"arquivo": arq.name, "texto": texto, "campos": campos}


@app.put("/api/presets/{arquivo}")
def salvar_preset(arquivo: str, t: TextoPreset):
    """O texto inteiro do preset (editor do app). Conferido antes de gravar: com erro, nada muda."""
    arq = painel.arquivo_preset(arquivo)
    if not arq.exists():
        raise HTTPException(404, "Esse preset não existe.")
    presets.conferir(t.texto, arq.name)
    _gravar_preset(arq, t.texto)
    return {"ok": True}


@app.patch("/api/presets/{arquivo}")
def mudar_preset(arquivo: str, c: ChavesPreset):
    """Troca os campos do formulário (ligado, revisão, fontes, texto, estilo...) sem mexer no resto do arquivo nem
    nos comentários. Conferido antes de gravar: com erro, nada muda."""
    arq = painel.arquivo_preset(arquivo)
    if not arq.exists():
        raise HTTPException(404, "Esse preset não existe.")
    novas = c.model_dump(exclude_none=True)
    for k in ("canais", "links", "pastas"):
        if k in novas:
            novas[k] = [x.strip() for x in novas[k] if x.strip()]
    if novas:
        texto = presets.trocar(arq.read_text(encoding="utf-8"), novas)
        presets.conferir(texto, arq.name)
        _gravar_preset(arq, texto)
    return {"ok": True}


@app.post("/api/presets")
def criar_preset(p: PedidoPreset):
    """Preset novo a partir do modelo comentado, desligado: ligue depois de pôr as fontes."""
    nome = p.nome.strip()
    slug = re.sub(r"[^a-z0-9_-]+", "-", nome.lower()).strip("-")[:40]
    if not slug:
        raise HTTPException(400, "Dê um nome ao preset.")
    arq = painel.arquivo_preset(f"{slug}.yaml")
    if arq.exists():
        raise HTTPException(409, f"Já existe um preset em {arq.name}.")
    presets.criar(arq, {"ativo": False}, nome)
    return {"ok": True, "arquivo": arq.name}


# =============================================================== fila por etapa e falhas
@app.get("/api/fila")
def ver_fila():
    reg, falhas_envio = acoes.ler_registro(), acoes.ler_falhas()
    nomes = [p["nome"] for p in painel.listar_presets() if p.get("ativo")]
    banco = Banco()
    try:
        linhas = painel.fila(banco, nomes, pasta(), reg, falhas_envio, lambda mp4: Corte(mp4).pendente)
        falhas = painel.falhas(banco, falhas_envio, acoes.MAX_FALHAS)
    finally:
        banco.fechar()
    for f in falhas:
        if len(nomes) == 1 and not f["preset"]:
            f["preset"] = nomes[0]
        if f["tipo"] == "envio":
            mp4 = pasta() / f["id"]
            f["preset"] = Corte(mp4).ficha().get("preset") or "" if mp4.with_suffix(".json").exists() else ""
            f["titulo"] = Path(f["id"]).stem
    return {"fila": linhas, "falhas": falhas}


class PedidoTentar(BaseModel):
    tipo: Literal["video", "corte", "envio"]
    id: str
    rede: str | None = None


@app.post("/api/falhas/tentar")
def tentar_de_novo(p: PedidoTentar):
    """Volta pra fila sem espera. Vídeo e corte: na próxima volta do automático. Envio: na próxima postagem."""
    if p.tipo == "envio":
        with acoes.trava_postagem():
            ok = acoes.liberar_falha(p.id, p.rede)
    else:
        banco = Banco()
        try:
            ok = banco.reabrir_video(p.id) if p.tipo == "video" else p.id.isdigit() and banco.reabrir_corte(int(p.id))
        finally:
            banco.fechar()
    if not ok:
        raise HTTPException(404, "Não achei essa falha (talvez já tenha dado certo).")
    return {"ok": True}


@app.post("/api/falhas/descartar")
def descartar_falha(p: PedidoTentar):
    """Some com a falha do painel. Vídeo: sai da fila de vez. Corte: o trecho é descartado e a vaga do dia fica livre.
    Envio: a postagem sozinha para de tentar essa rede (pelo botão do corte ainda dá pra postar)."""
    if p.tipo == "envio":
        if not p.rede:
            raise HTTPException(400, "Falta a rede do envio.")
        with acoes.trava_postagem():
            ok = acoes.ignorar_falha(p.id, p.rede)
    else:
        banco = Banco()
        try:
            ok = banco.descartar_video(p.id) if p.tipo == "video" else p.id.isdigit() and banco.descartar_falha(int(p.id))
        finally:
            banco.fechar()
    if not ok:
        raise HTTPException(404, "Não achei essa falha (talvez já tenha dado certo).")
    return {"ok": True}


class PedidoConsertar(BaseModel):
    titulo: str = ""
    erro: str
    tarefa: int | None = None          # tarefa do app: o log dela vai junto
    detalhes: dict = {}                # falha do painel (tipo, id, url...) ou o que mais ajudar


CONSERTAR = Path.home() / "vnz-cortes" / "logs" / "consertar"


def _abrir_terminal(claude: str, pedido: str) -> None:
    """Abre uma janela nova do terminal com o Claude Code na pasta do projeto (separado pra os testes trocarem)."""
    subprocess.Popen([claude, pedido], cwd=RAIZ, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


@app.post("/api/consertar")
def consertar(p: PedidoConsertar):
    """O "Consertar com o Claude" de um erro: grava o erro (e o log da tarefa) num arquivo e abre o Claude Code numa
    janela nova, na pasta do projeto, pedindo pra achar a causa e consertar."""
    claude = escolha_ia.achar_claude()
    if not claude:
        raise HTTPException(400, "O Claude Code não está instalado neste PC (veja o README do app).")
    t = TAREFAS.get(p.tarefa) if p.tarefa is not None else None
    log = "\n".join(list(t.log)[-150:]) if t else ""
    CONSERTAR.mkdir(parents=True, exist_ok=True)
    arq = CONSERTAR / f"{datetime.now():%Y-%m-%d_%H%M%S}.md"
    arq.write_text(
        f"# Erro no app VNZ Clipper\n\nQuando: {datetime.now():%d/%m/%Y %H:%M}\n\n"
        + (f"## O que estava fazendo\n{t.titulo if t else p.titulo}\n" + (f"Etapa: {t.etapa}\n" if t else "") + "\n")
        + f"## Erro\n```\n{p.erro}\n```\n\n"
        + (f"## Detalhes\n```json\n{json.dumps(p.detalhes, ensure_ascii=False, indent=2)}\n```\n\n" if p.detalhes else "")
        + (f"## Log (últimas linhas)\n```\n{log}\n```\n" if log else ""), encoding="utf-8")
    _abrir_terminal(claude, f"Deu um erro no app VNZ Clipper. Leia {arq} (o erro e o log), ache a causa no código "
                            "deste projeto e me explique em português antes de consertar.")
    return {"ok": True, "arquivo": str(arq)}


@app.get("/api/metricas")
def ver_metricas():
    """O ritmo de cada rede (quantos por dia e por quê) e quando os números foram puxados."""
    cfg, _ = _config()
    ritmo = metricas.ler_ritmo()
    ligado = cfg["ritmo_automatico"]
    ajuste = ritmo["ajuste"] if ligado else {}
    return {"ligado": ligado, "coletado": metricas.ler_metricas().get("coletado") or "", "erro": METRICAS["erro"],
            "tem_buffer": bool(os.getenv("BUFFER_ACCESS_TOKEN", "").strip()),
            "redes": [{"rede": r, "por_dia": metricas.por_dia(cfg["posts_por_dia"], r, ajuste),
                       "teto": max(cfg["posts_por_dia"], metricas.TETO.get(r, 0)),
                       "motivo": ritmo["motivo"].get(r, "") if ligado else ""} for r in cfg["redes"]]}


@app.post("/api/metricas/atualizar")
def atualizar_metricas():
    t = enfileirar(Tarefa("metricas", "puxar as views das redes"), lambda t: _medir(t, forcar=True), fila="postagem")
    return {"tarefa": t.id}


# =============================================================== automático simples (Início)
# Dois cartões: "lives" (tratamento longo: acha os melhores momentos) e "repost" (curto: o Short inteiro, com o
# cabeçalho tweet e o seu @). Cada um é um preset comum por baixo; o primeiro com aquele tratamento.
AUTO_TIPOS = {
    "lives": {"tratamento": "longo", "nome": "lives", "chaves": {}},
    "repost": {"tratamento": "curto", "nome": "repost", "chaves": {"layout": "tweet", "duracao_max": 180}},
}
CANAL_OK = {
    "lives": re.compile(r"^https?://(www\.|m\.)?(youtube\.com/(@[\w.\-]+|channel/[\w\-]+|c/[\w.\-]+)(/(videos|streams|shorts))?|"
                        r"twitch\.tv/[\w]+)/?$", re.I),
    "repost": re.compile(r"^https?://(www\.|m\.)?youtube\.com/(@[\w.\-]+|channel/[\w\-]+|c/[\w.\-]+)(/shorts)?/?$",
                         re.I),
}


def _agendar_windows() -> None:
    """Põe o worker no Agendador do Windows (scripts\\agendar-auto.ps1, sem admin). Separado pros testes trocarem."""
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(RAIZ / "scripts" / "agendar-auto.ps1")], capture_output=True, text=True, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise HTTPException(500, "Não consegui pôr o automático no Agendador do Windows: "
                                 + ((r.stderr or r.stdout).strip().splitlines() or ["erro desconhecido"])[-1])


def _preset_do_tipo(tipo: str, criar: bool = False) -> Path | None:
    alvo = AUTO_TIPOS[tipo]
    for p in painel.listar_presets():
        if not p["erro"] and p.get("tratamento") == alvo["tratamento"]:
            return painel.arquivo_preset(p["arquivo"])
    if not criar:
        return None
    arq = painel.arquivo_preset(f"{alvo['nome']}.yaml")
    presets.criar(arq, {"ativo": False}, alvo["nome"])
    texto = presets.trocar(arq.read_text(encoding="utf-8"), {"tratamento": alvo["tratamento"], **alvo["chaves"]})
    presets.conferir(texto, arq.name)
    _gravar_preset(arq, texto)
    return arq


def _cartao(tipo: str) -> dict:
    arq = _preset_do_tipo(tipo)
    if not arq:
        return {"arquivo": "", "canais": [], "ativo": False, "auto_publish": True, "marca": "", "nome_canal": ""}
    p = presets.ler(arq)
    return {"arquivo": arq.name, "canais": p["fontes"]["canais"], "ativo": p["ativo"],
            "auto_publish": p["publicacao"]["auto_publish"], "marca": p["texto"]["marca"],
            "nome_canal": p["texto"]["nome_canal"]}


@app.get("/api/auto-simples")
def ver_auto_simples():
    cfg, erro = _config()
    agenda = _agendamento()
    return {"modo": cfg["modo"], "agendado": bool(agenda.get("agendado_as") or agenda.get("agendado_cada")),
            "avisos": _avisos(cfg, erro, agenda) if cfg["modo"] == "automatico" else [],
            "lives": _cartao("lives"), "repost": _cartao("repost")}


class AutoSimples(BaseModel):
    model_config = {"extra": "forbid"}
    canais: list[str] | None = None
    ativo: bool | None = None
    marca: str | None = None
    nome_canal: str | None = None


@app.put("/api/auto-simples/{tipo}")
def mudar_auto_simples(tipo: Literal["lives", "repost"], p: AutoSimples):
    """Muda o cartão e deixa o resto em ordem: ligar = posta sozinho (sem aprovar), modo automático e o Agendador
    do Windows rodando; os dois desligados = volta pro manual."""
    canais = None
    if p.canais is not None:
        canais = [c.strip().rstrip("/") for c in p.canais if c.strip()]
        ruins = [c for c in canais if not CANAL_OK[tipo].match(c)]
        if ruins:
            raise HTTPException(400, f"Isso não é link de canal{' do YouTube' if tipo == 'repost' else ''}: "
                                     f"{ruins[0]}. Use o endereço do canal, tipo https://www.youtube.com/@nome"
                                     + (" ou https://www.twitch.tv/nome." if tipo == "lives" else "."))
        canais = list(dict.fromkeys(re.sub(r"/(shorts|videos|streams)$", "", c, flags=re.I) for c in canais))
    arq = _preset_do_tipo(tipo, criar=True)
    atual = presets.ler(arq)
    if p.ativo and not (canais if canais is not None else atual["fontes"]["canais"]):
        raise HTTPException(400, "Cole pelo menos um canal antes de ligar.")
    if p.ativo and tipo == "repost" and not ((p.marca if p.marca is not None else atual["texto"]["marca"]) or "").strip():
        raise HTTPException(400, "Escreva o seu @ antes de ligar: ele vai no cabeçalho de cada vídeo.")
    marca = p.marca.strip() if p.marca is not None else None
    if marca is None and p.ativo and tipo == "repost":
        marca = atual["texto"]["marca"].strip()      # o cabeçalho desenha o @ como está escrito: garante o "@"
    if marca and not marca.startswith("@"):
        marca = "@" + marca
    cfg, _ = _config()
    if p.ativo and cfg["modo"] != "automatico":
        # no manual a tela mostra os dois desligados: o outro cartão não pode começar a rodar junto sem você marcar
        for outro in AUTO_TIPOS:
            if outro != tipo and _cartao(outro)["ativo"]:
                mudar_preset(_cartao(outro)["arquivo"], ChavesPreset(ativo=False))
    mudar_preset(arq.name, ChavesPreset(canais=canais, ativo=p.ativo, marca=marca, nome_canal=p.nome_canal,
                                        auto_publish=True if p.ativo else None))
    if p.ativo is not None:
        algum = p.ativo or cfg["modo"] == "automatico" and any(_cartao(t)["ativo"] for t in AUTO_TIPOS)
        config.mudar({"modo": "automatico" if algum else "manual"})
        agenda = _agendamento()
        if algum and not (agenda.get("agendado_as") or agenda.get("agendado_cada")):
            _agendar_windows()
    return ver_auto_simples()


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
