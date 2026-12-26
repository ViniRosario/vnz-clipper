import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from clipper import auto, config, escolher
from clipper.banco import Banco
from tests.test_postagem import Postagem

HOJE = date(2026, 12, 16)
CANAL = "https://www.youtube.com/@teste"
HIST = ("data;arquivo;fonte;inicio;fim;titulo;nota\n"
        "2026-12-13;02 - A.mp4;https://www.youtube.com/watch?v=usado;00:00:10;00:00:40;A;90\n")


def ytdlp_falso(args):
    """Um vídeo novo e um já cortado à mão na aba de vídeos; o resto vazio."""
    if "--flat-playlist" not in args:
        return 0, json.dumps({"title": "Vídeo bom", "like_count": 1, "upload_date": "20261215"}), ""
    if not args[-1].endswith("/videos"):
        return 0, "", ""
    return 0, "\n".join(json.dumps({"id": i, "title": i, "view_count": 9, "duration": 800, "timestamp": 1765800000,
                                    "url": f"https://www.youtube.com/watch?v={i}"}) for i in ("bom", "usado")), ""


class TestRodada(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        (self.pasta / "historico.csv").write_text(HIST, encoding="utf-8-sig")
        self.b = Banco(self.pasta / "t.db")
        self.addCleanup(self.b.fechar)
        self.processados, self.montados, self.log = [], [], []

    def rodar(self, ate="escolher", ytdlp=ytdlp_falso, erro=None, extra=None):
        if extra:       # mais um vídeo no acervo, pra ainda ter o que processar
            self.b.salvar_lista([{"id": extra, "tipo": "video", "url": f"https://y/watch?v={extra}", "titulo": extra,
                                  "views": 1, "duracao": 900, "publicado": "2026-01-01"}])

        def processar(v):
            self.processados.append(v["id"])
            if erro:
                raise erro
            return "pasta", [{"inicio": 10, "fim": 40, "nota": 90, "titulo": "Corte bom"}]

        def montar(pasta, momentos):
            self.montados += [m["titulo"] for m in momentos]
            (self.pasta / "2026-12-16").mkdir(exist_ok=True)
            for m in momentos:
                (self.pasta / "2026-12-16" / "01 - Corte bom.json").write_text(json.dumps(m["auto"]), encoding="utf-8")
        return auto.rodada({**config.PADRAO, "canais": [CANAL]}, self.b, self.pasta, HOJE, ate, self.log.append, ytdlp, processar, montar)

    def test_rodada_inteira_escolhe_e_mostra_o_corte_sem_repetir_o_manual(self):
        self.assertTrue(self.rodar())
        self.assertEqual(self.processados, ["bom"])
        self.assertTrue(any("Corte bom" in x for x in self.log))

    def test_rodada_completa_monta_o_escolhido_e_diz_onde_esta(self):
        self.assertTrue(self.rodar(ate="editar"))
        self.assertEqual(self.montados, ["Corte bom"])
        self.assertTrue(any(str(Path("2026-12-16/01 - Corte bom.mp4")) in x for x in self.log))

    def test_ate_escolher_nao_monta_nada(self):
        self.rodar()
        self.assertEqual(self.montados, [])

    def test_escolhido_de_ontem_que_nao_foi_montado_entra_na_disputa_de_hoje(self):
        self.b.salvar_lista([{"id": "antigo", "tipo": "video", "url": "https://y/watch?v=antigo", "titulo": "antigo",
                              "views": 1, "duracao": 900, "publicado": "2026-01-01"}])
        self.b.processado("antigo", "pasta-antigo")
        c = self.b.guardar_momentos("antigo", [{"inicio": 10, "fim": 40, "nota": 99, "titulo": "De ontem"}])[0]
        self.b.escolher(c["id"], "2026-12-15", "acervo")
        self.rodar()
        self.assertIn("De ontem", [x["titulo"] for x in self.b.do_dia("2026-12-16")])

    def test_claude_fora_do_ar_ainda_monta_o_que_ja_estava_escolhido(self):
        self.rodar()
        self.assertFalse(self.rodar(ate="editar", erro=escolher.ErroClaude("precisa de login"), extra="outro"))
        self.assertEqual(self.montados, ["Corte bom"])

    def test_ate_buscar_nao_transcreve_nada(self):
        self.assertTrue(self.rodar(ate="buscar"))
        self.assertEqual(self.processados, [])

    def test_sem_conseguir_listar_nao_tenta_processar(self):
        self.assertFalse(self.rodar(ytdlp=lambda a: (1, "", "ERROR: getaddrinfo failed")))
        self.assertEqual(self.processados, [])
        self.assertTrue(any("getaddrinfo failed" in x for x in self.log))

    def test_claude_fora_do_ar_aparece_no_log_e_a_rodada_termina(self):
        self.assertFalse(self.rodar(erro=escolher.ErroClaude("precisa de login")))
        self.assertTrue(any("precisa de login" in x for x in self.log))


class TestPostar(Postagem):
    """A etapa POSTAR com o postador de verdade e redes de mentira."""

    def setUp(self):
        super().setUp()
        self.b = Banco(self.pasta / "t.db")
        self.addCleanup(self.b.fechar)
        self.log = []

    def rodar(self, ate="postar", simular=False, ytdlp=ytdlp_falso, **cfg):
        return auto.rodada({**config.PADRAO, "modo": "automatico", "canais": [CANAL], **cfg}, self.b, self.pasta, date.today(), ate,
                           self.log.append, ytdlp, lambda v: ("pasta", []), lambda pasta, ms: None, simular)

    def test_posta_o_aprovado_e_deixa_o_pendente(self):
        self.corte(1)
        self.corte(2, "pendente")
        self.assertTrue(self.rodar())
        self.assertEqual(self.postados(), [("01", "instagram"), ("01", "tiktok"), ("01", "youtube")])

    def test_usa_as_redes_da_config_da_rodada(self):
        self.corte(1)
        self.rodar(redes=["youtube"])
        self.assertEqual(self.postados(), [("01", "youtube")])

    def test_rede_com_problema_aparece_no_log_e_a_rodada_avisa_que_nao_terminou(self):
        self.corte(1)
        self.quebradas = {"tiktok"}
        self.assertFalse(self.rodar())
        self.assertEqual(self.postados(), [("01", "instagram"), ("01", "youtube")])
        self.assertTrue(any("canal desconectado" in x for x in self.log))

    def test_resumo_nao_diz_que_mandou_o_que_falhou(self):
        self.corte(1)
        self.corte(2)
        self.sem_espera()
        self.quebradas = set(config.REDES)
        self.rodar()
        self.assertEqual(self.log[-1], "0 corte(s) agendado(s) no Buffer; 6 envio(s) falharam, tento de novo mais tarde "
                                       "(15 min, 1 h, 4 h)")
        self.quebradas = {"tiktok"}
        self.rodar()
        self.assertTrue(self.log[-1].startswith("2 corte(s) agendado(s) no Buffer; 2 envio(s) falharam"), self.log[-1])

    def test_sem_aprovado_diz_que_nao_tem_nada(self):
        self.corte(1, "pendente")
        self.assertTrue(self.rodar())
        self.assertEqual(self.log[-1], "nenhum corte aprovado esperando postagem")

    def test_modo_manual_nao_posta_nada(self):
        self.corte(1)
        self.assertTrue(self.rodar(modo="manual"))
        self.assertEqual(self.posts, [])

    def test_simular_mostra_o_horario_sem_postar(self):
        self.corte(1)
        self.assertTrue(self.rodar(simular=True))
        self.assertEqual(self.posts, [])
        self.assertTrue(any("01 - A.mp4" in x and "youtube" in x for x in self.log))

    def test_ate_editar_nao_posta(self):
        self.corte(1)
        self.rodar(ate="editar")
        self.assertEqual(self.posts, [])

    def test_youtube_fora_do_ar_nao_impede_de_postar_o_que_ja_estava_aprovado(self):
        self.corte(1)
        self.assertFalse(self.rodar(ytdlp=lambda a: (1, "", "ERROR: getaddrinfo failed")))
        self.assertEqual(len(self.posts), 3)

    def test_postagem_que_quebra_inteira_fica_no_log(self):
        self.corte(1)
        (self.pasta / "postados.json").write_text("{quebrado", encoding="utf-8")
        self.assertFalse(self.rodar())
        self.assertTrue(any("POSTAR parou" in x for x in self.log))


class TestMain(unittest.TestCase):
    """O comando inteiro, como o Agendador do Windows chama."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.casa = Path(tmp.name)
        self.rodada = mock.Mock(return_value=True)
        for p in (mock.patch.object(auto, "CASA", self.casa), mock.patch.object(auto, "rodada_todos", self.rodada),
                  mock.patch.object(auto, "Banco"), mock.patch.object(config, "ARQUIVO", self.casa / "config.yaml"),
                  mock.patch.dict(os.environ, {"PASTA_CORTES": str(self.casa)})):
            p.start()
            self.addCleanup(p.stop)
        (self.casa / "presets").mkdir()
        (self.casa / "presets" / "teste.yaml").write_text(f"fontes:\n  canais: [{CANAL}]\n", encoding="utf-8")

    def main(self, *args):
        with mock.patch.object(sys, "argv", ["auto", *args]), mock.patch("builtins.print"):
            return auto.main()

    def log(self):
        return next((self.casa / "logs").glob("*.log")).read_text(encoding="utf-8")

    def test_a_rodada_agendada_respeita_o_modo_manual(self):
        config.mudar({"modo": "manual"})
        self.assertEqual(self.main("--agendado"), 0)
        self.rodada.assert_not_called()
        self.assertIn("modo manual", self.log())

    def test_sem_config_a_rodada_agendada_roda(self):
        self.assertEqual(self.main("--agendado"), 0)
        self.rodada.assert_called_once()

    def test_a_rodada_agendada_roda_no_modo_automatico(self):
        config.mudar({"modo": "automatico"})
        self.assertEqual(self.main("--agendado"), 0)
        self.rodada.assert_called_once()

    def test_chamada_na_mao_roda_mesmo_no_modo_manual(self):
        self.main()
        self.rodada.assert_called_once()

    def test_sem_preset_ativo_nao_roda_e_diz_o_que_fazer(self):
        (self.casa / "presets" / "teste.yaml").write_text("ativo: off\n", encoding="utf-8")
        self.assertEqual(self.main(), 2)
        self.rodada.assert_not_called()
        self.assertIn("nenhum preset ativo", self.log())

    def test_diz_no_log_qual_preset_rodou(self):
        self.main()
        self.assertIn("preset(s): teste", self.log())

    def test_sem_janela_pythonw_funciona_e_erro_inesperado_vai_pro_log(self):
        self.rodada.side_effect = KeyError("surpresa")
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            self.assertEqual(self.main(), 2)
        self.assertIn("surpresa", self.log())


class TestAgendador(unittest.TestCase):
    XML = ("<Task><Triggers><CalendarTrigger><StartBoundary>2026-12-17T09:30:00</StartBoundary></CalendarTrigger>"
           "</Triggers><Settings>{}</Settings></Task>")

    def horario(self, codigo=0, extra=""):
        r = subprocess.CompletedProcess([], codigo, self.XML.format(extra).encode("cp850"), b"")
        with mock.patch.object(auto.subprocess, "run", return_value=r):
            return auto.horario_agendado()

    def test_diz_a_hora_da_tarefa_do_windows(self):
        self.assertEqual(self.horario(), "09:30")

    def test_sem_tarefa_ou_com_ela_desligada_nao_tem_hora(self):
        self.assertEqual((self.horario(codigo=1), self.horario(extra="<Enabled>false</Enabled>")), ("", ""))


class TestTrava(unittest.TestCase):
    def test_nao_deixa_rodar_duas_vezes_ao_mesmo_tempo(self):
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "auto.lock"
            with auto.trava(arq):
                with self.assertRaises(auto.JaRodando), auto.trava(arq):
                    pass
            with auto.trava(arq):       # solta quando termina
                pass


class TestLog(unittest.TestCase):
    def test_escreve_no_arquivo_do_dia_com_a_hora(self):
        with tempfile.TemporaryDirectory() as d:
            log = auto.criar_log(Path(d), HOJE, tela=False)
            log("olá 🔴")
            self.assertRegex((Path(d) / "auto-2026-12-16.log").read_text(encoding="utf-8"), r"^\d\d:\d\d:\d\d olá 🔴\n$")


if __name__ == "__main__":
    unittest.main()
