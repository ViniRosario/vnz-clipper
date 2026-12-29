"""ESCOLHER: transcreve os vídeos mais promissores, pede os momentos ao Claude e separa os do dia.

Momento bom que sobra fica na reserva do banco e entra nos próximos dias, sem transcrever nada de novo.
"""
from __future__ import annotations

import re
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from . import buscar, presets
from .banco import Banco, segundos
from .config import RAIZ

sys.path.insert(0, str(RAIZ / "app" / "backend"))
from escolha_ia import ErroClaude, escolher_momentos  # noqa: E402

DUR_CORTE = (8, 180)                                # segundos: os mesmos limites do `vnz fazer`
PEDIR = {"live": 5, "video": 3, "clipe": 1, "link": 3, "arquivo": 3, "short": 1,
         "drive": 1}                                # quantos momentos de cada tipo
NAO_SERVE = 3                                       # código do `vnz curto` pra vídeo fora da duração ou resolução
PROGRESSO = re.compile(r"^frame=|speed=|transcrevendo… \d+%")
TRABALHO = Path.home() / "vnz-cortes" / "trabalho"

Processar = Callable[[dict], tuple]                 # recebe o vídeo, devolve (pasta de trabalho, momentos)


class NaoServe(Exception):
    """O vídeo não passou na checagem do tratamento curto: sai da fila sem contar como falha."""


def valido(m: dict, v: dict, nota_minima: int, cfg: dict | None = None) -> bool:
    try:
        ini, fim, nota = segundos(m["inicio"]), segundos(m["fim"]), int(m["nota"])
    except (KeyError, TypeError, ValueError):
        return False
    limites = (cfg["duracao_min"] - 1, cfg["duracao_max"] + 2) if buscar.eh_curto(cfg) else DUR_CORTE
    return (limites[0] <= fim - ini <= limites[1] and 0 <= ini and (fim <= v["duracao"] + 2 or not v["duracao"])
            and nota >= nota_minima and bool(m.get("titulo")))


def saida_no_log(log) -> SimpleNamespace:
    """O rodar_skill do app escreve numa Tarefa; aqui a saída da skill vai pro log da rodada, sem as porcentagens."""
    def escrever(linha: str) -> None:
        if linha.strip() and not PROGRESSO.search(linha):
            log(linha)
    return SimpleNamespace(escrever=escrever)


def limpar(pasta: Path, *padroes: str) -> None:
    """Apaga downloads grandes que já cumpriram o papel (se precisar de novo, a skill baixa outra vez)."""
    for padrao in padroes:
        for arq in pasta.glob(padrao):
            try:
                arq.unlink()
            except OSError:         # aberto em outro programa: fica pra próxima
                pass


def processador(cfg: dict, banco: Banco, pasta_cortes: Path, log) -> Processar:
    """O processar de verdade: baixa o áudio, transcreve (só os picos, em live longa) e pergunta ao Claude. No
    tratamento curto baixa o vídeo inteiro, confere e pede só título, post e nota."""
    from tarefas import ErroSkill, rodar_skill

    def processar(v: dict) -> tuple[str, list[dict]]:
        preset = str(presets.gravar_para_skill(cfg))
        fonte = v["url"]
        if v["tipo"] == "drive":            # a skill lê o arquivo baixado como se fosse de uma pasta do PC
            log(f"baixando do Drive: {v['titulo']}")
            fonte = buscar.baixar_drive(v)
        if buscar.eh_curto(cfg):
            try:
                saida = rodar_skill(saida_no_log(log), "curto", fonte, "--preset", preset)
            except ErroSkill as e:
                motivo = re.search(r"NÃO SERVE: (.+)", e.saida or "")
                if e.codigo == NAO_SERVE and motivo:
                    raise NaoServe(motivo.group(1).strip()) from e
                raise
        else:
            saida = rodar_skill(saida_no_log(log), "preparar", fonte, "--picos", str(cfg["picos_por_live"]),
                                "--preset", preset)
        m = re.search(r"trabalho[\\/]([^\\/\r\n]+)[\\/]candidatos\.txt", saida)
        if not m:
            raise RuntimeError("não achei a pasta de trabalho na saída do preparar")
        usados = [c["titulo"] for s in ("escolhido", "reserva") for c in banco.cortes(s)]
        pasta = TRABALHO / m.group(1)
        momentos = escolher_momentos(pasta, PEDIR.get(v["tipo"], 3), pasta_cortes, log, usados, cfg["nota_minima"])
        limpar(pasta, "audio.*", "chat.*")          # uma live de 10 h ocupa mais de 600 MB
        if not momentos:
            limpar(pasta, "video.*")                # curto sem nota: o vídeo baixado não vai servir pra nada
            if fonte != v["url"]:
                Path(fonte).unlink(missing_ok=True)     # do Drive e sem momento bom: não guarda à toa
        return pasta.name, momentos

    return processar


