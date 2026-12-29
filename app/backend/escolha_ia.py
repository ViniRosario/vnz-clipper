"""Escolha dos momentos pelo Claude Code (claude -p): regras gerais da SKILL.md + regras do nicho (preset.json que
o preparar deixa na pasta de trabalho)."""
from __future__ import annotations

import base64
import csv
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SKILL_MD = RAIZ / ".claude" / "skills" / "vnz-cortes" / "SKILL.md"


class ErroClaude(RuntimeError):
    """O Claude não respondeu (sem instalação, login ou limite): tentar com outro vídeo não adianta."""


def achar_claude() -> str | None:
    """Caminho do Claude Code de linha de comando (instalador nativo põe em ~/.local/bin)."""
    for c in (shutil.which("claude"), Path.home() / ".local" / "bin" / "claude.exe",
              Path(os.getenv("APPDATA", "")) / "npm" / "claude.cmd"):
        if c and Path(c).exists():
            return str(c)
    return None


def _num(texto) -> int:
    try:
        return int(float(str(texto or "").replace(",", ".")))
    except ValueError:
        return 0


def _views(l: dict) -> int:
    return sum(_num(l.get(c)) for c in ("views_tiktok", "views_shorts", "views_reels"))


def _desempenho(l: dict) -> str:
    """Os números que o app puxa sozinho das redes (metricas.py) ou que você anotou."""
    partes = [f"{nome} {l.get(c)}" for nome, c in (("TikTok", "views_tiktok"), ("Shorts", "views_shorts"),
                                                    ("Reels", "views_reels")) if (l.get(c) or "").strip()]
    if (l.get("retencao_%") or "").strip():
        partes.append(f"retenção {l['retencao_%']}%")
    return f"views: {', '.join(partes)}" if partes else "views: ainda sem números"


def _historico_recente(pasta_cortes: Path, n: int = 30) -> str:
    arq = pasta_cortes / "historico.csv"
    if not arq.exists():
        return "(nenhum vídeo ainda)"
    with open(arq, encoding="utf-8-sig") as f:
        todas = list(csv.DictReader(f, delimiter=";"))
    linhas = todas[-n:]
    texto = "\n".join(f"- {l.get('data')}: {l.get('titulo')} ({l.get('tipo') or 'tipo ?'}, {l.get('duracao_s') or '?'} s; "
                      f"{_desempenho(l)})" for l in linhas) or "(nenhum vídeo ainda)"
    com_numeros = sorted((l for l in todas[-60:] if _views(l)), key=_views, reverse=True)
    if len(com_numeros) >= 6:
        linha = lambda l: (f"- {l.get('titulo')} ({l.get('tipo') or 'tipo ?'}, {l.get('duracao_s') or '?'} s, "
                           f"{_views(l)} views no total, retenção {l.get('retencao_%') or '?'}%)")
        texto += ("\n\n# O QUE O PÚBLICO MAIS ASSISTIU (números reais das redes)\nUse como pista do que funciona "
                  "(tipo de momento, duração, jeito do título e do gancho) e dê nota maior a momentos parecidos com "
                  "os de cima. Não repita os temas.\nMais assistidos:\n"
                  + "\n".join(linha(l) for l in com_numeros[:5])
                  + "\nMenos assistidos:\n" + "\n".join(linha(l) for l in com_numeros[-3:]))
    return texto


TIPOS_GERAIS = ["história", "surto", "resposta ao chat", "opinião", "convidado", "valor/compra", "reação",
                "falha em jogo", "piada"]


