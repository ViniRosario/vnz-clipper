import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from clipper import banco as banco_mod, config, escolher
from clipper.banco import Banco

HOJE = date(2026, 12, 16)


def video(id, publicado, views=1000):
    return {"id": id, "tipo": "video", "url": f"https://www.youtube.com/watch?v={id}", "titulo": f"Vídeo {id}",
            "views": views, "duracao": 800, "publicado": publicado}


def momentos(*notas):
    return [{"inicio": i * 100, "fim": i * 100 + 30, "nota": n, "titulo": f"M{i}"} for i, n in enumerate(notas)]


class TestEscolher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.b = Banco(Path(tmp.name) / "t.db")
        self.addCleanup(self.b.fechar)
        self.cfg, self.processados, self.log = dict(config.PADRAO), [], []
        # aqui as rodadas vêm uma atrás da outra: sem a espera entre tentativas (ela tem teste no test_banco)
        p = mock.patch.object(banco_mod, "ESPERAS", [timedelta(0)] * 3)
        p.start()
        self.addCleanup(p.stop)

    def videos(self, novos=(), acervo=()):
        self.b.salvar_lista([video(i, f"2026-12-{15 - k:02d}") for k, i in enumerate(novos)]
                            + [video(i, "2022-01-01", 9000 - k) for k, i in enumerate(acervo)])

    def rodar(self, respostas, hoje=HOJE):
        """respostas: {id do vídeo: momentos que a IA devolveria, ou um erro}."""
        def processar(v):
            self.processados.append(v["id"])
            r = respostas.get(v["id"], [])
            if isinstance(r, Exception):
                raise r
            return f"pasta-{v['id']}", r
        escolher.escolher(self.cfg, self.b, hoje, processar, self.log.append)
        return [(c["video_id"], c["nota"], c["origem"]) for c in self.b.do_dia(hoje.isoformat())]

    def test_dois_novos_e_um_do_acervo(self):
        self.videos(["n1"], ["a1"])
        dia = self.rodar({"n1": momentos(95, 92, 90), "a1": momentos(91, 89)})
        self.assertEqual(sorted(dia), [("a1", 91, "acervo"), ("n1", 92, "novo"), ("n1", 95, "novo")])

    def test_sem_novo_bom_o_acervo_completa(self):
        self.videos(["n1"], ["a1", "a2"])
        dia = self.rodar({"n1": [], "a1": momentos(90, 88, 87), "a2": momentos(86)})
        self.assertEqual(sorted(dia), [("a1", 88, "acervo"), ("a1", 90, "acervo"), ("a2", 86, "acervo")])

    def test_sem_acervo_bom_o_novo_que_sobrou_completa(self):
        self.cfg["max_por_video"] = 3
        self.videos(["n1"], [])
        dia = self.rodar({"n1": momentos(95, 92, 90)})
        self.assertEqual([d[1:] for d in dia], [(95, "novo"), (92, "novo"), (90, "novo")])

    def test_nota_baixa_nao_entra_e_o_dia_fica_com_menos(self):
        self.videos([], ["a1"])
        self.assertEqual(self.rodar({"a1": momentos(84, 90)}), [("a1", 90, "acervo")])

    def test_rodar_de_novo_no_mesmo_dia_nao_escolhe_mais(self):
        self.videos(["n1"], ["a1", "a2"])
        r = {"n1": momentos(95, 92), "a1": momentos(91)}
        self.assertEqual(self.rodar(r), self.rodar(r))
        self.assertEqual(self.processados, ["n1", "a1"])

    def test_sobra_boa_de_ontem_vai_hoje_sem_transcrever_de_novo(self):
        self.cfg.update(cortes_por_dia=1, novos_por_dia=0)
        self.videos([], ["a1"])
        self.rodar({"a1": momentos(95, 90)})
        dia = self.rodar({}, date(2026, 12, 17))
        self.assertEqual((dia, self.processados), ([("a1", 90, "acervo")], ["a1"]))

    def test_para_no_limite_de_videos_por_rodada(self):
        self.cfg["videos_por_rodada"] = 2
        self.videos([], ["a1", "a2", "a3"])
        self.rodar({})
        self.assertEqual(self.processados, ["a1", "a2"])

    def test_novos_fracos_deixam_pelo_menos_um_video_pro_acervo(self):
        self.cfg["videos_por_rodada"] = 2
        self.videos(["n1", "n2", "n3"], ["a1"])
        self.assertEqual(self.rodar({"a1": momentos(90)}), [("a1", 90, "acervo")])

    def test_um_video_com_erro_nao_derruba_a_rodada(self):
        self.videos([], ["a1", "a2"])
        self.assertEqual(self.rodar({"a1": RuntimeError("ffmpeg falhou"), "a2": momentos(90)}), [("a2", 90, "acervo")])
        self.assertTrue(any("ffmpeg falhou" in x for x in self.log))

    def test_video_que_falha_tres_vezes_sai_da_fila(self):
        self.videos([], ["a1"])
        for _ in range(4):
            self.rodar({"a1": RuntimeError("quebrado")})
        self.assertEqual((self.processados, self.b.video("a1")["status"]), (["a1"] * 3, "bloqueado"))

    def test_claude_fora_do_ar_para_tudo_sem_culpar_o_video(self):
        self.videos([], ["a1", "a2"])
        with self.assertRaises(escolher.ErroClaude):
            self.rodar({"a1": escolher.ErroClaude("precisa de login")})
        self.assertEqual((self.processados, self.b.video("a1")["status"], self.b.video("a1")["falhas"]),
                         (["a1"], "novo", 0))

    def test_youtube_limitando_para_a_rodada_sem_culpar_o_video(self):
        self.videos([], ["a1", "a2"])
        for msg in ("ERROR: HTTP Error 429: Too Many Requests", "ERROR: [Errno 11001] getaddrinfo failed"):
            with self.subTest(msg), self.assertRaisesRegex(RuntimeError, "tento de novo"):
                self.processados.clear()
                self.rodar({"a1": RuntimeError(msg)})
            self.assertEqual((self.processados, self.b.video("a1")["falhas"]), (["a1"], 0))

    def test_pasta_de_trabalho_fica_guardada_pra_edicao(self):
        self.videos([], ["a1"])
        self.rodar({"a1": momentos(90)})
        self.assertEqual(self.b.do_dia(HOJE.isoformat())[0]["video"]["pasta"], "pasta-a1")


