"""YouTube Shorts direto pela YouTube Data API v3, sem o Buffer (que limita o YouTube a poucos Shorts por dia).

Liga com youtube_via: direto no config.yaml. Login e segredos: postador/README.md, parte "YouTube direto".
"""
from datetime import datetime

from .. import youtube_api
from ..corte import Corte
from .youtube_buffer import CATEGORIA_GAMES

PREFIXO = "yt:"         # no postados.json o id ganha isto: o status sabe que é do YouTube, não do Buffer


def postar(corte: Corte, agendar_para: datetime | None = None) -> str:
    """Sem horário: público agora. Com horário: privado + publishAt, e o YouTube publica sozinho na hora."""
    titulo = corte.titulo or corte.video.stem
    corpo = youtube_api.corpo_do_video(titulo, corte.descricao_youtube(), CATEGORIA_GAMES, agendar_para)
    return PREFIXO + youtube_api.enviar(corte.video, corpo, corte.conta("youtube"))
