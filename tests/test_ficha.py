"""A ficha (.json) que o `fazer` deixa ao lado de cada corte, e a trava de postagem dos pendentes."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from clipper import config
from clipper.config import RAIZ

sys.path.insert(0, str(RAIZ / ".claude" / "skills" / "vnz-cortes" / "scripts"))
sys.path.insert(0, str(RAIZ / "postador"))
import vnz  # noqa: E402
from vnz_postador import acoes, auto  # noqa: E402
from vnz_postador.corte import Corte  # noqa: E402

INFO = {"url": "https://www.youtube.com/watch?v=v1", "titulo": "A live", "canal": "LOUD Coringa"}
MOMENTO = {"inicio": "00:08:34", "fim": "00:09:01", "nota": 92, "titulo": "Coringa trancou o GS", "post": "Olha isso",
           "tipo": "surto", "porque": "grito alto", "hashtags": "#coringa"}


class Pasta(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)

    def corte(self, momento, nome="01 - A", dia="2026-12-17"):
        d = self.pasta / dia
        d.mkdir(exist_ok=True)
        (d / f"{nome}.mp4").write_bytes(b"x")
        vnz.escrever_textos(d, nome, momento, INFO, 27, {"tiktok_shorts": f"{nome}.mp4"})
        return d / f"{nome}.mp4"


class TestFicha(Pasta):
    def ficha(self, momento):
        return json.loads(self.corte(momento).with_suffix(".json").read_text(encoding="utf-8"))

    def test_corte_automatico_guarda_de_onde_veio_e_nasce_pendente(self):
        f = self.ficha({**MOMENTO, "auto": {"id": 7, "origem": "acervo", "aprovacao": "pendente"}})
        self.assertEqual((f["id"], f["origem"], f["aprovacao"]), (7, "acervo", "pendente"))
        self.assertEqual((f["fonte"], f["inicio"], f["fim"], f["nota"], f["legenda"], f["duracao_s"]),
                         ("https://www.youtube.com/watch?v=v1&t=514s", "00:08:34", "00:09:01", 92, "Olha isso", 27))

    def test_corte_manual_ja_nasce_aprovado(self):
        f = self.ficha(MOMENTO)
        self.assertEqual((f["id"], f["origem"], f["aprovacao"]), (None, "manual", "aprovado"))

    def test_o_txt_continua_com_o_credito(self):
        txt = self.corte(MOMENTO).with_suffix(".txt").read_text(encoding="utf-8")
        self.assertIn("🎥 Créditos: LOUD Coringa — https://www.youtube.com/watch?v=v1&t=514s", txt)


class TestTextoDoPreset(Pasta):
    """Com preset, hashtags, crédito, rodapé e @ vêm só dele (nada do config.json pessoal da skill)."""

    def setUp(self):
        super().setUp()
        self.addCleanup(vnz._PRESET.clear)
        vnz._PRESET.update({"hashtags_padrao": "#podcast #cortes", "marca": "@meupod", "rodape": "Segue o {marca}",
                            "credito": "Fonte: {canal} ({link})", "vocabulario": "Flow Podcast"})

    def txt(self, momento):
        return self.corte(momento).with_suffix(".txt").read_text(encoding="utf-8")

    def test_hashtags_do_preset_na_frente_e_sem_repetir(self):
        self.assertIn("HASHTAGS:\n#podcast #cortes #humor\n", self.txt({**MOMENTO, "hashtags": "#Podcast #humor"}))

    def test_credito_e_rodape_do_preset(self):
        txt = self.txt(MOMENTO)
        self.assertIn("Fonte: LOUD Coringa (https://www.youtube.com/watch?v=v1&t=514s)\nSegue o @meupod\n", txt)

    def test_arquivo_do_pc_leva_o_credito_sem_link_e_nunca_o_caminho(self):
        local = {"url": "C:/Users/eu/material/drive/x.mp4", "titulo": "x", "canal": None}
        d = self.pasta / "2026-12-29"
        d.mkdir()
        vnz._PRESET.update({"credito": "🎥 IG @zanoliniii | TikTok @lucaszanolini"})
        vnz.escrever_textos(d, "01 - A", MOMENTO, local, 27, {"tiktok_shorts": "01 - A.mp4"})
        txt = (d / "01 - A.txt").read_text(encoding="utf-8")
        self.assertIn("🎥 IG @zanoliniii | TikTok @lucaszanolini\n", txt)
        vnz._PRESET.update({"credito": "Fonte: {canal} ({link})"})
        vnz.escrever_textos(d, "02 - B", MOMENTO, local, 27, {"tiktok_shorts": "02 - B.mp4"})
        txt = (d / "02 - B.txt").read_text(encoding="utf-8")
        self.assertNotIn("Fonte:", txt)
        self.assertNotIn("material", txt)

    def test_preset_vazio_nao_herda_o_canal_do_config_json(self):
        vnz._PRESET.update({"marca": "", "hashtags_padrao": "", "rodape": ""})
        with mock.patch.object(vnz, "CONFIG") as conf:
            conf.exists.return_value = True
            conf.read_text.return_value = json.dumps({"marca": "@outro", "hashtags_padrao": "#outro"})
            self.assertEqual((vnz.cfg()["marca"], vnz.cfg()["hashtags_padrao"]), ("", ""))
            self.assertNotIn("#outro", self.txt(MOMENTO))

    def test_nomes_do_vocabulario_saem_escritos_certo_e_juntos_no_titulo(self):
        self.assertEqual(vnz.frase("FLOW PODCAST CONVIDOU"), "Flow Podcast convidou")
        self.assertNotIn("FLOW\\NPODCAST", vnz.quebrar_titulo("flow podcast convidou um cara muito engraçado"))


class TestTrecho(unittest.TestCase):
    def test_outro_momento_da_mesma_live_nao_reaproveita_o_video_baixado(self):
        self.assertNotEqual(vnz.nome_trecho(100, 130.5), vnz.nome_trecho(400, 430.5))
        self.assertEqual(vnz.nome_trecho(100, 130.5), vnz.nome_trecho(100.0, 130.5))


class TestTravaDePostagem(Pasta):
    AUTO = {**MOMENTO, "auto": {"id": 7, "origem": "novo", "aprovacao": "pendente"}}

    def fila(self, dia=None):
        with mock.patch.dict(os.environ, {"PASTA_CORTES": str(self.pasta)}):
            agora = datetime.now(acoes.BAHIA) + timedelta(hours=2)
            return [v.name for v, _ in auto.na_fila(agora, auto.regras_de(config.PADRAO), {}, dia)]

    def test_pendente_nao_entra_na_fila_nem_no_agendar_o_dia(self):
        hoje = datetime.now(acoes.BAHIA).date()
        self.corte(self.AUTO, "01 - A", hoje.isoformat())
        self.corte(MOMENTO, "02 - B", hoje.isoformat())
        self.assertEqual((self.fila(), self.fila(hoje)), (["02 - B.mp4"], ["02 - B.mp4"]))

    def test_ficha_estragada_conta_como_pendente_e_corte_antigo_sem_ficha_nao(self):
        mp4 = self.corte(MOMENTO)
        mp4.with_suffix(".json").write_text("{quebrado", encoding="utf-8")
        self.assertTrue(Corte.do_arquivo(mp4).pendente)
        mp4.with_suffix(".json").unlink()
        self.assertFalse(Corte.do_arquivo(mp4).pendente)


if __name__ == "__main__":
    unittest.main()
