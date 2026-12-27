"""YouTube direto (YouTube Data API, sem o Buffer), com um cliente HTTP de mentira: nenhum teste fala com o Google
nem com o Buffer."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests

from clipper import config

sys.path.insert(0, str(config.RAIZ / "postador"))
from vnz_postador import acoes, youtube_api  # noqa: E402
from vnz_postador.corte import Corte  # noqa: E402
from vnz_postador.redes import youtube, youtube_buffer, youtube_direto  # noqa: E402

BAHIA = acoes.BAHIA


class Resp:
    def __init__(self, status=200, corpo=None, headers=None):
        self.status_code, self._corpo, self.headers = status, corpo, headers or {}
        self.text = json.dumps(corpo) if corpo is not None else ""

    def json(self):
        if self._corpo is None:
            raise ValueError("sem corpo")
        return self._corpo


class Google:
    """Faz o papel do requests dentro do youtube_api. Cada pedido fica em self.pedidos; as respostas do PUT saem da
    fila self.puts (um item pode ser uma exceção, pra simular a internet caindo)."""

    def __init__(self):
        self.pedidos, self.puts, self.gets = [], [], []
        self.upload_inicio = Resp(200, {}, {"Location": "https://upload.example/sessao-1"})
        self.RequestException = requests.RequestException

    def post(self, url, **kw):
        self.pedidos.append(("POST", url, kw))
        if url == youtube_api.TOKEN:
            return Resp(200, {"access_token": "acesso-1", "expires_in": 3600})
        return self.upload_inicio

    def put(self, url, data=None, headers=None, **kw):
        corpo = b"".join(data) if data is not None and not isinstance(data, (bytes, str)) else data
        self.pedidos.append(("PUT", url, {"headers": headers, "corpo": corpo}))
        r = self.puts.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def get(self, url, **kw):
        self.pedidos.append(("GET", url, kw))
        return self.gets.pop(0)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.google = Google()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("YOUTUBE_", "BUFFER_"))}
        env.update({"YOUTUBE_CLIENT_ID": "cid", "YOUTUBE_CLIENT_SECRET": "seg", "YOUTUBE_REFRESH_TOKEN": "rt-padrao",
                    "BUFFER_ACCESS_TOKEN": "", "PASTA_CORTES": str(self.tmp / "Videos")})
        for p in (mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(youtube_api, "requests", self.google),
                  mock.patch.object(youtube_api, "_tokens", {}),
                  mock.patch.object(youtube_api.time, "sleep", lambda s: None),
                  mock.patch.object(config, "ARQUIVO", self.tmp / "config.yaml"),
                  mock.patch.object(acoes, "TRAVA", self.tmp / "postagem.lock"),
                  mock.patch.object(acoes, "LOGS", self.tmp / "logs")):
            p.start()
            self.addCleanup(p.stop)
        (self.tmp / "Videos").mkdir()

    def video(self, conteudo=b"0123456789"):
        d = self.tmp / "Videos" / "2026-12-27"
        d.mkdir(exist_ok=True)
        mp4 = d / "01 - Teste.mp4"
        mp4.write_bytes(conteudo)
        mp4.with_suffix(".txt").write_text(
            "TÍTULO (YouTube Shorts):\nO <melhor> lance #shorts\n\nLEGENDA (TikTok / Reels):\nQue jogada\n\n"
            "HASHTAGS:\n#gta #rp\n\nCrédito: live do fulano\n", encoding="utf-8")
        return mp4

    def direto(self):
        (self.tmp / "config.yaml").write_text("youtube_via: direto\n", encoding="utf-8")


class TestCorpo(Base):
    def test_sem_horario_e_publico_agora(self):
        c = youtube_api.corpo_do_video("T", "D", "20", None)
        self.assertEqual(c["status"], {"privacyStatus": "public", "selfDeclaredMadeForKids": False})
        self.assertEqual(c["snippet"], {"title": "T", "description": "D", "categoryId": "20"})

    def test_agendado_e_privado_com_publishat_em_utc(self):
        agora = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
        c = youtube_api.corpo_do_video("T", "D", "20", datetime(2026, 12, 27, 18, 0, tzinfo=BAHIA), agora)
        self.assertEqual(c["status"]["privacyStatus"], "private")
        self.assertEqual(c["status"]["publishAt"], "2026-12-27T21:00:00.000Z")

    def test_horario_que_ja_passou_publica_agora(self):
        agora = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
        c = youtube_api.corpo_do_video("T", "D", "20", agora - timedelta(minutes=5), agora)
        self.assertEqual(c["status"]["privacyStatus"], "public")
        self.assertNotIn("publishAt", c["status"])

    def test_tira_sinais_que_o_youtube_recusa_e_corta_o_tamanho(self):
        c = youtube_api.corpo_do_video("<a>" + "x" * 200, "1 < 2", "20", None)
        self.assertNotIn("<", c["snippet"]["title"] + c["snippet"]["description"])
        self.assertEqual(len(c["snippet"]["title"]), 100)

    def test_nome_da_variavel_de_cada_conta(self):
        self.assertEqual(youtube_api.nome_env(""), "YOUTUBE_REFRESH_TOKEN")
        self.assertEqual(youtube_api.nome_env("@Memes do Dia"), "YOUTUBE_REFRESH_TOKEN_MEMES_DO_DIA")
        self.assertEqual(youtube_api.nome_env("memesdodia"), youtube_api.nome_env("MemesDoDia"))


class TestEnvio(Base):
    def test_upload_resumable_com_titulo_descricao_e_categoria_do_corte(self):
        self.google.puts = [Resp(200, {"id": "vid123"})]
        pid = youtube_direto.postar(Corte.do_arquivo(self.video()), datetime.now(BAHIA) + timedelta(hours=3))
        self.assertEqual(pid, "yt:vid123")
        token, inicio, envio = self.google.pedidos
        self.assertEqual(token[2]["data"]["refresh_token"], "rt-padrao")
        self.assertEqual(inicio[2]["params"]["uploadType"], "resumable")
        self.assertEqual(inicio[2]["headers"]["Authorization"], "Bearer acesso-1")
        self.assertEqual(inicio[2]["headers"]["X-Upload-Content-Length"], "10")
        corpo = inicio[2]["json"]
        self.assertEqual(corpo["snippet"]["title"], "O ‹melhor› lance #shorts")
        self.assertEqual(corpo["snippet"]["categoryId"], youtube_buffer.CATEGORIA_GAMES)
        self.assertIn("Que jogada", corpo["snippet"]["description"])
        self.assertIn("#gta", corpo["snippet"]["description"])
        self.assertIn("Crédito: live do fulano", corpo["snippet"]["description"])
        self.assertEqual(corpo["status"]["privacyStatus"], "private")
        self.assertEqual((envio[0], envio[1], envio[2]["corpo"]), ("PUT", "https://upload.example/sessao-1", b"0123456789"))

    def test_internet_cai_no_meio_e_continua_de_onde_parou(self):
        self.google.puts = [requests.ConnectionError("caiu"), Resp(308, None, {"Range": "bytes=0-3"}),
                            Resp(201, {"id": "vid9"})]
        self.assertEqual(youtube_direto.postar(Corte.do_arquivo(self.video())), "yt:vid9")
        pergunta, resto = [p for p in self.google.pedidos if p[0] == "PUT"][1:]
        self.assertEqual(pergunta[2]["headers"]["Content-Range"], "bytes */10")
        self.assertEqual(resto[2]["headers"]["Content-Range"], "bytes 4-9/10")
        self.assertEqual(resto[2]["corpo"], b"456789")

    def test_cota_acabou_vira_erro_explicado(self):
        self.google.upload_inicio = Resp(403, {"error": {"errors": [{"reason": "quotaExceeded"}], "message": "q"}})
        with self.assertRaisesRegex(youtube_api.ErroYouTube, "cota"):
            youtube_direto.postar(Corte.do_arquivo(self.video()))

    def test_sem_login_diz_o_comando(self):
        del os.environ["YOUTUBE_REFRESH_TOKEN"]
        with self.assertRaisesRegex(youtube_api.ErroYouTube, "youtube-login"):
            youtube_direto.postar(Corte.do_arquivo(self.video()))
        self.assertEqual(self.google.pedidos, [])

    def test_token_do_google_e_reaproveitado(self):
        self.google.puts = [Resp(200, {"id": "a"}), Resp(200, {"id": "b"})]
        c = Corte.do_arquivo(self.video())
        youtube_direto.postar(c)
        youtube_direto.postar(c)
        self.assertEqual(sum(1 for p in self.google.pedidos if p[1] == youtube_api.TOKEN), 1)

    def test_conta_do_preset_usa_o_token_dela(self):
        os.environ["YOUTUBE_REFRESH_TOKEN_MEMESDODIA"] = "rt-memes"
        self.google.puts = [Resp(200, {"id": "a"})]
        c = Corte.do_arquivo(self.video())
        c.conta = lambda rede: "memesdodia"
        youtube_direto.postar(c)
        self.assertEqual(self.google.pedidos[0][2]["data"]["refresh_token"], "rt-memes")


class TestEscolha(Base):
    """youtube_via no config.yaml escolhe por onde vai; o padrão continua o Buffer."""

    def test_padrao_e_o_buffer(self):
        with mock.patch.object(youtube_buffer, "postar", return_value="buf1") as buf:
            self.assertEqual(youtube.postar(Corte.do_arquivo(self.video())), "buf1")
        buf.assert_called_once()
        self.assertEqual(self.google.pedidos, [])

    def test_direto_registra_o_id_do_youtube_e_a_conta(self):
        self.direto()
        self.google.puts = [Resp(200, {"id": "vid1"})]
        mp4 = self.video()
        with mock.patch.object(youtube_buffer, "postar", side_effect=AssertionError("foi pro Buffer")):
            res = acoes.postar_em_todas(mp4, datetime.now(BAHIA) + timedelta(hours=2), ["youtube"])
        self.assertEqual(res, {"youtube": "ok (yt:vid1)"})
        self.assertEqual(acoes.ler_registro()[acoes.chave(mp4)]["youtube"]["id"], "yt:vid1")

    def test_valor_errado_no_config(self):
        (self.tmp / "config.yaml").write_text("youtube_via: api\n", encoding="utf-8")
        with self.assertRaisesRegex(config.ErroConfig, "youtube_via"):
            config.ler()

    def test_status_pergunta_pro_youtube(self):
        mp4 = self.video()
        acoes.salvar_registro({acoes.chave(mp4): {
            "youtube": {"id": "yt:vid1", "quando": "2026-12-27T18:00-03:00", "conta": ""},
            "tiktok": {"id": "b" * 24, "quando": "2026-12-27T18:00-03:00", "conta": ""}}})
        self.google.gets = [Resp(200, {"items": [{"status": {"uploadStatus": "uploaded", "privacyStatus": "private",
                                                             "publishAt": "2026-12-27T21:00:00Z"}}]})]
        with mock.patch.object(acoes.buffer, "ver_post", return_value={"status": "sent", "externalLink": "t"}):
            st = acoes.status()[0]["redes"]
        self.assertEqual(st["youtube"], {"status": "scheduled", "quando": "2026-12-27T18:00-03:00",
                                         "link": "https://youtube.com/shorts/vid1"})
        self.assertEqual(st["tiktok"]["status"], "sent")
        self.assertEqual(self.google.pedidos[-1][2]["params"], {"part": "status", "id": "vid1"})

    def test_situacao_do_video(self):
        casos = [({"uploadStatus": "processed", "privacyStatus": "public"}, "sent"),
                 ({"uploadStatus": "uploaded", "privacyStatus": "public"}, "sending"),
                 ({"uploadStatus": "rejected", "privacyStatus": "public"}, "error")]
        self.google.gets = [Resp(200, {"items": [{"status": s}]}) for s, _ in casos]
        for _, esperado in casos:
            self.assertEqual(youtube_api.ver_video("v")["status"], esperado)

    def test_teste_recusa_a_conta_de_verdade(self):
        self.direto()
        os.environ["YOUTUBE_REFRESH_TOKEN_TESTE"] = "rt-teste"
        os.environ["YOUTUBE_REFRESH_TOKEN_COPIA"] = "rt-padrao"     # mesma conta da padrão, outro nome
        self.google.puts = [Resp(200, {"id": "t1"})]
        mp4 = self.video()
        self.assertIn("ERRO", acoes.postar_teste(mp4, "copia", ["youtube"])["youtube"])
        self.assertEqual(acoes.postar_teste(mp4, "teste", ["youtube"]), {"youtube": "ok (yt:t1)"})
        self.assertEqual(acoes.ler_registro(), {})


class TestLogin(Base):
    def test_login_grava_o_refresh_token_no_env(self):
        env = self.tmp / ".env"
        env.write_text("PASTA_CORTES=x\n", encoding="utf-8")
        self.google.post = lambda url, **kw: (self.google.pedidos.append(("POST", url, kw)) or
                                              Resp(200, {"access_token": "a", "refresh_token": "rt-novo",
                                                         "expires_in": 3600}))
        self.google.gets = [Resp(200, {"items": [{"snippet": {"title": "VNZ Cortes"}}]})]

        def navegador(url):
            q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
            self.assertEqual((q["access_type"], q["code_challenge_method"]), ("offline", "S256"))
            volta = f"{q['redirect_uri']}/?code=cod1&state={q['state']}"
            threading.Thread(target=lambda: urllib.request.urlopen(volta, timeout=10).read(), daemon=True).start()

        canal = youtube_api.login(env, "memes", abrir=navegador, log=lambda *a: None)
        self.assertEqual(canal, "VNZ Cortes")
        texto = env.read_text(encoding="utf-8")
        self.assertIn("PASTA_CORTES=x", texto)
        self.assertIn("YOUTUBE_REFRESH_TOKEN_MEMES=rt-novo", texto)
        troca = self.google.pedidos[0][2]["data"]
        self.assertEqual((troca["code"], troca["grant_type"]), ("cod1", "authorization_code"))
        self.assertTrue(troca["code_verifier"])


if __name__ == "__main__":
    unittest.main()
