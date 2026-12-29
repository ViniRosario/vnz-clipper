"""O que o app mostra do modo automático: os presets (todos, até os desligados e os quebrados), a fila por etapa de
cada preset e as falhas que dá pra tentar de novo. Só lê: as mudanças são do config, do banco e do postador."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import config, eventos, presets
from .banco import Banco

NOME_ARQUIVO = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}\.yaml")


def arquivo_preset(nome_arquivo: str, onde: Path | None = None) -> Path:
    """O arquivo do preset pelo nome (só "nome.yaml" direto em presets\\: nada de caminho)."""
    if not NOME_ARQUIVO.fullmatch(nome_arquivo or ""):
        raise config.ErroConfig(f"nome de preset inválido: {nome_arquivo!r} (letras minúsculas, números, - e _)")
    return (onde or presets.pasta()) / nome_arquivo


def listar_presets(onde: Path | None = None) -> list[dict]:
    onde = onde or presets.pasta()
    out = []
    for arq in presets.arquivos(onde):
        item = {"arquivo": arq.name, "nome": arq.stem, "ativo": False, "erro": ""}
        try:
            p = presets.ler(arq)
        except config.ErroConfig as e:
            out.append({**item, "erro": str(e)})
            continue
        f = p["fontes"]
        out.append({**item, "nome": p["nome"], "ativo": p["ativo"], "tratamento": p["tratamento"],
                    "auto_publish": p["publicacao"]["auto_publish"], "cortes_por_dia": p["escolha"]["cortes_por_dia"],
                    "layout": p["estilo"]["layout"], "contas": p["publicacao"]["contas"],
                    "fontes": {"canais": len(f["canais"]), "links": len(f["links"]), "pastas": len(f["pastas"]),
                               "drive": len(f["drive"])}})
    return out


def _ultimos_eventos(pasta_eventos: Path | None = None) -> dict:
    ult = {}
    for ev in eventos.ler(pasta_eventos, ultimos=2000):
        ult[(ev["preset"], ev["etapa"])] = ev
    return ult


def fila(banco: Banco, nomes: list[str], pasta_cortes: Path, reg: dict, falhas_envio: dict, pendente,
         hoje: date | None = None, pasta_eventos: Path | None = None) -> list[dict]:
    """Uma linha por preset: quantos estão em cada etapa e como foi a última vez de cada etapa.
    pendente(mp4) -> bool: o corte espera aprovação (vem do postador, que sabe ler a ficha)."""
    hoje = hoje or date.today()
    ult = _ultimos_eventos(pasta_eventos)
    linhas = []
    for nome in nomes:
        # com um preset só, o que é de antes dos presets (sem dono) é dele: a rodada adota na próxima vez
        filtro = None if len(nomes) == 1 else nome
        n = banco.contar(filtro)
        prontos = [c for c in banco.cortes("pronto", filtro) if c.get("arquivo")]
        aprovar = esperando = agendados = 0
        for c in prontos:
            mp4 = pasta_cortes / c["arquivo"]
            if reg.get(c["arquivo"]):
                agendados += 1
            elif mp4.exists():
                if pendente(mp4):
                    aprovar += 1
                else:
                    esperando += 1
        linhas.append({
            "preset": nome,
            "buscar": {"na_fila": n.get("videos_novo", 0) - n["videos_esperando"], "esperando": n["videos_esperando"],
                       "fora": n.get("videos_bloqueado", 0)},
            "escolher": {"reserva": n.get("cortes_reserva", 0)},
            "editar": {"montando": len([c for c in banco.do_dia(hoje.isoformat(), filtro)
                                        if c["status"] == "escolhido"]),
                       "desistiu": n.get("cortes_falhou", 0)},
            "aprovar": {"esperando": aprovar},
            "postar": {"esperando": esperando, "agendados": agendados,
                       "com_erro": sum(1 for c in prontos if any(not f.get("ignorado") for f in
                                                                 falhas_envio.get(c["arquivo"], {}).values()))},
            "ultimo": {etapa: ult.get((nome, etapa)) for etapa in ("buscar", "escolher", "editar")},
        })
    return linhas


def falhas(banco: Banco, falhas_envio: dict, max_envio: int) -> list[dict]:
    """Tudo que falhou e dá pra tentar de novo pelo app: vídeo (BUSCAR/ESCOLHER), corte (EDITAR) e envio (POSTAR)."""
    videos, cortes = banco.com_falha()
    out = [{"tipo": "video", "id": v["id"], "preset": v.get("preset") or "", "titulo": v["titulo"], "url": v["url"],
            "erro": v["motivo"], "tentativas": v["falhas"], "proxima": v.get("proxima_tentativa") or "",
            "desistiu": v["status"] == "bloqueado"} for v in videos]
    out += [{"tipo": "corte", "id": str(c["id"]), "preset": (c.get("video") or {}).get("preset") or "",
             "titulo": c["titulo"], "url": (c.get("video") or {}).get("url", ""), "erro": c.get("motivo") or "",
             "tentativas": c["falhas"], "proxima": c.get("proxima_tentativa") or "",
             "desistiu": c["status"] == "falhou"} for c in cortes]
    for chave, redes in falhas_envio.items():
        for rede, f in redes.items():
            if f.get("ignorado"):           # você descartou no app
                continue
            out.append({"tipo": "envio", "id": chave, "rede": rede, "preset": "", "titulo": chave, "url": "",
                        "erro": f.get("erro", ""), "tentativas": f.get("tentativas", 0),
                        "proxima": f.get("proxima", ""), "desistiu": f.get("tentativas", 0) >= max_envio})
    return out
