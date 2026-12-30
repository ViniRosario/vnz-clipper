import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from clipper import banco as banco_mod, config, editar
from clipper.banco import Banco

HOJE = date(2026, 12, 17)


class TestEditar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.b = Banco(self.pasta / "t.db")
        self.addCleanup(self.b.fechar)
        self.cfg, self.log, self.chamadas = dict(config.PADRAO), [], []
        # aqui as rodadas vêm uma atrás da outra: sem a espera entre tentativas (ela tem teste no test_banco)
        p = mock.patch.object(banco_mod, "ESPERAS", [timedelta(0)] * 3)
        p.start()
        self.addCleanup(p.stop)

    def escolhido(self, video, *inicios, dia="2026-12-17"):
        self.b.salvar_lista([{"id": video, "tipo": "video", "url": f"https://y/watch?v={video}", "titulo": video,
                              "views": 1, "duracao": 900, "publicado": "2026-12-12"}])
        self.b.processado(video, f"pasta-{video}")
        for c in self.b.guardar_momentos(video, [{"inicio": i, "fim": i + 30, "nota": 90, "titulo": f"{video}-{i}"}
                                                 for i in inicios]):
            self.b.escolher(c["id"], dia, "novo")

    def fazer(self, faltar=(), erro=None, dia="2026-12-17"):
        """Finge o `vnz fazer`: deixa a ficha de cada corte, menos dos que 'faltaram'."""
        def montar(pasta, momentos):
            self.chamadas.append((pasta, momentos))
            if erro and pasta == erro:
                raise RuntimeError("ffmpeg falhou")
            (self.pasta / dia).mkdir(exist_ok=True)
            for m in momentos:
                if m["titulo"] not in faltar:
                    (self.pasta / dia / f"01 - {m['titulo']}.json").write_text(json.dumps(m["auto"]), encoding="utf-8")
        return montar

    def rodar(self, montar):
        return editar.editar(self.cfg, self.b, HOJE, self.pasta, montar, self.log.append)

    def test_monta_junto_os_cortes_do_mesmo_video_e_guarda_o_arquivo(self):
        self.escolhido("a", 10, 200)
        self.escolhido("b", 50)
        self.assertTrue(self.rodar(self.fazer()))
        self.assertEqual(sorted((p, len(ms)) for p, ms in self.chamadas), [("pasta-a", 2), ("pasta-b", 1)])
        self.assertEqual(sorted(c["arquivo"] for c in self.b.cortes("pronto")),
                         ["2026-12-17/01 - a-10.mp4", "2026-12-17/01 - a-200.mp4", "2026-12-17/01 - b-50.mp4"])

    def test_corte_montado_antes_do_dia_dele_conta_como_pronto_e_nao_e_montado_de_novo(self):
        # corte de amanhã montado hoje: a skill grava na pasta de hoje, que é mais antiga que o dia do corte
        hoje, amanha = date.today().isoformat(), (date.today() + timedelta(days=1)).isoformat()
        self.escolhido("a", 10, dia=amanha)
        (self.pasta / hoje).mkdir()
        c = self.b.do_dia(amanha)[0]
        (self.pasta / hoje / "01 - a.json").write_text(json.dumps({"id": c["id"]}), encoding="utf-8")
        editar.conferir(self.b, self.pasta)
        self.assertEqual([(x["status"], x["arquivo"]) for x in self.b.do_dia(amanha)],
                         [("pronto", f"{hoje}/01 - a.mp4")])

    def test_com_aprovacao_ligada_sai_pendente_e_desligada_sai_aprovado(self):
        self.cfg["modo_aprovacao"] = True
        self.escolhido("a", 10)
        self.rodar(self.fazer(faltar=["a-10"]))
        self.cfg["modo_aprovacao"] = False
        self.rodar(self.fazer())
        self.assertEqual([ms[0]["auto"]["aprovacao"] for _, ms in self.chamadas], ["pendente", "aprovado"])

    def test_um_video_com_erro_nao_impede_o_outro(self):
        self.escolhido("a", 10)
        self.escolhido("b", 50)
        self.assertFalse(self.rodar(self.fazer(erro="pasta-a")))
        self.assertEqual([c["titulo"] for c in self.b.cortes("pronto")], ["b-50"])
        self.assertTrue(any("ffmpeg falhou" in x for x in self.log))

    def test_rodar_de_novo_so_monta_o_que_faltou(self):
        self.escolhido("a", 10, 200)
        self.rodar(self.fazer(faltar=["a-200"]))
        self.chamadas.clear()
        self.assertTrue(self.rodar(self.fazer()))
        self.assertEqual([m["titulo"] for _, ms in self.chamadas for m in ms], ["a-200"])

    def test_corte_que_falha_tres_vezes_libera_a_vaga_do_dia(self):
        self.escolhido("a", 10)
        for _ in range(3):
            self.rodar(self.fazer(faltar=["a-10"]))
        self.assertEqual((self.b.do_dia("2026-12-17"), len(self.b.cortes("falhou"))), ([], 1))
        self.assertTrue(self.b.usado("a", 10, 40))

    def test_corte_montado_antes_de_um_desligamento_nao_e_montado_de_novo(self):
        self.escolhido("a", 10)
        c = self.b.cortes("escolhido")[0]
        self.fazer()("pasta-a", [{"titulo": "a-10", "auto": {"id": c["id"]}}])
        self.chamadas.clear()
        self.assertTrue(self.rodar(self.fazer()))
        self.assertEqual((self.chamadas, len(self.b.cortes("pronto"))), ([], 1))


class TestLimpar(unittest.TestCase):
    def test_apaga_so_o_que_da_pra_baixar_de_novo(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for n in ("audio.m4a", "chat.live_chat.json", "trecho_1.0-2.0.mp4", "transcricao.json", "sinais.json",
                      "momentos.json"):
                (d / n).write_text("x")
            editar.limpar(d, "audio.*", "chat.*")
            self.assertEqual(sorted(p.name for p in d.iterdir()),
                             ["momentos.json", "sinais.json", "transcricao.json", "trecho_1.0-2.0.mp4"])


if __name__ == "__main__":
    unittest.main()
