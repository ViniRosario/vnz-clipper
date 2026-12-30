"""Presets: um arquivo por nicho de cortes em presets/NOME.yaml (modelo comentado em presets/exemplos/modelo.yaml).

O preset diz de onde vêm os vídeos, como escolher os momentos e se o corte espera aprovação. O que é igual pra
todos (modo, horários e redes de postagem) fica no config.yaml. Os arquivos em presets/ são pessoais (fora do Git);
os de presets/exemplos/ vão pro repo.

Vários presets podem ficar ativos ao mesmo tempo: cada um tem a própria cota do dia e os próprios vídeos.
Chave que faltar vale o PADRAO. Os nomes das chaves não se repetem entre as seções: é assim que o app troca um
valor sem saber em que seção ele está.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import yaml

from . import config

MODELO = config.RAIZ / "presets" / "exemplos" / "modelo.yaml"

PADRAO = {
    "nome": "",
    "ativo": True,
    "tratamento": "longo",
    "fontes": {"canais": [], "links": [], "pastas": [], "drive": [], "drive_filtro": ""},
    "escolha": {"tema": "", "cortes_por_dia": 3, "novos_por_dia": 2, "nota_minima": 85, "max_por_video": 2,
                "dias_novo": 7, "videos_por_rodada": 4, "acervo_abrir": 15, "picos_por_live": 12,
                "duracao_min": 3, "duracao_max": 90, "altura_min": 360},
    "texto": {"nome_canal": "", "marca": "", "idioma": "pt", "tom": "", "regras": "", "tipos": [],
              "hashtags_base": "", "credito": "🎥 Créditos: {canal} — {link}", "rodape": "", "vocabulario": ""},
    "estilo": {"layout": "tweet", "template": "", "logo": "", "versao_ig": False, "legenda": True,
               "titulo_na_tela": True, "cortar_silencio": True, "normalizar_audio": True, "marca_dagua": "",
               "marca_dagua_largura": 220, "marca_dagua_canto": "cima_direita", "desfocar_overlay": True,
               "capa": "auto"},
    "publicacao": {"auto_publish": True, "contas": {}, "cadencia": {}},
}
SECAO = {folha: secao for secao, d in PADRAO.items() if isinstance(d, dict) for folha in d}
LIMITES = {"cortes_por_dia": (1, 10), "novos_por_dia": (0, 10), "nota_minima": (0, 100), "max_por_video": (1, 10),
           "dias_novo": (1, 60), "videos_por_rodada": (1, 20), "acervo_abrir": (0, 200), "picos_por_live": (3, 40),
           "duracao_min": (1, 600), "duracao_max": (2, 600), "altura_min": (0, 2160)}
TRATAMENTOS = ("longo", "curto")
LAYOUTS = ("tweet", "classico", "tela_cheia", "desfocado", "template", "preto")
CANTOS = ("cima_direita", "video_baixo_esquerda")       # onde vai a imagem da marca d'água
IMAGENS = (".png", ".jpg", ".jpeg", ".webp")
CAMINHOS = ("template", "logo", "marca_dagua")
CADENCIA = {"redes": "redes", "horarios": "horarios_postagem", "posts_por_dia": "posts_por_dia",
            "intervalo_h": "intervalo_h", "por_rede": "posts_por_rede"}           # cadência do preset -> chave global que ela troca         # podem ser caminho de imagem (relativo à pasta do preset)
# o que o resto do código lê do preset, com os nomes de sempre (config.ler() devolve tudo junto com o global)
PLANAS = ["preset", "tratamento", *PADRAO["fontes"], *PADRAO["escolha"], *PADRAO["texto"], *PADRAO["estilo"],
          "modo_aprovacao"]
CASA = Path.home() / "vnz-cortes"


def pasta(arquivo_config: Path | None = None) -> Path:
    """presets/ ao lado do config.yaml (num teste com config em pasta temporária, os presets também ficam lá)."""
    if os.getenv("CLIPPER_PRESETS"):
        return Path(os.environ["CLIPPER_PRESETS"])
    return Path(arquivo_config or config.ARQUIVO).parent / "presets"


def arquivos(onde: Path) -> list[Path]:
    return sorted(onde.glob("*.yaml")) if onde.is_dir() else []


def _copia(d: dict) -> dict:
    return {k: _copia(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v for k, v in d.items()}


def conferir(texto: str, nome_arquivo: str) -> dict:
    """Lê e valida o texto de um preset. Devolve o preset completo (com o padrão no que faltou)."""
    p = _copia(PADRAO)
    try:
        lido = yaml.safe_load(texto) or {}
    except yaml.YAMLError as e:
        raise config.ErroConfig(f"{nome_arquivo} está mal escrito: {e}") from e
    if not isinstance(lido, dict):
        raise config.ErroConfig(f"{nome_arquivo} precisa ter linhas no formato chave: valor")
    for chave, valor in lido.items():
        if chave not in PADRAO:
            raise config.ErroConfig(f"{nome_arquivo}: não conheço {chave}. As chaves são: {', '.join(PADRAO)}")
        if isinstance(PADRAO[chave], dict):
            if valor is None:
                continue
            if not isinstance(valor, dict):
                raise config.ErroConfig(f"{nome_arquivo}: {chave} precisa ter as chaves embaixo dele, uma por linha")
            estranhas = sorted(set(valor) - set(PADRAO[chave]))
            if estranhas:
                raise config.ErroConfig(f"{nome_arquivo}: em {chave}, não conheço {', '.join(map(str, estranhas))}. "
                                        f"As chaves são: {', '.join(PADRAO[chave])}")
            p[chave].update(valor)
        else:
            p[chave] = valor
    p["nome"] = str(p["nome"] or Path(nome_arquivo).stem).strip()
    e = p["escolha"]
    for k, (mini, maxi) in LIMITES.items():
        if isinstance(e[k], bool) or not isinstance(e[k], int) or not mini <= e[k] <= maxi:
            raise config.ErroConfig(f"{nome_arquivo}: {k} precisa ser um número inteiro de {mini} a {maxi} "
                                    f"(está {e[k]!r})")
    if e["duracao_min"] >= e["duracao_max"]:
        raise config.ErroConfig(f"{nome_arquivo}: duracao_min ({e['duracao_min']}) precisa ser menor que duracao_max "
                                f"({e['duracao_max']})")
    if e["novos_por_dia"] > e["cortes_por_dia"]:
        raise config.ErroConfig(f"{nome_arquivo}: novos_por_dia ({e['novos_por_dia']}) não pode passar de "
                                f"cortes_por_dia ({e['cortes_por_dia']})")
    e["tema"] = str(e["tema"] or "").strip()
    for k, valor in (("ativo", p["ativo"]), ("auto_publish", p["publicacao"]["auto_publish"])):
        if not isinstance(valor, bool):
            raise config.ErroConfig(f"{nome_arquivo}: {k} precisa ser on ou off (está {valor!r})")
    if p["tratamento"] not in TRATAMENTOS:
        raise config.ErroConfig(f"{nome_arquivo}: tratamento precisa ser {' ou '.join(TRATAMENTOS)} "
                                f"(está {p['tratamento']!r})")
    for k in ("canais", "links"):
        lista = p["fontes"][k] or []
        if not isinstance(lista, list) or not all(isinstance(x, str) and x.startswith("http") for x in lista):
            raise config.ErroConfig(f"{nome_arquivo}: {k} precisa ser uma lista de links (https://...)")
        p["fontes"][k] = [x.strip() for x in lista]
    drive = p["fontes"]["drive"] or []
    if not isinstance(drive, list) or not all(isinstance(x, str) and "drive.google.com" in x for x in drive):
        raise config.ErroConfig(f"{nome_arquivo}: drive precisa ser uma lista de links de pasta do Google Drive "
                                f"(https://drive.google.com/drive/folders/...)")
    p["fontes"]["drive"] = [x.strip() for x in drive]
    if isinstance(p["fontes"]["drive_filtro"], (dict, list, bool)):
        raise config.ErroConfig(f"{nome_arquivo}: drive_filtro precisa ser um texto (ex.: \"ANO NOVO, DIA\")")
    p["fontes"]["drive_filtro"] = str(p["fontes"]["drive_filtro"] or "").strip()
    pastas = p["fontes"]["pastas"] or []
    if not isinstance(pastas, list) or not all(isinstance(x, str) and x.strip() for x in pastas):
        raise config.ErroConfig(f"{nome_arquivo}: pastas precisa ser uma lista de caminhos de pasta")
    p["fontes"]["pastas"] = [x.strip() for x in pastas]
    tx = p["texto"]
    for k, v in tx.items():
        if k == "tipos":
            if not isinstance(v or [], list) or not all(isinstance(x, str) for x in v or []):
                raise config.ErroConfig(f"{nome_arquivo}: tipos precisa ser uma lista de nomes (ex.: [surto, piada])")
            tx[k] = [x.strip() for x in v or [] if x.strip()]
        elif isinstance(v, (dict, list, bool)):
            raise config.ErroConfig(f"{nome_arquivo}: {k} precisa ser um texto (está {v!r})")
        else:
            tx[k] = str(v if v is not None else "").strip()
    if not tx["idioma"]:
        tx["idioma"] = PADRAO["texto"]["idioma"]
    es = p["estilo"]
    for k, v in es.items():
        if isinstance(PADRAO["estilo"][k], bool):
            if not isinstance(v, bool):
                raise config.ErroConfig(f"{nome_arquivo}: {k} precisa ser on ou off (está {v!r})")
        elif k == "marca_dagua_largura":
            if isinstance(v, bool) or not isinstance(v, int) or not 60 <= v <= 1080:
                raise config.ErroConfig(f"{nome_arquivo}: marca_dagua_largura precisa ser um número inteiro de 60 "
                                        f"a 1080 (está {v!r})")
        elif k != "capa":
            es[k] = str(v if v is not None else "").strip()
    if es["layout"] not in LAYOUTS:
        raise config.ErroConfig(f"{nome_arquivo}: layout precisa ser um destes: {', '.join(LAYOUTS)} "
                                f"(está {es['layout']!r})")
    if es["marca_dagua_canto"] not in CANTOS:
        raise config.ErroConfig(f"{nome_arquivo}: marca_dagua_canto precisa ser {' ou '.join(CANTOS)} "
                                f"(está {es['marca_dagua_canto']!r})")
    if es["layout"] == "template" and not es["template"]:
        raise config.ErroConfig(f"{nome_arquivo}: o layout template precisa da imagem de fundo em template")
    for k in ("template", "logo"):
        if es[k] and not es[k].lower().endswith(IMAGENS):
            raise config.ErroConfig(f"{nome_arquivo}: {k} precisa ser uma imagem ({', '.join(IMAGENS)})")
    pub = p["publicacao"]
    contas = pub["contas"] or {}
    if not isinstance(contas, dict) or set(contas) - set(config.REDES) or \
            not all(isinstance(v, str) for v in contas.values()):
        raise config.ErroConfig(f"{nome_arquivo}: contas precisa ser rede: canal do Buffer (redes: "
                                f"{', '.join(config.REDES)}), ex.: tiktok: memesdodia")
    pub["contas"] = {k: v.strip() for k, v in contas.items() if v and v.strip()}
    cad = pub["cadencia"] or {}
    if not isinstance(cad, dict) or set(cad) - set(CADENCIA):
        raise config.ErroConfig(f"{nome_arquivo}: cadencia só aceita {', '.join(CADENCIA)}")
    pub["cadencia"] = config.conferir_cadencia({CADENCIA[k]: v for k, v in cad.items() if v not in (None, "", [])},
                                               nome_arquivo)
    capa = es["capa"]
    if isinstance(capa, bool) or not (capa in ("auto", "inicio") or isinstance(capa, (int, float)) and capa >= 0):
        raise config.ErroConfig(f"{nome_arquivo}: capa precisa ser auto, inicio ou o segundo do vídeo (ex.: 2.5)")
    return p


def eh_imagem(valor: str) -> bool:
    return str(valor or "").lower().endswith(IMAGENS)


def ler(arquivo: Path) -> dict:
    """Lê e valida. Imagem com caminho relativo (template, logo, marca d'água) vale a partir da pasta do preset."""
    arquivo = Path(arquivo)
    p = conferir(arquivo.read_text(encoding="utf-8"), arquivo.name)
    for k in CAMINHOS:
        v = p["estilo"][k]
        if v and (k != "marca_dagua" or eh_imagem(v)) and not Path(v).expanduser().is_absolute():
            p["estilo"][k] = str((arquivo.parent / v).resolve())
    return p


def achar(nome: str, onde: Path) -> dict | None:
    """O preset com esse nome, ligado ou não (um corte feito por um preset que você desligou continua indo pra conta
    dele). None se não existe ou está quebrado."""
    for arq in arquivos(onde):
        try:
            p = ler(arq)
        except config.ErroConfig:
            continue
        if p["nome"] == nome:
            return p
    return None


def ativos(onde: Path) -> list[tuple[dict, Path]]:
    """Os presets ligados e os arquivos deles, em ordem alfabética do arquivo. Dois com o mesmo nome: ErroConfig."""
    ligados = [(p, arq) for arq in arquivos(onde) for p in [ler(arq)] if p["ativo"]]
    nomes = [p["nome"] for p, _ in ligados]
    repetidos = sorted({n for n in nomes if nomes.count(n) > 1})
    if repetidos:
        raise config.ErroConfig(f"dois presets ativos com o mesmo nome ({', '.join(repetidos)}): troque o nome de um")
    return ligados


def ativo(onde: Path) -> tuple[dict | None, Path | None]:
    """O primeiro preset ativo (o que o app mostra) e o arquivo dele. (None, None) se não tem nenhum."""
    ligados = ativos(onde)
    return ligados[0] if ligados else (None, None)


def achatar(p: dict) -> dict:
    """Preset -> as chaves de sempre (canais, cortes_por_dia, modo_aprovacao...), que o resto do código já lê."""
    return {"preset": p["nome"], "tratamento": p["tratamento"], **p["fontes"], **p["escolha"], **p["texto"],
            **p["estilo"], "contas": p["publicacao"]["contas"], "cadencia": p["publicacao"]["cadencia"],
            "modo_aprovacao": not p["publicacao"]["auto_publish"]}


# o que a skill (vnz.py) lê do preset.json, com os nomes do config.json dela
PARA_SKILL = {"nome_canal": "nome_canal", "marca": "marca", "idioma": "idioma", "vocabulario": "vocabulario",
              "hashtags_base": "hashtags_padrao", "credito": "credito", "rodape": "rodape", "tom": "tom",
              "regras": "regras", "tipos": "tipos", "canais": "canais", "nota_minima": "nota_minima",
              "preset": "preset", "tratamento": "tratamento", "duracao_min": "duracao_min",
              "duracao_max": "duracao_max", "altura_min": "altura_min",
              # estilo: a skill chama o layout de "estilo" desde antes dos presets
              "layout": "estilo", "template": "template", "logo": "logo", "versao_ig": "versao_ig",
              "legenda": "legenda", "titulo_na_tela": "titulo_na_tela", "cortar_silencio": "cortar_silencio",
              "normalizar_audio": "normalizar_audio", "marca_dagua": "marca_dagua",
              "marca_dagua_largura": "marca_dagua_largura", "marca_dagua_canto": "marca_dagua_canto",
              "desfocar_overlay": "desfocar_overlay", "capa": "capa"}


def para_skill(cfg: dict) -> dict:
    """Config já juntada (config.ler()) -> o preset.json que a skill usa. Vai tudo, até o vazio: com preset, a
    identidade do canal (nome, @, hashtags, crédito) é só a dele, nada do config.json pessoal da skill."""
    return {destino: cfg[k] for k, destino in PARA_SKILL.items() if k in cfg}


def gravar_para_skill(cfg: dict, casa: Path | None = None) -> Path:
    """Grava o preset.json da skill em ~/vnz-cortes/presets/ e devolve o caminho (vai no --preset do vnz)."""
    nome = re.sub(r"[^\w-]+", "-", cfg.get("preset") or "sem-preset").strip("-").lower() or "preset"
    arq = Path(casa or CASA) / "presets" / f"{nome}.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(para_skill(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
    return arq


def para_preset(planas: dict) -> dict:
    """O contrário do achatar: chaves de sempre -> chaves do preset (modo_aprovacao vira auto_publish)."""
    out = {}
    for k, v in planas.items():
        if k == "modo_aprovacao":
            if not isinstance(v, bool):
                raise config.ErroConfig(f"modo_aprovacao precisa ser on ou off (está {v!r})")
            out["auto_publish"] = not v
        elif k != "preset":
            out[k] = v
    return out


def _escrever_valor(valor) -> str:
    if isinstance(valor, bool):
        return "on" if valor else "off"
    if isinstance(valor, list):
        return "[" + ", ".join(valor) + "]"
    if isinstance(valor, str) and "\n" in valor:
        return json.dumps(valor, ensure_ascii=False)      # o YAML lê string JSON com \n normalmente
    # entre aspas: vazio, o que o YAML leria como outra coisa (": ", " #", listas) e o que começa com um caractere
    # especial do YAML (o "@" do @seucanal quebrava o arquivo)
    if isinstance(valor, str) and (valor == "" or re.search(r"[:#,\[\]{}]|^[\s@`!&*|>%'\"?-]|\s$", valor)):
        return '"' + valor.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return str(valor)


def trocar(texto: str, novas: dict) -> str:
    """Troca valores no texto do preset sem mexer nos comentários. Chave que falta entra embaixo da seção dela."""
    for chave, valor in novas.items():
        escrito = _escrever_valor(valor)

        def linha(m, chave=chave, valor=valor, escrito=escrito):
            recuo, comentario = m.group(1), m.group(2) or ""
            if isinstance(valor, list) and valor:          # lista com itens: um por linha, embaixo da chave
                return f"{recuo}{chave}:{comentario}" + "".join(f"\n{recuo}  - {x}" for x in valor)
            return f"{recuo}{chave}: {escrito}{comentario}"

        # o valor antigo sai junto: lista "- item" ou texto em várias linhas, mais recuados que a chave
        texto, trocou = re.subn(rf"^([ \t]*){re.escape(chave)}:[^#\n]*?([ \t]*#.*)?$(?:\n\1[ \t]+\S.*|\n\1- .*)*", linha,
                                texto, count=1, flags=re.M)
        if trocou:
            continue
        secao = SECAO.get(chave)       # chave que não estava no arquivo: lista entra como [a, b]
        if not secao:
            texto = f"{texto.rstrip()}\n{chave}: {escrito}\n"
        elif re.search(rf"^{secao}:", texto, re.M):
            texto = re.sub(rf"^{secao}:.*$", lambda m: f"{m.group(0)}\n  {chave}: {escrito}", texto, count=1,
                           flags=re.M)
        else:
            texto = f"{texto.rstrip()}\n\n{secao}:\n  {chave}: {escrito}\n"
    return texto


def mudar(arquivo: Path, novas: dict) -> dict:
    """Troca valores (chaves de sempre ou do preset) no arquivo do preset. Valor errado: ErroConfig, e o arquivo
    fica como estava."""
    arquivo = Path(arquivo)
    texto = trocar(arquivo.read_text(encoding="utf-8"), para_preset(novas))
    p = conferir(texto, arquivo.name)
    arquivo.write_text(texto, encoding="utf-8", newline="\n")
    return p


def criar(arquivo: Path, valores: dict, nome: str = "") -> dict:
    """Novo preset a partir do modelo comentado. Valores com as chaves de sempre ou do preset."""
    arquivo = Path(arquivo)
    novas = {"nome": nome or arquivo.stem, **para_preset(valores)}
    texto = trocar(MODELO.read_text(encoding="utf-8"), novas)
    # o modelo explica o que é o arquivo; o preset criado diz de onde veio
    texto = re.sub(r"\A(#.*\n)+", f"# Preset {novas['nome']} (modelo comentado: presets\\\\exemplos\\\\modelo.yaml)\n",
                   texto)
    p = conferir(texto, arquivo.name)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(texto, encoding="utf-8", newline="\n")
    return p
