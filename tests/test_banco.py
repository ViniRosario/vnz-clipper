import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from clipper.banco import Banco, id_da_url, na_vez, segundos

HIST = [{"data": "2026-12-13", "arquivo": "02 - A.mp4", "fonte": "https://www.youtube.com/watch?v=4IAy_HwSi9c",
         "inicio": "00:02:06", "fim": "00:02:40", "titulo": "A", "nota": "90"}]


def video(id="v1", **kw):
    return {"id": id, "tipo": "video", "url": f"https://www.youtube.com/watch?v={id}", "titulo": "T", "views": 10,
            "duracao": 800, "publicado": "2026-12-12", **kw}


def momento(inicio, fim, nota=90, titulo="M"):
    return {"inicio": inicio, "fim": fim, "nota": nota, "titulo": titulo}


class TestUtil(unittest.TestCase):
    def test_id_da_url(self):
        self.assertEqual(id_da_url("https://www.youtube.com/watch?v=4IAy_HwSi9c&t=9s"), "4IAy_HwSi9c")
        self.assertEqual(id_da_url("https://youtu.be/4IAy_HwSi9c"), "4IAy_HwSi9c")
        self.assertEqual(id_da_url("https://www.twitch.tv/coringa/clip/Abc-1_x"), "Abc-1_x")

    def test_segundos(self):
        self.assertEqual((segundos("01:00:05"), segundos("02:06"), segundos(7.5)), (3605, 126, 7.5))


