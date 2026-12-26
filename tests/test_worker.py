"""Operação contínua: voltas do worker, eventos por etapa e preset, alertas e limpeza de disco. Sem rede: yt-dlp,
Claude, montagem e postagem são de mentira, e a notificação do Windows e o webhook não saem."""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from clipper import alertas, auto, config, eventos, limpeza, worker
from clipper.banco import Banco
from tests.test_auto import CANAL, ytdlp_falso

AGORA = datetime(2026, 12, 16, 10, 0)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.casa = Path(tmp.name)
        self.avisos = []
        for p in (mock.patch.object(alertas, "ARQUIVO", self.casa / "alertas.json"),
                  mock.patch.object(alertas, "notificar_windows", lambda t, x: self.avisos.append(("win", t))),
                  mock.patch.object(alertas, "enviar_webhook", lambda t, x: self.avisos.append(("web", t))),
                  mock.patch.object(eventos, "PASTA", self.casa / "logs")):
            p.start()
            self.addCleanup(p.stop)


class TestVolta(Base):
    def setUp(self):
        super().setUp()
        self.pasta = self.casa / "Videos"
        self.pasta.mkdir()
        self.b = Banco(self.casa / "t.db")
        self.addCleanup(self.b.fechar)
        self.chamadas, self.log, self.estado = [], [], {}
        self.postar = mock.patch.object(auto, "postar", return_value=True)
        self.postar.start()
        self.addCleanup(self.postar.stop)

    def ytdlp(self, args):
        self.chamadas.append(args[-1])
        return ytdlp_falso(args)

    def volta(self, agora=AGORA, erro=None, **cfg):
        def processar(v):
            if erro:
                raise erro
            return "pasta", []
        cfgs = [{**config.PADRAO, "preset": "lives", "canais": [CANAL], "espaco_minimo_gb": 0, **cfg}]
        return worker.volta(cfgs, self.b, self.pasta, agora, self.log.append, self.estado, ytdlp=self.ytdlp,
                            processar=processar, montar=lambda p, m: None, casa=self.casa)

    def test_canais_so_a_cada_buscar_cada_h(self):
        self.volta()
        listou = len(self.chamadas)
        self.assertGreater(listou, 0)
        self.volta(AGORA + timedelta(minutes=30))
        self.assertEqual(len(self.chamadas), listou)                       # meia hora depois: não lista
        self.assertTrue(any("canais fora da hora" in x for x in self.log))
        self.volta(AGORA + timedelta(hours=6))
        self.assertGreater(len(self.chamadas), listou)                     # 6 h depois: lista de novo

    def test_busca_que_falhou_tenta_de_novo_na_proxima_volta(self):
        self.ytdlp = lambda a: (self.chamadas.append(a[-1]), (1, "", "ERROR: getaddrinfo failed"))[1]
        self.assertFalse(self.volta())
        n = len(self.chamadas)
        self.volta(AGORA + timedelta(minutes=30))
        self.assertGreater(len(self.chamadas), n)

    def test_cada_etapa_vira_um_evento_com_o_preset(self):
        self.volta()
        evs = [(e["etapa"], e["preset"], e["ok"]) for e in eventos.ler()]
        self.assertEqual(evs[:4], [("buscar", "lives", True), ("escolher", "lives", True), ("editar", "lives", True),
                                   ("postar", "", True)])

    def test_etapa_que_falha_alerta_uma_vez_e_resolve_quando_volta_a_dar_certo(self):
        from clipper import escolher
        self.b.salvar_lista([{"id": "x", "tipo": "video", "url": "https://y/watch?v=x", "titulo": "x", "views": 1,
                              "duracao": 900, "publicado": "2026-01-01"}], "lives")
        self.assertFalse(self.volta(erro=escolher.ErroClaude("precisa de login")))
        abertos = alertas.abertos()
        self.assertEqual([(a["chave"], a["titulo"]) for a in abertos], [("escolher:lives",
                                                                          "ESCOLHER parou no preset lives")])
        self.assertIn("precisa de login", abertos[0]["texto"])
        self.assertEqual(self.avisos, [("win", "ESCOLHER parou no preset lives"),
                                       ("web", "ESCOLHER parou no preset lives")])
        self.b.salvar_lista([{"id": "y", "tipo": "video", "url": "https://y/watch?v=y", "titulo": "y", "views": 1,
                              "duracao": 900, "publicado": "2026-01-01"}], "lives")
        self.volta(AGORA + timedelta(minutes=30), erro=escolher.ErroClaude("precisa de login"))
        self.assertEqual(len(self.avisos), 2)                              # mesmo problema: não avisa de novo
        self.assertEqual(alertas.abertos()[0]["vezes"], 2)
        self.volta(AGORA + timedelta(hours=1))
        self.assertEqual(alertas.abertos(), [])                            # deu certo: resolvido

    def test_postar_que_falha_alerta_com_o_erro(self):
        self.postar.stop()
        with mock.patch.object(auto, "postar", side_effect=lambda c, l, s, erros: erros.append(
                "01 - X.mp4 tiktok: canal desconectado") or False):
            self.assertFalse(self.volta())
        a = alertas.abertos()[0]
        self.assertEqual((a["chave"], a["titulo"]), ("postar:", "POSTAR parou"))
        self.assertIn("canal desconectado", a["texto"])
        self.postar.start()

    def test_corte_esperando_aprovacao_avisa_uma_vez_por_dia(self):
        (self.pasta / "2026-12-16").mkdir()
        (self.pasta / "2026-12-16" / "01 - X.json").write_text(json.dumps({"aprovacao": "pendente"}), encoding="utf-8")
        self.volta()
        self.volta(AGORA + timedelta(minutes=30))
        self.assertEqual([t for _, t in self.avisos], ["Cortes esperando aprovação"] * 2)   # janela + webhook, 1 vez

    def test_pouco_espaco_alerta(self):
        with mock.patch.object(limpeza, "espaco_livre_gb", return_value=[(self.pasta, 1.5)]):
            self.volta(espaco_minimo_gb=5)
        self.assertEqual(alertas.abertos()[0]["titulo"], "Pouco espaço no disco")
        with mock.patch.object(limpeza, "espaco_livre_gb", return_value=[(self.pasta, 50.0)]):
            self.volta(AGORA + timedelta(minutes=30), espaco_minimo_gb=5)
        self.assertEqual(alertas.abertos(), [])

    def test_limpeza_uma_vez_por_dia(self):
        with mock.patch.object(limpeza, "limpar", return_value={"pastas": [], "aliviadas": [], "logs": [],
                                                                "bytes": 0}) as limpar:
            self.volta()
            self.volta(AGORA + timedelta(hours=2))
            self.volta(AGORA + timedelta(days=1))
        self.assertEqual(limpar.call_count, 2)


