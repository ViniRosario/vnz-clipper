"""Fila de tarefas em segundo plano: roda a skill (preparar, fazer) e as postagens, guardando o log ao vivo.

Duas filas: uma pra edição (pesada: transcrição e montagem, uma por vez) e outra pra postagem (upload pro
Buffer), assim agendar um post não espera a montagem de outro corte terminar.
"""
from __future__ import annotations

import itertools
import os
import queue
import re
import subprocess
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

VNZ_CMD = Path.home() / "vnz-cortes" / "vnz.cmd"
_ids = itertools.count(1)


@dataclass
class Tarefa:
    tipo: str                       # "novo", "fazer", "postar", "auto"
    titulo: str
    id: int = field(default_factory=lambda: next(_ids))
    status: str = "na fila"         # na fila | rodando | aguardando | ok | erro
    etapa: str = ""
    progresso: int | None = None    # 0–100 quando dá pra saber
    log: deque = field(default_factory=lambda: deque(maxlen=400))
    resultado: dict = field(default_factory=dict)
    erro: str = ""
    criada: float = field(default_factory=time.time)

    def escrever(self, linha: str) -> None:
        linha = linha.rstrip()
        if not linha:
            return
        m = re.search(r"transcrevendo… (\d+)%", linha)
        if m:
            self.progresso = int(m.group(1))
            if self.log and "transcrevendo" in self.log[-1]:
                self.log[-1] = linha   # não enche o log com 20 linhas de porcentagem
                return
        if linha.startswith("frame=") or "speed=" in linha:
            return                     # progresso do ffmpeg
        self.log.append(linha)

    def resumo(self, com_log: bool = False) -> dict:
        d = {"id": self.id, "tipo": self.tipo, "titulo": self.titulo, "status": self.status, "etapa": self.etapa,
             "progresso": self.progresso, "resultado": self.resultado, "erro": self.erro, "criada": self.criada}
        if com_log:
            d["log"] = list(self.log)
        return d


TAREFAS: dict[int, Tarefa] = {}
_filas = {"edicao": queue.Queue(), "postagem": queue.Queue()}


def _trabalhador(fila: queue.Queue) -> None:
    while True:
        tarefa, funcao = fila.get()
        tarefa.status = "rodando"
        try:
            funcao(tarefa)
            if tarefa.status == "rodando":
                tarefa.status = "ok"
        except Exception as e:
            tarefa.status = "erro"
            tarefa.erro = str(e) or e.__class__.__name__
            tarefa.escrever(traceback.format_exc().splitlines()[-1])
        finally:
            tarefa.progresso = None if tarefa.status != "ok" else 100


for _f in _filas.values():
    threading.Thread(target=_trabalhador, args=(_f,), daemon=True).start()


def enfileirar(tarefa: Tarefa, funcao: Callable[[Tarefa], None], fila: str = "edicao") -> Tarefa:
    TAREFAS[tarefa.id] = tarefa
    _filas[fila].put((tarefa, funcao))
    return tarefa


class ErroSkill(RuntimeError):
    """A skill saiu com erro. Guarda a saída inteira e o código (ex.: 4 = faltou corte no fazer)."""

    def __init__(self, msg: str, saida: str, codigo: int):
        super().__init__(msg)
        self.saida, self.codigo = saida, codigo


def rodar_skill(tarefa: Tarefa, *args: str) -> str:
    """Roda vnz.cmd ARGS mostrando a saída no log da tarefa. Devolve a saída inteira; ErroSkill se falhar."""
    if not VNZ_CMD.exists():
        raise RuntimeError(f"Skill não instalada ({VNZ_CMD} não existe). Rode o instalar.ps1 da skill.")
    return rodar_comando(tarefa, ["cmd", "/c", str(VNZ_CMD), *args], f"vnz {args[0]}")


def rodar_comando(tarefa: Tarefa, cmd: list[str], nome: str, cwd: Path | None = None) -> str:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=cwd,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    tudo, buf = [], b""
    while True:
        pedaco = p.stdout.read1(4096)   # o que já chegou (read(256) segurava as últimas linhas do log)
        if not pedaco:
            break
        buf += pedaco
        partes = re.split(rb"[\r\n]", buf)
        buf = partes.pop()
        for linha in partes:
            txt = linha.decode("utf-8", errors="replace")
            tudo.append(txt)
            tarefa.escrever(txt)
    if buf:
        txt = buf.decode("utf-8", errors="replace")
        tudo.append(txt)
        tarefa.escrever(txt)
    codigo = p.wait()
    if codigo != 0:
        ultimas = [x for x in tudo if x.strip()][-3:]
        raise ErroSkill(" / ".join(ultimas) or f"{nome} falhou", "\n".join(tudo), codigo)
    return "\n".join(tudo)
