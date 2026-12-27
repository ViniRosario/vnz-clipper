"""Métricas dos posts, puxadas sozinhas uma vez por dia, e o ritmo de posts por dia que se ajusta com elas.

coletar(): views, curtidas, comentários, compartilhamentos e tempo médio assistido de cada post já enviado (Buffer,
com a mesma chave da postagem; o YouTube direto pela API do Google). Grava em metricas.json e preenche o
historico.csv (views por rede e retenção), que é o que o Claude lê pra repetir o que funcionou.

ajustar(): uma vez por semana no máximo, cada rede sobe ou desce 1 post por dia conforme as views e a retenção da
semana contra a anterior. Tem teto por rede pra conta não ficar com cara de robô, e os horários, a distância mínima
e o minuto sorteado continuam valendo. O ajuste fica em ritmo.json e o planejador (auto.py) soma ele ao posts_por_dia.
"""
from __future__ import annotations

import csv
import json
import os
import statistics
from datetime import datetime, timedelta
from pathlib import Path

from clipper.trava import trava

from . import acoes, buffer, youtube_api
from .redes import youtube_direto

CASA = Path.home() / "vnz-cortes"
TRAVA = CASA / "metricas.lock"
JANELA_DIAS = {"youtube": 90}           # o Buffer atualiza por 30 dias (YouTube 90); depois o número congela
JANELA_PADRAO = 30
CADA_H = 20                             # "uma vez por dia", com folga pro horário de quem abre o app variar
TETO = {"tiktok": 4, "instagram": 3, "youtube": 3}     # posts por dia: o ritmo automático nunca passa disso
MATURO = timedelta(hours=48)            # post mais novo que isso ainda está subindo: não entra na comparação
SEMANA = timedelta(days=7)
MINIMO_POR_SEMANA = 3                   # menos que isso por semana não dá pra comparar
SUBIU, CAIU, RETENCAO_CAIU = 1.2, 0.8, 0.85
COLUNA_VIEWS = {"tiktok": "views_tiktok", "youtube": "views_shorts", "instagram": "views_reels"}
NOMES = {"tiktok": "TikTok", "instagram": "Instagram", "youtube": "YouTube"}
DO_BUFFER = {"views": "views", "reactions": "curtidas", "comments": "comentarios", "shares": "compartilhamentos",
             "averageTimeWatched": "tempo_medio_s", "reach": "alcance"}
LOTE = 20                               # posts por pedido ao Buffer (um pedido com vários "post(...)")


def _arq(nome: str) -> Path:
    return acoes.pasta_cortes() / nome


