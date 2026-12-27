"""Memória do modo automático (SQLite em ~/vnz-cortes/clipper.db): vídeos conhecidos e trechos já usados.

Fica fora do OneDrive de propósito: a sincronização pode travar ou corromper um banco aberto.
Cada vídeo é de um preset (coluna preset; o primeiro preset que achar o vídeo fica com ele). Vídeo ou corte que falha
espera um pouco antes da próxima tentativa (proxima_tentativa: 5 min, 30 min, 2 h) e na 3ª falha sai da fila.
Status do vídeo: novo | processado | bloqueado (idade, membros, privado ou falhou 3 vezes).
Status do corte: reserva (bom, esperando vaga) | escolhido (é de um dia) | pronto (montado, com o arquivo) |
falhou (não montou 3 vezes) | descartado (você não quis) | feito (montado à mão, do historico.csv).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

ARQUIVO = Path(os.getenv("CLIPPER_BANCO") or Path.home() / "vnz-cortes" / "clipper.db")
MARGEM = 20     # segundos: trecho colado num já usado é quase o mesmo corte
MAX_FALHAS = 3
ESPERAS = [timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2)]     # antes da 2ª, 3ª... tentativa

ESQUEMA = """
CREATE TABLE IF NOT EXISTS videos (
  id TEXT PRIMARY KEY, tipo TEXT, url TEXT, titulo TEXT, views INTEGER DEFAULT 0, duracao REAL DEFAULT 0,
  publicado TEXT, likes INTEGER, comentarios INTEGER, heatmap TEXT, aberto_em TEXT,
  status TEXT NOT NULL DEFAULT 'novo', motivo TEXT DEFAULT '', falhas INTEGER NOT NULL DEFAULT 0, pasta TEXT);
CREATE TABLE IF NOT EXISTS cortes (
  id INTEGER PRIMARY KEY, video_id TEXT NOT NULL, inicio REAL NOT NULL, fim REAL NOT NULL, titulo TEXT,
  nota INTEGER DEFAULT 0, status TEXT NOT NULL, origem TEXT, dia TEXT, momento TEXT, criado_em TEXT);
