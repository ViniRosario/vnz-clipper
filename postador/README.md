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
.venv\Scripts\python -m vnz_postador auto --simular         # mostra a fila e os horários, sem postar
.venv\Scripts\python -m vnz_postador auto                   # agenda a fila nos próximos horários livres
.venv\Scripts\python -m vnz_postador agendar --dia 2026-12-13   # o mesmo, só com os cortes daquele dia
.venv\Scripts\python -m vnz_postador postar "C:\...\2026-12-12\01 - TITULO.mp4" --quando "2026-12-12 15:30"
.venv\Scripts\python -m vnz_postador status                 # agendado / publicado / erro, com o link
```
O que já foi agendado fica em `postados.json` na pasta dos cortes: rodar de novo não duplica.

## Postagem automática (sem cara de spam)
Quem agenda sozinho:
- **Modo automático** (`modo: automatico`): os cortes dele, assim que aprovados, pela rodada diária e pelo app aberto.
- **Postagem automática** (aba Postagens, `postagem_automatica: on`): todos os cortes, inclusive os feitos à mão, de
  10 em 10 min enquanto o app estiver aberto.

Na mão, `auto` agenda a fila inteira uma vez. As regras ficam no `config.yaml` da raiz (dá pra mudar na aba Postagens):

| regra | padrão | por quê |
|---|---|---|
| `horarios_postagem` | 12:00, 18:00, 21:00 | horários-base do dia |
| `redes` | as três | onde postar |
| `posts_por_dia` | 3 por rede | conta também o que você postou à mão |
| `intervalo_h` | 2 h | nunca dois posts colados na mesma rede |
| `variacao_min` | ±20 min | cada rede sai num minuto sorteado, nada de 12:00 cravado todo dia |
| `carencia_min` | 30 min | corte feito à mão espera antes de entrar na fila: dá tempo de assistir e descartar |
| `dias_a_frente` | 1 (hoje e amanhã) | o Buffer grátis guarda só 10 posts agendados por rede |
| `validade_dias` | 5 | corte velho não sai sozinho (assunto esfriou) |

Fila: cortes mais novos primeiro. Uma rede falhando não trava as outras, e só a que falhou é tentada de novo; no app,
erro do Buffer pausa o automático por 1 h. App, terminal e rodada agendada nunca postam ao mesmo tempo (um espera o outro). O texto vai com no máximo 5 hashtags (limite do Instagram).

## Código
```
vnz_postador/
  __main__.py      # comandos: canais, auto, agendar, postar, status
  auto.py          # fila e horários com as regras anti-spam (config.yaml)
  buffer.py        # API do Buffer: upload do vídeo (1 vez) + createPost agendado
  corte.py         # lê o .txt da skill (título do Shorts, legenda, pergunta, hashtags, crédito)
  redes/
    tiktok_buffer.py     # BUFFER_TIKTOK_MODO=notificacao: o Buffer manda pro celular pra pôr som em alta
    instagram_buffer.py  # Reel + compartilha no feed; a pergunta vai como 1º comentário
    youtube_buffer.py    # Short, categoria Jogos
```
Cada rede expõe a mesma função: `postar(corte: Corte, agendar_para: datetime | None) -> str` (id do post no Buffer).
