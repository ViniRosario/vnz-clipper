import tempfile
import unittest
from pathlib import Path

from clipper import config, presets

EXEMPLOS = config.RAIZ / "presets" / "exemplos"


class TestPresets(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = Path(self._tmp.name) / "config.yaml"
        self.pasta = Path(self._tmp.name) / "presets"
        self.pasta.mkdir()

    def preset(self, nome, texto):
        arq = self.pasta / f"{nome}.yaml"
        arq.write_text(texto, encoding="utf-8")
        return arq

    def test_modelo_do_repo_e_igual_ao_padrao(self):
        self.assertEqual(presets.ler(EXEMPLOS / "modelo.yaml"), {**presets.PADRAO, "nome": "modelo"})

    def test_exemplos_do_repo_sao_validos(self):
        for arq in EXEMPLOS.glob("*.yaml"):
            with self.subTest(arq.name):
                presets.ler(arq)

    def test_codigo_nao_tem_canal_de_ninguem_no_padrao(self):
        self.assertEqual(presets.PADRAO["fontes"]["canais"], [])

    def test_o_preset_ativo_entra_na_config_com_os_nomes_de_sempre(self):
        self.preset("podcasts", "fontes:\n  canais:\n    - https://www.youtube.com/@pod\nescolha:\n  cortes_por_dia: 5\n"
                                "publicacao:\n  auto_publish: on\n")
        c = config.ler(self.config)
        self.assertEqual((c["preset"], c["canais"], c["cortes_por_dia"], c["novos_por_dia"], c["modo_aprovacao"]),
                         ("podcasts", ["https://www.youtube.com/@pod"], 5, 2, False))

    def test_nome_no_arquivo_vale_mais_que_o_nome_do_arquivo(self):
        self.preset("x", "nome: Memes BR\n")
        self.assertEqual(config.ler(self.config)["preset"], "Memes BR")

    def test_preset_desligado_fica_de_fora(self):
        self.preset("a", "ativo: off\n")
        self.preset("b", "")
        self.assertEqual(config.ler(self.config)["preset"], "b")

    def test_varios_ativos_cada_um_com_a_propria_config(self):
        self.preset("a", "escolha:\n  cortes_por_dia: 1\n  novos_por_dia: 1\n")
        self.preset("b", "escolha:\n  cortes_por_dia: 4\n")
        self.preset("c", "ativo: off\n")
        todos = config.ler_todos(self.config)
        self.assertEqual([(c["preset"], c["cortes_por_dia"]) for c in todos], [("a", 1), ("b", 4)])
        self.assertEqual((config.ler(self.config)["preset"], config.ler(self.config)["presets"]), ("a", ["a", "b"]))

    def test_dois_ativos_com_o_mesmo_nome_e_avisado(self):
        self.preset("a", "nome: memes\n")
        self.preset("b", "nome: memes\n")
        with self.assertRaisesRegex(config.ErroConfig, "mesmo nome"):
            config.ler(self.config)

    def test_mudar_aprovacao_vale_pra_todos_os_ativos_ou_so_pro_escolhido(self):
        a, b = self.preset("a", ""), self.preset("b", "")
        config.mudar({"modo_aprovacao": False}, self.config)
        self.assertEqual([presets.ler(x)["publicacao"]["auto_publish"] for x in (a, b)], [True, True])
        config.mudar({"modo_aprovacao": True}, self.config, preset="b")
        self.assertEqual([presets.ler(x)["publicacao"]["auto_publish"] for x in (a, b)], [True, False])

    def test_links_e_pastas_sao_conferidos(self):
        for texto, chave in (("fontes:\n  links: [abc]\n", "links"), ("fontes:\n  pastas: [1]\n", "pastas")):
            with self.subTest(chave):
                self.preset("a", texto)
                with self.assertRaisesRegex(config.ErroConfig, chave):
                    config.ler(self.config)

    def test_drive_e_largura_da_marca_sao_conferidos(self):
        for texto, chave in (("fontes:\n  drive: [https://youtube.com/x]\n", "drive"),
                             ("estilo:\n  marca_dagua_largura: 5000\n", "marca_dagua_largura"),
                             ("estilo:\n  marca_dagua_canto: meio\n", "marca_dagua_canto")):
            with self.subTest(chave):
                self.preset("a", texto)
                with self.assertRaisesRegex(config.ErroConfig, chave):
                    config.ler(self.config)

    def test_chave_errada_diz_em_que_secao(self):
        self.preset("a", "escolha:\n  cortes_por_dai: 2\n")
        with self.assertRaisesRegex(config.ErroConfig, "em escolha, não conheço cortes_por_dai"):
            config.ler(self.config)
        self.preset("a", "visual: bonito\n")
        with self.assertRaisesRegex(config.ErroConfig, "não conheço visual"):
            config.ler(self.config)

    def test_estilo_conferido_e_imagem_relativa_a_pasta_do_preset(self):
        for texto, msg in (("estilo:\n  layout: bonito\n", "layout precisa"),
                           ("estilo:\n  layout: template\n", "precisa da imagem"),
                           ("estilo:\n  legenda: talvez\n", "legenda precisa ser on ou off"),
                           ("estilo:\n  capa: meio\n", "capa precisa"),
                           ("estilo:\n  logo: logo.gif\n", "logo precisa ser uma imagem")):
            with self.subTest(texto):
                self.preset("a", texto)
                with self.assertRaisesRegex(config.ErroConfig, msg):
                    config.ler(self.config)
        arq = self.preset("a", "estilo:\n  layout: template\n  template: fundos/f.png\n  marca_dagua: \"@eu\"\n"
                               "  capa: 2.5\n")
        c = config.ler(self.config)
        self.assertEqual(Path(c["template"]), (arq.parent / "fundos" / "f.png").resolve())
        self.assertEqual((c["marca_dagua"], c["capa"], c["layout"]), ("@eu", 2.5, "template"))
        self.assertEqual(presets.para_skill(c)["estilo"], "template")

    def test_trocar_aguenta_arroba_e_outros_caracteres_do_yaml(self):
        for valor in ("@vnzcortes7", "- traço", "!importante", "*estrela", "? pergunta", "'aspas"):
            texto = presets.trocar("texto:\n  marca: \"\"   # seu @\n", {"marca": valor})
            self.assertEqual(presets.conferir(texto, "t.yaml")["texto"]["marca"], valor)

    def test_valores_errados_dizem_qual_chave(self):
        for texto, chave in (("escolha:\n  nota_minima: alta\n", "nota_minima"),
                             ("escolha:\n  cortes_por_dia: 1\n  novos_por_dia: 2\n", "novos_por_dia"),
                             ("publicacao:\n  auto_publish: talvez\n", "auto_publish"),
                             ("tratamento: magico\n", "tratamento"),
                             ("fontes:\n  canais: [youtube]\n", "canais"),
                             ("escolha: 3\n", "escolha")):
            with self.subTest(chave):
                self.preset("a", texto)
                with self.assertRaisesRegex(config.ErroConfig, chave):
                    config.ler(self.config)

    def test_mudar_aprovacao_vai_pro_preset_e_mantem_comentarios(self):
        arq = self.preset("a", "# meu nicho\nescolha:\n  cortes_por_dia: 2   # pouco\n")
        c = config.mudar({"modo_aprovacao": False, "modo": "automatico"}, self.config)
        self.assertEqual((c["modo_aprovacao"], c["modo"], c["cortes_por_dia"]), (False, "automatico", 2))
        self.assertEqual(arq.read_text(encoding="utf-8"),
                         "# meu nicho\nescolha:\n  cortes_por_dia: 2   # pouco\n\npublicacao:\n  auto_publish: on\n")

    def test_mudar_chave_que_falta_entra_na_secao_que_ja_existe(self):
        arq = self.preset("a", "escolha:\n  cortes_por_dia: 2\n")
        config.mudar({"nota_minima": 70}, self.config)
        self.assertEqual(arq.read_text(encoding="utf-8"), "escolha:\n  nota_minima: 70\n  cortes_por_dia: 2\n")

    def test_mudar_canais_troca_a_lista_inteira(self):
        arq = self.preset("a", "fontes:\n  canais:   # meus\n    - https://a\n    - https://b\nescolha: {}\n")
        config.mudar({"canais": ["https://c"]}, self.config)
        self.assertEqual(arq.read_text(encoding="utf-8"), "fontes:\n  canais:   # meus\n    - https://c\nescolha: {}\n")

    def test_mudar_com_valor_errado_nao_estraga_nenhum_arquivo(self):
        arq = self.preset("a", "escolha:\n  cortes_por_dia: 2\n")
        with self.assertRaisesRegex(config.ErroConfig, "cortes_por_dia"):
            config.mudar({"cortes_por_dia": 99, "modo": "automatico"}, self.config)
        self.assertEqual(arq.read_text(encoding="utf-8"), "escolha:\n  cortes_por_dia: 2\n")
        self.assertFalse(self.config.exists())

    def test_criar_parte_do_modelo_comentado(self):
        p = presets.criar(self.pasta / "memes.yaml", {"tema": "humor: br", "modo_aprovacao": True})
        texto = (self.pasta / "memes.yaml").read_text(encoding="utf-8")
        self.assertEqual((p["nome"], p["escolha"]["tema"], p["publicacao"]["auto_publish"]), ("memes", "humor: br", False))
        self.assertTrue(texto.startswith("# Preset memes"))
        self.assertIn("# no mesmo dia, no máximo N cortes do mesmo vídeo", texto)


class TestTexto(unittest.TestCase):
    """A parte do preset que vira título, legenda, hashtags e crédito (vai pra skill no preset.json)."""

    def conferir(self, texto):
        return presets.conferir(texto, "x.yaml")

    def test_regras_em_varias_linhas_e_tipos_em_lista(self):
        p = self.conferir("texto:\n  regras: |\n    linha 1\n    linha 2\n  tipos: [piada, reação]\n")
        self.assertEqual((p["texto"]["regras"], p["texto"]["tipos"]), ("linha 1\nlinha 2", ["piada", "reação"]))

    def test_tipos_e_textos_errados_sao_avisados(self):
        for texto, chave in (("texto:\n  tipos: piada\n", "tipos"), ("texto:\n  marca: [a]\n", "marca")):
            with self.subTest(chave), self.assertRaisesRegex(config.ErroConfig, chave):
                self.conferir(texto)

    def test_para_skill_leva_ate_o_vazio_pra_nao_herdar_o_canal_de_outro_nicho(self):
        cfg = {**config.PADRAO, "preset": "memes", "hashtags_base": "#memes", "marca": ""}
        s = presets.para_skill(cfg)
        self.assertEqual((s["preset"], s["hashtags_padrao"], s["marca"], s["credito"]),
                         ("memes", "#memes", "", "🎥 Créditos: {canal} — {link}"))

    def test_gravar_para_skill_usa_o_nome_do_preset(self):
        with tempfile.TemporaryDirectory() as d:
            arq = presets.gravar_para_skill({**config.PADRAO, "preset": "Memes BR"}, Path(d))
            self.assertEqual(arq.name, "memes-br.json")
            self.assertIn('"preset": "Memes BR"', arq.read_text(encoding="utf-8"))

    def test_mudar_regras_em_varias_linhas_troca_o_bloco_inteiro(self):
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "a.yaml"
            arq.write_text("texto:\n  regras: |\n    velha 1\n    velha 2\n  tom: seco\n", encoding="utf-8")
            p = presets.mudar(arq, {"regras": "nova 1\nnova 2"})
            self.assertEqual((p["texto"]["regras"], p["texto"]["tom"]), ("nova 1\nnova 2", "seco"))
            self.assertNotIn("velha", arq.read_text(encoding="utf-8"))


class TestSemCriadorNoCodigo(unittest.TestCase):
    """O nicho é do preset: nome, canal, @ ou hashtag de criador não pode voltar pro código."""

    ARQUIVOS = [".claude/skills/vnz-cortes/scripts/vnz.py", ".claude/skills/vnz-cortes/SKILL.md",
                "app/backend/escolha_ia.py", "app/backend/main.py", "app/frontend/index.html", "app/frontend/app.js",
                *[str(p.relative_to(config.RAIZ)) for p in (config.RAIZ / "clipper").glob("*.py")]]

    def test_nenhum_arquivo_fala_de_um_criador(self):
        import re
        for nome in self.ARQUIVOS:
            with self.subTest(nome):
                texto = (config.RAIZ / nome).read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"(?<!lives-)coringa|@vnzcortes7|gta 6 curiosidades", texto, re.I))


if __name__ == "__main__":
    unittest.main()