def escolher(cfg: dict, banco: Banco, hoje: date, processar: Processar, log=print) -> None:
    """Completa os cortes do dia. Rodar de novo no mesmo dia só preenche o que ainda falta."""
    dia = hoje.isoformat()
    preset = cfg.get("preset") or None
    tentados: set[str] = set()

    def origem(v: dict) -> str:
        return "novo" if buscar.eh_novo(v, cfg, hoje) else "acervo"

    def faltam(qual: str) -> int:
        do_dia = banco.do_dia(dia, preset)
        total = cfg["cortes_por_dia"] - len(do_dia)
        if qual == "novo":
            return min(total, cfg["novos_por_dia"] - sum(c["origem"] == "novo" for c in do_dia))
        return total

    def da_reserva(qual: str, quantos: int) -> None:
        for c in banco.cortes("reserva", preset):   # já vem da maior nota pra menor
            if quantos <= 0:
                return
            if origem(c["video"]) != qual or c["nota"] < cfg["nota_minima"]:
                continue
            if sum(x["video_id"] == c["video_id"] for x in banco.do_dia(dia, preset)) >= cfg["max_por_video"]:
                continue
            banco.escolher(c["id"], dia, qual)
            quantos -= 1

    def encher(qual: str, fila: list[dict], limite: int) -> None:
        da_reserva(qual, faltam(qual))
        for v in fila:
            if faltam(qual) <= 0 or len(tentados) >= limite:
                return
            tentados.add(v["id"])
            log(f"[{len(tentados)}/{cfg['videos_por_rodada']}] {qual}: {v['titulo']}  ({v['url']})")
            try:
                pasta, momentos = processar(v)
            except ErroClaude:
                raise                               # sem o Claude nenhum vídeo vai dar certo: para a rodada
            except NaoServe as e:
                banco.marcar(v["id"], "bloqueado", f"não serve: {e}")
                log(f"esse não serve ({e}); sigo com o próximo")
                continue
            except Exception as e:
                if buscar.TEMPORARIO.search(str(e)):
                    banco.adiar(v["id"], str(e)[:250])
                    raise RuntimeError("o YouTube está limitando (ou a internet caiu); tento de novo na próxima "
                                       f"rodada ({str(e)[:200]})") from e
                # um vídeo com problema não derruba os outros
                banco.falhou(v["id"], str(e)[:250])
                log(f"deu erro nesse vídeo, sigo com o próximo: {e}")
                continue
            bons = [m for m in momentos if valido(m, v, cfg["nota_minima"], cfg)]
            guardados = banco.guardar_momentos(v["id"], bons)
            banco.processado(v["id"], pasta)
            log(f"{len(guardados)} momento(s) com nota {cfg['nota_minima']} ou mais")
            da_reserva(qual, faltam(qual))

    # deixa pelo menos um vídeo da rodada pro acervo: se os novos forem fracos, é ele que completa o dia
    encher("novo", buscar.novos(banco, cfg, hoje), max(1, cfg["videos_por_rodada"] - 1))
    encher("acervo", buscar.acervo(banco, cfg, hoje), cfg["videos_por_rodada"])
    da_reserva("novo", faltam("acervo"))            # acervo não deu conta: usa o novo que sobrou


def resumo(c: dict) -> str:
    """O corte escolhido em texto, pra mostrar no fim da rodada."""
    v, m = c["video"], c["momento"]
    return (f"nota {c['nota']} | {c['origem']} | {c['titulo']}\n"
            f"   fonte: {v['titulo']} ({v['publicado'] or 'sem data'}, {v['views']} views)\n"
            f"   trecho: {timedelta(seconds=int(c['inicio']))}, {c['fim'] - c['inicio']:.0f} s | {v['url']}\n"
            f"   por quê: {m.get('porque') or '-'}")