class TestAlertas(Base):
    def test_mesmo_problema_avisa_de_novo_so_depois_de_6_h(self):
        self.assertTrue(alertas.alertar("k", "T", "x", agora=AGORA))
        self.assertFalse(alertas.alertar("k", "T", "x", agora=AGORA + timedelta(hours=5)))
        self.assertTrue(alertas.alertar("k", "T", "x", agora=AGORA + timedelta(hours=7)))
        self.assertEqual(len(alertas.abertos()), 1)

    def test_aviso_que_nao_sai_nao_derruba(self):
        with mock.patch.object(alertas, "notificar_windows", side_effect=OSError("sem powershell")):
            self.assertTrue(alertas.alertar("k", "T", "x"))


class TestWebhook(unittest.TestCase):
    def test_manda_pro_webhook_do_env(self):
        with mock.patch.dict(os.environ, {"ALERTA_WEBHOOK": "https://exemplo.test/w"}), \
                mock.patch("requests.post") as post:
            alertas.enviar_webhook("BUSCAR parou", "sem internet")
        self.assertEqual(post.call_args.args[0], "https://exemplo.test/w")
        self.assertIn("BUSCAR parou", post.call_args.kwargs["json"]["content"])

    def test_sem_webhook_nao_manda_nada(self):
        with mock.patch.dict(os.environ, {"ALERTA_WEBHOOK": ""}), mock.patch("requests.post") as post:
            alertas.enviar_webhook("T", "x")
        self.assertFalse(post.called)

    def test_texto_do_alerta_vai_por_variavel_nao_pelo_comando(self):
        with mock.patch.object(alertas.subprocess, "run") as run:
            alertas.notificar_windows("Título'; rm", "texto $(x)")
        self.assertNotIn("rm", " ".join(run.call_args.args[0]))
        self.assertEqual(run.call_args.kwargs["env"]["VNZ_TITULO"], "Título'; rm")


