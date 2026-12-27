"""Métricas puxadas sozinhas e ritmo de posts por dia. Buffer e YouTube de mentira: nenhum teste fala com eles."""
import csv
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from clipper import config

sys.path.insert(0, str(config.RAIZ / "postador"))
from vnz_postador import acoes, auto, metricas  # noqa: E402

AGORA = datetime(2026, 12, 27, 12, 0, tzinfo=acoes.BAHIA)
CAMPOS = ["data", "arquivo", "titulo", "duracao_s", "tipo", "views_tiktok", "views_shorts", "views_reels",
          "retencao_%", "ig_compartilhamentos", "obs"]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        for p in (mock.patch.dict(os.environ, {"PASTA_CORTES": str(self.pasta), "BUFFER_ACCESS_TOKEN": ""}),
                  mock.patch.object(metricas, "TRAVA", self.pasta / "metricas.lock"),
                  mock.patch.object(metricas.buffer, "gql", lambda *a, **k: self.fail("falou com o Buffer")),
                  mock.patch.object(metricas.youtube_api, "estatisticas", lambda *a: self.fail("falou com o Google"))):
            p.start()
            self.addCleanup(p.stop)
        self.reg = {}

    def postado(self, chave, rede, dias_atras, id_=None):
        quando = (AGORA - timedelta(days=dias_atras)).isoformat(timespec="minutes")
        self.reg.setdefault(chave, {})[rede] = {"id": id_ or f"{chave}/{rede}", "quando": quando}
        acoes.salvar_registro(self.reg)

    def historico(self, linhas):
        with open(self.pasta / "historico.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CAMPOS, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows(linhas)

    def ler_historico(self):
        with open(self.pasta / "historico.csv", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter=";"))


class TestColeta(Base):
    def test_preenche_views_e_retencao_sem_apagar_o_que_voce_anotou(self):
        self.historico([{"data": "2026-12-26", "arquivo": "01 - A.mp4", "duracao_s": "20", "views_shorts": "50"}])
        self.postado("2026-12-26/01 - A.mp4", "tiktok", 1, "b1")
        self.postado("2026-12-26/01 - A.mp4", "instagram", 1, "b2")
        self.postado("2026-12-26/01 - A.mp4", "youtube", 1, "b3")
        pedidos = []

        def no_buffer(ids):
            pedidos.extend(ids)
            return {"b1": {"views": 177, "tempo_medio_s": 10, "atualizado": "x"},
                    "b2": {"views": 163, "tempo_medio_s": 14, "compartilhamentos": 2, "atualizado": "x"},
                    "b3": {"views": 0, "atualizado": "x"}}      # o Buffer devolve 0 quando a rede não informou

        metricas.coletar(AGORA, log=lambda *_: None, no_buffer=no_buffer)
        l = self.ler_historico()[0]
        self.assertEqual((l["views_tiktok"], l["views_reels"], l["ig_compartilhamentos"]), ("177", "163", "2"))
        self.assertEqual(l["views_shorts"], "50")                   # o 0 do Buffer não apagou o que você anotou
        self.assertEqual(l["retencao_%"], "60")                     # média de 10/20 e 14/20
        self.assertEqual(sorted(pedidos), ["b1", "b2", "b3"])
        self.assertEqual(metricas.ler_metricas()["coletado"], AGORA.isoformat(timespec="minutes"))

    def test_so_pede_posts_ja_enviados_e_dentro_da_janela(self):
        self.postado("a", "tiktok", -1)         # agendado pra amanhã
        self.postado("b", "tiktok", 40)         # velho: o número já congelou
        self.postado("c", "youtube", 40)        # YouTube atualiza por 90 dias
        self.postado("d", "tiktok", 3)
        pedidos = []
        metricas.coletar(AGORA, log=lambda *_: None, no_buffer=lambda ids: pedidos.extend(ids) or {})
        self.assertEqual(sorted(pedidos), ["c/youtube", "d/tiktok"])

    def test_youtube_direto_vai_pela_api_do_google_e_erro_nao_para_os_outros(self):
        self.postado("a", "youtube", 2, "yt:AAA")
        self.postado("b", "youtube", 2, "yt:BBB")
        logs = []

        def no_youtube(vid, conta):
            if vid == "AAA":
                raise RuntimeError("o vídeo não está mais no canal")
            return {"views": 900}

        dados = metricas.coletar(AGORA, log=logs.append, no_buffer=lambda ids: {}, no_youtube=no_youtube)
        self.assertEqual(dados["posts"]["b"]["youtube"]["views"], 900)
        self.assertNotIn("a", dados["posts"])
        self.assertTrue(any("não está mais no canal" in l for l in logs))

    def test_sem_chave_do_buffer_nao_faz_nada(self):
        self.assertIsNone(metricas.rodar(config.PADRAO, AGORA, log=lambda *_: None))


