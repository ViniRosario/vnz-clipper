"""EDITAR: monta os escolhidos do dia com o `vnz fazer`, o mesmo do modo manual.

Cada corte sai com uma ficha .json ao lado do .mp4. É por ela que se sabe quais ficaram prontos, mesmo que o PC
tenha desligado no meio da montagem.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Callable

from .banco import Banco, na_vez
from .escolher import TRABALHO, limpar, saida_no_log

Montar = Callable[[str, list], None]        # recebe a pasta de trabalho e os momentos


def montador(log) -> Montar:
    from tarefas import ErroSkill, rodar_skill

    def montar(pasta: str, momentos: list[dict]) -> None:
        (TRABALHO / pasta / "escolhidos.json").write_text(json.dumps(momentos, ensure_ascii=False, indent=2),
                                                         encoding="utf-8")
        try:
            rodar_skill(saida_no_log(log), "fazer", pasta)
        except ErroSkill as e:
            if e.codigo != 4:               # 4 = algum trecho não baixou, mas os outros saíram
                raise

    return montar


def conferir(banco: Banco, pasta_cortes: Path) -> None:
    """Marca como prontos os escolhidos que já têm ficha na pasta dos cortes."""
    escolhidos = {c["id"]: c for c in banco.cortes("escolhido")}
    if not escolhidos or not pasta_cortes.exists():
        return
    # a skill grava na pasta do dia em que montou: corte feito antes do dia dele fica numa pasta mais antiga
    desde = min([c["dia"] for c in escolhidos.values() if c["dia"]] + [date.today().isoformat()])
    for ficha in pasta_cortes.glob("????-??-??/*.json"):
        if ficha.parent.name < desde:
            continue
        try:
            id = json.loads(ficha.read_text(encoding="utf-8")).get("id")
        except (OSError, ValueError, AttributeError):
            continue
        if id in escolhidos:
            banco.pronto(id, f"{ficha.parent.name}/{ficha.stem}.mp4")


def editar(cfg: dict, banco: Banco, hoje: date, pasta_cortes: Path, montar: Montar, log=print) -> bool:
    """Monta o que falta do dia. Devolve False se algum corte não saiu (fica pra próxima rodada)."""
    conferir(banco, pasta_cortes)
    por_video: dict[str, list[dict]] = {}
    for c in banco.do_dia(hoje.isoformat(), cfg.get("preset") or None):
        if c["status"] == "escolhido" and na_vez(c):        # falhou há pouco: espera antes de tentar de novo
            por_video.setdefault(c["video_id"], []).append(c)
    if not por_video:
        log("nada pra montar")
    aprovacao = "pendente" if cfg["modo_aprovacao"] else "aprovado"
    faltou = False
    for cortes in por_video.values():
        video, motivo = cortes[0]["video"], "o trecho não baixou"
        log(f"montando {len(cortes)} corte(s) de {video['titulo']}")
        try:
            montar(video["pasta"], [{**c["momento"], "auto": {"id": c["id"], "origem": c["origem"],
                                                              "aprovacao": aprovacao,
                                                              "preset": cfg.get("preset") or None}} for c in cortes])
        except Exception as e:              # um vídeo com problema não derruba os outros
            motivo = str(e)[:250]
            log(f"deu erro na montagem, sigo com o próximo: {e}")
        conferir(banco, pasta_cortes)
        ainda = {c["id"] for c in banco.cortes("escolhido")}
        for c in cortes:
            if c["id"] in ainda:
                faltou = True
                banco.corte_falhou(c["id"], motivo)
                log(f"não saiu: {c['titulo']} ({motivo})")
        if not ainda & {c["id"] for c in cortes}:
            limpar(TRABALHO / video["pasta"], "trecho_*.mp4", "video.*")
    return not faltou
