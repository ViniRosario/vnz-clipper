import sys
import unittest
from unittest import mock

from clipper.config import RAIZ

sys.path.insert(0, str(RAIZ / ".claude" / "skills" / "vnz-cortes" / "scripts"))
import vnz  # noqa: E402


class TestPicos(unittest.TestCase):
    def test_live_longa_usa_picos_e_video_curto_nao(self):
        self.assertTrue(vnz.vale_picos(36000, 12))
        self.assertFalse(vnz.vale_picos(900, 12))

    def test_sem_a_opcao_transcreve_tudo(self):
        self.assertFalse(vnz.vale_picos(36000, None))

    def test_picos_ficam_com_os_mais_quentes_longe_um_do_outro(self):
        calor = [(9, 1000), (8, 1100), (7, 3000), (1, 5000)]
        self.assertEqual(vnz.espalhar_picos(calor, 2), [1000, 3000])

    def test_janela_nao_passa_do_comeco_nem_do_fim(self):
        self.assertEqual(vnz.janela_do_pico(30, 10000), (0, 135))
        self.assertEqual(vnz.janela_do_pico(950, 1000), (905, 1000))

    def test_transcricao_dos_picos_volta_no_tempo_da_live(self):
        with mock.patch.object(vnz, "rodar"), mock.patch.object(vnz, "whisper", return_value=[(1.0, 1.5, "oi")]):
            palavras = vnz.transcrever_picos("a.m4a", [(3600, 3750), (100, 250)], vnz.Path("."), "pt")
        self.assertEqual(palavras, [(101.0, 101.5, "oi"), (3601.0, 3601.5, "oi")])


if __name__ == "__main__":
    unittest.main()
