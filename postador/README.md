# postador/

Pega cada corte pronto (`.mp4` + `.txt` gerados pela skill) e agenda no TikTok, Instagram (Reels) e YouTube
(Shorts) pelo **Buffer**. O Buffer guarda o vídeo e publica no horário, mesmo com o PC desligado.

## Configurar (uma vez)
1. No Buffer (publish.buffer.com), conecte os 3 canais do @vnzcortes7. O Instagram precisa ser conta
   **Profissional** (Criador ou Empresa) pra postar sozinho.
2. Buffer → Settings → API → **Create a new API key**. Cole em `BUFFER_ACCESS_TOKEN` no `.env` da raiz.
3. Teste: `python -m vnz_postador canais` deve listar tiktok, instagram e youtube.

## Usar
```
cd postador
.venv\Scripts\python -m vnz_postador agendar --simular      # mostra o plano do dia, sem postar
.venv\Scripts\python -m vnz_postador agendar                # agenda os cortes de hoje às 12h, 18h e 21h
.venv\Scripts\python -m vnz_postador agendar --dia 2026-12-13
.venv\Scripts\python -m vnz_postador postar "C:\...\2026-12-12\01 - TITULO.mp4" --quando "2026-12-12 15:30"
.venv\Scripts\python -m vnz_postador status                 # agendado / publicado / erro, com o link
```
O que já foi agendado fica em `postados.json` na pasta dos cortes: rodar `agendar` de novo não duplica.

## Código
```
vnz_postador/
  __main__.py      # comandos: canais, agendar, postar, status
  buffer.py        # API do Buffer: upload do vídeo (1 vez) + createPost agendado
  corte.py         # lê o .txt da skill (título do Shorts, legenda, pergunta, hashtags, crédito)
  redes/
    tiktok_buffer.py     # BUFFER_TIKTOK_MODO=notificacao: o Buffer manda pro celular pra pôr som em alta
    instagram_buffer.py  # Reel + compartilha no feed; a pergunta vai como 1º comentário
    youtube_buffer.py    # Short, categoria Jogos
```
Cada rede expõe a mesma função: `postar(corte: Corte, agendar_para: datetime | None) -> str` (id do post no Buffer).