def ler_metricas() -> dict:
    """{"coletado": iso, "posts": {chave do corte: {rede: {views, curtidas, ..., retencao, atualizado}}}}"""
    try:
        return json.loads(_arq("metricas.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"coletado": "", "posts": {}}


def ler_ritmo() -> dict:
    """{"ajuste": {rede: +N/-N}, "mudou_em": {rede: iso}, "motivo": {rede: texto}, "avaliado": iso}"""
    try:
        r = json.loads(_arq("ritmo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        r = {}
    for k in ("ajuste", "mudou_em", "motivo"):
        r.setdefault(k, {})
    return r


def _gravar(nome: str, dados: dict) -> None:
    arq = _arq(nome)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(arq)


def por_dia(base: int, rede: str, ajuste: dict) -> int:
    """Posts por dia de verdade numa rede: o da config (ou do preset) mais o ajuste, entre 1 e o teto. Se você mesmo
    pôs mais que o teto, o ajuste não tira o seu número de cima; só não sobe além dele."""
    return max(1, min(base + int(ajuste.get(rede, 0)), max(base, TETO.get(rede, base))))


# ---------------------------------------------------------------- coleta
def buscar_no_buffer(ids: list[str]) -> dict[str, dict]:
    """{id do post no Buffer: {views, curtidas, ..., atualizado}}. Post sem número ainda fica de fora."""
    out = {}
    for i in range(0, len(ids), LOTE):
        lote = ids[i:i + LOTE]
        q = "query { " + " ".join(
            f"p{n}: post(input: {{id: {buffer._literal(pid)}}}) {{ id metrics {{ type value }} metricsUpdatedAt }}"
            for n, pid in enumerate(lote)) + " }"
        for p in (buffer.gql(q) or {}).values():
            if p and p.get("metrics"):
                m = {DO_BUFFER[x["type"]]: x["value"] for x in p["metrics"] if x["type"] in DO_BUFFER}
                out[p["id"]] = {**m, "atualizado": p.get("metricsUpdatedAt") or ""}
    return out


def buscar_no_youtube(video_id: str, conta: str) -> dict:
    return youtube_api.estatisticas(video_id, conta)


def _historico() -> tuple[list[str], list[dict]]:
    arq = _arq("historico.csv")
    if not arq.exists():
        return [], []
    with open(arq, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f, delimiter=";")
        return list(r.fieldnames or []), list(r)


def _numero(texto) -> float | None:
    try:
        return float(str(texto).replace(",", ".").replace("%", "").strip())
    except ValueError:
        return None


def coletar(agora: datetime | None = None, log=print, no_buffer=buscar_no_buffer, no_youtube=buscar_no_youtube) -> dict:
    """Puxa os números dos posts enviados nos últimos 30 dias (YouTube 90) e grava. Devolve ler_metricas()."""
    agora = agora or datetime.now(acoes.BAHIA)
    reg = acoes.ler_registro()
    campos, linhas = _historico()
    duracao = {f"{l.get('data')}/{l.get('arquivo')}": _numero(l.get("duracao_s")) for l in linhas}
    dados = ler_metricas()
    posts = dados.setdefault("posts", {})

    pedir_buffer, pedir_yt = {}, []
    for chave, redes in reg.items():
        for rede, r in redes.items():
            quando = datetime.fromisoformat(r["quando"])
            if not timedelta(0) <= agora - quando <= timedelta(days=JANELA_DIAS.get(rede, JANELA_PADRAO)):
                continue                # agendado pro futuro, ou velho demais (o número já congelou)
            if r["id"].startswith(youtube_direto.PREFIXO):
                pedir_yt.append((chave, rede, r["id"][len(youtube_direto.PREFIXO):], r.get("conta", "")))
            else:
                pedir_buffer[r["id"]] = (chave, rede)

    novos = {}
    if pedir_buffer:
        for pid, m in no_buffer(list(pedir_buffer)).items():
            novos[pedir_buffer[pid]] = m
    for chave, rede, vid, conta in pedir_yt:
        try:
            novos[(chave, rede)] = no_youtube(vid, conta)
        except Exception as e:      # um vídeo apagado não pode parar a coleta dos outros
            log(f"métricas: {chave} ({rede}): {e}")

    for (chave, rede), m in novos.items():
        d = duracao.get(chave)
        if m.get("tempo_medio_s") and d:
            m["retencao"] = round(100 * m["tempo_medio_s"] / d)
        posts.setdefault(chave, {})[rede] = m
    dados["coletado"] = agora.isoformat(timespec="minutes")
    _gravar("metricas.json", dados)
    if linhas:
        _preencher_historico(campos, linhas, posts)
    log(f"métricas: {len(novos)} post(s) atualizado(s)")
    return dados


def _preencher_historico(campos: list[str], linhas: list[dict], posts: dict) -> None:
    """Views por rede, retenção (média das redes) e compartilhamentos do Instagram. Número que você anotou à mão só
    é trocado por um maior que zero: o Buffer devolve 0 quando a rede não informou."""
    mudou = False

    def por_valor(linha, campo, valor):
        nonlocal mudou
        if valor is None or (valor == 0 and (linha.get(campo) or "").strip()):
            return
        texto = str(int(round(valor)))
        if linha.get(campo) != texto:
            linha[campo] = texto
            if campo not in campos:
                campos.insert(campos.index("obs") if "obs" in campos else len(campos), campo)
            mudou = True

    for l in linhas:
        p = posts.get(f"{l.get('data')}/{l.get('arquivo')}")
        if not p:
            continue
        for rede, coluna in COLUNA_VIEWS.items():
            por_valor(l, coluna, (p.get(rede) or {}).get("views"))
        ret = [m["retencao"] for m in p.values() if m.get("retencao")]
        por_valor(l, "retencao_%", statistics.mean(ret) if ret else None)
        por_valor(l, "ig_compartilhamentos", (p.get("instagram") or {}).get("compartilhamentos"))
    if mudou:
        arq = _arq("historico.csv")
        tmp = arq.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows(linhas)
        tmp.replace(arq)


# ---------------------------------------------------------------- ritmo
def _semana(reg: dict, posts: dict, rede: str, ini: datetime, fim: datetime) -> tuple[list[float], list[float]]:
    views, ret = [], []
    for chave, redes in reg.items():
        r = redes.get(rede)
        if not r or not ini <= datetime.fromisoformat(r["quando"]) < fim:
            continue
        m = (posts.get(chave) or {}).get(rede)
        if m and m.get("views") is not None:
            views.append(m["views"])
            if m.get("retencao"):
                ret.append(m["retencao"])
    return views, ret


def ajustar(base: int, redes: list[str], agora: datetime | None = None, vagas: int | None = None) -> dict:
    """Compara a última semana fechada (posts de 2 a 9 dias atrás) com a anterior e mexe em 1 post por dia, no máximo
    uma vez por semana por rede. vagas: quantos horários-base o dia tem (não adianta subir além disso).
    Grava e devolve ler_ritmo()."""
    agora = agora or datetime.now(acoes.BAHIA)
    reg, posts, ritmo = acoes.ler_registro(), ler_metricas().get("posts", {}), ler_ritmo()
    fim = agora - MATURO
    for rede in redes:
        atual = por_dia(base, rede, ritmo["ajuste"])
        nome = NOMES.get(rede, rede)
        v1, r1 = _semana(reg, posts, rede, fim - SEMANA, fim)
        v0, r0 = _semana(reg, posts, rede, fim - 2 * SEMANA, fim - SEMANA)
        mudou = ritmo["mudou_em"].get(rede)
        if mudou and agora - datetime.fromisoformat(mudou) < SEMANA:
            continue                    # mexeu há menos de uma semana: espera o efeito aparecer
        if len(v1) < MINIMO_POR_SEMANA or len(v0) < MINIMO_POR_SEMANA:
            ritmo["motivo"][rede] = (f"{nome}: {atual} por dia. Ainda poucos posts com números pra comparar "
                                     f"(precisa de {MINIMO_POR_SEMANA} por semana).")
            continue
        m1, m0 = statistics.median(v1), statistics.median(v0)
        q1 = statistics.median(r1) if r1 else None
        q0 = statistics.median(r0) if r0 else None
        variacao = f"views {100 * (m1 / m0 - 1):+.0f}% na semana (mediana {m1:.0f} contra {m0:.0f})" if m0 else \
            f"views da semana: mediana {m1:.0f}"
        reteve_pior = q1 is not None and q0 and q1 < q0 * RETENCAO_CAIU
        if m0 and m1 <= m0 * CAIU or reteve_pior:
            passo = -1 if atual > 1 else 0
            if reteve_pior and not (m0 and m1 <= m0 * CAIU):
                variacao = f"retenção caiu de {q0:.0f}% pra {q1:.0f}%"
        elif (not m0 or m1 >= m0 * SUBIU) and (q1 is None or not q0 or q1 >= q0 * RETENCAO_CAIU):
            passo = 1 if atual < max(base, TETO.get(rede, base)) and (not vagas or atual < vagas) else 0
        else:
            passo = 0
        if passo:
            ritmo["ajuste"][rede] = int(ritmo["ajuste"].get(rede, 0)) + passo
            ritmo["mudou_em"][rede] = agora.isoformat(timespec="minutes")
            novo = por_dia(base, rede, ritmo["ajuste"])
            ritmo["motivo"][rede] = f"{nome} {'subiu' if passo > 0 else 'desceu'} pra {novo} por dia: {variacao}."
        else:
            teto = (" (já no teto, pra não parecer robô)" if atual >= TETO.get(rede, atual) else
                    " (pra subir, ponha mais um horário em Configurar › Postagem)" if vagas and atual >= vagas else "")
            ritmo["motivo"][rede] = f"{nome}: {atual} por dia{teto}. {variacao[0].upper()}{variacao[1:]}."
    ritmo["avaliado"] = agora.isoformat(timespec="minutes")
    _gravar("ritmo.json", ritmo)
    return ritmo


def vencido(agora: datetime | None = None) -> bool:
    agora = agora or datetime.now(acoes.BAHIA)
    feito = ler_metricas().get("coletado")
    return not feito or agora - datetime.fromisoformat(feito) >= timedelta(hours=CADA_H)


def rodar(cfg: dict, agora: datetime | None = None, log=print, forcar: bool = False) -> dict | None:
    """O que o app e o worker chamam: coleta e ajusta se já passou um dia. Um por vez (JaRodando se ocupado).
    Sem a chave do Buffer não faz nada. Devolve o ritmo, ou None se não era hora."""
    if not os.getenv("BUFFER_ACCESS_TOKEN", "").strip():
        return None
    with trava(TRAVA, 1, "as métricas já estão sendo puxadas"):
        if not forcar and not vencido(agora):
            return None
        coletar(agora, log)
        if not cfg.get("ritmo_automatico", True):
            return ler_ritmo()
        vagas = len([h for h in str(cfg["horarios_postagem"]).split(",") if h.strip()])
        return ajustar(cfg["posts_por_dia"], cfg["redes"], agora, vagas)
