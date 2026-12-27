"""Etapa 8 no app: tela de presets, fila por etapa, aprovação por preset e painel de falhas. Rotas chamadas direto,
com pasta, banco, config e presets de mentira; nada fala com o Buffer."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from clipper import banco, config, eventos, presets

sys.path.insert(0, str(config.RAIZ / "app" / "backend"))
import main  # noqa: E402

HOJE = date.today().isoformat()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.pasta = self.raiz / "Videos"
        self.pasta.mkdir()
        self.presets = self.raiz / "presets"
        self.presets.mkdir()
        for p in (mock.patch.dict(os.environ, {"PASTA_CORTES": str(self.pasta)}),
                  mock.patch.object(banco, "ARQUIVO", self.raiz / "t.db"),
                  mock.patch.object(config, "ARQUIVO", self.raiz / "config.yaml"),
                  mock.patch.object(eventos, "PASTA", self.raiz / "logs"),
                  mock.patch.object(main.acoes, "TRAVA", self.raiz / "postagem.lock")):
            p.start()
            self.addCleanup(p.stop)
        config.ARQUIVO.write_text("modo: automatico\n", encoding="utf-8")

    def preset(self, arquivo, texto):
        (self.presets / arquivo).write_text(texto, encoding="utf-8")


class TestPresets(Base):
    def test_lista_todos_ate_desligado_e_quebrado(self):
        self.preset("lives.yaml", "nome: lives\nfontes:\n  canais: [https://www.youtube.com/@a]\n")
        self.preset("memes.yaml", "nome: memes\nativo: off\ntratamento: curto\npublicacao:\n  auto_publish: off\n")
        self.preset("ruim.yaml", "tratamento: medio\n")
        ps = {p["arquivo"]: p for p in main.listar_presets()["presets"]}
        self.assertEqual((ps["lives.yaml"]["ativo"], ps["lives.yaml"]["fontes"]["canais"]), (True, 1))
        self.assertEqual((ps["memes.yaml"]["ativo"], ps["memes.yaml"]["auto_publish"]), (False, False))
        self.assertIn("tratamento", ps["ruim.yaml"]["erro"])

    def test_ligar_e_revisao_mudam_so_a_linha_e_mantem_os_comentarios(self):
        self.preset("memes.yaml", "# meu preset\nnome: memes\nativo: off   # ligue depois\npublicacao:\n"
                                  "  auto_publish: on\n")
        main.mudar_preset("memes.yaml", main.ChavesPreset(ativo=True, auto_publish=False))
        texto = (self.presets / "memes.yaml").read_text(encoding="utf-8")
        self.assertIn("ativo: on   # ligue depois", texto)
        self.assertIn("# meu preset", texto)
        p = presets.ler(self.presets / "memes.yaml")
        self.assertEqual((p["ativo"], p["publicacao"]["auto_publish"]), (True, False))
        self.assertTrue(config.ler_todos()[0]["modo_aprovacao"])           # vale na rodada: o corte espera aprovação

    def test_aprovacao_de_um_preset_nao_mexe_no_outro(self):
        self.preset("a.yaml", "nome: a\n")
        self.preset("b.yaml", "nome: b\n")
        main.mudar_preset("a.yaml", main.ChavesPreset(auto_publish=False))
        cfgs = {c["preset"]: c["modo_aprovacao"] for c in config.ler_todos()}
        self.assertEqual(cfgs, {"a": True, "b": False})

    def test_ligar_um_com_nome_repetido_nao_grava(self):
        self.preset("a.yaml", "nome: igual\n")
        self.preset("b.yaml", "nome: igual\nativo: off\n")
        with self.assertRaisesRegex(config.ErroConfig, "mesmo nome"):
            main.mudar_preset("b.yaml", main.ChavesPreset(ativo=True))
        self.assertIn("ativo: off", (self.presets / "b.yaml").read_text(encoding="utf-8"))

    def test_editor_confere_antes_de_gravar(self):
        self.preset("a.yaml", "nome: a\n")
        with self.assertRaises(config.ErroConfig):
            main.salvar_preset("a.yaml", main.TextoPreset(texto="nome: a\nescolha:\n  cortes_por_dia: 99\n"))
        self.assertEqual((self.presets / "a.yaml").read_text(encoding="utf-8"), "nome: a\n")
        main.salvar_preset("a.yaml", main.TextoPreset(texto="nome: a\nescolha:\n  cortes_por_dia: 5\n"))
        self.assertEqual(main.ver_preset("a.yaml")["texto"], "nome: a\nescolha:\n  cortes_por_dia: 5\n")

    def test_criar_nasce_desligado_a_partir_do_modelo(self):
        r = main.criar_preset(main.PedidoPreset(nome="Memes do Dia"))
        self.assertEqual(r["arquivo"], "memes-do-dia.yaml")
        p = presets.ler(self.presets / "memes-do-dia.yaml")
        self.assertEqual((p["nome"], p["ativo"]), ("Memes do Dia", False))
        with self.assertRaises(HTTPException):
            main.criar_preset(main.PedidoPreset(nome="memes do dia"))

    def test_nome_de_arquivo_nao_sai_da_pasta(self):
        for ruim in ("../config.yaml", "..\\x.yaml", "a/b.yaml", "C:x.yaml", "x.txt"):
            with self.subTest(ruim), self.assertRaises(config.ErroConfig):
                main.ver_preset(ruim)


class TestFila(Base):
    def setUp(self):
        super().setUp()
        self.preset("lives.yaml", "nome: lives\n")
        self.preset("memes.yaml", "nome: memes\n")
        self.b = banco.Banco()
        self.addCleanup(self.b.fechar)

    def video(self, id, preset):
        self.b.salvar_lista([{"id": id, "tipo": "video", "url": f"https://y/watch?v={id}", "titulo": id, "views": 1,
                              "duracao": 900, "publicado": "2026-12-12"}], preset)

    def corte(self, vid, titulo, aprovacao):
        c = self.b.guardar_momentos(vid, [{"inicio": len(titulo) * 100, "fim": len(titulo) * 100 + 30, "nota": 90,
                                           "titulo": titulo}])[0]
        self.b.escolher(c["id"], HOJE, "novo")
        nome = f"{HOJE}/{titulo}.mp4"
        self.b.pronto(c["id"], nome)
        mp4 = self.pasta / nome
        mp4.parent.mkdir(exist_ok=True)
        mp4.write_bytes(b"x")
        mp4.with_suffix(".json").write_text(json.dumps({"id": c["id"], "aprovacao": aprovacao, "preset": "lives"}),
                                            encoding="utf-8")
        return c

    def test_conta_cada_etapa_por_preset(self):
        self.video("a", "lives")
        self.video("b", "lives")
        self.video("c", "memes")
        self.b.falhou("b", "erro")                                 # espera pra tentar de novo
        self.b.processado("a", "pasta")
        self.b.guardar_momentos("a", [{"inicio": 10, "fim": 40, "nota": 90, "titulo": "reserva"}])
        self.corte("a", "pendente1", "pendente")
        self.corte("a", "aprovado12", "aprovado")
        eventos.registrar("buscar", "lives", False, "sem internet")
        fila = {l["preset"]: l for l in main.ver_fila()["fila"]}
        l = fila["lives"]
        self.assertEqual((l["buscar"]["na_fila"], l["buscar"]["esperando"]), (0, 1))
        self.assertEqual(l["escolher"]["reserva"], 1)
        self.assertEqual((l["aprovar"]["esperando"], l["postar"]["esperando"]), (1, 1))
        self.assertEqual(l["ultimo"]["buscar"]["msg"], "sem internet")
        self.assertEqual(fila["memes"]["buscar"]["na_fila"], 1)

    def test_falhas_de_cada_etapa_e_tentar_de_novo(self):
        self.video("v", "lives")
        for _ in range(3):
            self.b.falhou("v", "vídeo privado")                   # na 3ª sai da fila
        self.video("w", "lives")
        self.b.processado("w", "pasta")
        c = self.b.guardar_momentos("w", [{"inicio": 10, "fim": 40, "nota": 90, "titulo": "X"}])[0]
        self.b.escolher(c["id"], HOJE, "novo")
        for _ in range(3):
            self.b.corte_falhou(c["id"], "ffmpeg quebrou")
        (self.pasta / "postagem_falhas.json").write_text(json.dumps(
            {f"{HOJE}/01 - Y.mp4": {"tiktok": {"tentativas": 5, "proxima": "2026-12-26T10:00", "erro": "401"}}}),
            encoding="utf-8")
        falhas = {(f["tipo"], f["id"]): f for f in main.ver_fila()["falhas"]}
        self.assertTrue(falhas[("video", "v")]["desistiu"])
        self.assertEqual(falhas[("corte", str(c["id"]))]["erro"], "ffmpeg quebrou")
        self.assertTrue(falhas[("envio", f"{HOJE}/01 - Y.mp4")]["desistiu"])

        main.tentar_de_novo(main.PedidoTentar(tipo="video", id="v"))
        main.tentar_de_novo(main.PedidoTentar(tipo="corte", id=str(c["id"])))
        main.tentar_de_novo(main.PedidoTentar(tipo="envio", id=f"{HOJE}/01 - Y.mp4", rede="tiktok"))
        self.assertEqual(main.ver_fila()["falhas"], [])
        self.assertEqual(self.b.video("v")["status"], "novo")
        self.assertEqual([x["titulo"] for x in self.b.cortes("reserva")], ["X"])     # volta a disputar a vaga
        self.assertEqual(main.acoes.ler_falhas(), {})
        with self.assertRaises(HTTPException):
            main.tentar_de_novo(main.PedidoTentar(tipo="video", id="v"))

    def test_descartar_falha_de_cada_etapa_some_e_nao_volta(self):
        self.video("v", "lives")
        for _ in range(3):
            self.b.falhou("v", "vídeo privado")
        self.video("w", "lives")
        self.b.processado("w", "pasta")
        c = self.b.guardar_momentos("w", [{"inicio": 10, "fim": 40, "nota": 90, "titulo": "X"}])[0]
        self.b.escolher(c["id"], HOJE, "novo")
        self.b.corte_falhou(c["id"], "ffmpeg quebrou")              # ainda ia tentar de novo: ocupa a vaga do dia
        envio = f"{HOJE}/01 - Y.mp4"
        (self.pasta / "postagem_falhas.json").write_text(json.dumps(
            {envio: {"tiktok": {"tentativas": 2, "proxima": "2026-12-26T10:00", "erro": "401"},
                     "youtube": {"tentativas": 1, "proxima": "2026-12-26T10:00", "erro": "500"}}}), encoding="utf-8")

        main.descartar_falha(main.PedidoTentar(tipo="video", id="v"))
        main.descartar_falha(main.PedidoTentar(tipo="corte", id=str(c["id"])))
        main.descartar_falha(main.PedidoTentar(tipo="envio", id=envio, rede="tiktok"))
        self.assertEqual([(f["tipo"], f.get("rede")) for f in main.ver_fila()["falhas"]], [("envio", "youtube")])

        self.video("v", "lives")                                      # a busca acha de novo: continua fora
        self.assertEqual(self.b.video("v")["status"], "descartado")
        self.assertEqual(self.b.do_dia(HOJE), [])                     # a vaga do dia ficou livre
        self.assertNotIn("X", [x["titulo"] for x in self.b.cortes("reserva")])
        falhas = main.acoes.ler_falhas()
        self.assertFalse(main.acoes.pode_tentar(falhas, self.pasta / envio, "tiktok", datetime(2027, 1, 1)))
        with self.assertRaises(HTTPException):                       # descartar duas vezes: já não existe
            main.descartar_falha(main.PedidoTentar(tipo="envio", id=envio, rede="tiktok"))


    def test_com_um_preset_so_os_videos_sem_dono_contam_pra_ele(self):
        (self.presets / "memes.yaml").unlink()
        self.video("velho", "")
        self.assertEqual(main.ver_fila()["fila"][0]["buscar"]["na_fila"], 1)


class TestFormularioPreset(Base):
    def test_le_os_campos_e_grava_so_o_que_mudou(self):
        self.preset("lives.yaml", "# meu\nnome: lives\nfontes:\n  canais: []   # um por linha\ntexto:\n  tom: \"\"\n")
        p = main.ver_preset("lives.yaml")
        self.assertEqual((p["campos"]["nome"], p["campos"]["fontes"]["canais"], p["campos"]["escolha"]["cortes_por_dia"]),
                         ("lives", [], 3))
        main.mudar_preset("lives.yaml", main.ChavesPreset(
            canais=[" https://www.youtube.com/@a ", "", "https://www.youtube.com/@b"], tom="engraçado: casual",
            regras="linha 1\nlinha 2", cortes_por_dia=2, legenda=False))
        texto = (self.presets / "lives.yaml").read_text(encoding="utf-8")
        self.assertIn("# meu", texto)
        p = presets.conferir(texto, "lives.yaml")
        self.assertEqual(p["fontes"]["canais"], ["https://www.youtube.com/@a", "https://www.youtube.com/@b"])
        self.assertEqual((p["texto"]["tom"], p["texto"]["regras"], p["escolha"]["cortes_por_dia"], p["estilo"]["legenda"]),
                         ("engraçado: casual", "linha 1\nlinha 2", 2, False))

    def test_valor_fora_do_limite_nao_grava(self):
        self.preset("a.yaml", "nome: a\n")
        with self.assertRaises(config.ErroConfig):
            main.mudar_preset("a.yaml", main.ChavesPreset(cortes_por_dia=99))
        self.assertEqual((self.presets / "a.yaml").read_text(encoding="utf-8"), "nome: a\n")

    def test_preset_quebrado_abre_sem_campos(self):
        self.preset("ruim.yaml", "tratamento: medio\n")
        self.assertIsNone(main.ver_preset("ruim.yaml")["campos"])


class TestInicio(Base):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(main.alertas, "ARQUIVO", self.raiz / "alertas.json"),
                  mock.patch.object(main.modo_auto, "CASA", self.raiz),
                  mock.patch.object(main, "_agendamento", lambda: {"agendado_as": "09:00", "agendado_cada": 0}),
                  mock.patch.dict(os.environ, {"BUFFER_ACCESS_TOKEN": "x"})):
            p.start()
            self.addCleanup(p.stop)

    def test_automatico_sem_preset_ligado_avisa(self):
        self.preset("a.yaml", "nome: a\nativo: off\n")
        self.assertIn("Nenhum preset ligado", " ".join(main.ver_automatico()["avisos"]))
        main.mudar_preset("a.yaml", main.ChavesPreset(ativo=True))
        self.assertEqual(main.ver_automatico()["avisos"], [])

    def test_manual_nao_reclama_de_preset(self):
        config.ARQUIVO.write_text("modo: manual\n", encoding="utf-8")
        self.assertEqual(main.ver_automatico()["avisos"], [])

    def test_alerta_de_aprovacao_some_quando_nao_tem_mais_pendente(self):
        self.preset("a.yaml", "nome: a\n")
        main.alertas.alertar(f"aprovar:{HOJE}", "Cortes esperando aprovação", "3 corte(s)", nivel="info",
                             notificar=lambda *a: None, webhook=lambda *a: None)
        main.alertas.alertar("buscar:a", "Busca falhou", "sem internet", notificar=lambda *a: None,
                             webhook=lambda *a: None)
        self.assertEqual([a["chave"] for a in main.ver_automatico()["alertas"]], ["buscar:a"])


if __name__ == "__main__":
    unittest.main()
