"""Postagem automática sem cara de spam: põe os cortes prontos nos próximos horários livres do Buffer.

As regras ficam em postagem.json na pasta dos cortes (o app edita; o que faltar usa o padrão):
  automatico     o app agenda sozinho de 10 em 10 min enquanto estiver aberto (padrão: desligado)
  horarios       horários-base do dia, horário da Bahia (padrão: HORARIOS_POSTAGEM do .env)
  redes          onde postar (padrão: tiktok, instagram, youtube)
  max_por_dia    no máximo N posts por rede no mesmo dia, contando os feitos à mão (padrão 3)
  intervalo_h    pelo menos N horas entre dois posts na mesma rede (padrão 2: com 18h e 21h e a variação de ±20 min,
                 3 h às vezes não cabe e o dia fica com um post a menos)
  variacao_min   cada rede sai num minuto sorteado até ±N do horário-base: nada de 12:00 cravado todo dia (padrão 20)
  carencia_min   corte pronto espera N min antes de entrar na fila: dá tempo de assistir e descartar (padrão 30)
  dias_a_frente  agenda até N dias depois de hoje (padrão 1 = hoje e amanhã; o Buffer grátis guarda só 10 por rede)
  validade_dias  corte com mais de N dias não entra sozinho, o assunto já esfriou (padrão 5; dá pra postar na mão)
"""
from __future__ import annotations

import json
import os
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from . import acoes

PADRAO = {"automatico": False, "horarios": acoes.HORARIOS_PADRAO, "redes": list(acoes.REDES), "max_por_dia": 3,
          "intervalo_h": 2, "variacao_min": 20, "carencia_min": 30, "dias_a_frente": 1, "validade_dias": 5}
LIMITES = {"max_por_dia": (1, 10), "intervalo_h": (0, 12), "variacao_min": (0, 60), "carencia_min": (0, 1440),
           "dias_a_frente": (0, 6), "validade_dias": (1, 30)}
ANTECEDENCIA = timedelta(minutes=10)    # o Buffer só aceita horário no futuro


def _arq() -> Path:
    return acoes.pasta_cortes() / "postagem.json"


def ler_regras() -> dict:
    r = dict(PADRAO, horarios=os.getenv("HORARIOS_POSTAGEM", "").strip() or PADRAO["horarios"])
    if _arq().exists():
        r.update(json.loads(_arq().read_text(encoding="utf-8")))
    return r


