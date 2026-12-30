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
    "modo": "automatico",
    "horarios_postagem": "12:00,18:00,21:00",
    "redes": ["tiktok", "instagram", "youtube"],
    "posts_por_dia": 3,
    "posts_por_rede": {},
    "intervalo_h": 2,
    "variacao_min": 20,
    "dias_a_frente": 1,
    "validade_dias": 5,
    "postagem_automatica": False,
    "carencia_min": 30,
    "youtube_via": "buffer",
    "ritmo_automatico": True,
    "volta_min": 30,
    "buscar_cada_h": 6,
    "limpar_trabalho_dias": 7,
    "limpar_logs_dias": 30,
    "espaco_minimo_gb": 5,
}
LIMITES = {"posts_por_dia": (1, 10), "intervalo_h": (0, 12), "variacao_min": (0, 60), "dias_a_frente": (0, 6),
           "validade_dias": (1, 30), "carencia_min": (0, 1440), "volta_min": (10, 720), "buscar_cada_h": (1, 48),
           "limpar_trabalho_dias": (1, 90), "limpar_logs_dias": (7, 365), "espaco_minimo_gb": (0, 500)}
MODOS = ("manual", "automatico")
VIAS_YOUTUBE = ("buffer", "direto")         # direto = YouTube Data API, sem o Buffer (postador/README.md)
REDES = ("tiktok", "instagram", "youtube")
PRESET_MIGRADO = "principal"                # nome do preset criado com o que o config.yaml antigo tinha
ANTIGOS = {"modo": "manual", "modo_aprovacao": True}     # padrões de antes dos presets (até 2026-12-25)
SEGURO = {"modo": "manual", "modo_aprovacao": True}      # com a config quebrada: nada roda nem posta sozinho


class ErroConfig(ValueError):
    pass


def _padrao() -> dict:
    from . import presets
    return {**GLOBAL, **presets.achatar(presets.PADRAO), "preset": "", "presets": []}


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
    """config.yaml + o primeiro preset ativo (o app mostra esse). Sem preset ativo, as chaves do preset valem o
    padrão e "preset" fica vazio. "presets" = os nomes de todos os ativos."""
    from . import presets
    arquivo = Path(arquivo or ARQUIVO)
    c = _migrar(arquivo)
    ligados = presets.ativos(presets.pasta(arquivo))
    p = ligados[0][0] if ligados else None
    return {**c, **presets.achatar(p or presets.PADRAO), "preset": p["nome"] if p else "",
            "presets": [x["nome"] for x, _ in ligados]}


def ler_todos(arquivo: Path | None = None) -> list[dict]:
    """Uma config por preset ativo (config.yaml + aquele preset), na ordem dos arquivos. É o que a rodada usa."""
    from . import presets
    arquivo = Path(arquivo or ARQUIVO)
    c = _migrar(arquivo)
    ligados = presets.ativos(presets.pasta(arquivo))
    nomes = [p["nome"] for p, _ in ligados]
    return [{**c, **presets.achatar(p), "presets": nomes} for p, _ in ligados]


def mudar(novas: dict, arquivo: Path | None = None, preset: str | None = None) -> dict:
    """Troca valores sem mexer nos comentários: os globais no config.yaml (sem ele, parte do modelo), os do preset
    nos arquivos de todos os presets ativos (preset=NOME: só nesse). Valor errado: ErroConfig, e os arquivos ficam
    como estavam."""
    from . import presets
    arquivo = Path(arquivo or ARQUIVO)
    _migrar(arquivo)
    do_preset = {k: v for k, v in novas.items() if k in presets.PLANAS}
    globais = {k: v for k, v in novas.items() if k not in do_preset}
    alvos = []
    if do_preset:
        alvos = [arq for p, arq in presets.ativos(presets.pasta(arquivo)) if preset in (None, p["nome"])]
        if not alvos:
            raise ErroConfig(f"{', '.join(do_preset)} fica no preset, e nenhum preset está ativo"
                             + (f" com o nome {preset}" if preset else "") + ". Crie um em presets\\ (modelo em "
                             "presets\\exemplos\\modelo.yaml)")
        for arq in alvos:                       # confere todos antes de gravar qualquer um
            presets.conferir(presets.trocar(arq.read_text(encoding="utf-8"), presets.para_preset(do_preset)), arq.name)
    if globais:
        texto = _trocar((arquivo if arquivo.exists() else MODELO).read_text(encoding="utf-8"), globais)
        _conferir(texto, arquivo)
        arquivo.write_text(texto, encoding="utf-8", newline="\n")
    for arq in alvos:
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
    # config de antes dos presets: o que faltava nele valia os padrões de antigamente (manual e com aprovação),
    # não os de hoje. Sem isso, quem nunca escreveu "modo" passaria a rodar e postar sozinho ao atualizar.
    lido = {**ANTIGOS, **lido}
    antigas = {k: v for k, v in lido.items() if k in presets.PLANAS or k == "tema"}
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


def conferir_cadencia(cad: dict, nome_arquivo: str) -> dict:
    """A cadência de um preset (só as chaves escritas; o resto vale o global), com as mesmas regras do global."""
    out = {}
    if "redes" in cad:
        out["redes"] = _lista(cad["redes"])
        if not out["redes"] or set(out["redes"]) - set(REDES):
            raise ErroConfig(f"{nome_arquivo}: redes da cadência precisa ter só estas: {', '.join(REDES)}")
    if "horarios_postagem" in cad:
        try:
            out["horarios_postagem"] = ",".join(sorted({_hora(h) for h in _lista(cad["horarios_postagem"])}))
        except ValueError:
            out["horarios_postagem"] = ""
        if not out["horarios_postagem"]:
            raise ErroConfig(f"{nome_arquivo}: horarios da cadência precisa ser no formato 12:00,18:00")
    for k in ("posts_por_dia", "intervalo_h"):
        if k in cad:
            mini, maxi = LIMITES[k]
            if isinstance(cad[k], bool) or not isinstance(cad[k], int) or not mini <= cad[k] <= maxi:
                raise ErroConfig(f"{nome_arquivo}: {k} da cadência precisa ser um número inteiro de {mini} a {maxi}")
            out[k] = cad[k]
    if "posts_por_rede" in cad:
        out["posts_por_rede"] = _por_rede(cad["posts_por_rede"], nome_arquivo)
    return out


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
    if c["youtube_via"] not in VIAS_YOUTUBE:
        raise ErroConfig(f"{arquivo.name}: youtube_via precisa ser {' ou '.join(VIAS_YOUTUBE)} (está {c['youtube_via']!r})")
    if not isinstance(c["ritmo_automatico"], bool):
        raise ErroConfig(f"{arquivo.name}: ritmo_automatico precisa ser on ou off (está {c['ritmo_automatico']!r})")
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
    c["posts_por_rede"] = _por_rede(c["posts_por_rede"], arquivo.name)
    return c


def _por_rede(v, nome_arquivo: str) -> dict:
    """{rede: N}: teto de posts por dia só nessa rede (abaixo do posts_por_dia). Ex.: {youtube: 1}."""
    v = v or {}
    mini, maxi = LIMITES["posts_por_dia"]
    if not isinstance(v, dict) or set(v) - set(REDES) or any(
            isinstance(n, bool) or not isinstance(n, int) or not mini <= n <= maxi for n in v.values()):
        raise ErroConfig(f"{nome_arquivo}: posts_por_rede precisa ser {{rede: número de {mini} a {maxi}}}, "
                         f"com as redes {', '.join(REDES)} (ex.: {{youtube: 1}})")
    return dict(v)
