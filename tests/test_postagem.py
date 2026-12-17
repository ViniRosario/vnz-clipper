"""Fila e agendamento do postador, com redes de mentira: nenhum teste fala com o Buffer."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from clipper import config

sys.path.insert(0, str(config.RAIZ / "postador"))
from vnz_postador import acoes, auto  # noqa: E402

AGORA = datetime.now(acoes.BAHIA)
HOJE = AGORA.date()


class Postagem(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name) / "Videos"
        self.pasta.mkdir()
        self.posts, self.quebradas, self.demora = [], set(), 0

        def rede(nome):
            def postar(corte, agendar_para=None):
                time.sleep(self.demora)
                if nome in self.quebradas:
                    raise RuntimeError("canal desconectado")
                self.posts.append((corte.video.name[:2], nome, agendar_para))
                return f"id-{len(self.posts)}"
            return SimpleNamespace(postar=postar)

        for p in (mock.patch.dict(os.environ, {"PASTA_CORTES": str(self.pasta), "BUFFER_ACCESS_TOKEN": ""}),
                  mock.patch.object(config, "ARQUIVO", Path(tmp.name) / "config.yaml"),
                  mock.patch.object(acoes, "TRAVA", Path(tmp.name) / "postagem.lock"),
                  mock.patch.dict(acoes.REDES, {r: rede(r) for r in config.REDES}, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def corte(self, numero, aprovacao="aprovado", id=7, ha_min=0, dias_atras=0):
        """Corte pronto há ha_min minutos. id=None: feito à mão."""
        d = self.pasta / (HOJE - timedelta(days=dias_atras)).isoformat()
        d.mkdir(exist_ok=True)
        mp4 = d / f"{numero:02} - A.mp4"
        mp4.write_bytes(b"x")
        mp4.with_suffix(".txt").write_text("LEGENDA (TikTok / Reels):\nL\n", encoding="utf-8")
        mp4.with_suffix(".json").write_text(json.dumps({"id": id, "aprovacao": aprovacao}), encoding="utf-8")
        quando = time.time() - ha_min * 60
        os.utime(mp4, (quando, quando))
        return mp4

    def postados(self):
        return sorted((n, rede) for n, rede, _ in self.posts)


class TestRegras(Postagem):
    def test_regras_vem_do_config_e_o_app_grava_nele(self):
        config.ARQUIVO.write_text("posts_por_dia: 2\nhorarios_postagem: [10:00, 20:00]\n", encoding="utf-8")
        r = auto.ler_regras()
        self.assertEqual((r["max_por_dia"], r["horarios"], r["automatico"], r["intervalo_h"]),
                         (2, "10:00,20:00", False, 2))
        r = auto.salvar_regras({"automatico": True, "redes": ["youtube"], "max_por_dia": "4", "nao_existe": 1})
        self.assertEqual((r["automatico"], r["redes"], r["max_por_dia"]), (True, ["youtube"], 4))
        self.assertEqual((config.ler()["postagem_automatica"], config.ler()["posts_por_dia"]), (True, 4))


class TestAgendar(Postagem):
    def test_espaca_os_cortes_do_dia(self):
        for n in (1, 2, 3):
            self.corte(n)
        plano, sem_vaga, erros = auto.agendar(so_do_auto=True, log=lambda _: None)
        self.assertEqual((len(plano), sem_vaga, erros, len(self.posts)), (3, [], [], 9))
        for rede in config.REDES:
            horas = sorted(q for _, r, q in self.posts if r == rede)
            self.assertTrue(all(b - a >= timedelta(hours=2) for a, b in zip(horas, horas[1:])), horas)
            self.assertGreater(horas[0], AGORA)

    def test_uma_rede_falhar_nao_para_as_outras_e_so_ela_e_tentada_depois(self):
        self.corte(1)
        self.quebradas = {"instagram"}
        log = []
        _, _, erros = auto.agendar(log=log.append, so_do_auto=True)
        self.assertEqual(self.postados(), [("01", "tiktok"), ("01", "youtube")])
        self.assertIn("canal desconectado", erros[0])
        self.assertTrue(any("instagram" in x and "canal desconectado" in x for x in log))
        self.quebradas, self.posts = set(), []
        auto.agendar(log=log.append, so_do_auto=True)
        self.assertEqual(self.postados(), [("01", "instagram")])

    def test_modo_automatico_so_posta_os_dele_e_so_os_aprovados(self):
        self.corte(1, "pendente")
        self.corte(2, id=None, ha_min=600)          # feito à mão: só vai com a postagem automática ligada
        self.corte(3)                               # aprovado agora mesmo: não precisa da espera de 30 min
        self.corte(4, dias_atras=20)                # assunto velho
        auto.agendar(so_do_auto=True, log=lambda _: None)
        self.assertEqual({n for n, _, _ in self.posts}, {"03"})

    def test_corte_feito_a_mao_ainda_espera_a_carencia(self):
        self.corte(1, id=None, ha_min=5)
        self.corte(2, id=None, ha_min=50)
        auto.agendar(log=lambda _: None)
        self.assertEqual({n for n, _, _ in self.posts}, {"02"})

    def test_corte_com_problema_nao_impede_os_outros(self):
        self.corte(1)
        self.corte(2)
        original = acoes.Corte.do_arquivo

        def sumiu(video):
            if video.name.startswith("01"):
                raise FileNotFoundError("descartado no meio")
            return original(video)

        with mock.patch.object(acoes.Corte, "do_arquivo", sumiu):
            plano, _, erros = auto.agendar(so_do_auto=True, log=lambda _: None)
        self.assertEqual({n for n, _, _ in self.posts}, {"02"})
        self.assertEqual([len(i["agendado"]) for i in plano], [0, 3])
        self.assertIn("descartado no meio", erros[0])

    def test_app_e_rodada_ao_mesmo_tempo_nao_postam_duas_vezes(self):
        self.corte(1)
        self.corte(2)
        self.demora = 0.05
        ts = [threading.Thread(target=auto.agendar, kwargs={"so_do_auto": True, "log": lambda _: None})
              for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.postados()), 6)
        self.assertEqual(len(set(self.postados())), 6)

    def test_postar_agora_no_meio_de_outra_postagem_nao_apaga_o_registro(self):
        um, dois = self.corte(1), self.corte(2)
        self.demora = 0.05
        ts = [threading.Thread(target=acoes.postar_em_todas, args=(v, None, list(config.REDES))) for v in (um, dois)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual({k: len(v) for k, v in acoes.ler_registro().items()},
                         {acoes.chave(um): 3, acoes.chave(dois): 3})


if __name__ == "__main__":
    unittest.main()
