"""Config: config.yaml na raiz do repo (o que vale pra tudo) + o preset ativo em presets/ (o nicho de cortes).

config.yaml: modo e regras de postagem (modelo em config.example.yaml; fica fora do Git).
presets/NOME.yaml: de onde vêm os vídeos, como escolher e se espera aprovação (veja clipper/presets.py).
ler() devolve os dois juntos, com os nomes de sempre (canais, cortes_por_dia, modo_aprovacao...).

Sem o arquivo, ou sem alguma chave, vale o padrão. Segredo nunca entra aqui: só no .env.
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO = Path(os.getenv("CLIPPER_CONFIG") or RAIZ / "config.yaml")
MODELO = RAIZ / "config.example.yaml"

GLOBAL = {
    "modo": "manual",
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
LIMITES = {"posts_por_dia": (1, 10), "intervalo_h": (0, 12), "variacao_min": (0, 60), "dias_a_frente": (0, 6),
           "validade_dias": (1, 30), "carencia_min": (0, 1440)}
MODOS = ("manual", "automatico")
REDES = ("tiktok", "instagram", "youtube")
PRESET_MIGRADO = "principal"      # nome do preset criado com o que o config.yaml antigo tinha


class ErroConfig(ValueError):
    pass


def _padrao() -> dict:
    from . import presets
    return {**GLOBAL, **presets.achatar(presets.PADRAO), "preset": ""}


def __getattr__(nome: str):
    # config.PADRAO: tudo junto (global + preset padrão), como ler() devolve sem nenhum preset
    if nome == "PADRAO":
        return _padrao()
    raise AttributeError(nome)


def ler_global(arquivo: Path | None = None) -> dict:
    """Só o config.yaml, sem preset."""
    arquivo = Path(arquivo or ARQUIVO)
    return _conferir(arquivo.read_text(encoding="utf-8") if arquivo.exists() else "", arquivo)


def ler(arquivo: Path | None = None) -> dict:
    """config.yaml + o preset ativo. Sem preset ativo, as chaves do preset valem o padrão e "preset" fica vazio."""
    from . import presets
    arquivo = Path(arquivo or ARQUIVO)
    c = _migrar(arquivo)
    p, _ = presets.ativo(presets.pasta(arquivo))
    return {**c, **presets.achatar(p or presets.PADRAO), "preset": p["nome"] if p else ""}


def mudar(novas: dict, arquivo: Path | None = None) -> dict:
    """Troca valores sem mexer nos comentários: os globais no config.yaml (sem ele, parte do modelo), os do preset
    no arquivo do preset ativo. Valor errado: ErroConfig, e os arquivos ficam como estavam."""
    from . import presets
    arquivo = Path(arquivo or ARQUIVO)
    _migrar(arquivo)
    do_preset = {k: v for k, v in novas.items() if k in presets.PLANAS}
    globais = {k: v for k, v in novas.items() if k not in do_preset}
    if do_preset:
        _, arq = presets.ativo(presets.pasta(arquivo))
        if not arq:
            raise ErroConfig(f"{', '.join(do_preset)} fica no preset, e nenhum preset está ativo. Crie um em "
                             "presets\\ (modelo em presets\\exemplos\\modelo.yaml)")
        presets.conferir(presets.trocar(arq.read_text(encoding="utf-8"), presets.para_preset(do_preset)), arq.name)
    if globais:
        texto = _trocar((arquivo if arquivo.exists() else MODELO).read_text(encoding="utf-8"), globais)
        _conferir(texto, arquivo)
        arquivo.write_text(texto, encoding="utf-8", newline="\n")
    if do_preset:
        presets.mudar(arq, do_preset)
    return ler(arquivo)


def _trocar(texto: str, novas: dict) -> str:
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
    return texto


def _migrar(arquivo: Path) -> dict:
    """config.yaml de antes dos presets (com canais, cortes_por_dia...): essas chaves viram presets/principal.yaml e
    o config.yaml é reescrito a partir do modelo novo, com os seus valores globais. O antigo fica guardado ao lado.
    Devolve o config global já conferido."""
    from . import presets
    texto = arquivo.read_text(encoding="utf-8") if arquivo.exists() else ""
    lido = _yaml(texto, arquivo)
    antigas = {k: v for k, v in lido.items() if k in presets.PLANAS or k == "tema"}
    if not antigas:
        return _conferir(texto, arquivo)
    onde = presets.pasta(arquivo)
    if presets.arquivos(onde):
        raise ErroConfig(f"{arquivo.name}: {', '.join(antigas)} agora fica no preset (pasta presets\\), não aqui")
    # só o que é diferente do padrão: o resto fica escrito como no modelo
    globais = {k: v for k, v in _conferir(yaml.safe_dump({k: v for k, v in lido.items() if k not in antigas}),
                                          arquivo).items() if v != GLOBAL[k]}
    novo = _trocar(MODELO.read_text(encoding="utf-8"), globais)
    _conferir(novo, arquivo)                    # o global conferido antes de gravar; o criar confere o preset
    presets.criar(onde / f"{PRESET_MIGRADO}.yaml", antigas, PRESET_MIGRADO)
    shutil.copy2(arquivo, arquivo.with_name(f"{arquivo.name}.antes-dos-presets"))
    arquivo.write_text(novo, encoding="utf-8", newline="\n")
    return _conferir(novo, arquivo)


def _lista(v) -> list[str]:
    """Aceita [a, b] ou "a, b"."""
    return [x for x in (str(x).strip() for x in (v if isinstance(v, list) else str(v or "").split(","))) if x]


def _hora(v: str) -> str:
    """"9:30" -> "09:30". Sem aspas, o YAML lê 12:00 como o número 720 (base 60, do YAML antigo)."""
    if v.isdigit() and int(v) >= 60:
        v = f"{int(v) // 60}:{int(v) % 60:02}"
    return datetime.strptime(v, "%H:%M").strftime("%H:%M")


def _yaml(texto: str, arquivo: Path) -> dict:
    try:
        lido = yaml.safe_load(texto) or {}
    except yaml.YAMLError as e:
        raise ErroConfig(f"{arquivo.name} está mal escrito: {e}") from e
    if not isinstance(lido, dict):
        raise ErroConfig(f"{arquivo.name} precisa ter linhas no formato chave: valor")
    return lido


def _conferir(texto: str, arquivo: Path) -> dict:
    c = {k: list(v) if isinstance(v, list) else v for k, v in GLOBAL.items()}
    lido = _yaml(texto, arquivo)
    estranhas = sorted(set(lido) - set(GLOBAL))
    if estranhas:
        raise ErroConfig(f"{arquivo.name}: não conheço {', '.join(map(str, estranhas))}. "
                         f"As chaves são: {', '.join(GLOBAL)}")
    c.update(lido)
    for k, (mini, maxi) in LIMITES.items():
        if isinstance(c[k], bool) or not isinstance(c[k], int) or not mini <= c[k] <= maxi:
            raise ErroConfig(f"{arquivo.name}: {k} precisa ser um número inteiro de {mini} a {maxi} (está {c[k]!r})")
    if c["modo"] not in MODOS:
        raise ErroConfig(f"{arquivo.name}: modo precisa ser {' ou '.join(MODOS)} (está {c['modo']!r})")
    if not isinstance(c["postagem_automatica"], bool):
        raise ErroConfig(f"{arquivo.name}: postagem_automatica precisa ser on ou off (está {c['postagem_automatica']!r})")
    try:
        c["horarios_postagem"] = ",".join(sorted({_hora(h) for h in _lista(c["horarios_postagem"])}))
    except ValueError:
        c["horarios_postagem"] = ""
    if not c["horarios_postagem"]:
        raise ErroConfig(f"{arquivo.name}: horarios_postagem precisa ser no formato 12:00,18:00,21:00")
    c["redes"] = _lista(c["redes"])
    if not c["redes"] or set(c["redes"]) - set(REDES):
        raise ErroConfig(f"{arquivo.name}: redes precisa ter pelo menos uma destas: {', '.join(REDES)}")
    return c
