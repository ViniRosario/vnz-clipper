"""Tratamento curto (memes, clipes): o vídeo vai inteiro, com duração e resolução conferidas."""
import base64
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from clipper import banco as banco_mod, buscar, config, escolher
from clipper.banco import Banco
from clipper.config import RAIZ

sys.path.insert(0, str(RAIZ / ".claude" / "skills" / "vnz-cortes" / "scripts"))
sys.path.insert(0, str(RAIZ / "app" / "backend"))
import escolha_ia  # noqa: E402
import vnz  # noqa: E402

HOJE = date(2026, 12, 16)
CURTO = {**config.PADRAO, "tratamento": "curto", "duracao_min": 4, "duracao_max": 60, "altura_min": 480,
         "preset": "memes", "nota_minima": 70}


class TestBuscarCurto(unittest.TestCase):
    def test_canal_do_youtube_lista_shorts_e_nao_lives(self):
        self.assertEqual([t for t, _, _ in buscar._abas("https://www.youtube.com/@x", curto=True)], ["short", "video"])
        self.assertEqual([t for t, _, _ in buscar._abas("https://www.youtube.com/@x")], ["live", "video"])

    def test_duracao_do_preset_vale_no_curto(self):
        self.assertTrue(buscar.cabe(30, "video", CURTO))
        self.assertFalse(buscar.cabe(300, "video", CURTO))       # comprido demais pra ir inteiro
        self.assertFalse(buscar.cabe(2, "arquivo", CURTO))
        self.assertTrue(buscar.cabe(0, "short", CURTO))          # a lista do Shorts às vezes vem sem duração
        self.assertFalse(buscar.cabe(30, "video", config.PADRAO))  # no longo, vídeo de 30 s não serve

    def test_clipe_recente_conta_como_novo_no_curto(self):
        v = {"tipo": "clipe", "publicado": "2026-12-15"}
        self.assertTrue(buscar.eh_novo(v, CURTO, HOJE))
        self.assertFalse(buscar.eh_novo(v, config.PADRAO, HOJE))


class TestEscolherCurto(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.b = Banco(Path(tmp.name) / "t.db")
        self.addCleanup(self.b.fechar)
        p = mock.patch.object(banco_mod, "ESPERAS", [timedelta(0)] * 3)
        p.start()
        self.addCleanup(p.stop)
        self.b.salvar_lista([{"id": i, "tipo": "link", "url": f"https://y/{i}", "titulo": i, "views": 0,
                              "duracao": 20, "publicado": None} for i in ("m1", "m2")], "memes")

    def test_video_que_nao_serve_sai_da_fila_sem_contar_falha(self):
        def processar(v):
            if v["id"] == "m1":
                raise escolher.NaoServe("resolução baixa")
            return "pasta", [{"inicio": "00:00:00", "fim": "00:00:20", "nota": 80, "titulo": "Quando o gato"}]
        log = []
        escolher.escolher(CURTO, self.b, HOJE, processar, log.append)
        m1 = self.b.video("m1")
        self.assertEqual((m1["status"], m1["falhas"], m1["motivo"]), ("bloqueado", 0, "não serve: resolução baixa"))
        self.assertEqual([c["video_id"] for c in self.b.do_dia(HOJE.isoformat())], ["m2"])

    def test_corte_curto_de_5_segundos_vale_no_curto_e_nao_no_longo(self):
        m, v = {"inicio": "00:00:00", "fim": "00:00:05", "nota": 90, "titulo": "x"}, {"duracao": 5}
        self.assertTrue(escolher.valido(m, v, 70, CURTO))
        self.assertFalse(escolher.valido(m, v, 70, config.PADRAO))


class TestChecagem(unittest.TestCase):
    C = {"duracao_min": 4, "duracao_max": 60, "altura_min": 480}

    def test_motivos(self):
        bom = {"largura": 1080, "altura": 1920, "tem_audio": True}
        self.assertEqual(vnz.checar_curto(30, bom, self.C), "")
        self.assertIn("aceita de 4 a 60", vnz.checar_curto(90, bom, self.C))
        self.assertIn("resolução baixa", vnz.checar_curto(30, {**bom, "largura": 360, "altura": 640}, self.C))
        self.assertIn("imagem", vnz.checar_curto(30, {"largura": 0, "altura": 0, "tem_audio": True}, self.C))

    def test_deitado_conta_o_lado_menor(self):
        self.assertEqual(vnz.checar_curto(30, {"largura": 854, "altura": 480, "tem_audio": False}, self.C), "")


class TestPedidoCurto(unittest.TestCase):
    def test_pede_um_so_e_o_trecho_e_o_video_inteiro(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = Path(d)
            (pasta / "candidatos.txt").write_text("VÍDEO CURTO", encoding="utf-8")
            (pasta / "info.json").write_text(json.dumps({"curto": True, "duracao": 21.4}), encoding="utf-8")
            resposta = json.dumps([{"inicio": "00:00:03", "fim": "00:00:09", "nota": 80, "titulo": "Quando o gato"},
                                   {"inicio": "00:00:10", "fim": "00:00:15", "nota": 75, "titulo": "Outro"}])
            with mock.patch.object(escolha_ia, "achar_claude", return_value="claude"), \
                    mock.patch.object(escolha_ia.subprocess, "run") as run:
                run.return_value = SimpleNamespace(returncode=0, stdout=resposta, stderr="")
                momentos = escolha_ia.escolher_momentos(pasta, 3, pasta, log=lambda _: None, nota_minima=70)
            instrucao = run.call_args.args[0][2]
        self.assertIn("INTEIRO", instrucao)
        self.assertIn("abaixo de 70", instrucao)
        self.assertEqual([(m["inicio"], m["fim"], m["titulo"]) for m in momentos],
                         [("00:00:00", "00:00:21", "Quando o gato")])

    def test_com_quadros_as_imagens_vao_na_mensagem_e_continua_sem_ferramentas(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = Path(d)
            (pasta / "candidatos.txt").write_text("VÍDEO CURTO", encoding="utf-8")
            (pasta / "info.json").write_text(json.dumps({"curto": True, "duracao": 30}), encoding="utf-8")
            (pasta / "quadros").mkdir()
            for i in (2, 1, 10):
                (pasta / "quadros" / f"q{i}.jpg").write_bytes(f"img{i}".encode())
            resposta = json.dumps([{"inicio": "00:00:00", "fim": "00:00:30", "nota": 91, "titulo": "Zano no show"}])
            saida = "\n".join([json.dumps({"type": "system"}),
                               json.dumps({"type": "result", "subtype": "success", "result": resposta})])
            with mock.patch.object(escolha_ia, "achar_claude", return_value="claude"), \
                    mock.patch.object(escolha_ia.subprocess, "run") as run:
                run.return_value = SimpleNamespace(returncode=0, stdout=saida, stderr="")
                momentos = escolha_ia.escolher_momentos(pasta, 1, pasta, log=lambda _: None, nota_minima=80)
            args, msg = run.call_args.args[0], json.loads(run.call_args.kwargs["input"])
        self.assertIn("stream-json", args)
        self.assertEqual(args[args.index("--tools") + 1], "")
        imgs = [c["source"]["data"] for c in msg["message"]["content"] if c["type"] == "image"]
        self.assertEqual([base64.b64decode(x) for x in imgs], [b"img1", b"img2", b"img10"])
        self.assertEqual([m["titulo"] for m in momentos], ["Zano no show"])


if __name__ == "__main__":
    unittest.main()
