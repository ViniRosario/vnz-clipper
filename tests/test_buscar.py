import json
import tempfile
import unittest
import os
import time
from datetime import date, datetime, timezone
from pathlib import Path

from clipper import buscar, config
from clipper.banco import Banco

HOJE = date(2026, 12, 16)
YT = "https://www.youtube.com/@LOUDCoringa"


def quando(texto):
    return int(datetime.fromisoformat(texto).replace(tzinfo=timezone.utc).timestamp())


def linha(id, views=1000, dur=800, data="2026-12-12", titulo="Um vídeo", url=None, **kw):
    return {"id": id, "title": titulo, "view_count": views, "duration": dur, "timestamp": quando(data),
            "url": url or f"https://www.youtube.com/watch?v={id}", **kw}


class YtdlpFalso:
    """Responde como o yt-dlp: listas por pedaço da URL e detalhes (ou erro) por id do vídeo. Como no YouTube de
    verdade, com lang=pt a mensagem de erro vem em português."""

    def __init__(self, listas=None, detalhes=None):
        self.listas, self.detalhes, self.abertos = listas or {}, detalhes or {}, []

    def __call__(self, args):
        url = args[-1]
        if "--flat-playlist" in args:
            achou = next((v for k, v in self.listas.items() if k in url), [])
            if isinstance(achou, str):
                return 1, "", achou
            return 0, "\n".join(json.dumps(x) for x in achou), ""
        vid = url.split("v=")[-1]
        if vid not in self.abertos:
            self.abertos.append(vid)
        d = self.detalhes.get(vid, {})
        if isinstance(d, str) and "youtube:lang=pt" in args:
            return 1, "", f"ERROR: [youtube] {vid}: Alguma explicação em português."
        return (1, "", d) if isinstance(d, str) else (0, json.dumps({"id": vid, **d}), "")