def ler_preset(pasta_trabalho: Path) -> dict:
    try:
        return json.loads((Path(pasta_trabalho) / "preset.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def regras_do_nicho(preset: dict) -> str:
    """O pedaço do pedido que muda de nicho pra nicho."""
    partes = [f"Preset: {preset.get('preset') or '(sem nome)'}"]
    if preset.get("tom"):
        partes.append(f"Tom dos textos: {preset['tom']}")
    if preset.get("regras"):
        partes.append(f"Regras do nicho:\n{preset['regras']}")
    if preset.get("hashtags_padrao"):
        partes.append(f"Hashtags que sempre entram (não precisa repetir): {preset['hashtags_padrao']}")
    if preset.get("vocabulario"):
        partes.append(f"Nomes com a grafia certa: {preset['vocabulario']}")
    return "\n".join(partes)


def _ler_info(pasta_trabalho: Path) -> dict:
    try:
        return json.loads((pasta_trabalho / "info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _hms(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _json_da_resposta(texto: str):
    t = re.sub(r"```(json)?", "", texto)
    ini, fim = t.find("["), t.rfind("]")
    if ini < 0 or fim < ini:
        raise ValueError("o Claude não devolveu uma lista JSON")
    t = re.sub(r",\s*([\]}])", r"\1", t[ini:fim + 1])
    return json.loads(t)


def _imagens(pasta_trabalho: Path) -> list[Path]:
    """Os quadros que o `vnz curto` tirou do vídeo (q1.jpg, q2.jpg…), em ordem."""
    return sorted((pasta_trabalho / "quadros").glob("q*.jpg"), key=lambda q: int(re.sub(r"\D", "", q.stem) or 0))


def _perguntar(claude: str, instrucao: str, contexto: str, pasta_trabalho: Path, imagens: list[Path]):
    """Roda o claude -p sem ferramentas. Com imagens, a mensagem vai em stream-json com os quadros dentro dela
    (continua sem ferramentas: o Claude vê as imagens sem poder abrir arquivo nenhum). Devolve (código, texto, erro)."""
    base = [claude, "-p", "--tools", "", "--strict-mcp-config"]
    kw = dict(text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=900, cwd=str(pasta_trabalho),
              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not imagens:
        r = subprocess.run(base[:2] + [instrucao, "--output-format", "text"] + base[2:], input=contexto, **kw)
        return r.returncode, r.stdout, r.stderr
    conteudo = [{"type": "text", "text": f"{instrucao}\n\n{contexto}"}] + [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                     "data": base64.b64encode(q.read_bytes()).decode()}} for q in imagens]
    msg = {"type": "user", "message": {"role": "user", "content": conteudo}}
    r = subprocess.run(base + ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"],
                       input=json.dumps(msg) + "\n", **kw)
    texto = ""
    for linha in r.stdout.splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("type") == "result":
            texto = d.get("result") or ""
            if d.get("is_error"):
                return 1, "", texto or r.stderr
    return r.returncode, texto, r.stderr


def escolher_momentos(pasta_trabalho: Path, quantos: int, pasta_cortes: Path, log=print,
                      usados: list[str] = (), nota_minima: int | None = None) -> list[dict]:
    """usados: títulos já escolhidos que ainda não estão no historico.csv (fila do modo automático)."""
    claude = achar_claude()
    if not claude:
        raise ErroClaude("Claude Code não está instalado neste PC. Instale com o comando do README do app e "
                         "faça login uma vez rodando 'claude' no terminal.")
    candidatos = (pasta_trabalho / "candidatos.txt").read_text(encoding="utf-8")
    regras = SKILL_MD.read_text(encoding="utf-8")
    preset = ler_preset(pasta_trabalho)
    nota = int(nota_minima if nota_minima is not None else preset.get("nota_minima") or 85)
    tipos = preset.get("tipos") or TIPOS_GERAIS
    pedido = quantos + 2
    fila = "".join(f"\n- {t}" for t in usados)
    contexto = (
        f"# REGRAS GERAIS (SKILL.md)\n{regras}\n\n"
        f"# REGRAS DO NICHO (valem mais que as gerais quando as duas falam da mesma coisa)\n{regras_do_nicho(preset)}\n\n"
        f"# VÍDEOS JÁ POSTADOS (não repita tema nem trecho)\n{_historico_recente(pasta_cortes)}{fila}\n\n"
        f"# CANDIDATOS DO VÍDEO\n{candidatos}\n"
    )
    instrucao = (
        f"Você é a parte criativa da skill vnz-cortes descrita acima. Leia os CANDIDATOS DO VÍDEO e escolha os "
        f"{pedido} melhores momentos seguindo à risca as REGRAS GERAIS (seções 'Como escolher momentos', 'Regras de "
        f"retenção' e 'Títulos') e as REGRAS DO NICHO. Escreva o 'titulo' como frase normal (só a 1ª "
        f"letra maiúscula), até ~45 letras. Aplique a 'Checagem do gancho' em cada título (fique com a melhor de 3 "
        f"opções, nota mínima 4) e as regras do 'post' (frase que puxa o clique nos primeiros 125 caracteres, "
        f"uma pergunta só, 1 ou 2 hashtags do assunto; as do nicho entram sozinhas). Use 'tipo' com um destes: "
        f"{', '.join(tipos)}. Não escreva 'comentarios' nem 'congela'. Em "
        f"'destaques' ponha os nomes próprios e marcas do trecho com a grafia certa, mesmo que a transcrição erre. Só "
        f"entregue momentos com nota {nota} ou mais, mesmo que sobrem menos que {pedido}: qualidade antes de volume. "
        f"Responda SOMENTE com a lista JSON no formato do momentos.json, sem "
        f"nenhum texto antes ou depois. Não use ferramentas."
    )
    info = _ler_info(pasta_trabalho)
    if info.get("curto"):                       # tratamento curto: o vídeo vai inteiro, só falta título, post e nota
        pedido, fim = 1, _hms(info.get("duracao") or 0)
        instrucao = (
            f"Você é a parte criativa da skill vnz-cortes descrita acima. O vídeo dos CANDIDATOS é CURTO e vai "
            f"INTEIRO, sem cortar nada: não procure momentos. Devolva uma lista JSON com UM objeto no formato do "
            f"momentos.json, com 'inicio' \"00:00:00\" e 'fim' \"{fim}\", e escreva 'titulo', 'post', 'hashtags', "
            f"'destaques' e 'porque' seguindo as REGRAS GERAIS ('Títulos' e as regras do 'post') e as REGRAS DO "
            f"NICHO. O título é frase normal (só a 1ª letra maiúscula), até ~45 letras, e não entrega o final. Use "
            f"'tipo' com um destes: {', '.join(tipos)}. Não escreva 'gancho', 'comentarios' nem 'congela'. A 'nota' "
            f"(0 a 100) diz se vale postar: graça ou interesse, se entende sem contexto de fora, se não repete o que "
            f"já foi postado. Se a nota ficar abaixo de {nota}, devolva []. Responda SOMENTE com a lista JSON, sem "
            f"nenhum texto antes ou depois. Não use ferramentas."
        )
    log(f"pedindo {pedido} momento(s) ao Claude…")
    # sem ferramentas nem conectores: os candidatos trazem comentários de estranhos, e a resposta vira legenda pública
    imagens = _imagens(pasta_trabalho) if info.get("curto") else []
    codigo, saida, erro = _perguntar(claude, instrucao, contexto, pasta_trabalho, imagens)
    if codigo != 0:
        msg = (erro or saida or "").strip().splitlines()[-1:] or ["erro desconhecido"]
        if "login" in msg[0].lower() or "auth" in msg[0].lower():
            raise ErroClaude("O Claude Code precisa de login: abra um terminal, rode 'claude' e entre na conta.")
        if "too long" in msg[0].lower():
            raise RuntimeError("a transcrição desse vídeo não coube no pedido ao Claude")
        raise ErroClaude(f"Claude Code falhou: {msg[0]}")
    momentos = _json_da_resposta(saida)
    if info.get("curto"):                       # o trecho é o vídeo inteiro, diga o Claude o que disser
        momentos = [{**m, "inicio": "00:00:00", "fim": fim} for m in momentos[:1] if isinstance(m, dict)]
    momentos = [m for m in momentos if isinstance(m, dict) and m.get("inicio") and m.get("fim") and m.get("titulo")]
    momentos.sort(key=lambda m: -int(m.get("nota") or 0))
    (pasta_trabalho / "momentos.json").write_text(json.dumps(momentos, ensure_ascii=False, indent=2),
                                                  encoding="utf-8")
    log(f"o Claude sugeriu {len(momentos)} momentos")
    return momentos