class TestBanco(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.b = Banco(Path(tmp.name) / "t.db")
        self.addCleanup(self.b.fechar)

    def test_listar_de_novo_atualiza_views_sem_perder_o_que_ja_sabia(self):
        self.b.salvar_lista([video()])
        self.b.salvar_detalhes("v1", likes=5, comentarios=2, heatmap=[{"start_time": 0, "end_time": 8, "value": 1}])
        self.b.marcar("v1", "processado")
        self.b.salvar_lista([video(views=99)])
        v = self.b.video("v1")
        self.assertEqual((v["views"], v["likes"], v["status"], v["heatmap"][0]["end_time"]), (99, 5, "processado", 8))

    def test_titulo_em_portugues_do_video_aberto_nao_volta_pro_ingles(self):
        self.b.salvar_lista([video(titulo="HE'S BACK")])
        self.b.salvar_detalhes("v1", titulo="ELE VOLTOU")
        self.b.salvar_lista([video(titulo="HE'S BACK")])
        self.assertEqual(self.b.video("v1")["titulo"], "ELE VOLTOU")

    def test_corte_manual_do_historico_conta_como_usado(self):
        self.b.importar_historico(HIST)
        self.assertTrue(self.b.usado("4IAy_HwSi9c", 130, 150))
        self.assertFalse(self.b.usado("outro", 130, 150))

    def test_trecho_colado_num_ja_usado_tambem_conta(self):
        self.b.importar_historico(HIST)                       # 126s a 160s
        self.assertTrue(self.b.usado("4IAy_HwSi9c", 170, 200))
        self.assertFalse(self.b.usado("4IAy_HwSi9c", 300, 330))

    def test_importar_duas_vezes_nao_duplica(self):
        self.b.importar_historico(HIST)
        self.b.importar_historico(HIST)
        self.assertEqual(len(self.b.cortes("feito")), 1)

    def test_video_cortado_a_mao_fica_como_processado(self):
        self.b.salvar_lista([video("4IAy_HwSi9c")])
        self.b.importar_historico(HIST)
        self.assertEqual(self.b.video("4IAy_HwSi9c")["status"], "processado")

    def test_linha_do_historico_sem_tempo_e_ignorada(self):
        self.b.importar_historico([{"fonte": "curiosidade", "inicio": "", "fim": "", "titulo": "narrado"}])
        self.assertEqual(self.b.cortes("feito"), [])

    def test_guardar_momentos_pula_repetido_e_sobreposto(self):
        self.b.salvar_lista([video("4IAy_HwSi9c")])
        self.b.importar_historico(HIST)
        novos = self.b.guardar_momentos("4IAy_HwSi9c", [momento("00:02:10", "00:02:30"), momento("00:05:00", "00:05:30"),
                                                        momento("00:05:10", "00:05:40")])
        self.assertEqual([n["inicio"] for n in novos], [300])

    def test_momento_guardado_volta_inteiro(self):
        self.b.salvar_lista([video()])
        self.b.guardar_momentos("v1", [dict(momento("00:05:00", "00:05:30"), comentarios=[{"em": 1, "texto": "x"}])])
        r = self.b.cortes("reserva")[0]
        self.assertEqual((r["momento"]["comentarios"][0]["texto"], r["nota"], r["video"]["titulo"]), ("x", 90, "T"))

    def test_escolher_tira_da_reserva_e_entra_no_dia(self):
        self.b.salvar_lista([video()])
        c = self.b.guardar_momentos("v1", [momento("00:05:00", "00:05:30")])[0]
        self.b.escolher(c["id"], "2026-12-16", "novo")
        self.assertEqual(self.b.cortes("reserva"), [])
        self.assertEqual([(x["id"], x["origem"]) for x in self.b.do_dia("2026-12-16")], [(c["id"], "novo")])

    def test_reserva_que_voce_cortou_a_mao_depois_sai_da_reserva(self):
        self.b.salvar_lista([video("4IAy_HwSi9c")])
        self.b.guardar_momentos("4IAy_HwSi9c", [momento("00:02:05", "00:02:35"), momento("00:08:00", "00:08:30")])
        self.b.importar_historico(HIST)
        self.assertEqual([c["inicio"] for c in self.b.cortes("reserva")], [480])

    def test_falha_repetida_tira_o_video_da_fila(self):
        self.b.salvar_lista([video()])
        self.b.falhou("v1", "ffmpeg")
        self.b.falhou("v1", "ffmpeg")
        self.assertEqual((self.b.video("v1")["status"], self.b.video("v1")["falhas"]), ("novo", 2))
        self.b.falhou("v1", "ffmpeg")
        self.assertEqual((self.b.video("v1")["status"], self.b.video("v1")["motivo"]), ("bloqueado", "ffmpeg"))

    def test_falha_espera_cada_vez_mais_antes_de_tentar_de_novo(self):
        self.b.salvar_lista([video()])
        esperas = []
        for _ in range(3):
            self.b.falhou("v1", "ffmpeg")
            quando = datetime.fromisoformat(self.b.video("v1")["proxima_tentativa"])
            esperas.append(round((quando - datetime.now()).total_seconds() / 60))
        self.assertEqual(esperas, [5, 30, 120])
        self.assertFalse(na_vez(self.b.video("v1")))
        self.assertTrue(na_vez(self.b.video("v1"), (datetime.now() + timedelta(hours=3)).isoformat()))

    def test_site_limitando_adia_sem_contar_falha(self):
        self.b.salvar_lista([video()])
        self.b.adiar("v1", "429")
        v = self.b.video("v1")
        self.assertEqual((v["falhas"], v["status"]), (0, "novo"))
        self.assertFalse(na_vez(v))

    def test_corte_que_falha_tambem_espera(self):
        self.b.salvar_lista([video()])
        c = self.b.guardar_momentos("v1", [momento("00:01:00", "00:01:30")])[0]
        self.b.corte_falhou(c["id"], "403")
        self.assertFalse(na_vez(self.b.cortes("reserva")[0]))

    def test_cada_video_e_do_preset_que_achou_primeiro(self):
        self.b.salvar_lista([video("a")], "memes")
        self.b.salvar_lista([video("a"), video("b")], "podcasts")
        self.assertEqual([(v["id"], v["preset"]) for v in self.b.videos("novo")], [("a", "memes"), ("b", "podcasts")])
        self.assertEqual([v["id"] for v in self.b.videos("novo", "podcasts")], ["b"])

    def test_cortes_e_dia_separados_por_preset(self):
        self.b.salvar_lista([video("a")], "memes")
        self.b.salvar_lista([video("b")], "podcasts")
        for vid in ("a", "b"):
            c = self.b.guardar_momentos(vid, [momento("00:01:00", "00:01:30")])[0]
            self.b.escolher(c["id"], "2026-12-17", "novo")
        self.assertEqual([c["video_id"] for c in self.b.do_dia("2026-12-17", "memes")], ["a"])
        self.assertEqual(len(self.b.do_dia("2026-12-17")), 2)

    def test_videos_de_antes_dos_presets_ficam_com_o_preset(self):
        self.b.salvar_lista([video("a")])
        self.assertEqual(self.b.adotar("principal"), 1)
        self.b.salvar_lista([video("a")], "outro")          # já tem dono: não troca
        self.assertEqual(self.b.video("a")["preset"], "principal")

    def test_banco_da_versao_anterior_ganha_as_colunas_novas(self):
        arq = Path(self.b.con.execute("PRAGMA database_list").fetchone()[2]).with_name("velho.db")
        velho = sqlite3.connect(arq)
        velho.executescript("CREATE TABLE cortes (id INTEGER PRIMARY KEY, video_id TEXT NOT NULL, inicio REAL NOT NULL, "
                            "fim REAL NOT NULL, titulo TEXT, nota INTEGER DEFAULT 0, status TEXT NOT NULL, origem TEXT, "
                            "dia TEXT, momento TEXT, criado_em TEXT);"
                            "INSERT INTO cortes (video_id, inicio, fim, status, dia, origem) "
                            "VALUES ('v1', 1, 30, 'escolhido', '2026-12-17', 'novo')")
        velho.close()
        b = Banco(arq)
        self.addCleanup(b.fechar)
        c = b.do_dia("2026-12-17")[0]
        b.pronto(c["id"], "2026-12-17/01 - A.mp4")
        self.assertEqual(b.do_dia("2026-12-17")[0]["arquivo"], "2026-12-17/01 - A.mp4")

    def test_escolhido_que_nao_foi_montado_no_dia_volta_pra_reserva(self):
        self.b.salvar_lista([video()])
        c = self.b.guardar_momentos("v1", [momento(10, 40)])[0]
        self.b.escolher(c["id"], "2026-12-16", "novo")
        self.b.devolver_atrasados("2026-12-17")
        self.assertEqual(([x["id"] for x in self.b.cortes("reserva")], self.b.do_dia("2026-12-16")), ([c["id"]], []))

    def test_processado_guarda_a_pasta_de_trabalho(self):
        self.b.salvar_lista([video()])
        self.b.processado("v1", "loud-coringa-v1")
        self.assertEqual((self.b.video("v1")["status"], self.b.video("v1")["pasta"]), ("processado", "loud-coringa-v1"))


if __name__ == "__main__":
    unittest.main()
