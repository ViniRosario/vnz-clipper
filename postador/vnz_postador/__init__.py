"""Postador do VNZ Cortes. A config e a trava são as mesmas do modo automático (clipper/, na raiz do repo)."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ) not in sys.path:
    sys.path.append(str(RAIZ))