class TestBuscar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.b = Banco(Path(tmp.name) / "t.db")
        self.addCleanup(self.b.fechar)
        self.log = []

    def atualizar(self, ytdlp, **cfg):
        c = {**config.PADRAO, "canais": [YT], **cfg}
        buscar.atualizar(c, self.b, HOJE, self.log.append, ytdlp)
        return c

    # ---- links e pastas
    def arquivo(self, pasta, nome, conteudo=b"video", idade=3600):
        arq = Path(pasta) / nome
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_bytes(conteudo)
        os.utime(arq, (time.time() - idade, time.time() - idade))
        return arq

    def test_pasta_monitorada_entra_uma_vez_por_conteudo(self):
        with tempfile.TemporaryDirectory() as d:
            self.arquivo(d, "a.mp4", b"um")
            self.arquivo(d, "sub/copia de a.MP4", b"um")         # mesmo conteúdo com outro nome
            self.arquivo(d, "b.mov", b"dois")
            self.arquivo(d, "notas.txt", b"x")
            self.arquivo(d, "copiando.mp4", b"tres", idade=5)    # ainda pode estar sendo copiado
            buscar.atualizar({**config.PADRAO, "preset": "memes", "pastas": [d]}, self.b, HOJE, self.log.append,
                             YtdlpFalso(), duracao=lambda arq: 120)
            vs = self.b.videos("novo", "memes")
            self.assertEqual(sorted(v["titulo"] for v in vs), ["a", "b"])
            self.assertTrue(all(v["tipo"] == "arquivo" and v["id"].startswith("arq-") for v in vs))
            buscar.atualizar({**config.PADRAO, "preset": "memes", "pastas": [d]}, self.b, HOJE, self.log.append,
                             YtdlpFalso(), duracao=lambda arq: 120)
            self.assertEqual(len(self.b.videos("novo")), 2)

    def test_arquivo_curto_demais_fica_de_fora_e_pasta_que_nao_existe_e_avisada(self):
        with tempfile.TemporaryDirectory() as d:
            self.arquivo(d, "a.mp4")
            buscar.atualizar({**config.PADRAO, "pastas": [d, d + "-nao"]}, self.b, HOJE, self.log.append, YtdlpFalso(),
                             duracao=lambda arq: 10)
        self.assertEqual(self.b.videos("novo"), [])
        self.assertTrue(any("não existe" in x for x in self.log))

    def test_link_solto_e_aberto_uma_vez_e_conta_como_novo_mesmo_antigo(self):
        y = YtdlpFalso(detalhes={"L1": {"title": "Podcast antigo", "duration": 3600, "upload_date": "20200101"}})
        cfg = {**config.PADRAO, "links": ["https://www.youtube.com/watch?v=L1"]}
        buscar.atualizar(cfg, self.b, HOJE, self.log.append, y)
        buscar.atualizar(cfg, self.b, HOJE, self.log.append, y)
        self.assertEqual(y.abertos, ["L1"])
        self.assertEqual([(v["titulo"], v["tipo"]) for v in buscar.novos(self.b, cfg, HOJE)], [("Podcast antigo", "link")])

    def test_novos_de_um_preset_nao_aparecem_no_outro_e_esperando_fica_de_fora(self):
        self.b.salvar_lista([{"id": "a", "tipo": "link", "url": "u", "titulo": "a", "views": 0, "duracao": 900,
                              "publicado": None}], "memes")
        self.b.salvar_lista([{"id": "b", "tipo": "link", "url": "u", "titulo": "b", "views": 0, "duracao": 900,
                              "publicado": None}], "podcasts")
        self.assertEqual([v["id"] for v in buscar.novos(self.b, {**config.PADRAO, "preset": "memes"}, HOJE)], ["a"])
        self.b.adiar("a", "429")
        self.assertEqual(buscar.novos(self.b, {**config.PADRAO, "preset": "memes"}, HOJE), [])

    # ---- listar
    def test_lista_lives_videos_e_clipes_da_twitch(self):
        clipe = linha("123", 60000, 26, "2020-12-20", url="https://www.twitch.tv/coringa/clip/Abc-1")
        self.atualizar(YtdlpFalso({"/streams": [linha("live1", dur=36000)], "/videos": [linha("vid1")],
                                   "/clips": [clipe]}), canais=[YT, "https://www.twitch.tv/coringa"])
        self.assertEqual({v["id"]: v["tipo"] for v in self.b.videos()},
                         {"live1": "live", "vid1": "video", "Abc-1": "clipe"})

    def test_ignora_ao_vivo_curto_demais_e_videoclipe(self):
        self.atualizar(YtdlpFalso({"/streams": [linha("a", live_status="is_live"), linha("b", live_status="is_upcoming")],
                                   "/videos": [linha("c", dur=140), linha("d", titulo="CAMISA (Videoclipe Oficial)"),
                                               linha("ok")]}))
        self.assertEqual([v["id"] for v in self.b.videos()], ["ok"])

    def test_uma_aba_fora_do_ar_nao_derruba_as_outras(self):
        self.atualizar(YtdlpFalso({"/streams": "ERROR: boom", "/videos": [linha("vid1")]}))
        self.assertEqual([v["id"] for v in self.b.videos()], ["vid1"])
        self.assertTrue(any("boom" in x for x in self.log))

    def test_nada_listado_em_lugar_nenhum_e_erro(self):
        with self.assertRaisesRegex(RuntimeError, "boom"):
            self.atualizar(YtdlpFalso({"/streams": "ERROR: boom", "/videos": "ERROR: boom"}))

    # ---- abrir
    def test_abre_so_os_mais_vistos_que_ainda_nao_abriu(self):
        y = YtdlpFalso({"/videos": [linha(f"v{i}", views=i * 1000, data="2022-01-01") for i in range(1, 6)]})
        self.atualizar(y, acervo_abrir=2)
        self.assertEqual(y.abertos, ["v5", "v4"])
        self.atualizar(y, acervo_abrir=2)
        self.assertEqual(y.abertos, ["v5", "v4", "v3", "v2"])

    def test_detalhes_ficam_guardados(self):
        y = YtdlpFalso({"/videos": [linha("v1", data="2022-01-01")]},
                       {"v1": {"title": "Título certo", "like_count": 50, "comment_count": 3, "upload_date": "20220105",
                               "heatmap": [{"start_time": 0, "end_time": 8, "value": 1}]}})
        self.atualizar(y)
        v = self.b.video("v1")
        self.assertEqual((v["titulo"], v["likes"], v["comentarios"], v["publicado"], len(v["heatmap"])),
                         ("Título certo", 50, 3, "2022-01-05", 1))

    def test_video_que_pede_login_fica_bloqueado(self):
        y = YtdlpFalso({"/videos": [linha("v1", data="2022-01-01"), linha("v2", data="2022-01-01")]},
                       {"v1": "ERROR: [youtube] v1: Sign in to confirm your age. This video may be inappropriate"})
        self.atualizar(y)
        self.assertEqual((self.b.video("v1")["status"], self.b.video("v2")["status"]), ("bloqueado", "novo"))

    def test_bloqueio_temporario_do_youtube_para_de_abrir_sem_marcar_ninguem(self):
        robo = "ERROR: [youtube] v5: Sign in to confirm you're not a bot"
        y = YtdlpFalso({"/videos": [linha(f"v{i}", views=i, data="2022-01-01") for i in range(1, 6)]}, {"v5": robo})
        self.atualizar(y)
        self.assertEqual(y.abertos, ["v5"])
        self.assertEqual(len(self.b.videos("novo")), 5)

    def test_falha_passageira_nao_bloqueia_o_video(self):
        for erro in ("ERROR: [youtube] v1: Video unavailable. This content isn't available, try again later.",
                     "ERROR: [youtube] v1: Requested format is not available."):
            with self.subTest(erro):
                self.atualizar(YtdlpFalso({"/videos": [linha("v1", data="2022-01-01")]}, {"v1": erro}))
                self.assertEqual(self.b.video("v1")["status"], "novo")

    # ---- novos e acervo
    def test_novos_sao_os_publicados_ha_poucos_dias_mais_recente_primeiro(self):
        c = self.atualizar(YtdlpFalso({"/videos": [linha("velho", data="2026-11-01"), linha("a", data="2026-12-10"),
                                                   linha("b", data="2026-12-15")]}))
        self.assertEqual([v["id"] for v in buscar.novos(self.b, c, HOJE)], ["b", "a"])

    def test_processado_sai_dos_novos_e_do_acervo(self):
        c = self.atualizar(YtdlpFalso({"/videos": [linha("n", data="2026-12-15"), linha("v", data="2022-01-01")]}))
        self.b.marcar("n", "processado")
        self.b.marcar("v", "processado")
        self.assertEqual(buscar.novos(self.b, c, HOJE) + buscar.acervo(self.b, c, HOJE), [])

    def test_acervo_prefere_mais_visto_e_nao_traz_novo(self):
        c = self.atualizar(YtdlpFalso({"/videos": [linha("pouco", 10, data="2022-01-01"),
                                                   linha("muito", 9000, data="2022-01-01"),
                                                   linha("novo", 99999, data="2026-12-15")]}))
        self.assertEqual([v["id"] for v in buscar.acervo(self.b, c, HOJE)], ["muito", "pouco"])

    def test_acervo_compara_cada_tipo_com_o_seu(self):
        """O clipe mais visto da Twitch (60 mil) disputa com os vídeos de milhões em vez de ficar sempre por último."""
        videos = [linha(f"v{i}", views=i * 1_000_000, data="2022-01-01") for i in range(1, 9)]
        clipes = [linha(f"{i}", views=i * 10_000, dur=20, data="2021-01-01",
                        url=f"https://www.twitch.tv/coringa/clip/c{i}") for i in range(1, 7)]
        c = self.atualizar(YtdlpFalso({"/videos": videos, "/clips": clipes}),
                           canais=[YT, "https://www.twitch.tv/coringa"])
        ordem = [v["id"] for v in buscar.acervo(self.b, c, HOJE)]
        self.assertLess(ordem.index("c6"), ordem.index("v5"))

    def test_tema_sobe_no_acervo(self):
        y = YtdlpFalso({"/videos": [linha("a", 1100, data="2022-01-01"), linha("b", 1000, data="2022-01-01"),
                                    linha("c", 900, data="2022-01-01"), linha("g", 800, data="2022-01-01",
                                                                             titulo="GTA VI: DIA 1"),
                                    linha("d", 10, data="2022-01-01")]})
        c = self.atualizar(y)
        self.assertEqual(buscar.acervo(self.b, c, HOJE)[0]["id"], "a")
        self.assertEqual(buscar.acervo(self.b, {**c, "tema": "gta 6, gta vi"}, HOJE)[0]["id"], "g")


