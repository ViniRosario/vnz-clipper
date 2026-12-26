"""Instagram (Reels) via Buffer. A conta precisa ser Profissional (Criador ou Empresa) pra postar sozinho.

BUFFER_PRIMEIRO_COMENTARIO=sim no .env põe a pergunta do .txt como 1º comentário (só no plano pago do Buffer).
"""
import os
from datetime import datetime

from .. import buffer
from ..corte import Corte


def postar(corte: Corte, agendar_para: datetime | None = None) -> str:
    comentario = os.getenv("BUFFER_PRIMEIRO_COMENTARIO", "").strip().lower() in ("sim", "s", "1", "true")
    meta = {"instagram": {"type": buffer.Enum("reel"), "shouldShareToFeed": True,
                          "firstComment": (corte.pergunta or None) if comentario else None}}
    # Reels com borda perde alcance: usa a versão em tela cheia (_ig.mp4) quando a skill gerou uma
    canal = buffer.canal_id("instagram", corte.conta("instagram"))     # a conta do preset do corte
    return buffer.criar_post(canal, corte.texto_curto()[:2200], corte.video_ig or corte.video,
                             meta, agendar_para, capa_ms=corte.capa_ms())
