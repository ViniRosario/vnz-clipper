# postador/

Pega cada corte pronto (`.mp4` + `.txt` gerados pela skill) e publica nas 3 redes.

```
vnz_postador/
  __main__.py       # python -m vnz_postador "D:\...\2026-12-11\01 - TITULO.mp4"
  corte.py          # lê o .txt da skill (título, legenda, hashtags) -> objeto Corte
  redes/
    tiktok_buffer.py    # Buffer API
    instagram_meta.py   # Meta Graph API (Reels: cria container, espera, publica)
    youtube.py          # YouTube Data API v3 (videos.insert, OAuth)
```

Cada rede expõe a mesma função: `postar(corte: Corte, agendar_para: datetime | None) -> str` (devolve o link/ID).
Segredos vêm do `.env` (veja `.env.example` na raiz).