class TestLimpeza(unittest.TestCase):
    CFG = {"limpar_trabalho_dias": 7, "limpar_logs_dias": 30}

    def test_apaga_o_parado_alivia_o_em_uso_e_deixa_o_recente(self):
        with tempfile.TemporaryDirectory() as d:
            trabalho, logs = Path(d) / "trabalho", Path(d) / "logs"
            velho = time.time() - 10 * 86400
            for nome in ("parado", "reserva", "recente"):
                (trabalho / nome).mkdir(parents=True)
                for arq in ("audio.m4a", "momentos.json"):
                    (trabalho / nome / arq).write_text("x" * 10)
                    if nome != "recente":
                        os.utime(trabalho / nome / arq, (velho, velho))
            logs.mkdir()
            for arq, idade in (("auto-velho.log", 40), ("auto-novo.log", 1), ("eventos-2026-01.jsonl", 40)):
                (logs / arq).write_text("x")
                os.utime(logs / arq, (time.time() - idade * 86400,) * 2)
            feito = limpeza.limpar(self.CFG, {"reserva"}, trabalho, logs)
            self.assertEqual((feito["pastas"], feito["aliviadas"]), (["parado"], ["reserva"]))
            self.assertEqual(sorted(p.name for p in trabalho.iterdir()), ["recente", "reserva"])
            self.assertEqual([p.name for p in (trabalho / "reserva").iterdir()], ["momentos.json"])
            self.assertEqual(sorted(feito["logs"]), ["auto-velho.log", "eventos-2026-01.jsonl"])
            self.assertEqual([p.name for p in logs.iterdir()], ["auto-novo.log"])

    def test_espaco_livre(self):
        with tempfile.TemporaryDirectory() as d:
            (lugar, livre), = limpeza.espaco_livre_gb(Path(d) / "ainda-nao-existe")
            self.assertGreater(livre, 0)


class TestAgendadorVoltas(unittest.TestCase):
    XML = ("<Task><Triggers><TimeTrigger><Repetition><Interval>{}</Interval></Repetition>"
           "<StartBoundary>2026-12-26T10:01:00</StartBoundary></TimeTrigger></Triggers>"
           "<Actions><Exec><Arguments>-m clipper.worker --agendado</Arguments></Exec></Actions></Task>")

    def test_diz_o_intervalo_das_voltas(self):
        for intervalo, minutos in (("PT30M", 30), ("PT1H", 60), ("PT1H30M", 90)):
            xml = self.XML.format(intervalo)
            self.assertEqual((auto.agendado_cada(xml), auto.horario_agendado(xml)), (minutos, ""))

    def test_tarefa_diaria_nao_e_de_voltas(self):
        xml = "<Task><StartBoundary>2026-12-17T09:30:00</StartBoundary><Arguments>-m clipper.auto</Arguments></Task>"
        self.assertEqual((auto.agendado_cada(xml), auto.horario_agendado(xml)), (0, "09:30"))


class TestMain(Base):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(worker, "CASA", self.casa), mock.patch.object(worker, "ESTADO",
                                                                                  self.casa / "worker.json"),
                  mock.patch.object(config, "ARQUIVO", self.casa / "config.yaml"),
                  mock.patch.object(worker, "load_dotenv"), mock.patch("sys.argv", ["worker", "--agendado"])):
            p.start()
            self.addCleanup(p.stop)

    def test_manual_agendado_sai_sem_escrever_nada(self):
        config.ARQUIVO.write_text("modo: manual\n", encoding="utf-8")
        self.assertEqual(worker.main(), 0)
        self.assertFalse((self.casa / "logs").exists())

    def test_config_quebrada_alerta(self):
        config.ARQUIVO.write_text("posts_por_dia: 99\n", encoding="utf-8")
        self.assertEqual(worker.main(), 2)
        self.assertEqual(alertas.abertos()[0]["titulo"], "Config com erro")

    def test_volta_com_outra_rodando_e_pulada(self):
        config.ARQUIVO.write_text("modo: automatico\n", encoding="utf-8")
        (self.casa / "presets").mkdir()
        (self.casa / "presets" / "a.yaml").write_text("nome: a\n", encoding="utf-8")
        with worker.trava(self.casa / "auto.lock"), mock.patch.object(worker, "volta") as volta:
            self.assertEqual(worker.main(), 0)
        self.assertFalse(volta.called)
        self.assertIn("volta pulada", (self.casa / "logs" / f"auto-{datetime.now():%Y-%m-%d}.log").read_text(
            encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
