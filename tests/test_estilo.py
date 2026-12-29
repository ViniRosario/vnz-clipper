"""Estilo por preset: layouts, liga/desliga de legenda, título, corte seco e volume, marca d'água e capa."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from clipper.config import RAIZ

sys.path.insert(0, str(RAIZ / ".claude" / "skills" / "vnz-cortes" / "scripts"))
sys.path.insert(0, str(RAIZ / "postador"))
import vnz  # noqa: E402
from vnz_postador.corte import Corte  # noqa: E402


class TestLayouts(unittest.TestCase):
    def test_tela_cheia_corta_pra_9x16_no_rosto(self):
        f, _, _ = vnz.filtro_tela_cheia(1920, 1080, (1500, 100, 100, 100))
        self.assertIn("crop=606:1080:1246:0", f)            # 1080*9/16 de largura, centrado no rosto
        f, _, _ = vnz.filtro_tela_cheia(1080, 1920, None)
        self.assertIn("crop=1080:1920:0:0", f)

    def test_desfocado_mostra_o_video_inteiro_com_titulo_em_cima_e_legenda_embaixo(self):
        f, y_leg, y_tit = vnz.filtro_desfocado(1920, 1080, None)
        self.assertIn("scale=1080:606", f)                    # inteiro na largura, sem cortar
        self.assertIn("boxblur", f)
        self.assertLess(y_tit, 656)                           # acima do topo do vídeo
        self.assertGreater(y_leg, 656 + 606)                  # abaixo do vídeo
        self.assertLessEqual(y_leg, 1920 - 200)

    def test_video_em_pe_no_desfocado_ocupa_a_tela(self):
        f, y_leg, y_tit = vnz.filtro_desfocado(1080, 1920, None)
        self.assertIn("scale=1080:1920", f)
        self.assertEqual((y_leg, y_tit), (1430, vnz.Y_TITULO))

    def test_template_usa_a_imagem_copiada_como_fundo(self):
        f, _, _ = vnz.filtro_template(1920, 1080, None)
        self.assertIn(f"movie={vnz.FUNDO}", f)
        self.assertIn("scale=960:540", f)                     # caixa com margem de 60 px dos lados


class TestCapa(unittest.TestCase):
    def test_inicio_e_segundo_fixo(self):
        self.assertEqual(vnz.escolher_capa("x.mp4", 20, "inicio"), 0)
        self.assertEqual(vnz.escolher_capa("x.mp4", 20, 2.5), 2500)
        self.assertEqual(vnz.escolher_capa("x.mp4", 10, 99), 9900)    # depois do fim: o último quadro

    def test_postador_le_a_capa_da_ficha(self):
        with tempfile.TemporaryDirectory() as d:
            v = Path(d) / "01 - A.mp4"
            v.write_bytes(b"x")
            self.assertEqual(Corte.do_arquivo(v).capa_ms(), 1000)    # sem ficha: 1 s, como antes
            v.with_suffix(".json").write_text(json.dumps({"capa_ms": 2500}), encoding="utf-8")
            self.assertEqual(Corte.do_arquivo(v).capa_ms(), 2500)


class TestFazerComEstilo(unittest.TestCase):
    def fazer(self, preset, estilo=None):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            (t / "x").mkdir()
            (t / "x" / "info.json").write_text('{"url": "https://y/v"}', encoding="utf-8")
            (t / "x" / "escolhidos.json").write_text(json.dumps([{"inicio": 10, "fim": 20, "titulo": "Um título",
                                                                  "nota": 90}]), encoding="utf-8")
            (t / "x" / vnz.nome_trecho(8.5, 22)).write_bytes(b"0")
            (t / "p.json").write_text(json.dumps(preset), encoding="utf-8")
            tela = {"logos": [], "cam": None, "y0": 0, "y1": 1}
            with mock.patch.multiple(
                    vnz, TRABALHO=t, CONFIG=t / "nao.json", garantir_ffmpeg=mock.DEFAULT, duracao=lambda _: 13,
                    pasta_do_dia=lambda: t, ouvir_legenda=lambda *_: [(2, 3, "fala"), (3, 11, "outra")],
                    db_janelas=lambda _: ([], 0.05), cortes_secos=lambda *_: [(1.5, 4), (6, 11.5)],
                    achar_camera=lambda _: (1920, 1080, None), analisar_tela=lambda *_: tela,
                    montar=mock.DEFAULT, escrever_textos=mock.DEFAULT, registrar=mock.DEFAULT,
                    escolher_capa=mock.Mock(return_value=1500)) as m, mock.patch.object(vnz, "_PRESET", {}):
                vnz.fazer(SimpleNamespace(nome="x", estilo=estilo, so=None, preset=str(t / "p.json")))
                ass = (t / "x" / "legenda_01.ass").read_text(encoding="utf-8")
            return m, ass

    def test_tudo_ligado_e_o_de_sempre(self):
        m, ass = self.fazer({"estilo": "desfocado"})
        args, kw = m["montar"].call_args
        self.assertEqual(args[1], [(1.5, 4), (6, 11.5)])      # corte seco
        self.assertTrue(kw["normalizar"])
        self.assertIn(",Titulo,,", ass)
        self.assertIn("FALA", ass.upper())
        self.assertEqual(m["escrever_textos"].call_args.args[-1], 1500)     # capa na ficha
        self.assertIn("boxblur", args[4][0])

    def test_tudo_desligado(self):
        m, ass = self.fazer({"estilo": "tela_cheia", "cortar_silencio": False, "normalizar_audio": False,
                             "legenda": False, "titulo_na_tela": False, "marca_dagua": "@meucanal"})
        args, kw = m["montar"].call_args
        self.assertEqual(args[1], [(1.5, 11.5)])              # o trecho inteiro, sem tirar as pausas
        self.assertFalse(kw["normalizar"])
        self.assertNotIn(",Titulo,,", ass)
        self.assertNotIn("FALA", ass.upper())
        self.assertIn("@meucanal", ass)
        self.assertIn("crop=", args[4][0])

    def test_template_sem_imagem_cai_no_desfocado(self):
        m, _ = self.fazer({"estilo": "template", "template": "C:/nao/existe.png"})
        self.assertIn("boxblur", m["montar"].call_args.args[4][0])

    def test_marca_dagua_em_imagem_vai_pro_montar(self):
        with tempfile.TemporaryDirectory() as d:
            img = Path(d) / "marca.png"
            img.write_bytes(b"png")
            m, ass = self.fazer({"estilo": "desfocado", "marca_dagua": str(img)})
        self.assertTrue(m["montar"].call_args.kwargs["marca_img"])
        self.assertNotIn("marca.png", ass)

    def test_preto_corta_as_laterais_ate_4_por_3_e_o_titulo_fica_acima(self):
        filtro, _, y_tit = vnz.filtro_preto(1920, 1080, None)
        self.assertIn("crop=1440:1080", filtro)
        self.assertIn("pad=1080:1920:0:554:black", filtro)
        self.assertLess(y_tit, 554)
        self.assertIn("crop=720:1280", vnz.filtro_preto(720, 1280, None)[0])     # vertical: não corta nada

    def test_marca_no_canto_de_baixo_do_video(self):
        self.assertEqual(vnz.lugar_marca("video_baixo_esquerda", "preto", 1920, 1080), "24:1364-h-24")
        self.assertEqual(vnz.lugar_marca("video_baixo_esquerda", "tweet", 1920, 1080), "W-w-40:40")
        self.assertEqual(vnz.lugar_marca("cima_direita", "preto", 1920, 1080), "W-w-40:40")

    def test_com_preset_sem_logo_o_tweet_sai_sem_o_logo_da_skill(self):
        with mock.patch.object(vnz, "_PRESET", {"preset": "memes", "logo": ""}):
            self.assertIsNone(vnz.logo_tweet())
        with mock.patch.object(vnz, "_PRESET", {}):
            self.assertEqual(vnz.logo_tweet(), vnz.LOGO)


if __name__ == "__main__":
    unittest.main()
