"""Publicação por preset: conta e cadência de cada preset, limites por conta + rede, espera depois de falhar e limite
de requisições do Buffer. Redes de mentira: nenhum teste fala com o Buffer."""
import json
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from clipper import config, presets

sys.path.insert(0, str(config.RAIZ / "postador"))
from vnz_postador import acoes, auto, buffer  # noqa: E402
from vnz_postador.corte import Corte  # noqa: E402

from tests.test_postagem import HOJE, Postagem  # noqa: E402


class Publicacao(Postagem):
    def setUp(self):
        super().setUp()
        config.ARQUIVO.write_text("horarios_postagem: \"08:00,14:00,20:00\"\nvariacao_min: 0\ndias_a_frente: 3\n"
                                  "posts_por_dia: 1\nintervalo_h: 2\n", encoding="utf-8")
        self.presets = config.ARQUIVO.parent / "presets"
        self.presets.mkdir()

    def preset(self, nome, publicacao):
        (self.presets / f"{nome}.yaml").write_text(f"publicacao:\n{publicacao}", encoding="utf-8")

    def do_preset(self, numero, preset):
        mp4 = self.corte(numero)
        ficha = json.loads(mp4.with_suffix(".json").read_text(encoding="utf-8"))
        mp4.with_suffix(".json").write_text(json.dumps({**ficha, "preset": preset}), encoding="utf-8")
        return mp4

    def plano(self):
        plano, sem_vaga = auto.planejar()
        return {i["video"].name[:2]: i["quando"] for i in plano}, sem_vaga


class TestContas(Publicacao):
    def test_contas_diferentes_nao_dividem_os_horarios(self):
        # só TikTok: Instagram e YouTube iriam pra conta padrão dos dois, e aí dividiriam os horários
        self.preset("a", "  contas:\n    tiktok: memesA\n  cadencia:\n    redes: [tiktok]\n")
        self.preset("b", "  contas:\n    tiktok: memesB\n  cadencia:\n    redes: [tiktok]\n")
        self.do_preset(1, "a")
        self.do_preset(2, "b")
        plano, _ = self.plano()
        self.assertEqual(plano["01"]["tiktok"], plano["02"]["tiktok"])     # 1 por dia em cada conta: mesmo horário

    def test_mesma_conta_em_dois_presets_soma_os_limites(self):
        self.preset("a", "  contas:\n    tiktok: MemesA\n")
        self.preset("b", "  contas:\n    tiktok: memesa\n")           # maiúscula não importa
        self.do_preset(1, "a")
        self.do_preset(2, "b")
        plano, _ = self.plano()
        self.assertNotEqual(plano["01"]["tiktok"].date(), plano["02"]["tiktok"].date())

    def test_o_envio_usa_a_conta_do_preset_e_o_registro_guarda_ela(self):
        self.preset("a", "  contas:\n    tiktok: memesA\n")
        contas = []
        acoes.REDES["tiktok"] = SimpleNamespace(postar=lambda corte, q=None: contas.append(corte.conta("tiktok")) or "x")
        mp4 = self.do_preset(1, "a")
        acoes.postar_em_todas(mp4, None, ["tiktok", "youtube"])
        reg = acoes.ler_registro()[acoes.chave(mp4)]
        self.assertEqual((contas, reg["tiktok"]["conta"], reg["youtube"]["conta"]), (["memesA"], "memesa", ""))

    def test_corte_sem_preset_vai_pra_conta_padrao(self):
        self.assertEqual(Corte(self.corte(1)).conta("tiktok"), "")

    def test_preset_desligado_continua_valendo_pros_cortes_dele(self):
        self.preset("a", "  contas:\n    tiktok: memesA\n")
        (self.presets / "a.yaml").write_text("ativo: off\n" + (self.presets / "a.yaml").read_text(encoding="utf-8"),
                                             encoding="utf-8")
        self.assertEqual(Corte(self.do_preset(1, "a")).conta("tiktok"), "memesA")


