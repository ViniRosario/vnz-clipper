"""Validação ponta a ponta: os três tipos de preset (live, podcast e meme) passando por BUSCAR, ESCOLHER, EDITAR e
POSTAR em voltas do worker, com os presets de exemplo do repositório. Só o que sai do PC é de mentira: yt-dlp,
transcrição + Claude, montagem (a skill) e as redes. Nenhum teste fala com o Buffer, nem mostra notificação."""
import json
import os
import shutil
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from clipper import alertas, buscar, config, escolher, eventos, presets, worker
from clipper.banco import Banco
from tests.test_postagem import Postagem, acoes

from vnz_postador.corte import Corte  # noqa: E402  (o test_postagem já pôs o postador no caminho)

EXEMPLOS = config.RAIZ / "presets" / "exemplos"
CANAL = "https://www.youtube.com/@canal-de-lives"
EPISODIO = "https://www.youtube.com/watch?v=episodio12"


class TestPontaAPonta(Postagem):
    def setUp(self):
        super().setUp()
        self.casa = config.ARQUIVO.parent
        self.agora = datetime.now().replace(microsecond=0)
        self.hoje = self.agora.date()
        self.enviados, self.chamadas, self.processados, self.avisos = [], [], [], []
        config.ARQUIVO.write_text("modo: automatico\nvariacao_min: 0\nespaco_minimo_gb: 0\n", encoding="utf-8")

        # os três presets saem dos exemplos do repositório; só as fontes e as contas mudam
        pasta_presets = self.casa / "presets"
        pasta_presets.mkdir()
        self.memes = self.casa / "Memes"
        self.memes.mkdir()
        self.preset(pasta_presets, "lives-coringa", {"canais": [CANAL]}, "lives")
        self.preset(pasta_presets, "podcasts", {"links": [EPISODIO]}, "pods")
        self.preset(pasta_presets, "memes", {"pastas": [str(self.memes)]}, "memes")
        for i in (1, 2):
            arq = self.memes / f"gato {i}.mp4"
            arq.write_bytes(f"meme {i}".encode())
            velho = time.time() - 3600              # já terminou de copiar
            os.utime(arq, (velho, velho))

        def rede(nome):
            def postar(corte, agendar_para=None):
                self.enviados.append((Corte(corte.video).ficha().get("preset"), corte.conta(nome), nome,
                                      corte.video.name))
                return f"id-{len(self.enviados)}"
            return SimpleNamespace(postar=postar)

        self.b = Banco(self.casa / "t.db")
        self.addCleanup(self.b.fechar)
        self.estado, self.log = {}, []
        for p in (mock.patch.dict(acoes.REDES, {r: rede(r) for r in config.REDES}, clear=True),
                  mock.patch.dict(os.environ, {"CLIPPER_PRESETS": str(pasta_presets)}),
                  mock.patch.object(buscar, "duracao_arquivo", lambda arq: 20.0),
                  mock.patch.object(alertas, "ARQUIVO", self.casa / "alertas.json"),
                  mock.patch.object(alertas, "notificar_windows", lambda t, x: self.avisos.append(("win", t))),
                  mock.patch.object(alertas, "enviar_webhook", lambda t, x: self.avisos.append(("web", t))),
                  mock.patch.object(eventos, "PASTA", self.casa / "logs")):
            p.start()
            self.addCleanup(p.stop)

    def preset(self, onde: Path, exemplo: str, fontes: dict, conta: str) -> None:
        arq = onde / f"{exemplo}.yaml"
        shutil.copy(EXEMPLOS / f"{exemplo}.yaml", arq)
        texto = presets.trocar(arq.read_text(encoding="utf-8"), fontes)
        contas = "".join(f"\n    {r}: {conta}" for r in config.REDES)
        texto = texto.replace("\npublicacao:", f"\npublicacao:\n  contas:{contas}", 1)
        arq.write_text(texto, encoding="utf-8")

    # ---- o que sai do PC, de mentira ----

    def ytdlp(self, args):
        self.chamadas.append(args[-1])
        if args[-1] == EPISODIO:
            return 0, json.dumps({"title": "Episódio 12", "duration": 5400, "view_count": 900,
                                  "upload_date": f"{self.hoje:%Y%m%d}"}), ""
        if "--flat-playlist" not in args:           # abrir um vídeo do canal pra ver os detalhes
            return 0, json.dumps({"title": "Live de ontem", "like_count": 50, "upload_date": f"{self.hoje:%Y%m%d}"}), ""
        if args[-1].endswith("/streams"):
            return 0, json.dumps({"id": "live1", "title": "Live de ontem", "view_count": 5000, "duration": 10800,
                                  "timestamp": time.time() - 86400,
                                  "url": "https://www.youtube.com/watch?v=live1"}), ""
        return 0, "", ""

    def processar(self, v):
        """Transcrição + Claude: dois momentos no que é longo, o vídeo inteiro no meme."""
        self.processados.append((v["tipo"], v["titulo"]))
        if v["tipo"] == "arquivo":
            return f"t-{v['id']}", [{"inicio": "00:00:00", "fim": "00:00:20", "nota": 90, "titulo": f"Quando o {v['titulo']}"}]
        return f"t-{v['id']}", [{"inicio": 600 + 300 * i, "fim": 650 + 300 * i, "nota": 95,
                                 "titulo": f"{v['titulo']} parte {i}"} for i in (1, 2)]

    def montar(self, pasta, momentos):
        """A skill: .mp4, ficha .json e por último o .txt (que avisa que o corte está pronto)."""
        dia = self.pasta / self.hoje.isoformat()
        dia.mkdir(exist_ok=True)
        for m in momentos:
            n = len([x for x in dia.glob("*.mp4") if not x.stem.endswith("_ig")]) + 1
            mp4 = dia / f"{n:02} - {m['titulo']}.mp4"
            mp4.write_bytes(b"video")
            mp4.with_suffix(".json").write_text(json.dumps({**m["auto"], "titulo": m["titulo"]}), encoding="utf-8")
            mp4.with_suffix(".txt").write_text(f"LEGENDA (TikTok / Reels):\n{m['titulo']}\n", encoding="utf-8")

    def volta(self, agora=None):
        cfgs = config.ler_todos()
        return worker.volta(cfgs, self.b, self.pasta, agora or self.agora, self.log.append, self.estado,
                            ytdlp=self.ytdlp, processar=self.processar, montar=self.montar,
                            pasta_eventos=self.casa / "logs", casa=self.casa)

    def por_preset(self):
        out = {}
        for preset, conta, rede, _ in self.enviados:
            out.setdefault(preset, set()).add((conta, rede))
        return out

    def fichas(self):
        return {mp4.name: Corte(mp4).ficha() for mp4 in sorted((self.pasta / self.hoje.isoformat()).glob("*.mp4"))}

    # ---- os testes ----

    def test_os_tres_tipos_do_comeco_ao_fim(self):
        cfgs = config.ler_todos()
        self.assertEqual([(c["preset"], c["tratamento"], c["modo_aprovacao"]) for c in cfgs],
                         [("lives-coringa", "longo", True), ("memes", "curto", True), ("podcasts", "longo", False)])

        self.assertTrue(self.volta(), "\n".join(self.log))

        # BUSCAR: a live veio do canal, o episódio do link e os memes da pasta
        self.assertEqual(sorted(self.processados), [("arquivo", "gato 1"), ("arquivo", "gato 2"),
                                                    ("link", "Episódio 12"), ("live", "Live de ontem")])
        # EDITAR: cada corte com a ficha do preset dele. Live e meme estão em revisão (o exemplo das lives fica
        # assim até a permissão de cortes sair); o podcast já sai aprovado
        fichas = self.fichas()
        self.assertEqual(len(fichas), 6)
        aprovacao = {}
        for f in fichas.values():
            aprovacao.setdefault(f["preset"], set()).add(f["aprovacao"])
        self.assertEqual(aprovacao, {"lives-coringa": {"pendente"}, "podcasts": {"aprovado"}, "memes": {"pendente"}})
        # POSTAR: o podcast na conta dele, em todas as redes; o que está esperando aprovação não sai
        todas = set(config.REDES)
        self.assertEqual(self.por_preset(), {"podcasts": {("pods", r) for r in todas}})
        self.assertEqual(len(self.enviados), 2 * len(todas))
        # eventos: cada etapa de cada preset deu certo; o único aviso é o dos cortes esperando você
        ev = [(e["etapa"], e["preset"], e["ok"]) for e in eventos.ler(self.casa / "logs", 100)]
        for nome in ("lives-coringa", "podcasts", "memes"):
            for etapa in ("buscar", "escolher", "editar"):
                self.assertIn((etapa, nome, True), ev)
        self.assertIn(("postar", "", True), ev)
        self.assertEqual([a["chave"] for a in alertas.abertos()], [f"aprovar:{self.hoje.isoformat()}"])
        aviso = [("win", "Cortes esperando aprovação"), ("web", "Cortes esperando aprovação")]
        self.assertEqual(self.avisos, aviso)

        # você aprova no app (o mesmo que o botão faz) e a próxima volta posta só esses, cada um na conta dele
        for nome, f in fichas.items():
            if f["aprovacao"] == "pendente":
                Corte(self.pasta / self.hoje.isoformat() / nome).mudar_ficha(aprovacao="aprovado")
        antes, listou = len(self.enviados), len(self.chamadas)
        self.assertTrue(self.volta(self.agora + timedelta(minutes=30)), "\n".join(self.log))
        novos = self.enviados[antes:]
        self.assertEqual({(p, c) for p, c, _, _ in novos}, {("lives-coringa", "lives"), ("memes", "memes")})
        self.assertEqual(len(novos), 4 * len(todas))
        # nada foi postado duas vezes, nada foi transcrito de novo e o canal não foi listado de novo (fora da hora)
        self.assertEqual(len({(r, v) for _, _, r, v in self.enviados}), len(self.enviados))
        self.assertEqual(len(self.processados), 4)
        self.assertFalse(any(x.endswith("/streams") for x in self.chamadas[listou:]))
        self.assertEqual(self.avisos, aviso)        # o aviso de aprovação é um por dia

    def test_simular_mostra_os_horarios_de_todos_sem_postar(self):
        cfgs = config.ler_todos()
        self.assertTrue(worker.volta(cfgs, self.b, self.pasta, self.agora, self.log.append, self.estado,
                                     ytdlp=self.ytdlp, processar=self.processar, montar=self.montar, simular=True,
                                     pasta_eventos=self.casa / "logs", casa=self.casa))
        self.assertEqual(self.enviados, [])
        self.assertTrue(any("simulação: 2 corte(s) iriam pro Buffer" in x for x in self.log), "\n".join(self.log))

    def test_um_preset_quebrado_nao_para_os_outros(self):
        normal = self.processar

        def processar(v):
            if v["tipo"] == "link":
                raise escolher.ErroClaude("o Claude precisa de login")
            return normal(v)
        self.processar = processar
        self.assertFalse(self.volta())
        self.assertEqual(self.por_preset(), {})          # o único que sai sozinho é o podcast, que quebrou
        self.assertEqual(len(self.fichas()), 4)          # mas a live e os memes saíram
        self.assertEqual([a["chave"] for a in alertas.abertos() if not a["chave"].startswith("aprovar")],
                         ["escolher:podcasts"])


