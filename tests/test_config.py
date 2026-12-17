import tempfile
import unittest
from pathlib import Path

from clipper import config


class TestConfig(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.arq = Path(self._tmp.name) / "config.yaml"
        self.addCleanup(self._tmp.cleanup)

    def ler(self, texto):
        self.arq.write_text(texto, encoding="utf-8")
        return config.ler(self.arq)

    def test_sem_arquivo_usa_o_padrao(self):
        c = config.ler(self.arq)
        self.assertEqual((c["cortes_por_dia"], c["novos_por_dia"], c["nota_minima"]), (3, 2, 85))

    def test_arquivo_troca_so_o_que_foi_escrito(self):
        c = self.ler("cortes_por_dia: 5\n")
        self.assertEqual((c["cortes_por_dia"], c["novos_por_dia"]), (5, 2))

    def test_chave_digitada_errado_e_avisada(self):
        with self.assertRaisesRegex(config.ErroConfig, "cortes_por_dai"):
            self.ler("cortes_por_dai: 5\n")

    def test_numero_invalido_diz_qual_chave(self):
        with self.assertRaisesRegex(config.ErroConfig, "nota_minima"):
            self.ler("nota_minima: alta\n")

    def test_novos_nao_passa_do_total_do_dia(self):
        with self.assertRaisesRegex(config.ErroConfig, "novos_por_dia"):
            self.ler("cortes_por_dia: 1\nnovos_por_dia: 2\n")

    def test_aprovacao_comeca_ligada_e_so_aceita_sim_ou_nao_do_yaml(self):
        self.assertIs(config.ler(self.arq)["modo_aprovacao"], True)
        self.assertIs(self.ler("modo_aprovacao: off\n")["modo_aprovacao"], False)
        with self.assertRaisesRegex(config.ErroConfig, "modo_aprovacao"):
            self.ler("modo_aprovacao: talvez\n")

    def test_mudar_troca_o_valor_e_mantem_os_comentarios(self):
        self.arq.write_text("# meu comentário\ncortes_por_dia: 5   # gosto de 5\nmodo: manual  # troco no app\n",
                            encoding="utf-8")
        c = config.mudar({"modo": "automatico", "modo_aprovacao": False}, self.arq)
        self.assertEqual((c["modo"], c["modo_aprovacao"], c["cortes_por_dia"]), ("automatico", False, 5))
        self.assertEqual(self.arq.read_text(encoding="utf-8"),
                         "# meu comentário\ncortes_por_dia: 5   # gosto de 5\nmodo: automatico  # troco no app\n"
                         "modo_aprovacao: off\n")

    def test_mudar_sem_arquivo_parte_do_modelo_comentado(self):
        config.mudar({"modo": "automatico"}, self.arq)
        self.assertIn("# Onde buscar", self.arq.read_text(encoding="utf-8"))
        self.assertEqual(config.ler(self.arq), {**config.PADRAO, "modo": "automatico"})

    def test_mudar_recusa_valor_errado_sem_estragar_o_arquivo(self):
        self.arq.write_text("modo: manual\n", encoding="utf-8")
        with self.assertRaisesRegex(config.ErroConfig, "modo"):
            config.mudar({"modo": "turbo"}, self.arq)
        self.assertEqual(self.arq.read_text(encoding="utf-8"), "modo: manual\n")

    def test_yaml_quebrado_vira_erro_claro(self):
        with self.assertRaisesRegex(config.ErroConfig, "config.yaml"):
            self.ler("canais: [a, b\n")

    def test_horarios_de_postagem_saem_no_mesmo_formato_de_qualquer_jeito_que_escrever(self):
        # sem aspas o YAML lê 12:00 como o número 720
        for escrito in ('"18:00, 9:30"', "18:00,9:30", "[18:00, 9:30]", "\n  - 18:00\n  - 9:30"):
            with self.subTest(escrito):
                self.assertEqual(self.ler(f"horarios_postagem: {escrito}\n")["horarios_postagem"], "09:30,18:00")
        self.assertEqual(self.ler("horarios_postagem: 12:00\n")["horarios_postagem"], "12:00")

    def test_horario_que_nao_existe_e_avisado(self):
        for escrito in ("25:00", "meio-dia", '""', "12"):
            with self.subTest(escrito), self.assertRaisesRegex(config.ErroConfig, "horarios_postagem"):
                self.ler(f"horarios_postagem: {escrito}\n")

    def test_redes_aceita_lista_ou_texto_e_avisa_nome_errado(self):
        for escrito in ("tiktok, youtube", "[tiktok, youtube]", "\n  - tiktok\n  - youtube"):
            with self.subTest(escrito):
                self.assertEqual(self.ler(f"redes: {escrito}\n")["redes"], ["tiktok", "youtube"])
        for escrito in ("tiktok, kwai", '""'):
            with self.subTest(escrito), self.assertRaisesRegex(config.ErroConfig, "redes"):
                self.ler(f"redes: {escrito}\n")

    def test_mudar_redes_e_horarios_mesmo_com_o_arquivo_em_lista(self):
        self.arq.write_text("redes:   # onde posto\n  - tiktok\n  - youtube\nposts_por_dia: 2\n", encoding="utf-8")
        c = config.mudar({"redes": ["instagram", "tiktok"], "horarios_postagem": "20:00,8:00"}, self.arq)
        self.assertEqual((c["redes"], c["horarios_postagem"], c["posts_por_dia"]),
                         (["instagram", "tiktok"], "08:00,20:00", 2))
        self.assertEqual(config.ler(self.arq), c)
        self.assertIn("# onde posto", self.arq.read_text(encoding="utf-8"))

    def test_exemplo_do_repo_e_igual_ao_padrao(self):
        self.assertEqual(config.ler(config.RAIZ / "config.example.yaml"), config.PADRAO)


if __name__ == "__main__":
    unittest.main()