def salvar_regras(novas: dict) -> dict:
    """Confere e grava só as chaves conhecidas. ValueError com a explicação se algo estiver errado."""
    r = ler_regras()
    for k, v in novas.items():
        if k == "automatico":
            r[k] = bool(v)
        elif k == "horarios":
            hs = [h.strip() for h in str(v).replace(";", ",").split(",") if h.strip()]
            if not hs or not all(re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", h) for h in hs):
                raise ValueError("Horários no formato 12:00,18:00,21:00")
            r[k] = ",".join(sorted({datetime.strptime(h, "%H:%M").strftime("%H:%M") for h in hs}))
        elif k == "redes":
            redes = [x for x in v if x in acoes.REDES]
            if not redes:
                raise ValueError("Escolha pelo menos uma rede.")
            r[k] = redes
        elif k in LIMITES:
            mini, maxi = LIMITES[k]
            r[k] = max(mini, min(maxi, int(v)))
    _arq().write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    return r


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


def ocupacao(reg: dict) -> dict[str, list[datetime]]:
    """Horários já usados em cada rede (agendados pelo app, à mão ou no automático)."""
    oc: dict[str, list[datetime]] = {}
    for redes in reg.values():
        for nome, r in redes.items():
            oc.setdefault(nome, []).append(datetime.fromisoformat(r["quando"]).astimezone(acoes.BAHIA))
    return oc


def cabe(t: datetime, usados: list[datetime], regras: dict) -> bool:
    no_dia = sum(1 for x in usados if x.date() == t.date())
    return no_dia < regras["max_por_dia"] and all(abs(t - x) >= timedelta(hours=regras["intervalo_h"]) for x in usados)


def variacao(base: datetime, rede: str, minutos: int) -> timedelta:
    """Sorteio fixo por horário + rede: o plano não muda a cada vez que o app consulta."""
    return timedelta(minutes=random.Random(f"{base:%Y-%m-%d %H:%M}/{rede}").randint(-minutos, minutos))


def horarios_base(agora: datetime, regras: dict) -> list[datetime]:
    hs = sorted(datetime.strptime(h.strip(), "%H:%M").time() for h in regras["horarios"].split(",") if h.strip())
    return [datetime.combine(agora.date() + timedelta(days=d), h, acoes.BAHIA)
            for d in range(regras["dias_a_frente"] + 1) for h in hs]


def na_fila(agora: datetime, regras: dict, reg: dict, dia: date | None = None) -> list[tuple[Path, list[str]]]:
    """Cortes que faltam postar e em quais redes. Mais novos primeiro (dia mais recente; dentro dele 01, 02...).
    Com dia (botão "Agendar o dia"): só os daquele dia, sem carência nem validade, porque você já revisou."""
    raiz = acoes.pasta_cortes()
    if dia:
        pastas = [raiz / dia.isoformat()]
    else:
        limite = agora.date() - timedelta(days=regras["validade_dias"])
        pastas = [p for p in raiz.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)
                  and date.fromisoformat(p.name) >= limite] if raiz.exists() else []
    fila = []
    for pasta in sorted(pastas, key=lambda p: p.name, reverse=True):
        for video in sorted(pasta.glob("*.mp4")) if pasta.exists() else []:
            if video.stem.endswith("_ig"):
                continue
            faltam = [r for r in regras["redes"] if r not in reg.get(acoes.chave(video), {})]
            if not faltam:
                continue
            if not dia:
                # o .txt é o último arquivo que a skill escreve: sem ele o corte ainda está sendo montado
                if not video.with_suffix(".txt").exists():
                    continue
                pronto = datetime.fromtimestamp(video.stat().st_mtime, acoes.BAHIA)
                if agora - pronto < timedelta(minutes=regras["carencia_min"]):
                    continue
            fila.append((video, faltam))
    return fila


def planejar(agora: datetime | None = None, regras: dict | None = None,
             dia: date | None = None) -> tuple[list[dict], list[Path]]:
    """([{"video": Path, "quando": {rede: horário}}], cortes sem vaga até o fim do horizonte). Não posta nada."""
    agora = agora or datetime.now(acoes.BAHIA)
    regras = regras or ler_regras()
    reg = acoes.ler_registro()
    oc = ocupacao(reg)
    bases = horarios_base(agora, regras)
    plano, sem_vaga = [], []
    for video, faltam in na_fila(agora, regras, reg, dia):
        for base in bases:
            quando = {r: base + variacao(base, r, regras["variacao_min"]) for r in faltam}
            if all(t > agora + ANTECEDENCIA and cabe(t, oc.get(r, []), regras) for r, t in quando.items()):
                for r, t in quando.items():
                    oc.setdefault(r, []).append(t)
                plano.append({"video": video, "quando": quando})
                break
        else:
            sem_vaga.append(video)
    return plano, sem_vaga


def executar(plano: list[dict], log=print) -> list[str]:
    """Agenda o plano no Buffer. Devolve os erros (uma rede falhar não impede as outras)."""
    erros = []
    for item in plano:
        video, quando = item["video"], item["quando"]
        log(f"{video.name}: " + ", ".join(f"{r} {t:%d/%m %H:%M}" for r, t in quando.items()))
        for rede, res in acoes.postar_em_todas(video, quando, list(quando)).items():
            log(f"   {rede}: {res}")
            if res.startswith("ERRO"):
                erros.append(f"{video.name} ({rede}): {res[6:]}")
    return erros
