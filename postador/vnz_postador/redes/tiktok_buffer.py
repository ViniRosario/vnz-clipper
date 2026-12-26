"""TikTok via Buffer.

BUFFER_TIKTOK_MODO=notificacao no .env: o Buffer manda o vídeo pro app do celular na hora marcada e você só escolhe
o som em alta e publica (a API não consegue pôr som da biblioteca do TikTok). Padrão: automatico.
"""
import os
from datetime import datetime

from .. import buffer
from ..corte import Corte


def postar(corte: Corte, agendar_para: datetime | None = None) -> str:
    notificacao = os.getenv("BUFFER_TIKTOK_MODO", "automatico").strip().lower().startswith("notif")
    canal = buffer.canal_id("tiktok", corte.conta("tiktok"))     # a conta do preset do corte
    return buffer.criar_post(canal, corte.texto_curto()[:2200], corte.video,
                             {"tiktok": {"isAiGenerated": False}}, agendar_para, notificacao,
                             capa_ms=corte.capa_ms())
