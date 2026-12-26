"""Limpeza de disco da operação contínua (uma vez por dia, pelo worker).

- Pasta de trabalho (~/vnz-cortes/trabalho/NOME) parada há limpar_trabalho_dias dias: apagada inteira. A de um vídeo
  com corte na reserva ou escolhido continua (o `vnz fazer` precisa dela pra montar), mas perde os downloads grandes.
- Log com mais de limpar_logs_dias dias: apagado.
- Os cortes prontos (PASTA_CORTES) nunca são apagados: são seus.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

CASA = Path.home() / "vnz-cortes"
PESADOS = ("audio.*", "video.*", "chat.*", "trecho_*.mp4", "comentarios.*")


def _idade_dias(pasta: Path) -> float:
    """Dias desde a última mudança em qualquer arquivo da pasta."""
    ultimo = max((f.stat().st_mtime for f in pasta.rglob("*") if f.is_file()), default=pasta.stat().st_mtime)
    return (time.time() - ultimo) / 86400


def _tamanho(caminho: Path) -> int:
    if caminho.is_file():
        return caminho.stat().st_size
    return sum(f.stat().st_size for f in caminho.rglob("*") if f.is_file())


def limpar(cfg: dict, em_uso: set[str], trabalho: Path | None = None, logs: Path | None = None) -> dict:
    """em_uso: nomes de pastas de trabalho com corte na reserva ou escolhido. Devolve o que fez (pra log e testes)."""
    trabalho, logs = trabalho or CASA / "trabalho", logs or CASA / "logs"
    feito = {"pastas": [], "aliviadas": [], "logs": [], "bytes": 0}
    for pasta in sorted(trabalho.iterdir()) if trabalho.exists() else []:
        if not pasta.is_dir() or _idade_dias(pasta) < cfg["limpar_trabalho_dias"]:
            continue
        try:
            if pasta.name in em_uso:
                for padrao in PESADOS:
                    for arq in pasta.glob(padrao):
                        feito["bytes"] += _tamanho(arq)
                        arq.unlink()
                feito["aliviadas"].append(pasta.name)
            else:
                feito["bytes"] += _tamanho(pasta)
                shutil.rmtree(pasta)
                feito["pastas"].append(pasta.name)
        except OSError:             # arquivo aberto em outro programa: fica pra amanhã
            continue
    limite = time.time() - cfg["limpar_logs_dias"] * 86400
    for arq in sorted(logs.glob("*")) if logs.exists() else []:
        if arq.suffix in (".log", ".jsonl") and arq.stat().st_mtime < limite:
            try:
                feito["bytes"] += arq.stat().st_size
                arq.unlink()
                feito["logs"].append(arq.name)
            except OSError:
                continue
    return feito


def espaco_livre_gb(*lugares: Path) -> list[tuple[Path, float]]:
    """Espaço livre (GB) no disco de cada lugar que existe."""
    out = []
    for lugar in lugares:
        p = Path(lugar)
        while not p.exists() and p != p.parent:
            p = p.parent
        if p.exists():
            out.append((Path(lugar), shutil.disk_usage(p).free / 1024 ** 3))
    return out