CREATE INDEX IF NOT EXISTS cortes_video ON cortes (video_id);
"""
# colunas que entraram depois da 1ª versão: o banco que já existe ganha elas ao abrir
NOVAS = {"cortes": {"arquivo": "TEXT", "falhas": "INTEGER NOT NULL DEFAULT 0", "motivo": "TEXT",
                    "proxima_tentativa": "TEXT"},
         "videos": {"preset": "TEXT", "proxima_tentativa": "TEXT"}}


def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def depois(falhas: int) -> str:
    """Quando tentar de novo depois da N-ésima falha."""
    return (datetime.now() + ESPERAS[min(max(falhas, 1), len(ESPERAS)) - 1]).isoformat(timespec="seconds")


def na_vez(item: dict, quando: str | None = None) -> bool:
    """Sem espera marcada, ou a espera já passou."""
    return (item.get("proxima_tentativa") or "") <= (quando or agora())


def segundos(v) -> float:
    """"01:02:03", "02:03" ou 123.4 -> segundos."""
    if isinstance(v, (int, float)):
        return v
    s = 0.0
    for parte in str(v).strip().split(":"):
        s = s * 60 + float(parte)
    return s


def id_da_url(url: str) -> str:
    m = re.search(r"(?:[?&]v=|youtu\.be/|/clip/|clips\.twitch\.tv/|/shorts/|/live/)([\w-]+)", url or "")
    return m.group(1) if m else (url or "").strip()


class Banco:
    def __init__(self, arquivo: Path | None = None):
        arquivo = Path(arquivo or ARQUIVO)
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(arquivo, timeout=30)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode = WAL")       # o app pode ler enquanto a rodada escreve
        self.con.execute("PRAGMA synchronous = NORMAL")
        self.con.executescript(ESQUEMA)
        for tabela, colunas in NOVAS.items():
            tem = {l["name"] for l in self.con.execute(f"PRAGMA table_info({tabela})")}
            for coluna, tipo in colunas.items():
                if coluna not in tem:
                    self.con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")

    def fechar(self) -> None:
        self.con.close()

    # ---- vídeos
    def salvar_lista(self, videos: list[dict], preset: str = "") -> None:
        """Vídeo novo entra (do preset que achou); conhecido só atualiza views e título (status, detalhes e preset
        ficam). O título da lista vem traduzido pro inglês: se o vídeo já foi aberto, fica o título em português."""
        with self.con:
            self.con.executemany(
                "INSERT INTO videos (id, tipo, url, titulo, views, duracao, publicado, preset) VALUES "
                "(:id, :tipo, :url, :titulo, :views, :duracao, :publicado, :preset) ON CONFLICT (id) DO UPDATE SET "
                "titulo = CASE WHEN aberto_em IS NULL THEN excluded.titulo ELSE titulo END, views = excluded.views, "
                "preset = COALESCE(NULLIF(preset, ''), excluded.preset)",
                [{**v, "preset": preset} for v in videos])

    def adotar(self, preset: str) -> int:
        """Vídeos de antes dos presets (sem dono) passam a ser deste. Devolve quantos."""
        with self.con:
            return self.con.execute("UPDATE videos SET preset = ? WHERE preset IS NULL OR preset = ''",
                                    (preset,)).rowcount

    def salvar_detalhes(self, id: str, titulo=None, likes=None, comentarios=None, heatmap=None, publicado=None) -> None:
        with self.con:
            self.con.execute(
                "UPDATE videos SET titulo = COALESCE(?, titulo), likes = ?, comentarios = ?, heatmap = ?, "
                "publicado = COALESCE(?, publicado), aberto_em = ? WHERE id = ?",
                (titulo, likes, comentarios, json.dumps(heatmap or []), publicado,
                 datetime.now().isoformat(timespec="seconds"), id))

    def marcar(self, id: str, status: str, motivo: str = "") -> None:
        with self.con:
            self.con.execute("UPDATE videos SET status = ?, motivo = ? WHERE id = ?", (status, motivo, id))

    def falhou(self, id: str, motivo: str) -> None:
        """Erro ao processar: espera um pouco e volta pra fila (5 min, 30 min...); na 3ª falha sai dela."""
        falhas = (self.con.execute("SELECT falhas FROM videos WHERE id = ?", (id,)).fetchone() or [0])[0] + 1
        with self.con:
            self.con.execute("UPDATE videos SET falhas = ?, motivo = ?, proxima_tentativa = ?, status = CASE WHEN ? >= ? "
                             "THEN 'bloqueado' ELSE status END WHERE id = ?",
                             (falhas, motivo, depois(falhas), falhas, MAX_FALHAS, id))

    def adiar(self, id: str, motivo: str) -> None:
        """Erro passageiro que não é culpa do vídeo (site limitando, internet caiu): tenta depois sem contar falha."""
        quando = (datetime.now() + ESPERAS[0]).isoformat(timespec="seconds")
        with self.con:
            self.con.execute("UPDATE videos SET motivo = ?, proxima_tentativa = ? WHERE id = ?", (motivo, quando, id))

    def processado(self, id: str, pasta: str) -> None:
        with self.con:
            self.con.execute("UPDATE videos SET status = 'processado', motivo = '', pasta = ? WHERE id = ?", (pasta, id))

    @staticmethod
    def _video(l: sqlite3.Row) -> dict:
        v = dict(l)
        v["heatmap"] = json.loads(v["heatmap"] or "[]")
        return v

    def video(self, id: str) -> dict | None:
        l = self.con.execute("SELECT * FROM videos WHERE id = ?", (id,)).fetchone()
        return self._video(l) if l else None

    def videos(self, status: str = "novo", preset: str | None = None) -> list[dict]:
        """preset: só os desse preset (vazio ou None = todos)."""
        if preset:
            linhas = self.con.execute("SELECT * FROM videos WHERE status = ? AND preset = ?", (status, preset))
        else:
            linhas = self.con.execute("SELECT * FROM videos WHERE status = ?", (status,))
        return [self._video(l) for l in linhas]

    # ---- cortes
    def importar_historico(self, linhas: list[dict]) -> None:
        """Os cortes feitos no modo manual também contam como usados. Pode rodar sempre: não duplica."""
        for l in linhas:
            try:
                vid, ini, fim = id_da_url(l.get("fonte")), segundos(l.get("inicio")), segundos(l.get("fim"))
            except ValueError:          # vídeo de curiosidade narrado: não tem trecho de live
                continue
            with self.con:
                self.con.execute("DELETE FROM cortes WHERE status = 'reserva' AND video_id = ? AND inicio < ? AND "
                                 "fim > ?", (vid, fim + MARGEM, ini - MARGEM))
                if not self.usado(vid, ini, fim, margem=0):
                    self.con.execute(
                        "INSERT INTO cortes (video_id, inicio, fim, titulo, nota, status, origem, dia, criado_em) "
                        "VALUES (?, ?, ?, ?, ?, 'feito', 'manual', ?, ?)",
                        (vid, ini, fim, l.get("titulo"), int(l.get("nota") or 0), l.get("data"),
                         datetime.now().isoformat(timespec="seconds")))
                self.con.execute("UPDATE videos SET status = 'processado' WHERE id = ? AND status = 'novo'", (vid,))

    def usado(self, video_id: str, ini: float, fim: float, margem: float = MARGEM) -> bool:
        return self.con.execute("SELECT 1 FROM cortes WHERE video_id = ? AND inicio < ? AND fim > ?",
                                (video_id, fim + margem, ini - margem)).fetchone() is not None

    def guardar_momentos(self, video_id: str, momentos: list[dict]) -> list[dict]:
        """Guarda na reserva os que não repetem nada desse vídeo (os de nota maior têm preferência)."""
        ids = []
        for m in sorted(momentos, key=lambda m: -int(m.get("nota") or 0)):
            ini, fim = segundos(m["inicio"]), segundos(m["fim"])
            if self.usado(video_id, ini, fim):
                continue
            with self.con:
                ids.append(self.con.execute(
                    "INSERT INTO cortes (video_id, inicio, fim, titulo, nota, status, momento, criado_em) "
                    "VALUES (?, ?, ?, ?, ?, 'reserva', ?, ?)",
                    (video_id, ini, fim, m.get("titulo"), int(m.get("nota") or 0), json.dumps(m, ensure_ascii=False),
                     datetime.now().isoformat(timespec="seconds"))).lastrowid)
        return [c for c in self.cortes("reserva") if c["id"] in ids]

    def escolher(self, corte_id: int, dia: str, origem: str) -> None:
        with self.con:
            self.con.execute("UPDATE cortes SET status = 'escolhido', dia = ?, origem = ? WHERE id = ?",
                             (dia, origem, corte_id))

    def pronto(self, corte_id: int, arquivo: str) -> None:
        """arquivo = "AAAA-MM-DD/NN - TITULO.mp4", a mesma chave do postados.json."""
        with self.con:
            self.con.execute("UPDATE cortes SET status = 'pronto', arquivo = ?, motivo = NULL WHERE id = ?",
                             (arquivo, corte_id))

    def corte_falhou(self, corte_id: int, motivo: str) -> None:
        """Tenta de novo depois de esperar (5 min, 30 min...); na 3ª falha desiste e libera a vaga do dia pra outro."""
        falhas = (self.con.execute("SELECT falhas FROM cortes WHERE id = ?", (corte_id,)).fetchone() or [0])[0] + 1
        with self.con:
            self.con.execute("UPDATE cortes SET falhas = ?, motivo = ?, proxima_tentativa = ? WHERE id = ?",
                             (falhas, motivo, depois(falhas), corte_id))
            self.con.execute("UPDATE cortes SET status = 'falhou', dia = NULL WHERE id = ? AND falhas >= ?",
                             (corte_id, MAX_FALHAS))

    def com_falha(self) -> tuple[list[dict], list[dict]]:
        """(vídeos, cortes) que falharam: fora da fila (bloqueado/falhou) ou esperando pra tentar de novo."""
        videos = [self._video(l) for l in self.con.execute(
            "SELECT * FROM videos WHERE status = 'bloqueado' OR (status = 'novo' AND (falhas > 0 OR "
            "proxima_tentativa > ?)) ORDER BY proxima_tentativa DESC", (agora(),))]
        cortes = self._cortes("status = 'falhou' OR (status = 'escolhido' AND falhas > 0)", ())
        return videos, cortes

    def reabrir_video(self, id: str) -> bool:
        """O "Tentar de novo" do app: volta pra fila sem espera e com as falhas zeradas."""
        with self.con:
            return self.con.execute("UPDATE videos SET status = 'novo', falhas = 0, motivo = '', proxima_tentativa = "
                                    "NULL WHERE id = ? AND (status = 'bloqueado' OR (status = 'novo' AND "
                                    "(falhas > 0 OR proxima_tentativa IS NOT NULL)))", (id,)).rowcount > 0

    def reabrir_corte(self, corte_id: int) -> bool:
        """Corte que desistiu volta pra reserva (disputa a vaga de novo); o que está esperando tenta na próxima."""
        with self.con:
            return self.con.execute(
                "UPDATE cortes SET falhas = 0, motivo = NULL, proxima_tentativa = NULL, status = CASE status WHEN "
                "'falhou' THEN 'reserva' ELSE status END WHERE id = ? AND status IN ('falhou', 'escolhido')",
                (corte_id,)).rowcount > 0

    def descartar_video(self, id: str) -> bool:
        """O "Descartar" do painel de falhas: o vídeo sai da fila de vez (a busca não traz de volta)."""
        with self.con:
            return self.con.execute("UPDATE videos SET status = 'descartado', proxima_tentativa = NULL WHERE id = ? AND "
                                    "(status = 'bloqueado' OR (status = 'novo' AND (falhas > 0 OR proxima_tentativa "
                                    "IS NOT NULL)))", (id,)).rowcount > 0

    def descartar_falha(self, corte_id: int) -> bool:
        """O "Descartar" de um corte que falhou na montagem: libera a vaga do dia e o trecho nunca volta."""
        with self.con:
            return self.con.execute("UPDATE cortes SET status = 'descartado', dia = NULL WHERE id = ? AND "
                                    "(status = 'falhou' OR (status = 'escolhido' AND falhas > 0))",
                                    (corte_id,)).rowcount > 0

    def contar(self, preset: str | None = None) -> dict:
        """Quantos vídeos e cortes em cada situação (pra fila por etapa do app). preset None = todos."""
        filtro, args = ("AND preset = ?", (preset,)) if preset else ("", ())
        out = {}
        for status, n in self.con.execute(f"SELECT status, COUNT(*) FROM videos WHERE 1=1 {filtro} GROUP BY status",
                                          args):
            out[f"videos_{status}"] = n
        out["videos_esperando"] = self.con.execute(
            f"SELECT COUNT(*) FROM videos WHERE status = 'novo' AND proxima_tentativa > ? {filtro}",
            (agora(), *args)).fetchone()[0]
        onde = "video_id IN (SELECT id FROM videos WHERE preset = ?)" if preset else "1=1"
        for status, n in self.con.execute(f"SELECT status, COUNT(*) FROM cortes WHERE {onde} GROUP BY status", args):
            out[f"cortes_{status}"] = n
        return out

    def descartar(self, corte_id: int) -> None:
        """Libera a vaga do dia pra outro corte; o trecho continua contando como usado e nunca volta."""
        with self.con:
            self.con.execute("UPDATE cortes SET status = 'descartado', dia = NULL WHERE id = ?", (corte_id,))

    def devolver_atrasados(self, dia: str) -> None:
        """Escolhido num dia anterior e nunca montado (PC desligado no meio): volta a disputar vaga."""
        with self.con:
            self.con.execute("UPDATE cortes SET status = 'reserva', dia = NULL, origem = NULL "
                             "WHERE status = 'escolhido' AND dia < ?", (dia,))

    def _cortes(self, onde: str, args: tuple) -> list[dict]:
        out = []
        for l in self.con.execute(f"SELECT * FROM cortes WHERE {onde} ORDER BY nota DESC, id", args).fetchall():
            c = dict(l)
            c["momento"] = json.loads(c["momento"] or "{}")
            c["video"] = self.video(c["video_id"])
            out.append(c)
        return out

    @staticmethod
    def _do_preset(onde: str, args: tuple, preset: str | None) -> tuple[str, tuple]:
        if not preset:
            return onde, args
        return f"{onde} AND video_id IN (SELECT id FROM videos WHERE preset = ?)", (*args, preset)

    def cortes(self, status: str, preset: str | None = None) -> list[dict]:
        return self._cortes(*self._do_preset("status = ?", (status,), preset))

    def do_dia(self, dia: str, preset: str | None = None) -> list[dict]:
        """Os que o automático já escolheu pra esse dia (os manuais não entram na conta). preset: só os dele."""
        return self._cortes(*self._do_preset("dia = ? AND origem != 'manual'", (dia,), preset))

    def do_video(self, video_id: str) -> list[dict]:
        return self._cortes("video_id = ?", (video_id,))
