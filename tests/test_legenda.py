import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from clipper.config import RAIZ

sys.path.insert(0, str(RAIZ / ".claude" / "skills" / "vnz-cortes" / "scripts"))
import vnz  # noqa: E402


class TestLegenda(unittest.TestCase):
    def test_palavra_com_hifen_ou_ponto_nao_sai_partida(self):
        ws = [(0, .2, " V"), (.2, .5, "-Spec"), (.5, .7, " 30"), (.7, .9, ".000"), (.9, 1, " "), (1, 1.2, " mano")]
        self.assertEqual(vnz.juntar_palavras(ws), [(0, .5, "V-Spec"), (.5, .9, "30.000"), (1, 1.2, "mano")])

    def test_frase_inventada_no_silencio_nao_e_confundida_com_fala(self):
        for t in (" Obrigada.", " Legendas pela comunidade Amara.org"):
            self.assertTrue(vnz.INVENTADA.fullmatch(t), t)
        for t in (" Obrigado, mano, pelo carro", " Aí, rapaziada!"):
            self.assertFalse(vnz.INVENTADA.fullmatch(t), t)

    def test_sem_o_modelo_bom_a_legenda_sai_pelo_normal(self):
        with mock.patch.object(vnz, "whisper", side_effect=[OSError("sem internet"), [(0, 1, "oi")]]) as w:
            self.assertEqual(vnz.ouvir_legenda("a.mp4", ["R34"]), [(0, 1, "oi")])
        self.assertEqual(w.call_args.kwargs["nomes"], ["R34"])


class TestPlaca(unittest.TestCase):
    def falhar(self, erro):
        modelo = mock.Mock()
        modelo.transcribe.side_effect = [RuntimeError(erro), ([], mock.Mock(duration=1))]
        falso = mock.Mock(WhisperModel=mock.Mock(return_value=modelo))
        with mock.patch.dict(sys.modules, faster_whisper=falso), mock.patch.dict(vnz._WHISPER, clear=True), \
                mock.patch.multiple(vnz, CONFIG=Path("nao.json"), _SEM_CUDA=False, lembrar_cfg=mock.DEFAULT) as m:
            self.assertEqual(vnz.whisper("a.mp4", "pt", "x"), [])
        self.assertEqual(falso.WhisperModel.call_args.kwargs["device"], "cpu")
        return m["lembrar_cfg"]

    def test_placa_cheia_usa_o_processador_so_desta_vez(self):
        self.falhar("CUDA failed with error out of memory").assert_not_called()

    def test_placa_sem_biblioteca_fica_no_processador(self):
        self.falhar("Library cublas64_12.dll is not found").assert_called_once_with("whisper_dispositivo", "cpu")


class TestSemPausaNemComentario(unittest.TestCase):
    def test_momento_antigo_com_congela_e_comentarios_sai_limpo(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            (t / "x").mkdir()
            (t / "x" / "info.json").write_text('{"url": "u"}', encoding="utf-8")
            (t / "x" / "escolhidos.json").write_text(json.dumps([{
                "inicio": 10, "fim": 20, "titulo": "T", "nota": 90, "congela": {"em": 14, "texto": "C", "dur": 1},
                "comentarios": [{"em": 12, "texto": "COMENT"}]}]), encoding="utf-8")
            (t / "x" / vnz.nome_trecho(8.5, 22)).write_bytes(b"0")
            tela = {"logos": [], "cam": None, "y0": 0, "y1": 1}
            with mock.patch.multiple(
                    vnz, TRABALHO=t, CONFIG=t / "nao.json", garantir_ffmpeg=mock.DEFAULT, duracao=lambda _: 13,
                    pasta_do_dia=lambda: t, ouvir_legenda=lambda *_: [(2, 3, "a"), (3, 11, "b")],
                    db_janelas=lambda _: ([], 0.05), cortes_secos=lambda *_: [(1.5, 11.5)],
                    achar_camera=lambda _: (1920, 1080, None),
                    analisar_tela=lambda *_: tela, montar=mock.DEFAULT, escrever_textos=mock.DEFAULT,
                    registrar=mock.DEFAULT, escolher_capa=lambda *_: 1000) as m:
                vnz.fazer(SimpleNamespace(nome="x", estilo="classico", so=None))
            self.assertTrue(all(len(sg) == 2 for sg in m["montar"].call_args.args[1]))
            ass = (t / "x" / "legenda_01.ass").read_text(encoding="utf-8")
            self.assertNotIn("COMENT", ass)
            self.assertNotIn(",Cong,,", ass)


if __name__ == "__main__":
    unittest.main()
