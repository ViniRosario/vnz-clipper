"""Cliente mínimo da API do Buffer (GraphQL em api.buffer.com + upload de mídia em uploads.buffer.com).

Documentação: https://developers.buffer.com/  (chave: publish.buffer.com -> Settings -> API)
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import requests

API = "https://api.buffer.com"
UPLOAD = "https://uploads.buffer.com/uploads"


class ErroBuffer(RuntimeError):
    pass


# ---- limite de requisições: no mínimo INTERVALO s entre dois pedidos (de qualquer thread) e, se o Buffer pedir pra
# esperar (429), espera o Retry-After e tenta de novo, até ESPERA_MAX; passou disso, desiste e fica pra próxima vez.
INTERVALO = 1.0
ESPERA_MAX = 120
TENTATIVAS_429 = 3
_ultimo = [0.0]
_vez = threading.Lock()


def _pedir(url: str, arquivo: Path | None = None, **kw) -> requests.Response:
    """requests.post com o limite acima. arquivo: o corpo é esse arquivo (aberto de novo a cada tentativa)."""
    for tentativa in range(TENTATIVAS_429 + 1):
        with _vez:
            falta = _ultimo[0] + INTERVALO - time.monotonic()
            if falta > 0:
                time.sleep(falta)
            _ultimo[0] = time.monotonic()
        if arquivo is not None:
            with open(arquivo, "rb") as f:
                r = requests.post(url, data=f, **kw)
        else:
            r = requests.post(url, **kw)
        if r.status_code != 429:
            return r
        try:
            espera = int(r.headers.get("Retry-After", "60"))
        except ValueError:
            espera = 60
        if espera > ESPERA_MAX or tentativa == TENTATIVAS_429:
            raise ErroBuffer(f"Buffer: limite de requisições atingido, tento de novo mais tarde (pediu {espera}s).")
        time.sleep(espera)
    raise ErroBuffer("Buffer: limite de requisições atingido.")


class Enum(str):
    """Valor de enum do GraphQL: vai sem aspas na consulta (ex.: customScheduled)."""


def _literal(v) -> str:
    """Converte dict/list/str/bool/número/Enum em literal de input GraphQL."""
    if isinstance(v, Enum):
        return str(v)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return json.dumps(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {_literal(x)}" for k, x in v.items() if x is not None) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_literal(x) for x in v) + "]"
    raise TypeError(f"tipo não suportado: {type(v)}")


def _token() -> str:
    t = os.getenv("BUFFER_ACCESS_TOKEN", "").strip()
    if not t:
        raise ErroBuffer("Falta BUFFER_ACCESS_TOKEN no .env (Buffer -> Settings -> API -> Create a new API key).")
    return t


def gql(consulta: str) -> dict:
    r = _pedir(API, json={"query": consulta}, timeout=60,
               headers={"Authorization": f"Bearer {_token()}", "Content-Type": "application/json"})
    if r.status_code == 401:
        raise ErroBuffer("Buffer recusou a chave (401). Confira o BUFFER_ACCESS_TOKEN no .env.")
    r.raise_for_status()
    corpo = r.json()
    if corpo.get("errors"):
        raise ErroBuffer("Buffer: " + "; ".join(e.get("message", str(e)) for e in corpo["errors"]))
    return corpo["data"]


@lru_cache(maxsize=1)
def organizacao_id() -> str:
    org = os.getenv("BUFFER_ORGANIZATION_ID", "").strip()
    if org:
        return org
    orgs = gql("query { account { organizations { id name } } }")["account"]["organizations"]
    if not orgs:
        raise ErroBuffer("Nenhuma organização na conta do Buffer.")
    return orgs[0]["id"]


@lru_cache(maxsize=1)
def canais() -> list[dict]:
    q = f"query {{ channels(input: {{organizationId: {_literal(organizacao_id())}}}) " \
        "{ id name displayName service isQueuePaused isDisconnected } }"
    return gql(q)["channels"]


def canal_id(servico: str, conta: str = "") -> str:
    """ID do canal da rede (tiktok/instagram/youtube). conta (do preset): o id do canal, ou o nome dele no Buffer.
    Sem conta: do .env (BUFFER_CANAL_TIKTOK...) ou o primeiro canal daquela rede."""
    conta = (conta or "").strip()
    if re.fullmatch(r"[0-9a-f]{24}", conta):
        return conta
    fixo = os.getenv(f"BUFFER_CANAL_{servico.upper()}", "").strip()
    if fixo and not conta:
        return fixo
    achados = [c for c in canais() if str(c.get("service", "")).lower() == servico]
    if conta:
        nome = conta.lstrip("@").lower()
        achados = [c for c in achados if nome in (str(c.get("name") or "").lstrip("@").lower(),
                                                   str(c.get("displayName") or "").lstrip("@").lower())]
        if not achados:
            raise ErroBuffer(f"Não achei o canal {conta} de {servico} no Buffer (confira o nome em contas, no preset).")
    if not achados:
        raise ErroBuffer(f"Nenhum canal de {servico} conectado no Buffer. Conecte em publish.buffer.com.")
    if achados[0].get("isDisconnected"):
        raise ErroBuffer(f"O canal de {servico} está desconectado no Buffer: reconecte em publish.buffer.com.")
    return achados[0]["id"]


@lru_cache(maxsize=32)
def enviar_video(caminho: Path) -> str:
    """Sobe o .mp4 pro Buffer (uma vez por arquivo, mesmo postando nas 3 redes) e devolve o id do asset."""
    caminho = Path(caminho)
    tam = caminho.stat().st_size
    if tam > 100 * 1024 * 1024:
        raise ErroBuffer("Vídeo maior que 100 MB: o upload simples do Buffer não aceita.")
    b64 = lambda s: base64.b64encode(s.encode("utf-8")).decode()  # noqa: E731
    r = _pedir(UPLOAD, arquivo=caminho, timeout=600, headers={
        "Authorization": f"Bearer {_token()}",
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Upload-Length": str(tam),
        "Upload-Metadata": f"filename {b64(caminho.name)},organizationId {b64(organizacao_id())}",
    })
    if r.status_code not in (200, 201, 202):
        raise ErroBuffer(f"Upload do vídeo falhou ({r.status_code}): {r.text[:300]}")
    dados = r.json()
    if dados.get("status") == "failed":
        raise ErroBuffer("O Buffer não conseguiu processar o vídeo.")
    return dados["id"]


def criar_post(canal: str, texto: str, video: Path, metadata: dict, agendar_para: datetime | None = None,
               notificacao: bool = False, capa_ms: int = 1000) -> str:
    """Agenda o vídeo no canal. Sem horário: publica daqui a ~2 min. Devolve o id do post no Buffer.
    capa_ms: o quadro da capa (a skill escolhe e guarda na ficha)."""
    asset = enviar_video(Path(video))
    quando = agendar_para or datetime.now(timezone.utc) + timedelta(minutes=2)
    if quando.tzinfo is None:
        quando = quando.astimezone()  # hora local do PC
    entrada = {
        "channelId": canal,
        "text": texto,
        "schedulingType": Enum("notification" if notificacao else "automatic"),
        "mode": Enum("customScheduled"),
        "dueAt": quando.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "assets": [{"video": {"id": asset, "metadata": {"thumbnailOffset": int(capa_ms)}}}],
        "metadata": metadata,
    }
    q = (f"mutation {{ createPost(input: {_literal(entrada)}) {{ __typename "
         "... on PostActionSuccess { post { id status dueAt } } ... on MutationError { message } } }")
    for tentativa in range(6):
        res = gql(q)["createPost"]
        if "post" in res:
            return res["post"]["id"]
        msg = res.get("message", res.get("__typename"))
        # vídeo recém-enviado ainda processando: espera e tenta de novo
        if "process" in str(msg).lower() and tentativa < 5:
            time.sleep(15)
            continue
        raise ErroBuffer(f"Buffer recusou o post: {msg}")
    raise ErroBuffer("Buffer: o vídeo não terminou de processar a tempo.")


def posts_do_canal(servico: str) -> list[dict]:
    """Os últimos posts de um canal (tiktok/instagram/youtube)."""
    q = (f"query {{ posts(input: {{organizationId: {_literal(organizacao_id())}, filter: {{channelIds: "
         f"[{_literal(canal_id(servico))}]}}}}, first: 60) {{ edges {{ node {{ id status dueAt externalLink }} }} }} }}")
    return [e["node"] for e in gql(q)["posts"]["edges"]]


def ver_post(post_id: str) -> dict:
    q = f"query {{ post(input: {{id: {_literal(post_id)}}}) {{ id status dueAt sentAt externalLink channelService }} }}"
    return gql(q)["post"]
