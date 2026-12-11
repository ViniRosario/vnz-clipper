"""API local do VNZ Clipper. Rodar: uvicorn main:app --reload (dentro de app/backend)."""
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
PASTA = Path(os.getenv("PASTA_CORTES", "."))

app = FastAPI(title="VNZ Clipper")


@app.get("/cortes/{dia}")
def listar_cortes(dia: str):
    """Lista os .mp4 de um dia (AAAA-MM-DD)."""
    pasta = PASTA / dia
    return sorted(p.name for p in pasta.glob("*.mp4")) if pasta.exists() else []

# TODO: POST /pedidos (link da live) -> roda a skill em segundo plano
# TODO: POST /postar/{dia}/{arquivo} -> chama o postador