class TestRitmo(Base):
    def semanas(self, rede, antes, depois, ret_antes=None, ret_depois=None):
        """Posts com números: `antes` na semana retrasada, `depois` na última semana fechada."""
        posts = {}
        for i, v in enumerate(antes):
            self.postado(f"v{rede}{i}", rede, 10 + i % 5)
            posts[f"v{rede}{i}"] = {rede: {"views": v, "retencao": ret_antes}}
        for i, v in enumerate(depois):
            self.postado(f"n{rede}{i}", rede, 3 + i % 5)
            posts[f"n{rede}{i}"] = {rede: {"views": v, "retencao": ret_depois}}
        atual = metricas.ler_metricas()
        atual.setdefault("posts", {}).update(posts)
        metricas._gravar("metricas.json", atual)

    def test_views_subindo_sobe_um_post(self):
        self.semanas("tiktok", [100, 120, 110], [180, 170, 200], 30, 32)
        r = metricas.ajustar(3, ["tiktok"], AGORA)
        self.assertEqual(metricas.por_dia(3, "tiktok", r["ajuste"]), 4)
        self.assertIn("subiu pra 4", r["motivo"]["tiktok"])

    def test_views_caindo_desce_um_post(self):
        self.semanas("instagram", [200, 220, 210], [100, 90, 120])
        r = metricas.ajustar(3, ["instagram"], AGORA)
        self.assertEqual(metricas.por_dia(3, "instagram", r["ajuste"]), 2)
        self.assertIn("desceu pra 2", r["motivo"]["instagram"])

    def test_retencao_caindo_desce_mesmo_com_views_iguais(self):
        self.semanas("tiktok", [100, 100, 100], [100, 100, 100], 40, 20)
        r = metricas.ajustar(3, ["tiktok"], AGORA)
        self.assertEqual(r["ajuste"]["tiktok"], -1)
        self.assertIn("retenção caiu", r["motivo"]["tiktok"])

    def test_nunca_passa_do_teto_nem_dos_horarios(self):
        self.semanas("instagram", [100, 100, 100], [300, 300, 300])
        r = metricas.ajustar(3, ["instagram"], AGORA)       # Instagram: teto 3
        self.assertEqual(r["ajuste"].get("instagram", 0), 0)
        self.assertIn("teto", r["motivo"]["instagram"])
        self.semanas("tiktok", [100, 100, 100], [300, 300, 300])
        r = metricas.ajustar(3, ["tiktok"], AGORA, vagas=3)  # só 3 horários: o 4º não cabe
        self.assertEqual(r["ajuste"].get("tiktok", 0), 0)
        self.assertIn("horário", r["motivo"]["tiktok"])

    def test_mexe_no_maximo_uma_vez_por_semana(self):
        self.semanas("tiktok", [100, 120, 110], [180, 170, 200])
        metricas.ajustar(2, ["tiktok"], AGORA)
        r = metricas.ajustar(2, ["tiktok"], AGORA + timedelta(days=3))
        self.assertEqual(r["ajuste"]["tiktok"], 1)

    def test_poucos_posts_nao_mexe(self):
        self.semanas("tiktok", [100], [500, 600])
        r = metricas.ajustar(3, ["tiktok"], AGORA)
        self.assertEqual(r["ajuste"].get("tiktok", 0), 0)
        self.assertIn("poucos posts", r["motivo"]["tiktok"])

    def test_por_dia_respeita_o_seu_numero_e_o_minimo(self):
        self.assertEqual(metricas.por_dia(6, "tiktok", {"tiktok": 2}), 6)    # você pôs 6: o ajuste não passa disso
        self.assertEqual(metricas.por_dia(1, "tiktok", {"tiktok": -3}), 1)
        self.assertEqual(metricas.por_dia(3, "youtube", {}), 3)


class TestPlanejador(Base):
    def test_planejador_usa_o_ritmo_por_rede(self):
        metricas._gravar("ritmo.json", {"ajuste": {"instagram": -2}, "mudou_em": {}, "motivo": {}})
        regras = {**auto.regras_de(config.PADRAO), "horarios": "09:00,13:00,17:00,21:00", "intervalo_h": 1,
                  "variacao_min": 0, "max_por_dia": 3}
        uma = datetime(2026, 12, 28, 9, 0, tzinfo=acoes.BAHIA)
        usados_ig = [uma]                                   # Instagram já tem 1 hoje: com -2, o limite é 1
        self.assertFalse(auto.cabe(uma + timedelta(hours=4), usados_ig, regras,
                                   metricas.por_dia(3, "instagram", metricas.ler_ritmo()["ajuste"])))
        self.assertTrue(auto.cabe(uma + timedelta(hours=4), usados_ig, regras,
                                  metricas.por_dia(3, "tiktok", metricas.ler_ritmo()["ajuste"])))


if __name__ == "__main__":
    unittest.main()
