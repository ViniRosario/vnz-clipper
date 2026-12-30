"""Postagem automática sem cara de spam: põe os cortes prontos nos próximos horários livres do Buffer.

As regras ficam no config.yaml da raiz do repo, junto com as do modo automático (o app edita; o config.example.yaml
explica cada uma). Aqui e na API do app elas usam os nomes curtos de CHAVES. O preset de cada corte (ficha) pode
trocar a cadência (redes, horários, posts por dia, distância) e a conta de cada rede: os limites valem por conta +
rede, então dois presets na mesma conta dividem os horários e dois em contas diferentes não se atrapalham.
"""
from __future__ import annotations

import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from clipper import config

from . import acoes, metricas
from .corte import Corte

CHAVES = {"automatico": "postagem_automatica", "horarios": "horarios_postagem", "redes": "redes",
          "max_por_dia": "posts_por_dia", "intervalo_h": "intervalo_h", "variacao_min": "variacao_min",
          "carencia_min": "carencia_min", "dias_a_frente": "dias_a_frente", "validade_dias": "validade_dias",
          "ritmo": "ritmo_automatico", "por_rede": "posts_por_rede"}
ANTECEDENCIA = timedelta(minutes=10)    # o Buffer só aceita horário no futuro


def regras_de(cfg: dict) -> dict:
    return {curta: cfg[chave] for curta, chave in CHAVES.items()}


def ler_regras() -> dict:
    return regras_de(config.ler())


def salvar_regras(novas: dict) -> dict:
    """Grava só as chaves conhecidas. ErroConfig com a explicação se algo estiver errado."""
    numeros = {k for k, chave in CHAVES.items() if chave in config.LIMITES}
    return regras_de(config.mudar({CHAVES[k]: int(v) if k in numeros else v
                                   for k, v in novas.items() if k in CHAVES}))


def aviso(regras: dict) -> str:
    """Horários-base perto demais pra distância mínima + variação: o 2º às vezes não cabe e o dia perde um post."""
    hs = sorted(datetime.strptime(h.strip(), "%H:%M") for h in regras["horarios"].split(",") if h.strip())
    folga = timedelta(hours=regras["intervalo_h"], minutes=2 * regras["variacao_min"])
    perto = [f"{a:%H:%M} e {b:%H:%M}" for a, b in zip(hs, hs[1:]) if b - a < folga]
    if not perto:
        return ""
    return (f"{', '.join(perto)} ficam perto demais pra {regras['intervalo_h']} h de distância com ±"
            f"{regras['variacao_min']} min de variação: às vezes o segundo não cabe. Afaste os horários ou diminua a "
            "distância.")


def ocupacao(reg: dict) -> dict[tuple[str, str], list[datetime]]:
    """Horários já usados em cada conta + rede (agendados pelo app, à mão ou no automático). Registro de antes das
    contas por preset não tem "conta": foi tudo na conta padrão."""
    oc: dict[tuple[str, str], list[datetime]] = {}
    for redes in reg.values():
        for nome, r in redes.items():
            oc.setdefault((r.get("conta", ""), nome), []).append(
                datetime.fromisoformat(r["quando"]).astimezone(acoes.BAHIA))
    return oc


class DoCorte:
    """Regras e contas de cada corte (pelo preset da ficha), lidas uma vez por preset."""

    def __init__(self, regras: dict):
        self.regras, self.presets = regras, {}

    def preset(self, video: Path) -> dict | None:
        nome = Corte(video).ficha().get("preset") or ""
        if nome not in self.presets:
            self.presets[nome] = Corte(video).preset() if nome else None
        return self.presets[nome]

    def regras_de(self, video: Path) -> dict:
        p = self.preset(video)
        cad = p["publicacao"]["cadencia"] if p else {}
        return {**self.regras, **{curta: cad[chave] for curta, chave in CHAVES.items() if chave in cad}}

    def conta(self, video: Path, rede: str) -> str:
        p = self.preset(video)
        return acoes.conta_chave(p["publicacao"]["contas"].get(rede, "") if p else "")


def cabe(t: datetime, usados: list[datetime], regras: dict, maximo: int | None = None) -> bool:
    """maximo: posts por dia nessa rede já com o ritmo automático (metricas.por_dia); sem ele, o max_por_dia."""
    no_dia = sum(1 for x in usados if x.date() == t.date())
    return no_dia < (maximo or regras["max_por_dia"]) and all(abs(t - x) >= timedelta(hours=regras["intervalo_h"]) for x in usados)


def maximo(rc: dict, rede: str, ajuste: dict) -> int:
    """Posts por dia nessa rede: o ritmo automático em cima do posts_por_dia, sem passar do teto da rede."""
    n = metricas.por_dia(rc["max_por_dia"], rede, ajuste)
    teto = (rc.get("por_rede") or {}).get(rede)
    return min(n, teto) if teto else n


def variacao(base: datetime, rede: str, minutos: int) -> timedelta:
    """Sorteio fixo por horário + rede: o plano não muda a cada vez que o app consulta."""
    return timedelta(minutes=random.Random(f"{base:%Y-%m-%d %H:%M}/{rede}").randint(-minutos, minutos))


def horarios_base(agora: datetime, regras: dict) -> list[datetime]:
    hs = sorted(datetime.strptime(h.strip(), "%H:%M").time() for h in regras["horarios"].split(",") if h.strip())
    return [datetime.combine(agora.date() + timedelta(days=d), h, acoes.BAHIA)
            for d in range(regras["dias_a_frente"] + 1) for h in hs]