def entrada(fid, nome, pasta=False):
    href = f"https://drive.google.com/drive/folders/{fid}" if pasta else f"https://drive.google.com/file/d/{fid}/view?usp=drive_web"
    return (f'<div class="flip-entry" id="entry-{fid}"><div class="flip-entry-info"><a href="{href}" target="_blank">'
            f'<div class="flip-entry-visual"></div><div class="flip-entry-title">{nome}</div></a></div></div>')


class TestDrive(unittest.TestCase):
    """Pastas do Google Drive: a página pública da pasta, sem rede de verdade (a página é de mentira)."""
    PAI = "https://drive.google.com/drive/folders/PAI?usp=sharing"
    PAGINAS = {
        "PAI": entrada("D1", "🔵ANO NOVO/BC. DIA 1", True) + entrada("BET", "🔵CONTEÚDO SOBRE AS BETS", True)
               + entrada("SOLTO", "solto.mp4"),
        "D1": entrada("F1", "clip-clip_01AAA.mp4") + entrada("F1b", "clip-clip_01AAA.mp4")     # subiram 2 vezes
              + entrada("F2", "clip-clip_01BBB.mp4") + entrada("IMG", "foto.png"),
        "BET": entrada("F9", "propaganda.mp4"),
    }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.b = Banco(self.tmp / "t.db")
        self.addCleanup(self.b.fechar)
        self.log, self.abertas = [], []

    def pagina(self, pasta_id):
        self.abertas.append(pasta_id)
        if pasta_id not in self.PAGINAS:
            raise OSError("HTTP Error 404")
        return self.PAGINAS[pasta_id]

    def test_filtro_escolhe_as_subpastas_e_o_mesmo_clipe_entra_uma_vez(self):
        vids = buscar.listar_drive([self.PAI], "ano novo", self.b, self.log.append, self.pagina, HOJE)
        self.assertEqual(sorted(v["titulo"] for v in vids), ["clip-clip_01AAA", "clip-clip_01BBB", "solto"])
        self.assertNotIn("BET", self.abertas)
        v = next(v for v in vids if v["titulo"] == "clip-clip_01BBB")
        self.assertEqual((v["tipo"], v["url"], v["publicado"]),
                         ("drive", "https://drive.google.com/file/d/F2/view", HOJE.isoformat()))

    def test_sem_filtro_entra_em_todas_e_o_que_ja_esta_no_banco_fica_de_fora(self):
        cfg = {**config.PADRAO, "preset": "z", "drive": [self.PAI]}
        buscar.atualizar(cfg, self.b, HOJE, self.log.append, YtdlpFalso(), com_canais=False, pagina=self.pagina)
        self.assertEqual(len(self.b.videos("novo", "z")), 4)
        self.assertTrue(all(buscar.eh_novo(v, cfg, HOJE) for v in self.b.videos("novo", "z")))
        self.assertEqual(buscar.listar_drive([self.PAI], "", self.b, self.log.append, self.pagina, HOJE), [])

    def test_pasta_que_nao_abre_vira_aviso(self):
        vids = buscar.listar_drive(["https://drive.google.com/drive/folders/NADA", "https://exemplo.com/x"], "",
                                   self.b, self.log.append, self.pagina, HOJE)
        self.assertEqual(vids, [])
        self.assertTrue(any("NADA" in x for x in self.log) and any("não entendi" in x for x in self.log))

    def test_baixar_drive_usa_o_que_ja_baixou(self):
        chamadas = []

        def rodar(args):
            chamadas.append(args)
            Path(args[args.index("-o") + 1].replace("%(ext)s", "mp4")).write_bytes(b"v")
            return 0, "", ""

        v = {"id": "drive-x", "url": "https://drive.google.com/file/d/X/view", "titulo": "x"}
        a = buscar.baixar_drive(v, rodar, self.tmp / "drive")
        self.assertEqual((Path(a).name, buscar.baixar_drive(v, rodar, self.tmp / "drive")), ("drive-x.mp4", a))
        self.assertEqual(len(chamadas), 1)
        with self.assertRaisesRegex(RuntimeError, "Drive"):
            buscar.baixar_drive({**v, "id": "drive-y"}, lambda args: (1, "", "ERROR: 403"), self.tmp / "drive")


if __name__ == "__main__":
    unittest.main()
