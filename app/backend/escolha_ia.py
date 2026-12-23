"""Escolha dos momentos pelo Claude Code (claude -p), usando as regras da SKILL.md e a assinatura do Vini."""
from __future__ import annotations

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


def _historico_recente(pasta_cortes: Path, n: int = 30) -> str:
    arq = pasta_cortes / "historico.csv"
    if not arq.exists():
        return "(nenhum vídeo ainda)"
    with open(arq, encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))[-n:]
    return "\n".join(f"- {l.get('data')}: {l.get('titulo')} (views TikTok: {l.get('views_tiktok') or '?'})"
                     for l in linhas) or "(nenhum vídeo ainda)"


def _json_da_resposta(texto: str):
    t = re.sub(r"```(json)?", "", texto)
    ini, fim = t.find("["), t.rfind("]")
    if ini < 0 or fim < ini:
        raise ValueError("o Claude não devolveu uma lista JSON")
    t = re.sub(r",\s*([\]}])", r"\1", t[ini:fim + 1])
    return json.loads(t)


def escolher_momentos(pasta_trabalho: Path, quantos: int, pasta_cortes: Path, log=print,
                      usados: list[str] = ()) -> list[dict]:
    """usados: títulos já escolhidos que ainda não estão no historico.csv (fila do modo automático)."""
    claude = achar_claude()
    if not claude:
        raise ErroClaude("Claude Code não está instalado neste PC. Instale com o comando do README do app e "
                         "faça login uma vez rodando 'claude' no terminal.")
    candidatos = (pasta_trabalho / "candidatos.txt").read_text(encoding="utf-8")
    regras = SKILL_MD.read_text(encoding="utf-8")
    pedido = quantos + 2
    fila = "".join(f"\n- {t}" for t in usados)
    contexto = (
        f"# REGRAS DO CANAL (SKILL.md)\n{regras}\n\n"
        f"# VÍDEOS JÁ POSTADOS (não repita tema nem trecho)\n{_historico_recente(pasta_cortes)}{fila}\n\n"
        f"# CANDIDATOS DA LIVE\n{candidatos}\n"
    )
    instrucao = (
        f"Você é a parte criativa da skill vnz-cortes descrita acima. Leia os CANDIDATOS DA LIVE e escolha os "
        f"{pedido} melhores momentos seguindo à risca as regras (seção 'Como escolher momentos', 'Regras de "
        f"retenção' e 'Títulos'). O vídeo sai no estilo tweet: escreva o 'titulo' como frase normal (só a 1ª "
        f"letra maiúscula), até ~45 letras. Aplique a 'Checagem do gancho' em cada título (fique com a melhor de 3 "
        f"opções, nota mínima 4) e as regras do 'post' (frase que puxa o clique nos primeiros 125 caracteres, "
        f"uma pergunta só, 3–5 hashtags começando por #coringa). Não escreva 'comentarios' nem 'congela'. Em "
        f"'destaques' ponha os nomes próprios e marcas do trecho com a grafia certa, mesmo que a transcrição erre. Só "
        f"entregue momentos com nota 85 ou mais, mesmo que sobrem menos que {pedido}: qualidade antes de volume. "
        f"Responda SOMENTE com a lista JSON no formato do momentos.json, sem "
        f"nenhum texto antes ou depois. Não use ferramentas."
    )
    log(f"pedindo {pedido} momentos ao Claude…")
    # sem ferramentas nem conectores: os candidatos trazem comentários de estranhos, e a resposta vira legenda pública
    r = subprocess.run([claude, "-p", instrucao, "--output-format", "text", "--tools", "", "--strict-mcp-config"],
                       input=contexto, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=900,
                       cwd=str(pasta_trabalho), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        msg = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["erro desconhecido"]
        if "login" in msg[0].lower() or "auth" in msg[0].lower():
            raise ErroClaude("O Claude Code precisa de login: abra um terminal, rode 'claude' e entre na conta.")
        if "too long" in msg[0].lower():
            raise RuntimeError("a transcrição desse vídeo não coube no pedido ao Claude")
        raise ErroClaude(f"Claude Code falhou: {msg[0]}")
    momentos = _json_da_resposta(r.stdout)
    momentos = [m for m in momentos if isinstance(m, dict) and m.get("inicio") and m.get("fim") and m.get("titulo")]
    momentos.sort(key=lambda m: -int(m.get("nota") or 0))
    (pasta_trabalho / "momentos.json").write_text(json.dumps(momentos, ensure_ascii=False, indent=2),
                                                  encoding="utf-8")
    log(f"o Claude sugeriu {len(momentos)} momentos")
    return momentos
