"""Cliente mínimo da YouTube Data API v3: login OAuth do Google, upload resumable e situação do vídeo.

Sem passar pelo Buffer (que limita o YouTube a poucos Shorts por dia). Segredos só no .env:
  YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET   o cliente OAuth "App para computador" do seu projeto no Google Cloud
  YOUTUBE_REFRESH_TOKEN                       a conta padrão (o comando youtube-login grava)
  YOUTUBE_REFRESH_TOKEN_<CONTA>               a conta de um preset (publicacao.contas.youtube), ex.: _MEMESDODIA

Documentação: https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import secrets
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

TOKEN = "https://oauth2.googleapis.com/token"
AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
# upload pra postar; readonly pra ver a situação do vídeo agendado (privado) e o nome do canal no login;
# force-ssl pra apagar um agendado que não deve mais sair (apagar())
ESCOPOS = ("https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly "
           "https://www.googleapis.com/auth/youtube.force-ssl")
TENTATIVAS = 5                  # quedas no meio do upload: continua de onde parou, até N vezes

_tokens: dict[str, tuple[str, float]] = {}      # conta -> (access token, expira em)


class ErroYouTube(RuntimeError):
    pass


def nome_env(conta: str = "") -> str:
    """A variável do .env com o refresh token da conta. "" = a padrão. "@Memes do Dia" -> ..._MEMES_DO_DIA."""
    sufixo = re.sub(r"[^A-Z0-9]+", "_", (conta or "").strip().lstrip("@").upper()).strip("_")
    return "YOUTUBE_REFRESH_TOKEN" + (f"_{sufixo}" if sufixo else "")


def _cliente() -> tuple[str, str]:
    cid, seg = os.getenv("YOUTUBE_CLIENT_ID", "").strip(), os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    if not cid or not seg:
        raise ErroYouTube("Falta YOUTUBE_CLIENT_ID e YOUTUBE_CLIENT_SECRET no .env (veja o passo a passo no "
                          "postador/README.md, parte \"YouTube direto\").")
    return cid, seg


def _erro(r: requests.Response) -> str:
    """O motivo que o Google deu, em português quando é um dos conhecidos."""
    try:
        e = r.json().get("error", {})
    except ValueError:
        return f"{r.status_code}: {r.text[:300]}"
    if isinstance(e, str):          # erro do servidor de token: {"error": "invalid_grant", ...}
        motivo, msg = e, r.json().get("error_description", "")
    else:
        motivo = ((e.get("errors") or [{}])[0].get("reason") or e.get("status") or "")
        msg = e.get("message", "")
    conhecidos = {
        "quotaExceeded": "acabou a cota de hoje da API do YouTube (volta à meia-noite do horário do Pacífico)",
        "uploadLimitExceeded": "o canal passou do limite de uploads do YouTube por hoje",
        "rateLimitExceeded": "muitos pedidos seguidos pro YouTube, tento de novo mais tarde",
        "invalid_grant": "o login do Google venceu ou foi revogado: rode youtube-login de novo",
        "forbidden": "o Google recusou (a conta logada é dona do canal?)",
        "youtubeSignupRequired": "a conta logada não tem canal no YouTube",
        "invalidTitle": "o título foi recusado pelo YouTube",
        "invalidDescription": "a descrição foi recusada pelo YouTube",
        "invalidPublishAt": "o horário de agendamento foi recusado (precisa ser no futuro)",
    }
    return f"{conhecidos.get(motivo, motivo or r.status_code)}" + (f" ({msg[:200]})" if msg else "")


def token_de_acesso(conta: str = "") -> str:
    """Troca o refresh token do .env por um access token (vale ~1 h; guardado até perto de vencer)."""
    guardado = _tokens.get(conta)
    if guardado and guardado[1] > time.time() + 60:
        return guardado[0]
    refresh = os.getenv(nome_env(conta), "").strip()
    if not refresh:
        como = f" --conta {conta}" if conta else ""
        raise ErroYouTube(f"Falta {nome_env(conta)} no .env: rode  python -m vnz_postador youtube-login{como}")
    cid, seg = _cliente()
    r = requests.post(TOKEN, timeout=30, data={"client_id": cid, "client_secret": seg, "refresh_token": refresh,
                                               "grant_type": "refresh_token"})
    if r.status_code != 200:
        raise ErroYouTube(f"Login do Google falhou: {_erro(r)}")
    d = r.json()
    _tokens[conta] = (d["access_token"], time.time() + int(d.get("expires_in", 3600)))
    return d["access_token"]


def _limpo(texto: str) -> str:
    """O YouTube recusa < e > no título e na descrição."""
    return texto.replace("<", "‹").replace(">", "›")


def corpo_do_video(titulo: str, descricao: str, categoria: str, agendar_para: datetime | None,
                   agora: datetime | None = None) -> dict:
    """snippet + status. Agendar: privado com publishAt (o YouTube publica sozinho na hora). Sem horário, ou com um
    horário que já passou: público agora."""
    agora = agora or datetime.now(timezone.utc)
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    if agendar_para is not None:
        if agendar_para.tzinfo is None:
            agendar_para = agendar_para.astimezone()       # hora local do PC
        if agendar_para > agora + timedelta(minutes=1):
            status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                      "publishAt": agendar_para.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}
    return {"snippet": {"title": _limpo(titulo)[:100], "description": _limpo(descricao)[:5000],
                        "categoryId": categoria},
            "status": status}


def _enviar_de(sessao: str, video: Path, inicio: int, tam: int) -> requests.Response:
    """Manda o arquivo a partir do byte inicio. Vai o arquivo aberto (não um gerador): assim o requests manda só o
    Content-Length certo; com gerador ele somava "Transfer-Encoding: chunked" e o Google derrubava a conexão."""
    cab = {"Content-Type": "video/mp4"}
    if inicio:
        cab["Content-Range"] = f"bytes {inicio}-{tam - 1}/{tam}"
    with open(video, "rb") as f:
        f.seek(inicio)
        return requests.put(sessao, data=f, headers=cab, timeout=600)


def _onde_parou(sessao: str, tam: int) -> int | requests.Response:
    """Pergunta quanto do arquivo o Google já recebeu. Devolve o próximo byte, ou a resposta final se já acabou."""
    r = requests.put(sessao, headers={"Content-Range": f"bytes */{tam}", "Content-Length": "0"}, timeout=60)
    if r.status_code == 308:
        faixa = r.headers.get("Range", "")
        return int(faixa.rsplit("-", 1)[1]) + 1 if faixa else 0
    return r


def enviar(video: Path, corpo: dict, conta: str = "", avisar_inscritos: bool = True) -> str:
    """Upload resumable do .mp4 com os metadados. Devolve o id do vídeo no YouTube."""
    video = Path(video)
    tam = video.stat().st_size
    token = token_de_acesso(conta)
    r = requests.post(UPLOAD, params={"uploadType": "resumable", "part": "snippet,status",
                                      "notifySubscribers": "true" if avisar_inscritos else "false"},
                      json=corpo, timeout=60, headers={
                          "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                          "X-Upload-Content-Length": str(tam), "X-Upload-Content-Type": "video/mp4"})
    if r.status_code != 200 or not r.headers.get("Location"):
        raise ErroYouTube(f"YouTube recusou o envio: {_erro(r)}")
    sessao, inicio = r.headers["Location"], 0
    for tentativa in range(TENTATIVAS + 1):
        try:
            r = _enviar_de(sessao, video, inicio, tam)
        except requests.RequestException:
            r = None
        if r is not None and r.status_code in (200, 201):
            return r.json()["id"]
        if r is not None and r.status_code not in (308, 500, 502, 503, 504):
            raise ErroYouTube(f"Upload pro YouTube falhou: {_erro(r)}")
        if tentativa == TENTATIVAS:
            break
        time.sleep(min(2 ** tentativa, 30))
        try:
            parou = _onde_parou(sessao, tam)
        except requests.RequestException:
            continue
        if not isinstance(parou, int):          # a resposta final, não um "parei no byte N"
            if parou.status_code in (200, 201):
                return parou.json()["id"]
            if parou.status_code == 404:
                raise ErroYouTube("A sessão de upload do YouTube expirou: tento de novo na próxima vez.")
            continue
        inicio = parou
    raise ErroYouTube("Upload pro YouTube caiu várias vezes: tento de novo na próxima vez.")


def ver_video(video_id: str, conta: str = "") -> dict:
    """Situação no formato do status do Buffer: {"status": scheduled|sent|sending|error, "externalLink": ...}."""
    r = requests.get(f"{API}/videos", params={"part": "status", "id": video_id}, timeout=30,
                     headers={"Authorization": f"Bearer {token_de_acesso(conta)}"})
    if r.status_code != 200:
        raise ErroYouTube(f"YouTube: {_erro(r)}")
    itens = r.json().get("items") or []
    if not itens:
        raise ErroYouTube("o vídeo não está mais no canal (apagado ou de outra conta)")
    st = itens[0]["status"]
    if st.get("uploadStatus") in ("failed", "rejected"):
        status = "error"
    elif st.get("privacyStatus") == "private" and st.get("publishAt"):
        status = "scheduled"
    elif st.get("uploadStatus") == "uploaded":
        status = "sending"              # o YouTube ainda está processando
    else:
        status = "sent" if st.get("privacyStatus") in ("public", "unlisted") else "error"
    return {"id": video_id, "status": status, "dueAt": st.get("publishAt"),
            "externalLink": f"https://youtube.com/shorts/{video_id}"}


def apagar(video_id: str, conta: str = "", so_agendado: bool = True) -> None:
    """Apaga um vídeo do canal. so_agendado: só se ainda for privado com horário (nunca um que já está no ar)."""
    if so_agendado and ver_video(video_id, conta)["status"] != "scheduled":
        raise ErroYouTube(f"{video_id} já não está agendado (está no ar ou com erro): não apago")
    r = requests.delete(f"{API}/videos", params={"id": video_id}, timeout=30,
                        headers={"Authorization": f"Bearer {token_de_acesso(conta)}"})
    if r.status_code != 204:
        raise ErroYouTube(f"YouTube não apagou {video_id}: {_erro(r)}")


def estatisticas(video_id: str, conta: str = "") -> dict:
    """Views, curtidas e comentários do vídeo (1 unidade de cota). Tempo assistido só sai pela YouTube Analytics API,
    que este app não usa."""
    r = requests.get(f"{API}/videos", params={"part": "statistics", "id": video_id}, timeout=30,
                     headers={"Authorization": f"Bearer {token_de_acesso(conta)}"})
    if r.status_code != 200:
        raise ErroYouTube(f"YouTube: {_erro(r)}")
    itens = r.json().get("items") or []
    if not itens:
        raise ErroYouTube("o vídeo não está mais no canal (apagado ou de outra conta)")
    st = itens[0].get("statistics") or {}
    return {"views": int(st.get("viewCount", 0)), "curtidas": int(st.get("likeCount", 0)),
            "comentarios": int(st.get("commentCount", 0)), "atualizado": datetime.now().astimezone().isoformat(
                timespec="minutes")}


# ---- login (uma vez por conta): abre o navegador, você autoriza, o refresh token vai pro .env
def _pkce() -> tuple[str, str]:
    verificador = secrets.token_urlsafe(64)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    return verificador, desafio


def login(arquivo_env: Path, conta: str = "", abrir=webbrowser.open, log=print) -> str:
    """Login OAuth pelo navegador (app para computador: redireciona pro 127.0.0.1). Grava o refresh token no .env
    na variável da conta e devolve o nome do canal autorizado."""
    from dotenv import set_key
    cid, seg = _cliente()
    verificador, desafio = _pkce()
    estado = secrets.token_urlsafe(16)
    recebido: dict = {}

    class Volta(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = parse_qs(urlparse(self.path).query)
            if "code" not in q and "error" not in q:
                self.send_response(404)
                self.end_headers()
                return
            recebido.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Pronto. Pode fechar esta aba e voltar pro terminal.</h2>".encode("utf-8"))

        def log_message(self, *a):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), Volta)
    volta = f"http://127.0.0.1:{servidor.server_port}"
    url = AUTORIZAR + "?" + urlencode({
        "client_id": cid, "redirect_uri": volta, "response_type": "code", "scope": ESCOPOS,
        "access_type": "offline", "prompt": "consent select_account", "state": estado,
        "code_challenge": desafio, "code_challenge_method": "S256"})
    log("Abrindo o navegador pra você entrar na conta do Google dona do canal. Se não abrir, cole este link:")
    log(url)
    abrir(url)
    servidor.timeout, prazo = 5, time.time() + 300
    try:
        while not recebido:
            if time.time() > prazo:
                raise ErroYouTube("O login não voltou em 5 minutos. Rode de novo.")
            servidor.handle_request()
    finally:
        servidor.server_close()
    if recebido.get("state") != estado:
        raise ErroYouTube("Resposta do login não confere (state diferente). Rode de novo.")
    if "error" in recebido:
        raise ErroYouTube(f"Login cancelado: {recebido['error']}")
    r = requests.post(TOKEN, timeout=30, data={
        "client_id": cid, "client_secret": seg, "code": recebido["code"], "code_verifier": verificador,
        "grant_type": "authorization_code", "redirect_uri": volta})
    if r.status_code != 200:
        raise ErroYouTube(f"Login do Google falhou: {_erro(r)}")
    d = r.json()
    if not d.get("refresh_token"):
        raise ErroYouTube("O Google não mandou o refresh token. Tire o acesso do app em myaccount.google.com/"
                          "permissions e rode de novo.")
    _tokens[conta] = (d["access_token"], time.time() + int(d.get("expires_in", 3600)))
    arquivo_env = Path(arquivo_env)
    arquivo_env.touch(exist_ok=True)
    set_key(str(arquivo_env), nome_env(conta), d["refresh_token"], quote_mode="never")
    os.environ[nome_env(conta)] = d["refresh_token"]
    c = requests.get(f"{API}/channels", params={"part": "snippet", "mine": "true"}, timeout=30,
                     headers={"Authorization": f"Bearer {d['access_token']}"})
    itens = c.json().get("items") or [] if c.status_code == 200 else []
    return itens[0]["snippet"]["title"] if itens else "(não consegui ler o nome do canal)"