class TestCadencia(Publicacao):
    def test_redes_e_horarios_do_preset(self):
        self.preset("a", "  cadencia:\n    redes: [youtube]\n    horarios: \"07:00\"\n")
        self.do_preset(1, "a")
        plano, _ = self.plano()
        self.assertEqual(list(plano["01"]), ["youtube"])
        self.assertEqual(f"{plano['01']['youtube']:%H:%M}", "07:00")

    def test_posts_por_dia_do_preset(self):
        self.preset("a", "  cadencia:\n    posts_por_dia: 3\n    intervalo_h: 1\n")
        for n in (1, 2, 3):
            self.do_preset(n, "a")
        plano, _ = self.plano()
        self.assertEqual(len({q["tiktok"] for q in plano.values()}), 3)
        self.assertLess(len({q["tiktok"].date() for q in plano.values()}), 3)   # o global (1 por dia) daria 3 dias

    def test_teto_de_uma_rede_fica_com_a_maior_nota_e_nao_segura_as_outras(self):
        self.preset("a", "  cadencia:\n    posts_por_dia: 3\n    intervalo_h: 1\n    por_rede: {youtube: 1}\n")
        for n, nota in ((1, 80), (2, 95), (3, 85)):
            mp4 = self.do_preset(n, "a")
            ficha = json.loads(mp4.with_suffix(".json").read_text(encoding="utf-8"))
            mp4.with_suffix(".json").write_text(json.dumps({**ficha, "nota": nota}), encoding="utf-8")
        plano, _ = self.plano()
        primeiro_dia = min(q["tiktok"].date() for q in plano.values())
        no_dia = {k for k, q in plano.items() if q["tiktok"].date() == primeiro_dia}
        self.assertEqual(no_dia, {"01", "02", "03"})                           # TikTok: os 3 no mesmo dia
        com_yt = [k for k in no_dia if "youtube" in plano[k]]
        self.assertEqual(com_yt, ["02"])                                         # YouTube: só o de nota 95
        self.assertEqual(f"{plano['02']['tiktok']:%H:%M}", "08:00")              # e a maior nota vai primeiro

    def test_teto_por_rede_e_conferido(self):
        for texto in ("    por_rede: {orkut: 1}\n", "    por_rede: {youtube: 0}\n", "    por_rede: 1\n"):
            with self.subTest(texto):
                self.preset("a", "  cadencia:\n" + texto)
                with self.assertRaisesRegex(config.ErroConfig, "posts_por_rede"):
                    presets.ler(self.presets / "a.yaml")

    def test_cadencia_e_contas_sao_conferidas(self):
        for texto, msg in (("  contas:\n    orkut: x\n", "contas precisa"),
                           ("  cadencia:\n    ritmo: 2\n", "cadencia só aceita"),
                           ("  cadencia:\n    redes: [orkut]\n", "redes da cadência"),
                           ("  cadencia:\n    horarios: meio-dia\n", "horarios da cadência"),
                           ("  cadencia:\n    posts_por_dia: 99\n", "posts_por_dia da cadência")):
            with self.subTest(texto):
                self.preset("a", texto)
                with self.assertRaisesRegex(config.ErroConfig, msg):
                    presets.ler(self.presets / "a.yaml")


class TestEspera(Publicacao):
    def test_rede_que_falhou_espera_antes_de_tentar_sozinha(self):
        self.corte(1)
        self.quebradas = {"tiktok"}
        auto.agendar(log=lambda _: None)
        self.quebradas, self.posts = set(), []
        auto.agendar(log=lambda _: None)
        self.assertEqual(self.posts, [])                       # ainda na espera de 15 min
        auto.agendar(dia=HOJE, log=lambda _: None)             # o botão do app tenta na hora
        self.assertEqual(self.postados(), [("01", "tiktok")])
        self.assertEqual(acoes.ler_falhas(), {})               # deu certo: some das falhas

    def test_espera_cresce_e_para_depois_de_5(self):
        mp4 = self.corte(1)
        agora = datetime.now(acoes.BAHIA)
        falhas = {}
        for _ in range(5):
            acoes._marcar_falha(falhas, mp4, "tiktok", "erro", agora)
        self.assertEqual(datetime.fromisoformat(falhas[acoes.chave(mp4)]["tiktok"]["proxima"]) - agora.replace(
            second=0, microsecond=0) >= timedelta(hours=3, minutes=59), True)
        self.assertFalse(acoes.pode_tentar(falhas, mp4, "tiktok", agora + timedelta(days=1)))
        self.assertTrue(acoes.pode_tentar(falhas, mp4, "youtube", agora))


