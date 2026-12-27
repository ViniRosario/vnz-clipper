"""Ações do postador usadas pela linha de comando e pelo app: postar, registro e status (o plano de horários fica
em auto.py)."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clipper.trava import trava

from . import buffer, youtube_api
from .corte import Corte
from .redes import instagram_buffer, tiktok_buffer, youtube, youtube_direto

# youtube: pelo Buffer ou direto pela API do YouTube, conforme youtube_via no config.yaml (redes/youtube.py)
REDES = {"tiktok": tiktok_buffer, "instagram": instagram_buffer, "youtube": youtube}
BAHIA = timezone(timedelta(hours=-3))   # horário da Bahia (sem horário de verão)
TRAVA = Path.home() / "vnz-cortes" / "postagem.lock"
LOGS = Path.home() / "vnz-cortes" / "logs"    # postagem-AAAA-MM.log: o motivo de cada erro, mesmo com o app fechado
PERTO = timedelta(minutes=45)
ESPERAS = [timedelta(minutes=15), timedelta(hours=1), timedelta(hours=4)]   # depois da 1ª, 2ª, 3ª+ falha
MAX_FALHAS = 5                          # depois disso a rede daquele corte só vai pelo botão (você vê o erro antes)
ESPERA = 2 * 60 * 20                    # até 20 min (a trava tenta 2x por segundo): é o tempo de subir vários vídeos


def pasta_cortes() -> Path:
    p = os.getenv("PASTA_CORTES", "").strip().strip('"')
    if not p:
        raise RuntimeError("Falta PASTA_CORTES no .env.")
    return Path(p)


# ---- registro do que já foi agendado (postados.json na pasta dos cortes), pra nunca postar duas vezes
def _arq_registro() -> Path:
    return pasta_cortes() / "postados.json"


def ler_registro() -> dict:
    arq = _arq_registro()
    return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}


def salvar_registro(reg: dict) -> None:
    _arq_registro().write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


# ---- falhas de envio (postagem_falhas.json): a rede que falhou espera um pouco antes de tentar de novo sozinha
def _arq_falhas() -> Path:
    return pasta_cortes() / "postagem_falhas.json"


def ler_falhas() -> dict:
    """{chave do corte: {rede: {"tentativas": N, "proxima": iso, "erro": texto}}}"""
    try:
        return json.loads(_arq_falhas().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _marcar_falha(falhas: dict, video: Path, rede: str, erro: str, agora: datetime) -> None:
    f = falhas.setdefault(chave(video), {}).setdefault(rede, {"tentativas": 0})
    f["tentativas"] += 1
    f["proxima"] = (agora + ESPERAS[min(f["tentativas"], len(ESPERAS)) - 1]).isoformat(timespec="minutes")
    f["erro"] = erro[:300]


def pode_tentar(falhas: dict, video: Path, rede: str, agora: datetime) -> bool:
    """Sozinho, só depois da espera e até MAX_FALHAS. (O botão do app tenta na hora, sempre.)"""
    f = falhas.get(chave(video), {}).get(rede)
    return not f or f["tentativas"] < MAX_FALHAS and datetime.fromisoformat(f["proxima"]) <= agora


def liberar_falha(chave_corte: str, rede: str | None = None) -> bool:
    """O "Tentar de novo" do app: zera a espera e as tentativas dessa rede (ou de todas) desse corte. A próxima
    postagem automática já tenta. Chame com a trava da postagem."""
    falhas = ler_falhas()
    redes = falhas.get(chave_corte, {})
    tirou = bool(redes.pop(rede, None)) if rede else bool(falhas.pop(chave_corte, None))
    if tirou:
        _arq_falhas().write_text(json.dumps({k: v for k, v in falhas.items() if v}, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    return tirou


def ignorar_falha(chave_corte: str, rede: str) -> bool:
    """O "Descartar" do app: a postagem sozinha para de tentar essa rede desse corte e o erro some do painel. Postar
    pelo botão do corte continua valendo. Chame com a trava da postagem."""
    falhas = ler_falhas()
    f = falhas.get(chave_corte, {}).get(rede)
    if not f or f.get("ignorado"):
        return False
    f["ignorado"] = True
    f["tentativas"] = max(f.get("tentativas", 0), MAX_FALHAS)      # pode_tentar já não deixa
    _arq_falhas().write_text(json.dumps(falhas, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def conta_chave(conta: str) -> str:
    """Como a conta entra na conta dos limites: o mesmo texto (sem diferença de maiúscula) = a mesma conta."""
    return (conta or "").strip().lower()


def registrar_envio(video: Path, rede: str, resultado: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(BAHIA)
    with open(LOGS / f"postagem-{agora:%Y-%m}.log", "a", encoding="utf-8", newline="\n") as f:
        f.write(f"{agora:%d/%m %H:%M:%S} {chave(video)} {rede}: {resultado}\n")


def chave(video: Path) -> str:
    return f"{video.parent.name}/{video.name}"


def trava_postagem():
    """Uma postagem por vez, entre app, terminal e rodada agendada: sem isto, dois pegavam o mesmo corte ou horário."""
    return trava(TRAVA, ESPERA, "tem outra postagem em andamento há mais de 20 min")


def postar_em_todas(video: Path, quando: datetime | dict | None, redes: list[str]) -> dict:
    with trava_postagem():
        return postar_sem_trava(video, quando, redes)


def postar_sem_trava(video: Path, quando: datetime | dict | None, redes: list[str]) -> dict:
    """Agenda o vídeo em cada rede que ainda não tem. quando: um horário pra todas, ou {rede: horário} (a postagem
    automática sorteia um minuto diferente por rede). Devolve {rede: "ok id" | "já agendado" | "ERRO ..."}."""
    corte = Corte.do_arquivo(video)
    reg, falhas = ler_registro(), ler_falhas()
    feito = reg.setdefault(chave(video), {})
    res = {}
    for nome in redes:
        if nome in feito:
            res[nome] = f"já agendado antes ({feito[nome]['id']})"
            continue
        q = quando.get(nome) if isinstance(quando, dict) else quando
        try:
            pid = REDES[nome].postar(corte, q)
            feito[nome] = {"id": pid, "quando": (q or datetime.now(BAHIA)).isoformat(timespec="minutes"),
                           "conta": conta_chave(corte.conta(nome))}
            salvar_registro(reg)
            res[nome] = f"ok ({pid})"
            falhas.get(chave(video), {}).pop(nome, None)
        except Exception as e:  # uma rede falhar não impede as outras
            res[nome] = f"ERRO: {e}"
            _marcar_falha(falhas, video, nome, str(e), datetime.now(BAHIA))
        registrar_envio(video, nome, res[nome])
    falhas = {k: v for k, v in falhas.items() if v}
    if falhas or _arq_falhas().exists():
        _arq_falhas().write_text(json.dumps(falhas, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def _canais_de_verdade(rede: str) -> set[str]:
    """Os canais do Buffer que os cortes de verdade usam nessa rede: o padrão e as contas dos presets."""
    from clipper import config, presets
    ids = {buffer.canal_id(rede)}
    for p, _ in presets.ativos(presets.pasta(config.ARQUIVO)):
        conta = p["publicacao"]["contas"].get(rede)
        if conta:
            try:
                ids.add(buffer.canal_id(rede, conta))
            except buffer.ErroBuffer:
                pass
    return ids


def _conta_de_verdade_youtube(conta: str) -> bool:
    """YouTube direto: cada conta é um refresh token no .env. A de verdade é a padrão e as dos presets ativos; e uma
    conta de teste com o mesmo token de uma delas também é a de verdade."""
    from clipper import config, presets
    contas = {""} | {p["publicacao"]["contas"].get("youtube", "") for p, _ in presets.ativos(presets.pasta(config.ARQUIVO))}
    nomes = {youtube_api.nome_env(c) for c in contas}
    token = os.getenv(youtube_api.nome_env(conta), "").strip()
    return youtube_api.nome_env(conta) in nomes or bool(token) and token in {os.getenv(n, "").strip() for n in nomes}


def postar_teste(video: Path, conta: str, redes: list[str], quando: datetime | None = None) -> dict:
    """Post de teste antes de ligar as contas de verdade: manda o corte só pro canal `conta` do Buffer. Recusa o canal
    padrão e os dos presets ativos, e não entra no registro (o corte continua livre pra ir pra conta de verdade)."""
    conta = (conta or "").strip()
    if not conta:
        raise RuntimeError("Diga o canal de teste do Buffer (--conta NOME).")
    corte = Corte.do_arquivo(video)
    corte.conta = lambda rede: conta        # só neste envio: a ficha e o preset ficam como estão
    res = {}
    with trava_postagem():
        for nome in redes:
            try:
                if nome == "youtube" and youtube.via() == "direto":
                    if _conta_de_verdade_youtube(conta):
                        raise RuntimeError(f"{conta} é uma conta de verdade (youtube): o teste vai pra uma conta "
                                           "separada")
                elif buffer.canal_id(nome, conta) in _canais_de_verdade(nome):
                    raise RuntimeError(f"{conta} é um canal de verdade ({nome}): o teste vai pra uma conta separada")
                res[nome] = f"ok ({REDES[nome].postar(corte, quando)})"
            except Exception as e:
                res[nome] = f"ERRO: {e}"
            registrar_envio(video, nome, f"[teste em {conta}] {res[nome]}")
    return res


def status(ultimos: int = 15) -> list[dict]:
    """Situação no Buffer de cada post registrado: agendado / enviando / publicado / erro, com o link."""
    reg, out, mudou, canais = ler_registro(), [], False, {}
    for video, redes in sorted(reg.items())[-ultimos:]:
        item = {"video": video, "redes": {}}
        for nome, r in redes.items():
            try:
                if r["id"].startswith(youtube_direto.PREFIXO):        # postado direto no YouTube, sem o Buffer
                    p = youtube_api.ver_video(r["id"][len(youtube_direto.PREFIXO):], r.get("conta", ""))
                    item["redes"][nome] = {"status": p["status"], "quando": r["quando"], "link": p["externalLink"]}
                    continue
                try:
                    p = buffer.ver_post(r["id"])
                except buffer.ErroBuffer as e:
                    if nome not in canais:
                        canais[nome] = buffer.posts_do_canal(nome)
                    p = _post_novo(canais[nome], r, reg)
                    if not p:
                        raise e
                    r["id"], mudou = p["id"], True
                item["redes"][nome] = {"status": p["status"], "quando": r["quando"],
                                       "link": p.get("externalLink") or ""}
            except Exception as e:
                item["redes"][nome] = {"status": "?", "quando": r["quando"], "link": "", "erro": str(e)}
        out.append(item)
    if mudou:
        salvar_registro(reg)
    return out


def _post_novo(posts: list[dict], r: dict, reg: dict) -> dict | None:
    """O TikTok, ao publicar, vira outro post no Buffer (outro id, no minuto do envio). Acha o enviado mais perto do
    horário agendado que ainda não está no registro."""
    usados = {x["id"] for redes in reg.values() for x in redes.values()}
    quando = datetime.fromisoformat(r["quando"])
    perto = []
    for p in posts:
        if p["id"] in usados or not p.get("dueAt"):
            continue
        dif = abs(datetime.fromisoformat(p["dueAt"].replace("Z", "+00:00")) - quando)
        if dif <= PERTO:
            perto.append((dif, p))
    return min(perto, key=lambda x: x[0])[1] if perto else None