def na_fila(agora: datetime, regras: dict, reg: dict, dia: date | None = None,
            so_do_auto: bool = False, do_corte: DoCorte | None = None) -> list[tuple[Path, list[str]]]:
    """Cortes que faltam postar e em quais redes. Mais novos primeiro (dia mais recente; dentro dele a maior nota, depois 01, 02...).
    Com dia (botão "Agendar o dia"): só os daquele dia, sem carência nem validade, porque você já revisou.
    so_do_auto: só os que o modo automático fez. Os dele não têm carência (você já aprovou, ou desligou a aprovação),
    e o que está esperando aprovação nunca entra. Rede que falhou há pouco espera (sem dia) antes de entrar de novo."""
    do_corte = do_corte or DoCorte(regras)
    falhas = acoes.ler_falhas() if not dia else {}
    raiz = acoes.pasta_cortes()
    if dia:
        pastas = [raiz / dia.isoformat()]
    else:
        limite = agora.date() - timedelta(days=regras["validade_dias"])
        pastas = [p for p in raiz.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)
                  and date.fromisoformat(p.name) >= limite] if raiz.exists() else []
    fila = []
    for pasta in sorted(pastas, key=lambda p: p.name, reverse=True):
        # dentro do dia, a maior nota primeiro: rede com pouca vaga (posts_por_rede) fica com o melhor corte
        for video in sorted(pasta.glob("*.mp4"), key=lambda v: (-(Corte(v).ficha().get("nota") or 0), v.name)) \
                if pasta.exists() else []:
            do_auto = Corte(video).ficha().get("id") is not None
            if video.stem.endswith("_ig") or Corte(video).pendente or (so_do_auto and not do_auto):
                continue
            faltam = [r for r in do_corte.regras_de(video)["redes"] if r not in reg.get(acoes.chave(video), {})
                      and acoes.pode_tentar(falhas, video, r, agora)]
            if not faltam:
                continue
            if not dia:
                # o .txt é o último arquivo que a skill escreve: sem ele o corte ainda está sendo montado
                if not video.with_suffix(".txt").exists():
                    continue
                pronto = datetime.fromtimestamp(video.stat().st_mtime, acoes.BAHIA)
                if not do_auto and agora - pronto < timedelta(minutes=regras["carencia_min"]):
                    continue
            fila.append((video, faltam))
    return fila


def planejar(agora: datetime | None = None, regras: dict | None = None, dia: date | None = None,
             so_do_auto: bool = False) -> tuple[list[dict], list[Path]]:
    """([{"video": Path, "quando": {rede: horário}}], cortes sem vaga até o fim do horizonte). Não posta nada."""
    agora = agora or datetime.now(acoes.BAHIA)
    regras = regras or ler_regras()
    reg = acoes.ler_registro()
    oc = ocupacao(reg)
    do_corte = DoCorte(regras)
    ajuste = metricas.ler_ritmo()["ajuste"] if regras.get("ritmo", True) else {}
    plano, sem_vaga = [], []
    for video, faltam in na_fila(agora, regras, reg, dia, so_do_auto, do_corte):
        rc = do_corte.regras_de(video)
        contas = {r: do_corte.conta(video, r) for r in faltam}
        por_rede = rc.get("por_rede") or {}
        for base in horarios_base(agora, rc):
            quando = {r: base + variacao(base, r, rc["variacao_min"]) for r in faltam}
            cabem = {r: t for r, t in quando.items() if t > agora + ANTECEDENCIA and cabe(
                t, oc.get((contas[r], r), []), rc, maximo(rc, r, ajuste))}
            # rede com teto próprio (posts_por_rede) não segura as outras: sem vaga nela, o corte vai sem ela
            if cabem and all(r in cabem for r in quando if r not in por_rede):
                for r, t in cabem.items():
                    oc.setdefault((contas[r], r), []).append(t)
                plano.append({"video": video, "quando": cabem})
                break
        else:
            sem_vaga.append(video)
    return plano, sem_vaga


def agendar(regras: dict | None = None, dia: date | None = None, so_do_auto: bool = False,
            log=print) -> tuple[list[dict], list[Path], list[str]]:
    """Planeja e agenda no Buffer. Devolve (plano, cortes sem vaga, erros); cada item do plano ganha "agendado", as redes
    que deram certo. Uma rede ou um corte falhar não impede os outros; o que faltou entra no próximo agendamento."""
    erros = []
    with acoes.trava_postagem():
        plano, sem_vaga = planejar(regras=regras, dia=dia, so_do_auto=so_do_auto)
        for item in plano:
            video, quando = item["video"], item["quando"]
            log(f"{video.name}: " + ", ".join(f"{r} {t:%d/%m %H:%M}" for r, t in quando.items()))
            try:
                res = acoes.postar_sem_trava(video, quando, list(quando))
            except Exception as e:
                res = {"corte": f"ERRO: {e}"}
            item["agendado"] = [rede for rede, r in res.items() if not r.startswith("ERRO")]
            for rede, r in res.items():
                log(f"   {rede}: {r}")
                if r.startswith("ERRO"):
                    erros.append(f"{video.name} ({rede}): {r[6:]}")
    return plano, sem_vaga, erros