class TestLogDaSkill(unittest.TestCase):
    def test_progresso_do_ffmpeg_e_da_transcricao_nao_enche_o_log(self):
        linhas = []
        saida = escolher.saida_no_log(linhas.append)
        for x in ("   montando 01 - A.mp4", "frame=  359 fps= 12 q=25.0 speed=0.02x", "   transcrevendo… 14%", "  ",
                  "   ✓ pronto"):
            saida.escrever(x)
        self.assertEqual(linhas, ["   montando 01 - A.mp4", "   ✓ pronto"])


class TestValido(unittest.TestCase):
    V = {"duracao": 100}

    def test_aceita_o_normal(self):
        self.assertTrue(escolher.valido({"inicio": "00:10", "fim": "00:40", "nota": 90, "titulo": "x"}, self.V, 85))

    def test_recusa_curto_longo_fora_do_video_sem_titulo_e_tempo_quebrado(self):
        base = {"inicio": 10, "fim": 40, "nota": 90, "titulo": "x"}
        for troca in ({"fim": 15}, {"fim": 200}, {"inicio": 90, "fim": 130}, {"titulo": ""}, {"inicio": "abc"},
                      {"nota": 80}, {"nota": "alta"}):
            with self.subTest(troca):
                self.assertFalse(escolher.valido({**base, **troca}, self.V, 85))


if __name__ == "__main__":
    unittest.main()
