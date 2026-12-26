"""Log por etapa e por preset: uma linha JSON por etapa que terminou (ou falhou), em
~/vnz-cortes/logs/eventos-AAAA-MM.jsonl. O log de texto (auto-AAAA-MM-DD.log) continua contando os detalhes; este é
o resumo que dá pra filtrar ("o BUSCAR do preset memes falhou quantas vezes essa semana?").
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

PASTA = Path.home() / "vnz-cortes" / "logs"


def registrar(etapa: str, preset: str, ok: bool, msg: str = "", segundos: float = 0.0, pasta: Path | None = None,
              agora: datetime | None = None) -> dict:
    agora = agora or datetime.now()
    ev = {"quando": agora.isoformat(timespec="seconds"), "etapa": etapa, "preset": preset or "",
          "ok": ok, "msg": str(msg)[:500], "segundos": round(segundos, 1)}
    pasta = pasta or PASTA
    pasta.mkdir(parents=True, exist_ok=True)
    with open(pasta / f"eventos-{agora:%Y-%m}.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return ev


def ler(pasta: Path | None = None, ultimos: int = 200) -> list[dict]:
    """Os últimos eventos (dos dois meses mais recentes), mais novo por último."""
    arqs = sorted((pasta or PASTA).glob("eventos-*.jsonl"))[-2:]
    linhas = []
    for arq in arqs:
        for linha in arq.read_text(encoding="utf-8").splitlines():
            try:
                linhas.append(json.loads(linha))
            except ValueError:
                continue
    return linhas[-ultimos:]
