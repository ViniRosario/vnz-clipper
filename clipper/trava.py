"""Trava entre programas: o app, o terminal e o Agendador do Windows podem tentar a mesma coisa ao mesmo tempo."""
from __future__ import annotations

import msvcrt
import time
from contextlib import contextmanager
from pathlib import Path


class JaRodando(RuntimeError):
    pass


@contextmanager
def trava(arquivo: Path, tentativas: int = 1, ocupado: str = "o modo automático já está rodando"):
    """Um por vez (espera meio segundo entre as tentativas). O Windows solta a trava sozinho se o programa for fechado
    no meio."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with open(arquivo, "a") as f:
        f.seek(0)
        for n in range(tentativas):
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if n + 1 == tentativas:
                    raise JaRodando(ocupado) from None
                time.sleep(0.5)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
