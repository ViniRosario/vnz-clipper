"""YouTube Shorts via Buffer."""
from datetime import datetime

from .. import buffer
from ..corte import Corte

CATEGORIA_GAMES = "20"


def postar(corte: Corte, agendar_para: datetime | None = None) -> str:
    titulo = (corte.titulo or corte.video.stem)[:100]
    meta = {"youtube": {"title": titulo, "categoryId": CATEGORIA_GAMES, "type": buffer.Enum("short"),
                        "madeForKids": False, "notifySubscribers": True}}
    return buffer.criar_post(buffer.canal_id("youtube"), corte.descricao_youtube()[:5000], corte.video, meta,
                             agendar_para, capa_ms=corte.capa_ms())
