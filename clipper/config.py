"""Config do modo automático: config.yaml na raiz do repo (modelo em config.example.yaml; fica fora do Git).

Sem o arquivo, ou sem alguma chave, vale o PADRAO. Segredo nunca entra aqui: só no .env.
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO = Path(os.getenv("CLIPPER_CONFIG") or RAIZ / "config.yaml")
MODELO = RAIZ / "config.example.yaml"

PADRAO = {
    "modo": "manual",
    "canais": ["https://www.youtube.com/@LOUDCoringa", "https://www.twitch.tv/coringa"],
    "tema": "",
    "cortes_por_dia": 3,
    "novos_por_dia": 2,
    "nota_minima": 85,
    "max_por_video": 2,
    "dias_novo": 7,
    "videos_por_rodada": 4,
    "acervo_abrir": 15,
    "picos_por_live": 12,
    "modo_aprovacao": True,
    "horarios_postagem": "12:00,18:00,21:00",
    "redes": ["tiktok", "instagram", "youtube"],
    "posts_por_dia": 3,
    "intervalo_h": 2,
    "variacao_min": 20,
    "dias_a_frente": 1,
    "validade_dias": 5,
    "postagem_automatica": False,
    "carencia_min": 30,
}
LIMITES = {"cortes_por_dia": (1, 10), "novos_por_dia": (0, 10), "nota_minima": (0, 100), "max_por_video": (1, 10),
           "dias_novo": (1, 60), "videos_por_rodada": (1, 20), "acervo_abrir": (0, 200), "picos_por_live": (3, 40), "posts_por_dia": (1, 10),
           "intervalo_h": (0, 12), "variacao_min": (0, 60), "dias_a_frente": (0, 6), "validade_dias": (1, 30),
           "carencia_min": (0, 1440)}
MODOS = ("manual", "automatico")
REDES = ("tiktok", "instagram", "youtube")


class ErroConfig(ValueError):
    pass


def ler(arquivo: Path | None = None) -> dict:
    arquivo = Path(arquivo or ARQUIVO)
    return _conferir(arquivo.read_text(encoding="utf-8") if arquivo.exists() else "", arquivo)


def mudar(novas: dict, arquivo: Path | None = None) -> dict:
    """Troca valores no config.yaml sem mexer nos comentários. Sem o arquivo, parte do modelo. Valor errado:
    ErroConfig, e o arquivo fica como estava."""
    arquivo = Path(arquivo or ARQUIVO)
    texto = (arquivo if arquivo.exists() else MODELO).read_text(encoding="utf-8")
    for chave, valor in novas.items():
        if isinstance(valor, bool):
            valor = "on" if valor else "off"
        elif isinstance(valor, list):
            valor = ", ".join(valor)
        # a lista escrita em linhas "- item" embaixo da chave sai junto
        texto, trocou = re.subn(rf"^{re.escape(chave)}:[^#\n]*?([ \t]*#.*)?$(?:\n[ \t]*- .*)*",
                                lambda m: f"{chave}: {valor}{m.group(1) or ''}", texto, count=1, flags=re.M)
        if not trocou:
            texto = f"{texto.rstrip()}\n{chave}: {valor}\n"
    c = _conferir(texto, arquivo)
    arquivo.write_text(texto, encoding="utf-8", newline="\n")
    return c


def _lista(v) -> list[str]:
    """Aceita [a, b] ou "a, b"."""
    return [x for x in (str(x).strip() for x in (v if isinstance(v, list) else str(v or "").split(","))) if x]


def _hora(v: str) -> str:
    """"9:30" -> "09:30". Sem aspas, o YAML lê 12:00 como o número 720 (base 60, do YAML antigo)."""
    if v.isdigit() and int(v) >= 60:
        v = f"{int(v) // 60}:{int(v) % 60:02}"
    return datetime.strptime(v, "%H:%M").strftime("%H:%M")


def _conferir(texto: str, arquivo: Path) -> dict:
    c = {k: list(v) if isinstance(v, list) else v for k, v in PADRAO.items()}
    try:
        lido = yaml.safe_load(texto) or {}
    except yaml.YAMLError as e:
        raise ErroConfig(f"{arquivo.name} está mal escrito: {e}") from e
    if not isinstance(lido, dict):
        raise ErroConfig(f"{arquivo.name} precisa ter linhas no formato chave: valor")
    estranhas = sorted(set(lido) - set(PADRAO))
    if estranhas:
        raise ErroConfig(f"{arquivo.name}: não conheço {', '.join(map(str, estranhas))}. "
                         f"As chaves são: {', '.join(PADRAO)}")
    c.update(lido)
    for k, (mini, maxi) in LIMITES.items():
        if isinstance(c[k], bool) or not isinstance(c[k], int) or not mini <= c[k] <= maxi:
            raise ErroConfig(f"{arquivo.name}: {k} precisa ser um número inteiro de {mini} a {maxi} (está {c[k]!r})")
    if c["modo"] not in MODOS:
        raise ErroConfig(f"{arquivo.name}: modo precisa ser {' ou '.join(MODOS)} (está {c['modo']!r})")
    for k in ("modo_aprovacao", "postagem_automatica"):
        if not isinstance(c[k], bool):
            raise ErroConfig(f"{arquivo.name}: {k} precisa ser on ou off (está {c[k]!r})")
    try:
        c["horarios_postagem"] = ",".join(sorted({_hora(h) for h in _lista(c["horarios_postagem"])}))
    except ValueError:
        c["horarios_postagem"] = ""
    if not c["horarios_postagem"]:
        raise ErroConfig(f"{arquivo.name}: horarios_postagem precisa ser no formato 12:00,18:00,21:00")
    c["redes"] = _lista(c["redes"])
    if not c["redes"] or set(c["redes"]) - set(REDES):
        raise ErroConfig(f"{arquivo.name}: redes precisa ter pelo menos uma destas: {', '.join(REDES)}")
    if not isinstance(c["canais"], list) or not c["canais"] or not all(
            isinstance(x, str) and x.startswith("http") for x in c["canais"]):
        raise ErroConfig(f"{arquivo.name}: canais precisa ser uma lista de links (https://...)")
    c["tema"] = str(c["tema"] or "").strip()
    if c["novos_por_dia"] > c["cortes_por_dia"]:
        raise ErroConfig(f"{arquivo.name}: novos_por_dia ({c['novos_por_dia']}) não pode passar de cortes_por_dia "
                         f"({c['cortes_por_dia']})")
    return c
