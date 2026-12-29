"""Rotas do app pro modo automático, chamadas direto (sem servidor), com pasta, banco e config de mentira."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from clipper import banco, config

sys.path.insert(0, str(config.RAIZ / "app" / "backend"))
import main  # noqa: E402

HOJE = date.today().isoformat()
TXT = ("TÍTULO (YouTube Shorts, até 100 letras):\nT #shorts\n\nLEGENDA (TikTok / Reels):\nL\n\n"
       "PERGUNTA PRA FIXAR NOS COMENTÁRIOS:\nP?\n\nHASHTAGS:\n#coringa\n\ncrédito\n")


class TestApp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name) / "Videos"
        self.pasta.mkdir()
        self.config = Path(tmp.name) / "config.yaml"
        for p in (mock.patch.dict(os.environ, {"PASTA_CORTES": str(self.pasta)}),
                  mock.patch.object(banco, "ARQUIVO", Path(tmp.name) / "t.db"),
                  mock.patch.object(config, "ARQUIVO", self.config),
                  mock.patch.object(main.modo_auto, "CASA", Path(tmp.name)),       # a trava da rodada
                  mock.patch.object(main, "_agendamento", lambda: {"agendado_as": "09:00", "agendado_cada": 0}),
                  mock.patch.object(main.alertas, "ARQUIVO", Path(tmp.name) / "alertas.json"),
                  mock.patch.object(main.acoes, "TRAVA", Path(tmp.name) / "postagem.lock"),
                  mock.patch.object(main.acoes, "LOGS", Path(tmp.name) / "logs"),
                  mock.patch.dict(main.AUTO)):
            p.start()
            self.addCleanup(p.stop)
        # quase todos os testes partem do modo manual (o padrão novo é automático: tem teste próprio)
        self.config.write_text("modo: manual\n", encoding="utf-8")

    def na_hora(self, quebrada=""):
        """As tarefas rodam na hora e as redes são de mentira. Devolve a lista do que foi "postado"."""
        posts = []

        def rede(nome):
            def postar(corte, agendar_para=None):
                if nome == quebrada:
                    raise RuntimeError("canal desconectado")
                posts.append((corte.video.name, nome))
                return "id"
            return SimpleNamespace(postar=postar)

        def enfileirar(t, f, fila="edicao"):
            try:
                f(t)
            except RuntimeError as e:
                t.erro = str(e)
            return t

        for p in (mock.patch.dict(main.acoes.REDES, {r: rede(r) for r in config.REDES}),
                  mock.patch.object(main, "enfileirar", enfileirar)):
            p.start()
            self.addCleanup(p.stop)
        return posts

    def corte_auto(self, titulo="A", inicio=10, aprovacao="pendente"):
        """Um corte que o automático já escolheu e montou hoje."""
        b = banco.Banco()
        b.salvar_lista([{"id": "v1", "tipo": "video", "url": "https://y/watch?v=v1", "titulo": "Vídeo", "views": 1,
                         "duracao": 900, "publicado": "2026-12-12"}])
        c = b.guardar_momentos("v1", [{"inicio": inicio, "fim": inicio + 30, "nota": 90, "titulo": titulo}])[0]
        b.escolher(c["id"], HOJE, "novo")
        nome = f"01 - {titulo}.mp4"
        b.pronto(c["id"], f"{HOJE}/{nome}")
        b.fechar()
        d = self.pasta / HOJE
        d.mkdir(exist_ok=True)
        (d / nome).write_bytes(b"x")
        (d / nome).with_suffix(".txt").write_text(TXT, encoding="utf-8")
        (d / nome).with_suffix(".json").write_text(
            json.dumps({"id": c["id"], "origem": "novo", "aprovacao": aprovacao, "nota": 90, "legenda": "L",
                        "fonte": "https://y/watch?v=v1&t=10s"}), encoding="utf-8")
        return nome

    def pendentes(self):
        return [c["arquivo"] for c in main.ver_automatico()["pendentes"]]

    def test_pendente_aparece_com_nota_e_fonte_e_sai_depois_de_aprovado(self):
        nome = self.corte_auto()
        c = main.ver_automatico()["pendentes"][0]
        self.assertEqual((c["arquivo"], c["pendente"], c["ficha"]["nota"], c["ficha"]["fonte"]),
                         (nome, True, 90, "https://y/watch?v=v1&t=10s"))
        main.aprovar(HOJE, nome)
        self.assertEqual(self.pendentes(), [])
        self.assertFalse(main.Corte.do_arquivo(self.pasta / HOJE / nome).pendente)

    def test_postar_na_mao_um_pendente_conta_como_aprovar(self):
        nome = self.corte_auto()
        with mock.patch.object(main, "enfileirar"):
            main.postar(main.PedidoPostar(dia=HOJE, arquivo=nome))
        self.assertEqual(self.pendentes(), [])

    def test_descartar_leva_a_ficha_junto_e_libera_a_vaga_sem_o_trecho_voltar(self):
        nome = self.corte_auto()
        main.descartar(HOJE, nome)
        self.assertEqual(list((self.pasta / HOJE).iterdir()), [])
        self.assertTrue((self.pasta / "descartados" / HOJE / nome).with_suffix(".json").exists())
        b = banco.Banco()
        self.addCleanup(b.fechar)
        self.assertEqual((b.do_dia(HOJE), b.usado("v1", 10, 40)), ([], True))

    def test_descartar_corte_manual_continua_funcionando(self):
        d = self.pasta / HOJE
        d.mkdir()
        (d / "01 - M.mp4").write_bytes(b"x")
        main.descartar(HOJE, "01 - M.mp4")
        self.assertTrue((self.pasta / "descartados" / HOJE / "01 - M.mp4").exists())

    def test_editar_a_legenda_atualiza_a_ficha_sem_aprovar(self):
        nome = self.corte_auto()
        main.salvar_textos(HOJE, nome, main.Textos(titulo="T", legenda="Nova", hashtags="#coringa #x"))
        ficha = json.loads((self.pasta / HOJE / nome).with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual((ficha["legenda"], ficha["hashtags"], ficha["aprovacao"]), ("Nova", "#coringa #x", "pendente"))

    def test_mostra_a_fila_do_dia_e_a_reserva(self):
        self.corte_auto()
        b = banco.Banco()
        b.guardar_momentos("v1", [{"inicio": 300, "fim": 330, "nota": 88, "titulo": "Guardado"}])
        b.fechar()
        a = main.ver_automatico()
        self.assertEqual([(c["titulo"], c["situacao"]) for c in a["hoje"]], [("A", "esperando aprovação")])
        self.assertEqual([(c["titulo"], c["nota"], c["video"]) for c in a["reserva"]], [("Guardado", 88, "Vídeo")])

    def test_trocar_o_modo_e_a_aprovacao_grava_no_config_e_no_preset(self):
        (self.config.parent / "presets").mkdir()
        preset = self.config.parent / "presets" / "memes.yaml"
        preset.write_text("publicacao:\n  auto_publish: off   # revisão\n", encoding="utf-8")
        self.assertEqual(main.ver_automatico()["modo"], "manual")
        main.mudar_automatico(main.PedidoModo(modo="automatico"))
        main.mudar_automatico(main.PedidoModo(modo_aprovacao=False))
        a = main.ver_automatico()
        self.assertEqual((a["modo"], a["modo_aprovacao"], a["preset"]), ("automatico", False, "memes"))
        self.assertEqual(preset.read_text(encoding="utf-8"), "publicacao:\n  auto_publish: on   # revisão\n")
        self.assertNotIn("aprovacao", self.config.read_text(encoding="utf-8"))

    def test_link_mandado_na_mao_nao_usa_o_preset_nem_o_tratamento_curto(self):
        (self.config.parent / "presets").mkdir()
        (self.config.parent / "presets" / "memes.yaml").write_text(
            "nome: memes\ntratamento: curto\nfontes:\n  canais: [https://www.youtube.com/@a]\n", encoding="utf-8")
        chamadas = []

        def rodar_skill(t, *args):
            chamadas.append(args)
            raise RuntimeError("parou aqui")

        def enfileirar(t, f, fila="edicao"):
            try:
                f(t)
            except RuntimeError:
                pass
            return t

        with mock.patch.object(main, "rodar_skill", rodar_skill), mock.patch.object(main, "enfileirar", enfileirar):
            main.novo(main.PedidoNovo(link="https://www.youtube.com/watch?v=compilacao", quantos=3))
        self.assertEqual(chamadas, [("preparar", "https://www.youtube.com/watch?v=compilacao")])

    def rodar_novo(self, pedido, erro=None):
        """Roda o /api/novo na hora, com a skill de mentira. Devolve (chamadas da skill, tarefa)."""
        chamadas = []

        def rodar_skill(t, *args):
            chamadas.append(args)
            raise erro or RuntimeError("parou aqui")

        def enfileirar(t, f, fila="edicao"):
            try:
                f(t)
            except RuntimeError as e:
                t.erro = str(e)
            return t

        casa = Path(self.config.parent) / "casa"
        with mock.patch.object(main, "rodar_skill", rodar_skill), mock.patch.object(main, "enfileirar", enfileirar), \
                mock.patch.object(main.presets, "CASA", casa):
            main.novo(pedido)
        return chamadas, casa

    def test_meme_vai_pelo_curto_com_limite_de_tres_minutos(self):
        chamadas, casa = self.rodar_novo(main.PedidoNovo(link="https://www.tiktok.com/@a/video/1", tipo="meme"))
        self.assertEqual(chamadas[0][:2], ("curto", "https://www.tiktok.com/@a/video/1"))
        self.assertEqual(json.loads(Path(chamadas[0][3]).read_text(encoding="utf-8")),
                         {"duracao_min": 1, "duracao_max": 180, "altura_min": 0})

    def test_meme_que_nao_serve_explica_o_motivo(self):
        erro = main.ErroSkill("x", "Vídeo curto: X\nNÃO SERVE: tem 1093s; o preset aceita de 1 a 180s\n", 3)
        tarefas = []

        def guardar(t, f, fila="edicao"):
            tarefas.append(t)
            try:
                f(t)
            except RuntimeError as e:
                t.erro = str(e)
            return t

        with mock.patch.object(main, "rodar_skill", mock.Mock(side_effect=erro)), \
                mock.patch.object(main, "enfileirar", guardar), \
                mock.patch.object(main.presets, "CASA", Path(self.config.parent) / "casa"):
            main.novo(main.PedidoNovo(link="https://y/watch?v=longo", tipo="meme"))
        self.assertIn("tem 1093s", tarefas[0].erro)
        self.assertIn("Cortar live", tarefas[0].erro)

    # ---- Início › Automático (lives e repost)
    def test_automatico_simples_cria_o_preset_e_valida_o_canal(self):
        r = main.ver_auto_simples()
        self.assertEqual((r["lives"]["arquivo"], r["repost"]["arquivo"]), ("", ""))
        with self.assertRaises(main.HTTPException):
            main.mudar_auto_simples("repost", main.AutoSimples(canais=["https://www.twitch.tv/alguem"]))
        r = main.mudar_auto_simples("repost", main.AutoSimples(canais=["https://www.youtube.com/@memes/shorts/"]))
        self.assertEqual(r["repost"]["canais"], ["https://www.youtube.com/@memes"])
        p = main.presets.ler(main.painel.arquivo_preset(r["repost"]["arquivo"]))
        self.assertEqual((p["tratamento"], p["estilo"]["layout"], p["ativo"]), ("curto", "tweet", False))
        r = main.mudar_auto_simples("lives", main.AutoSimples(canais=["https://www.twitch.tv/coringa"]))
        self.assertEqual(main.presets.ler(main.painel.arquivo_preset(r["lives"]["arquivo"]))["tratamento"], "longo")

    def test_ligar_o_repost_pede_canal_e_arroba_e_poe_o_arroba(self):
        with self.assertRaises(main.HTTPException):         # sem canal
            main.mudar_auto_simples("repost", main.AutoSimples(ativo=True))
        main.mudar_auto_simples("repost", main.AutoSimples(canais=["https://www.youtube.com/@memes"]))
        with self.assertRaises(main.HTTPException):         # sem @
            main.mudar_auto_simples("repost", main.AutoSimples(ativo=True))
        main.mudar_auto_simples("repost", main.AutoSimples(marca="vnzcortes7"))
        r = main.mudar_auto_simples("repost", main.AutoSimples(ativo=True))
        self.assertEqual(r["repost"]["marca"], "@vnzcortes7")
        self.assertTrue(r["repost"]["auto_publish"])        # ligado aqui = posta sozinho

    def test_ligar_poe_no_automatico_e_no_agendador_e_desligar_tudo_volta_pro_manual(self):
        agendou = []
        with mock.patch.object(main, "_agendamento", lambda: {"agendado_as": "", "agendado_cada": 0}), \
                mock.patch.object(main, "_agendar_windows", lambda: agendou.append(1)):
            main.mudar_auto_simples("lives", main.AutoSimples(canais=["https://www.youtube.com/@LOUDCoringa"]))
            r = main.mudar_auto_simples("lives", main.AutoSimples(ativo=True))
            self.assertEqual(r["modo"], "automatico")
            self.assertEqual(agendou, [1])
            self.assertTrue(r["lives"]["auto_publish"])
            r = main.mudar_auto_simples("lives", main.AutoSimples(ativo=False))
        self.assertEqual(r["modo"], "manual")
        self.assertFalse(r["lives"]["ativo"])

    def test_no_manual_ligar_um_cartao_nao_liga_o_outro_junto(self):
        main.mudar_auto_simples("repost", main.AutoSimples(canais=["https://www.youtube.com/@memes"], marca="@eu"))
        main.mudar_preset(main.ver_auto_simples()["repost"]["arquivo"], main.ChavesPreset(ativo=True))  # ligado, modo manual
        main.mudar_auto_simples("lives", main.AutoSimples(canais=["https://www.twitch.tv/coringa"]))
        r = main.mudar_auto_simples("lives", main.AutoSimples(ativo=True))
        self.assertEqual((r["modo"], r["lives"]["ativo"], r["repost"]["ativo"]), ("automatico", True, False))

    def test_consertar_grava_o_erro_com_o_log_e_abre_o_claude(self):
        t = main.Tarefa("novo", "https://y/watch?v=x")
        t.etapa = "baixando o meme"
        t.escrever("linha do log da skill")
        main.TAREFAS[t.id] = t
        self.addCleanup(main.TAREFAS.pop, t.id, None)
        abertos = []
        pasta = Path(self.config.parent) / "consertar"
        with mock.patch.object(main.escolha_ia, "achar_claude", lambda: "claude.exe"), \
                mock.patch.object(main, "CONSERTAR", pasta), \
                mock.patch.object(main, "_abrir_terminal", lambda c, pedido: abertos.append((c, pedido))):
            r = main.consertar(main.PedidoConsertar(erro="NÃO SERVE: tem 1093s", tarefa=t.id))
        texto = Path(r["arquivo"]).read_text(encoding="utf-8")
        for pedaco in ("NÃO SERVE: tem 1093s", "linha do log da skill", "baixando o meme"):
            self.assertIn(pedaco, texto)
        self.assertEqual(abertos[0][0], "claude.exe")
        self.assertIn(r["arquivo"], abertos[0][1])

    def test_consertar_sem_claude_instalado_avisa(self):
        with mock.patch.object(main.escolha_ia, "achar_claude", lambda: None), \
                mock.patch.object(main, "_abrir_terminal", lambda *a: self.fail("não devia abrir")):
            with self.assertRaises(main.HTTPException):
                main.consertar(main.PedidoConsertar(erro="x"))

    def test_sem_config_o_app_mostra_o_modo_automatico(self):
        self.config.unlink()
        self.assertEqual(main.ver_automatico()["modo"], "automatico")

    def test_config_quebrado_aparece_na_tela_e_nao_derruba_o_app(self):
        self.config.write_text("cortes_por_dia: muitos\n", encoding="utf-8")
        self.assertIn("cortes_por_dia", main.ver_automatico()["erro"])
        self.assertEqual(main.estado()["modo"], "manual")

    def test_com_o_config_quebrado_aprovar_vale_mas_nada_e_postado(self):
        posts, nome = self.na_hora(), self.corte_auto()
        self.config.write_text("modo: automatico\ncortes_por_dia: muitos\n", encoding="utf-8")
        main.aprovar(HOJE, nome)
        self.assertEqual((posts, self.pendentes()), ([], []))

    def test_aprovar_no_modo_automatico_ja_agenda_e_diz_quando(self):
        posts, nome = self.na_hora(), self.corte_auto()
        d = self.pasta / HOJE
        (d / "02 - Feito a mao.mp4").write_bytes(b"x")
        (d / "02 - Feito a mao.txt").write_text(TXT, encoding="utf-8")
        os.utime(d / "02 - Feito a mao.mp4", (1, 1))        # pronto há muito tempo: passou da carência
        main.mudar_automatico(main.PedidoModo(modo="automatico"))
        self.assertRegex(main.aprovar(HOJE, nome)["quando"], r"^\d\d/\d\d \d\d:\d\d$")
        self.assertEqual(sorted(posts), [(nome, "instagram"), (nome, "tiktok"), (nome, "youtube")])
        a = main.ver_automatico()
        self.assertEqual((a["hoje"][0]["situacao"], set(a["hoje"][0]["postado"])), ("agendado", set(config.REDES)))

    def test_aprovar_no_modo_manual_nao_posta(self):
        posts, nome = self.na_hora(), self.corte_auto()
        self.assertEqual(main.aprovar(HOJE, nome)["quando"], "")
        self.assertEqual((posts, main.ver_automatico()["hoje"][0]["situacao"]), ([], "aprovado"))

    def test_aprovar_com_uma_rede_fora_agenda_nas_outras_e_mostra_o_erro(self):
        posts, nome = self.na_hora(quebrada="tiktok"), self.corte_auto()
        main.mudar_automatico(main.PedidoModo(modo="automatico"))
        main.aprovar(HOJE, nome)
        self.assertEqual(sorted(r for _, r in posts), ["instagram", "youtube"])
        self.assertIn("canal desconectado", main.AUTO["erro"])

    def test_aprovar_dois_seguidos_nao_deixa_o_segundo_pra_tras(self):
        """O 2º chega enquanto o 1º está sendo enviado: entra outra tarefa na fila em vez de esperar 10 min."""
        um, dois = self.corte_auto("A"), self.corte_auto("B", inicio=300)
        main.mudar_automatico(main.PedidoModo(modo="automatico"))
        with mock.patch.object(main, "enfileirar") as enf:
            main.aprovar(HOJE, um)
            enviar = enf.call_args.args[1]

            def no_meio(**_):
                main.aprovar(HOJE, dois)
                return [], [], []

            with mock.patch.object(main.auto, "agendar", no_meio):
                enviar(main.Tarefa("postar", "x"))
            self.assertEqual(enf.call_count, 2)

    def test_piloto_respeita_o_modo_e_a_postagem_automatica(self):
        self.assertIsNone(main._quem_vai_sozinho())
        main.mudar_automatico(main.PedidoModo(modo="automatico"))
        self.assertEqual(main._quem_vai_sozinho(), {"so_do_auto": True})
        with mock.patch.dict(os.environ, {"BUFFER_ACCESS_TOKEN": "x"}):
            main.salvar_auto({"automatico": True})
        self.assertEqual(main._quem_vai_sozinho(), {"so_do_auto": False})

    def test_mostra_o_horario_da_rodada_no_windows(self):
        self.assertEqual(main.ver_automatico()["agendado_as"], "09:00")

    def test_rodar_agora_nao_deixa_duas_rodadas_na_fila(self):
        with mock.patch.object(main, "TAREFAS", {}) as tarefas, mock.patch.object(main, "enfileirar") as enf:
            enf.side_effect = lambda t, f: tarefas.setdefault(t.id, t)
            main.rodar_agora()
            self.assertTrue(main.ver_automatico()["rodando"])
            with self.assertRaises(main.HTTPException) as e:
                main.rodar_agora()
        self.assertEqual(e.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
