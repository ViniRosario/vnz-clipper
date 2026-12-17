import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "backend"))
import escolha_ia  # noqa: E402

RESPOSTA = json.dumps([{"inicio": "00:10", "fim": "00:40", "nota": 88, "titulo": "B"},
                       {"inicio": "01:10", "fim": "01:40", "nota": 93, "titulo": "A"}])


class TestEscolhaIA(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        (self.pasta / "candidatos.txt").write_text("### PICO 1", encoding="utf-8")

    def pedir(self, codigo=0, saida=RESPOSTA, erro="", **kw):
        with mock.patch.object(escolha_ia, "achar_claude", return_value="claude"), \
                mock.patch.object(escolha_ia.subprocess, "run") as run:
            run.return_value = SimpleNamespace(returncode=codigo, stdout=saida, stderr=erro)
            momentos = escolha_ia.escolher_momentos(self.pasta, 3, self.pasta, log=lambda _: None, **kw)
        return momentos, run.call_args

    def test_devolve_da_maior_nota_pra_menor(self):
        self.assertEqual([m["titulo"] for m in self.pedir()[0]], ["A", "B"])

    def test_titulos_ja_usados_entram_no_pedido(self):
        _, chamada = self.pedir(usados=["Ele achou a casa do Franklin"])
        self.assertIn("- Ele achou a casa do Franklin", chamada.kwargs["input"])

    def test_claude_roda_sem_ferramentas_nem_conectores(self):
        """Os comentários do YouTube vão no pedido: texto de estranho não pode fazer o Claude abrir arquivo nenhum."""
        cmd = self.pedir()[1].args[0]
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", cmd)

    def test_limite_ou_login_e_erro_do_claude_e_nao_do_video(self):
        for msg in ("You've hit your session limit", "Please run /login", "API Error: 529 overloaded"):
            with self.subTest(msg), self.assertRaises(escolha_ia.ErroClaude):
                self.pedir(codigo=1, saida="", erro=msg)

    def test_transcricao_grande_demais_e_erro_do_video(self):
        with self.assertRaises(RuntimeError) as e:
            self.pedir(codigo=1, saida="Prompt is too long", erro="")
        self.assertNotIsInstance(e.exception, escolha_ia.ErroClaude)


if __name__ == "__main__":
    unittest.main()
