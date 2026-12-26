import tempfile
import unittest
from pathlib import Path

from clipper import config, presets


class TestConfig(unittest.TestCase):
    """config.yaml: o que vale pra todos os presets (modo e postagem)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.arq = Path(self._tmp.name) / "config.yaml"
        self.addCleanup(self._tmp.cleanup)

    def ler(self, texto):
        self.arq.write_text(texto, encoding="utf-8")
        return config.ler(self.arq)

    def test_sem_arquivo_usa_o_padrao(self):
        c = config.ler(self.arq)
        self.assertEqual((c["modo"], c["posts_por_dia"], c["preset"]), ("automatico", 3, ""))

    def test_sem_preset_as_chaves_do_preset_valem_o_padrao_e_nao_tem_canal_de_ninguem(self):
        c = config.ler(self.arq)
        self.assertEqual((c["cortes_por_dia"], c["nota_minima"], c["canais"]), (3, 85, []))

    def test_padrao_e_automatico_sem_aprovacao_e_postagem_de_corte_manual_desligada(self):
        c = config.ler(self.arq)
        self.assertEqual((c["modo"], c["modo_aprovacao"], c["postagem_automatica"]), ("automatico", False, False))

    def test_arquivo_troca_so_o_que_foi_escrito(self):
        c = self.ler("posts_por_dia: 5\n")
        self.assertEqual((c["posts_por_dia"], c["intervalo_h"]), (5, 2))

    def test_chave_digitada_errado_e_avisada(self):
        with self.assertRaisesRegex(config.ErroConfig, "posts_por_dai"):
            self.ler("posts_por_dai: 5\n")

    def test_numero_invalido_diz_qual_chave(self):
        with self.assertRaisesRegex(config.ErroConfig, "intervalo_h"):
            self.ler("intervalo_h: muito\n")

    def test_mudar_troca_o_valor_e_mantem_os_comentarios(self):
        self.arq.write_text("# meu comentário\nposts_por_dia: 5   # gosto de 5\nmodo: manual  # troco no app\n",
                            encoding="utf-8")
        c = config.mudar({"modo": "automatico", "postagem_automatica": True}, self.arq)
        self.assertEqual((c["modo"], c["postagem_automatica"], c["posts_por_dia"]), ("automatico", True, 5))
        self.assertEqual(self.arq.read_text(encoding="utf-8"),
                         "# meu comentário\nposts_por_dia: 5   # gosto de 5\nmodo: automatico  # troco no app\n"
                         "postagem_automatica: on\n")

    def test_mudar_sem_arquivo_parte_do_modelo_comentado(self):
        config.mudar({"modo": "automatico"}, self.arq)
        self.assertIn("# Postagem pelo Buffer", self.arq.read_text(encoding="utf-8"))
        self.assertEqual(config.ler(self.arq), {**config.PADRAO, "modo": "automatico"})

    def test_mudar_recusa_valor_errado_sem_estragar_o_arquivo(self):
        self.arq.write_text("modo: manual\n", encoding="utf-8")
        with self.assertRaisesRegex(config.ErroConfig, "modo"):
            config.mudar({"modo": "turbo"}, self.arq)
        self.assertEqual(self.arq.read_text(encoding="utf-8"), "modo: manual\n")

    def test_chave_do_preset_sem_preset_ativo_explica(self):
        with self.assertRaisesRegex(config.ErroConfig, "nenhum preset está ativo"):
            config.mudar({"modo_aprovacao": False}, self.arq)
        self.assertFalse(self.arq.exists())

    def test_yaml_quebrado_vira_erro_claro(self):
        with self.assertRaisesRegex(config.ErroConfig, "config.yaml"):
            self.ler("redes: [a, b\n")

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
        self.assertEqual(config.ler_global(config.RAIZ / "config.example.yaml"), config.GLOBAL)


class TestMigracao(unittest.TestCase):
    """config.yaml de antes dos presets: o nicho vai pra presets/principal.yaml e nada se perde."""

    ANTIGO = ("modo: automatico\ncanais:\n  - https://www.youtube.com/@alguem\ntema: \"gta 6\"\ncortes_por_dia: 2\n"
              "novos_por_dia: 1\nmodo_aprovacao: on\nposts_por_dia: 4\nhorarios_postagem: \"12:00,18:00,21:00\"\n")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.arq = Path(self._tmp.name) / "config.yaml"
        self.presets = Path(self._tmp.name) / "presets"

    def test_vira_preset_com_os_mesmos_valores_e_guarda_o_antigo(self):
        self.arq.write_text(self.ANTIGO, encoding="utf-8")
        c = config.ler(self.arq)
        self.assertEqual((c["preset"], c["modo"], c["canais"], c["tema"], c["cortes_por_dia"], c["novos_por_dia"],
                          c["modo_aprovacao"], c["posts_por_dia"]),
                         ("principal", "automatico", ["https://www.youtube.com/@alguem"], "gta 6", 2, 1, True, 4))
        self.assertEqual(self.arq.with_name("config.yaml.antes-dos-presets").read_text(encoding="utf-8"), self.ANTIGO)
        self.assertEqual(config.ler(self.arq), c)       # a segunda leitura não migra de novo

    def test_antigo_sem_modo_nem_aprovacao_continua_manual_e_com_aprovacao(self):
        """Antes o que faltava valia manual e com aprovação: atualizar não pode fazer ninguém postar sozinho."""
        self.arq.write_text("canais:\n  - https://www.youtube.com/@alguem\ncortes_por_dia: 2\nnovos_por_dia: 1\n",
                            encoding="utf-8")
        c = config.ler(self.arq)
        self.assertEqual((c["modo"], c["modo_aprovacao"]), ("manual", True))
        self.assertEqual(config.ler(self.arq)["modo"], "manual")     # gravado: vale também na segunda leitura

    def test_config_novo_sai_do_modelo_so_com_o_que_mudou(self):
        self.arq.write_text(self.ANTIGO, encoding="utf-8")
        config.ler(self.arq)
        novo = self.arq.read_text(encoding="utf-8")
        self.assertNotIn("canais", novo)
        self.assertIn("modo: automatico", novo)
        self.assertIn("posts_por_dia: 4", novo)
        self.assertIn('horarios_postagem: "12:00,18:00,21:00"', novo)       # igual ao padrão: escrito como no modelo

    def test_preset_migrado_tem_os_canais_um_por_linha_e_os_comentarios_do_modelo(self):
        self.arq.write_text(self.ANTIGO, encoding="utf-8")
        config.ler(self.arq)
        texto = (self.presets / "principal.yaml").read_text(encoding="utf-8")
        self.assertIn("  canais:\n    - https://www.youtube.com/@alguem\n", texto)
        self.assertIn("off = modo revisão", texto)
        self.assertIn("auto_publish: off", texto)

    def test_valor_errado_no_antigo_nao_grava_nada(self):
        self.arq.write_text("cortes_por_dia: muitos\n", encoding="utf-8")
        with self.assertRaisesRegex(config.ErroConfig, "cortes_por_dia"):
            config.ler(self.arq)
        self.assertEqual(self.arq.read_text(encoding="utf-8"), "cortes_por_dia: muitos\n")
        self.assertFalse(self.presets.exists())

    def test_aprovacao_desligada_vira_auto_publish(self):
        self.arq.write_text("modo_aprovacao: off\n", encoding="utf-8")
        self.assertIs(config.ler(self.arq)["modo_aprovacao"], False)
        self.assertIs(presets.ler(self.presets / "principal.yaml")["publicacao"]["auto_publish"], True)

    def test_com_preset_ja_criado_chave_antiga_no_config_e_avisada(self):
        self.presets.mkdir()
        (self.presets / "memes.yaml").write_text("", encoding="utf-8")
        self.arq.write_text("cortes_por_dia: 2\n", encoding="utf-8")
        with self.assertRaisesRegex(config.ErroConfig, "agora fica no preset"):
            config.ler(self.arq)


if __name__ == "__main__":
    unittest.main()
