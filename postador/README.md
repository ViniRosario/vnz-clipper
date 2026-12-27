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
- **Postagem automática** (app: Configurar › Postagem, "Postar sozinho"; `postagem_automatica: on`): todos os cortes, inclusive os feitos à mão, de
  10 em 10 min enquanto o app estiver aberto.

Na mão, `auto` agenda a fila inteira uma vez. As regras ficam no `config.yaml` da raiz (dá pra mudar no app, em Configurar › Postagem):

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

## Métricas e ritmo automático

Uma vez por dia (com o app aberto, ou na volta do modo automático) o `metricas.py` puxa views, curtidas, comentários,
compartilhamentos e tempo médio assistido de cada post enviado nos últimos 30 dias (YouTube 90): pelo Buffer, com a
mesma chave da postagem, e o YouTube direto pela API do Google. Grava em `metricas.json` na pasta dos cortes e preenche
o `historico.csv` (views por rede, retenção = tempo médio ÷ duração). Número anotado à mão só é trocado por um maior
que zero. O Claude lê esses números ao escolher os momentos.

Com `ritmo_automatico: on` (padrão), cada rede sobe ou desce 1 post por dia, no máximo uma vez por semana, comparando a
mediana de views e a retenção da última semana fechada (posts de 2 a 9 dias atrás) com a anterior. Tetos: TikTok 4,
Instagram 3, YouTube 3 por dia (`TETO` no `metricas.py`), e nunca mais que o número de `horarios_postagem`. O ajuste e o
motivo ficam em `ritmo.json`; o app mostra em Cortes › Desempenho, com o botão "Atualizar números".

## YouTube direto (sem o Buffer)
O Buffer limita quantos Shorts cada canal posta por dia (no fim de 2026: 1 por dia no plano grátis, 3 no pago). Com
`youtube_via: direto` no `config.yaml`, o YouTube vai direto pela **YouTube Data API v3** e o Buffer continua
cuidando do TikTok e do Instagram. O padrão é `buffer`: sem mexer, nada muda.

**Uma vez, no Google Cloud** (console.cloud.google.com, logado na conta do Google que é dona do canal):
1. Crie um projeto (ex.: `vnz-postador`).
2. APIs e serviços → Biblioteca → **YouTube Data API v3** → Ativar.
3. APIs e serviços → **Tela de consentimento OAuth** (Google Auth Platform): tipo **Externo**, nome do app, seu e-mail.
   Em Público-alvo, clique em **Publicar app** (status "Em produção"). Em "Teste" o Google derruba o login a cada
   7 dias e você teria que logar de novo toda semana. Não precisa mandar o app pra verificação: só você usa.
4. APIs e serviços → Credenciais → Criar credenciais → **ID do cliente OAuth** → tipo **App para computador**.
   Copie o ID e a chave secreta pro `.env` da raiz: `YOUTUBE_CLIENT_ID` e `YOUTUBE_CLIENT_SECRET`.

**Login (uma vez por canal):**
```
.venv\Scripts\python -m vnz_postador youtube-login
```
Abre o navegador: entre na conta dona do canal e autorize. Como o app não é verificado, o Google mostra "O Google não
verificou este app": clique em **Avançado → Acessar vnz-postador (não seguro)**. É o seu próprio app. O comando grava
`YOUTUBE_REFRESH_TOKEN` no `.env` e mostra o nome do canal. Depois, no `config.yaml`: `youtube_via: direto`.

Preset que posta num canal do YouTube diferente (`publicacao.contas.youtube: memesdodia`): faça o login desse canal
com `youtube-login --conta memesdodia`, que grava `YOUTUBE_REFRESH_TOKEN_MEMESDODIA`. Conta sem login dá erro no
post, com o comando que falta.

**Como posta:** com horário, o vídeo sobe na hora como privado e com `publishAt`: o YouTube publica sozinho no
horário, mesmo com o PC desligado. Sem horário (`postar` sem `--quando`), sai público na hora. Título, descrição
(legenda + crédito + hashtags) e categoria (Jogos) são os mesmos de pelo Buffer. A capa escolhida pela skill não vai:
o YouTube escolhe o quadro dos Shorts. O `status` pergunta direto pro YouTube (id `yt:...` no `postados.json`).

**Quantos por dia:** quem manda continua sendo o planejador. `posts_por_dia` (no `config.yaml` ou no app, em Configurar
› Postagem; até 10) vale por conta + rede, e cada post precisa de um horário em `horarios_postagem` com `intervalo_h`
de distância. Um preset pode trocar isso só pra ele na `cadencia` (`posts_por_dia`, `horarios`). Não existe um limite só do
YouTube: o mesmo número vale pras três redes. Como cada corte vai pras três no mesmo horário-base, na prática é
"quantos cortes por dia": pra postar 5 Shorts por dia, ponha `posts_por_dia: 5` e pelo menos 5 horários.

**Limites do Google (dez/2026):** cada envio gasta 1 unidade de uma cota só de uploads, de 100 vídeos por dia por
projeto (todos os canais do projeto somados). O `status` gasta 1 unidade por vídeo da cota normal (10.000 por dia).
Sobra muito. Se um dia acabar, o erro diz "acabou a cota de hoje" e a rede tenta de novo depois, como qualquer falha.
Vídeo de projeto não verificado já **não** fica travado como privado (o Google tirou essa regra em nov/2026); se mesmo
assim um vídeo aparecer como "bloqueado/privado" no YouTube Studio, peça a auditoria no formulário
"YouTube API Services - Audit and Quota Extension Form" (support.google.com/youtube/contact/yt_api_form).

Pra testar sem mexer no canal de verdade: faça login num canal de teste (`youtube-login --conta teste`) e use
`python -m vnz_postador teste VIDEO.mp4 --conta teste`. O teste recusa a conta padrão e as dos presets.

## Código
```
vnz_postador/
  __main__.py      # comandos: canais, auto, agendar, postar, teste, status, youtube-login
  auto.py          # fila e horários com as regras anti-spam (config.yaml)
  buffer.py        # API do Buffer: upload do vídeo (1 vez) + createPost agendado
  youtube_api.py   # YouTube Data API: login OAuth, upload resumable, situação do vídeo
  corte.py         # lê o .txt da skill (título do Shorts, legenda, pergunta, hashtags, crédito)
  redes/
    tiktok_buffer.py     # BUFFER_TIKTOK_MODO=notificacao: o Buffer manda pro celular pra pôr som em alta
    instagram_buffer.py  # Reel + compartilha no feed; a pergunta vai como 1º comentário
    youtube.py           # escolhe youtube_buffer ou youtube_direto pelo youtube_via do config.yaml
    youtube_buffer.py    # Short, categoria Jogos
    youtube_direto.py    # o mesmo Short, direto pela API do YouTube (privado + publishAt pra agendar)
```
Cada rede expõe a mesma função: `postar(corte: Corte, agendar_para: datetime | None) -> str` (id do post no Buffer,
ou `yt:` + id do vídeo no YouTube direto).
