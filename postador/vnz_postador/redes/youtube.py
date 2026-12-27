"""YouTube Shorts: pelo Buffer (padrão) ou direto pela API do YouTube, conforme youtube_via no config.yaml.

A escolha é lida a cada post: trocar no config.yaml vale na hora, sem reabrir o app.
"""
from datetime import datetime

from clipper import config

from ..corte import Corte
from . import youtube_buffer, youtube_direto


def via() -> str:
    return config.ler()["youtube_via"]


def postar(corte: Corte, agendar_para: datetime | None = None) -> str:
    return (youtube_direto if via() == "direto" else youtube_buffer).postar(corte, agendar_para)