class TestBuffer(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(buffer, "INTERVALO", 0), mock.patch.object(buffer.time, "sleep"),
                  mock.patch.dict("os.environ", {"BUFFER_ACCESS_TOKEN": "t", "BUFFER_CANAL_TIKTOK": ""})):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def resposta(codigo, espera=None):
        return SimpleNamespace(status_code=codigo, headers={"Retry-After": str(espera)} if espera else {},
                               json=lambda: {"data": {"ok": 1}}, raise_for_status=lambda: None)

    def test_limitado_espera_o_retry_after_e_tenta_de_novo(self):
        with mock.patch.object(buffer.requests, "post", side_effect=[self.resposta(429, 5), self.resposta(200)]) as p:
            self.assertEqual(buffer.gql("query { x }"), {"ok": 1})
        self.assertEqual(p.call_count, 2)
        buffer.time.sleep.assert_any_call(5)

    def test_espera_longa_demais_desiste_e_fica_pra_depois(self):
        with mock.patch.object(buffer.requests, "post", return_value=self.resposta(429, 3600)):
            with self.assertRaisesRegex(buffer.ErroBuffer, "limite de requisições"):
                buffer.gql("query { x }")

    def test_conta_pelo_nome_ou_id(self):
        canais = [{"id": "c1", "name": "vnz", "displayName": "VNZ", "service": "tiktok"},
                  {"id": "c2", "name": "memesdodia", "displayName": "Memes do Dia", "service": "tiktok"},
                  {"id": "c3", "name": "memesdodia", "displayName": "", "service": "youtube"}]
        with mock.patch.object(buffer, "canais", return_value=canais):
            self.assertEqual(buffer.canal_id("tiktok"), "c1")
            self.assertEqual(buffer.canal_id("tiktok", "@MemesDoDia"), "c2")
            self.assertEqual(buffer.canal_id("youtube", "memesdodia"), "c3")
            self.assertEqual(buffer.canal_id("tiktok", "0123456789abcdef01234567"), "0123456789abcdef01234567")
            with self.assertRaisesRegex(buffer.ErroBuffer, "Não achei o canal outro"):
                buffer.canal_id("tiktok", "outro")



class TestFicha(unittest.TestCase):
    def test_ficha_guarda_o_preset_do_automatico_ou_o_ativo(self):
        import tempfile
        from pathlib import Path
        sys.path.insert(0, str(config.RAIZ / ".claude" / "skills" / "vnz-cortes" / "scripts"))
        import vnz
        m = {"inicio": "00:00:10", "fim": "00:00:40", "titulo": "T", "nota": 90}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vnz, "CONFIG", Path(d) / "nao.json"):
            with mock.patch.object(vnz, "_PRESET", {"preset": "memes"}):
                vnz.escrever_textos(Path(d), "01 - T", m, {"url": "https://y/v"}, 30, {})
                self.assertEqual(json.loads((Path(d) / "01 - T.json").read_text(encoding="utf-8"))["preset"], "memes")
                vnz.escrever_textos(Path(d), "02 - T", {**m, "auto": {"id": 3, "preset": "lives"}},
                                    {"url": "https://y/v"}, 30, {})
                self.assertEqual(json.loads((Path(d) / "02 - T.json").read_text(encoding="utf-8"))["preset"], "lives")


if __name__ == "__main__":
    unittest.main()