class TestPostTeste(Postagem):
    """O post de teste vai só pro canal separado e não marca o corte como postado. Buffer de mentira."""

    def setUp(self):
        super().setUp()
        pasta_presets = config.ARQUIVO.parent / "presets"
        pasta_presets.mkdir()
        (pasta_presets / "lives.yaml").write_text("publicacao:\n  contas:\n    youtube: canal-das-lives\n",
                                                  encoding="utf-8")
        self.canais = []

        def canal_id(rede, conta=""):
            """"vnz cortes" é o canal padrão (o de verdade) com outro nome; "sumiu" não existe no Buffer."""
            if conta == "sumiu":
                raise acoes.buffer.ErroBuffer("Não achei o canal sumiu")
            return {"": "real", "vnz cortes": "real", "canal-das-lives": "lives"}.get(conta, f"teste-{conta}")

        def postar(corte, agendar_para=None):
            self.canais.append(canal_id("youtube", corte.conta("youtube")))
            return "post-1"

        for p in (mock.patch.object(acoes.buffer, "canal_id", canal_id),
                  mock.patch.dict(os.environ, {"CLIPPER_PRESETS": str(pasta_presets)}),
                  mock.patch.dict(acoes.REDES, {"youtube": SimpleNamespace(postar=postar)})):
            p.start()
            self.addCleanup(p.stop)

    def test_vai_so_pro_canal_de_teste_e_nao_conta_como_postado(self):
        mp4 = self.corte(1)
        res = acoes.postar_teste(mp4, "minha-conta-teste", ["youtube"])
        self.assertEqual((res, self.canais), ({"youtube": "ok (post-1)"}, ["teste-minha-conta-teste"]))
        self.assertEqual(acoes.ler_registro(), {})          # continua livre pra ir pra conta de verdade
        self.assertEqual(Corte(mp4).ficha().get("preset"), None)

    def test_recusa_o_canal_padrao_e_os_dos_presets(self):
        mp4 = self.corte(1)
        self.assertTrue(acoes.postar_teste(mp4, "vnz cortes", ["youtube"])["youtube"].startswith("ERRO"))
        self.assertTrue(acoes.postar_teste(mp4, "canal-das-lives", ["youtube"])["youtube"].startswith("ERRO"))
        self.assertIn("Não achei", acoes.postar_teste(mp4, "sumiu", ["youtube"])["youtube"])
        self.assertEqual(self.canais, [])

    def test_sem_conta_nao_posta(self):
        with self.assertRaises(RuntimeError):
            acoes.postar_teste(self.corte(1), " ", ["youtube"])
        self.assertEqual(self.canais, [])


if __name__ == "__main__":
    unittest.main()
