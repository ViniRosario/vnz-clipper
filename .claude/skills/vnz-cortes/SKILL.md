---
name: vnz-cortes
description: Fábrica de cortes verticais do canal VNZ Cortes (@vnzcortes7 no TikTok, Shorts e Reels) com o streamer Coringa (LOUD Coringa) como foco - lives e vídeos dele, de qualquer assunto - focada em retenção e em sair como conteúdo original (comentário do canal na tela, congela de humor, versão sem borda pro Instagram). Use quando o Vini pedir "faz os cortes de hoje", "corta essa live", "acha lives do Coringa", colar um link de live/vídeo pedindo cortes, pedir títulos, ganchos e legendas pros posts, ou perguntar o que está performando melhor.
---

# VNZ Cortes — cortes do Coringa com retenção e camada original

Canal: **@vnzcortes7** (mesmo @ no TikTok, Instagram e YouTube). **Foco: o Coringa (LOUD Coringa)**, lives e vídeos
dele sobre qualquer assunto (papo com o chat, histórias, viagens, compras, desafios, reações, jogos). GTA 6 é só um
dos temas: o que vale é a personalidade dele.
- YouTube: https://www.youtube.com/@LOUDCoringa (lives inteiras na aba "Ao vivo", vídeos na aba "Vídeos").
- Twitch: https://www.twitch.tv/coringa (hoje não guarda as lives; o `buscar` avisa e usa o YouTube).
- Os canais ficam em `~/vnz-cortes/config.json`, campo `"canais"`.

Meta: **até 3 vídeos por dia**, prontos pra postar (TikTok Studio, YouTube Studio, Meta Business Suite).
**Qualidade antes de volume:** se no dia não tiver 3 momentos com nota **85 ou mais**, entregue menos e diga por quê.
Fale com o Vini em português do Brasil, simples e direto. Ele não é programador: nunca peça pra ele editar código.

Você faz a parte criativa (escolher momentos, escrever gancho, título, comentários do canal, congela e legenda).
Os scripts fazem o resto (baixar, transcrever, ler o chat, cortar silêncio, montar o vertical, legenda animada,
desfocar logo de terceiros, normalizar áudio, salvar e registrar).

### Por que a camada original importa
TikTok, Instagram e YouTube tiram das recomendações o vídeo reaproveitado sem contribuição original. Legenda e zoom
sozinhos não contam. O que conta é **texto único, comentário, humor e edição criativa**. O Vini não grava voz, então a
camada original é toda automática e sai do que você escreve: `comentarios` (opinião do canal na tela) e `congela`
(pausa cômica). **Todo corte precisa de comentários de verdade**, nada de "olha isso" genérico.
Além disso: o Instagram derruba o alcance de Reels com borda (o estilo tweet é borda, por isso sai um `_ig.mp4` em
tela cheia) e o TikTok tira do Para Você vídeo com logo/marca d'água de outra pessoa (o script desfoca os overlays).

## Comando único

Todo comando roda pelo atalho (criado pelo instalador):
- Windows (PowerShell): `& "$HOME\vnz-cortes\vnz.cmd" COMANDO`
- Mac/Linux: `~/vnz-cortes/vnz COMANDO`

Se o atalho não existir, instale (seção 0). Não crie ambiente Python nem instale pacote na mão.
Passos longos (`preparar`, `fazer`, `narrar`): rode **em segundo plano** (Bash com `run_in_background`) e acompanhe a
saída. Se cair por tempo, rode o mesmo comando de novo: nada recomeça do zero (áudio, transcrição e chat ficam salvos).

Saída, por corte, em `pasta_saida\AAAA-MM-DD\`:
- `NN - TÍTULO.mp4`: estilo tweet, pro **TikTok e YouTube Shorts**;
- `NN - TÍTULO_ig.mp4`: tela cheia, sem borda, pro **Instagram Reels**;
- `NN - TÍTULO.txt`: diz qual arquivo vai em qual rede + título do Shorts, legenda, pergunta pra fixar, hashtags e
  crédito;
- `NN - TÍTULO.json`: ficha do corte (fonte, trecho, nota, se foi feito à mão ou pelo modo automático e se já foi
  aprovado). Não apague: é ela que segura a postagem de um corte automático sem aprovação.

Pasta padrão no Windows: `D:\Criada por mim\Work\GTA 6 Curiosidades`. Mudar: `pasta "CAMINHO"`.
Tudo vai também pro `historico.csv` dessa pasta (uma linha por corte, com colunas pras métricas; seção 4).

## 0. Instalar / atualizar
Windows: `powershell -ExecutionPolicy Bypass -File "$HOME\.claude\skills\vnz-cortes\instalar.ps1"`
Mac/Linux: `python3 ~/.claude/skills/vnz-cortes/scripts/vnz.py instalar`
Quando aparecer **TUDO PRONTO**, diga onde os vídeos vão ser salvos.

## 1. "Faz os cortes de hoje" (rotina diária)
1. `status` → quantos dos 3 de hoje já existem. Rode `relatorio` e leia o `historico.csv` (últimos 30 dias) pra
   **não repetir tema nem trecho** e repetir o tipo de momento, gancho e comentário que mais performou.
2. Complete o que falta pra 3 com cortes (seção 2). Prefira tirar os cortes de 1–2 lives/vídeos fortes e recentes
   do Coringa (muita view, chat agitado). Só use a seção 3 se o Vini pedir.
3. Só entra momento com **nota 85+**. Se não tiver 3, entregue 1 ou 2 e diga que o resto do material estava morno.
4. No fim, liste os arquivos (qual vai em qual rede) e sugira horários de postagem (padrão: 12h, 18h e 21h, horário
   da Bahia), um corte por horário.

## 2. Corte de live/vídeo do Coringa
1. Sem link: `buscar` (lista primeiro as lives e depois os vídeos mais recentes dos canais do config;
   `buscar --termo "coringa ..."` busca no YouTube inteiro). Mostre título, duração, views; pergunte qual cortar (ou
   pegue a 1ª se ele já pediu pra ir direto).
2. `preparar LINK` (segundo plano). Em live do YouTube ele baixa **o replay do chat** e os comentários mais curtidos
   em paralelo com a transcrição, e usa isso pra achar os picos (na Twitch não dá: ele avisa e segue só com o áudio).
   Ao aparecer **PRONTO PRA ESCOLHER**, leia **só** o `candidatos.txt` indicado. Para a live inteira (mais lento), leia
   os `blocos/bloco_NN.txt`.
   Marcas no texto: `[ALTO +XdB]` grito/susto; `[CHAT xN]` o chat ficou N vezes mais rápido logo depois da fala
   (a plateia reagiu); `[CITADO Nx]` esse minuto foi citado nos comentários do vídeo. O cabeçalho de cada trecho
   mostra o ritmo do chat e quanto o trecho é "mais repetido" no YouTube. **Peso alto pra `[CHAT x3]`+ e `[CITADO]`.**
   Live longa (3 h+) com pressa: `preparar LINK --picos 12` transcreve só os 12 picos (minutos em vez de horas). Nesse
   modo não existe `blocos/`: se o Vini quiser a live inteira, rode sem `--picos`.
3. Escreva `momentos.json` na mesma pasta com uns 2 momentos a mais do que o pedido (formato abaixo), **com
   `comentarios` em todos** e `congela` onde tiver um pico engraçado.
4. `escolher NOME --manter N` (fica só com nota 85+; `--nota-min 75` baixa o corte se o Vini pedir) → `fazer NOME`
   (segundo plano) até **CORTES PRONTOS**. Se o `escolher` disser **NADA PRA FAZER**, ofereça outra live.

### Como escolher momentos (seja rigoroso)
Vale corte: história engraçada ou absurda contada por ele; surto, grito, susto, risada descontrolada; resposta
afiada ao chat; opinião forte/polêmica; momento com convidado/amigo famoso; valor alto, compra ou aposta; reação a
algo inesperado (vídeo, notícia, presente); falha engraçada em jogo; piada que fecha sozinha.
Jogue fora: o que precisa de contexto anterior; começo com enrolação ("então…", "tipo assim", "voltando…");
leitura de doação, propaganda, papo sobre a própria live; trecho com fala picada.
Nota 0–100: 90+ = para o dedo de qualquer um; **85 = mínimo pra entrar**; abaixo de 60 nem escreva. Não invente pra
encher. Chat explodindo (`[CHAT x3]`+) é sinal forte, mas o trecho ainda tem que fechar sozinho.
Use `tipo` sempre com um destes nomes (o `relatorio` agrupa por ele): `história`, `surto`, `resposta ao chat`,
`opinião`, `convidado`, `valor/compra`, `reação`, `falha em jogo`, `piada`.

### Regras de retenção (o script aplica parte; você decide o resto)
- **0–2 s decidem tudo.** O `inicio` é no máximo 1 s antes da 1ª frase forte. Nunca abra com contexto.
- **Gancho flash-forward** (`gancho`): se o pico (grito/revelação) vem depois de 5 s, marque 1,5–3 s desse pico; o
  vídeo abre com ele (zoom forte) e depois volta pro início. Use em quase todo corte.
- **Duração:** mire 20–40 s (completam mais). Até 60 s se a história segurar. Só passe de 61 s de propósito
  (TikTok só paga no programa de recompensas vídeo com mais de 1 min) e nunca com trecho morno.
- **Final em loop:** termine logo após a reação/conclusão, sem despedida. Melhor ainda se a última frase "encaixar" na
  primeira (o espectador revê sem perceber).
- **Uma ideia por vídeo.** Se tem duas, são dois cortes.
- O script já faz: corte seco de silêncio (mantém grito/risada), zoom alternado a cada corte, legenda de 1–3 palavras
  com a palavra falada em amarelo e números/destaques em verde, título fixo na zona segura, áudio em −14 LUFS,
  desfoque de logo/patrocinador/QR code fixo fora da câmera (`"desfocar_overlay": false` no config desliga; em
  gameplay o minimapa fixo pode ser desfocado junto) e as duas versões (tweet + `_ig` tela cheia;
  `"versao_ig": false` no config desliga).
- **Estilo do canal = "tweet"** (padrão do `fazer`, pro TikTok e Shorts): fundo branco, cabeçalho com logo
  (`marca/logo.png`), "VnZ Cortes" e @vnzcortes7, título em frase normal e o vídeo num cartão de cantos arredondados
  (câmera em cima, jogo embaixo, @ no topo do jogo, barra amarela de progresso). `fazer NOME --estilo classico` faz só
  a versão em tela cheia (e ela vai pras 3 redes). O `narrar` (curiosidades) continua tela cheia.

### Camada original: comentários do canal e congela (obrigatório pensar em todo corte)
- `comentarios`: **2 ou 3** textos curtos (até ~35 letras) com a **opinião do canal**, como um amigo comentando por
  cima: ironia, aviso do que vem, zoeira com a reação. Cada um aparece ~2 s numa caixa branca estilo meme, levemente
  torta, na base da câmera (longe da legenda e do título). `em` = o tempo da live, igual ao do `candidatos.txt`
  (ex.: `"01:12:08"`); o script leva pro tempo do vídeo editado.
  - Bons: "repara na cara dele 👀", "ele ainda não sabe o que vem", "o chat sabia 💀", "confia, espera 3 segundos",
    "isso foi caro hein", "ninguém avisou ele".
  - Ruins: repetir o que ele está falando, "olha isso", "kkkkk", narrar o óbvio, spoiler do final.
  - Espalhe: um nos primeiros 5 s (depois do gancho), outro antes do pico, um na reação. Não ponha durante o congela.
  - Pode ter 1 emoji no máximo; se aparecer quadradinho no lugar, tire o emoji.
- `congela` (opcional, 1 por corte no máximo): `{"em": "01:12:21", "texto": "o rosto de quem perdeu 40 mil",
  "dur": 1.0}`. No `em` o quadro congela por `dur` segundos (0,5–2,5), com zoom forte na câmera, flash branco e o
  texto grande amarelo; sem som (nada de música ou efeito sonoro com direitos autorais). Use no pico da reação
  (a cara de choque, o silêncio antes do grito), não em todo corte: só quando o congelamento for a piada.

### Títulos (texto no vídeo) e post
- `titulo`: até ~45 letras, cria curiosidade sem entregar o final. No estilo tweet ele aparece como frase normal
  (a 1ª letra maiúscula). Fórmulas que funcionam: "Coringa não acreditou no que o chat pediu",
  "Coringa contou o que aconteceu no avião", "Coringa gastou [VALOR] em…", "Ninguém esperava essa resposta do
  Coringa". Comece com "Coringa" na maioria (o nome dele é o que faz o fã parar), mas varie a fórmula: o `relatorio`
  compara nome / número / negação / pergunta / afirmação.
- **Checagem do gancho (faça em todo `titulo` antes de entregar; dê 0–5 e reescreva se tirar menos de 4):**
  1. **Tamanho:** 5 a 12 palavras.
  2. **Começa forte:** a parte que prende vem nas 3 primeiras palavras (nome do streamer, número, "Ninguém",
     "Nunca", "Ele não…"). Nada de abrir com "Então", "Olha", "Galera", "Gente", "Vocês viram".
  3. **Concreto:** tem um nome, número ou coisa específica ("primeiro carro", "40 mil", "Japão"),
     não algo vago ("isso aqui", "uma coisa").
  4. **Algo em jogo:** surpresa, perda, erro, exagero ou contraste ("perdeu tudo no último segundo").
  5. **Não entrega o final:** a pessoa precisa assistir pra saber o que aconteceu.
  Escreva 3 opções de gancho de fórmulas diferentes, dê a nota de cada uma e fique com a maior.
- `titulo_youtube`: frase normal com o nome no começo ("Coringa: …"), até 70 letras.
- `post` (legenda do TikTok e do Reels), regras:
  - **Os primeiros 125 caracteres decidem:** é só isso que aparece antes do "mais". A frase que puxa o clique
    ou o comentário tem que caber aí. Nunca comece repetindo o título do vídeo.
  - 1–2 frases + **uma pergunta só** no fim (um pedido por post: comentar OU salvar OU seguir, nunca os três).
  - Até 4 emojis a cada 100 letras. **Nenhum link** na legenda (o crédito com link fica no fim, depois das
    hashtags, e já vem pronto no `.txt`).
- `pergunta`: pergunta fácil de responder em uma palavra ou número (gera comentário). Diferente da do `post`.
- `hashtags`: `#coringa #loudcoringa #cortes` + **1 ou 2 do assunto** do corte (`#gta6`, `#japao`, `#carros`,
  `#humor`…). Nada de hashtag de trailer nem genérica tipo `#fyp`. Se faltar `#coringa`, o script põe.
- O `.txt` já fecha com "Segue o @vnzcortes7 pra mais cortes" e o crédito com link e minuto da live.
- `destaques`: palavras que ficam verdes na legenda (nomes, números, valores).

Formato de `momentos.json` (exemplo completo):
```json
[{
  "inicio": "01:12:03", "fim": "01:12:35", "nota": 90, "tipo": "valor/compra",
  "gancho": {"inicio": "01:12:21", "fim": "01:12:23"},
  "titulo": "Coringa não acreditou no preço do carro no Japão",
  "titulo_youtube": "Coringa: o preço desse carro no leilão do Japão chocou ele",
  "post": "Ele achou que ia ser barato… 😳 Você pagaria isso num carro?",
  "pergunta": "Qual carro você compraria no Japão?",
  "hashtags": "#coringa #loudcoringa #cortes #japao #carros",
  "destaques": ["Japão", "R34"],
  "comentarios": [
    {"em": "01:12:06", "texto": "ele tá confiante demais 👀"},
    {"em": "01:12:15", "texto": "ninguém avisou ele do preço"},
    {"em": "01:12:27", "texto": "o chat sabia 💀"}
  ],
  "congela": {"em": "01:12:22", "texto": "a carteira chorou", "dur": 1.0},
  "porque": "reação forte ao valor; chat x4 logo depois; fecha sozinho sem contexto"
}]
```
Obrigatórios: `inicio`, `fim`, `nota`, `titulo`. O resto é opcional, mas `comentarios`, `tipo`, `post`, `pergunta`
e `hashtags` devem vir sempre.

## 3. Curiosidade narrada (extra, só se o Vini pedir)
Formato antigo (da época do GTA 6). Precisa de material de gameplay em `~/vnz-cortes/material` (`material LINK` baixa
um vídeo; `material ARQUIVO` copia um seu). Os cortes de cena trocam a cada 2–3 s com zoom alternado.
1. Pesquise o fato na web (fontes confiáveis: Rockstar, Rockstar Newswire, imprensa de games). **Nunca invente**.
2. Escreva o roteiro em `~/vnz-cortes/trabalho/curiosidades/ROTEIRO.json` e rode `narrar ROTEIRO.json` (voz IA
   pt-BR) ou `narrar ROTEIRO.json --audio minha_voz.m4a` (só se o Vini mandar um áudio).

Estrutura do roteiro (60–110 palavras ≈ 25–45 s):
1. **Gancho (1ª frase, até 10 palavras)**: afirmação ou pergunta que gera "como assim?". Nada de "Fala galera".
2. **Promessa**: "e o terceiro é o mais absurdo".
3. **Fatos** curtos, um por frase, com número concreto quando der.
4. **Fecho em loop / CTA leve**: frase que puxa comentário ou reconecta com o gancho.

```json
{
  "titulo": "3 DETALHES DO GTA 6 QUE NINGUÉM PERCEBEU",
  "narracao": "Você reparou no reflexo da água em Vice City? ...",
  "post": "Qual desses você já tinha visto? 👀",
  "titulo_youtube": "GTA 6: 3 detalhes escondidos no mapa",
  "pergunta": "Qual detalhe te surpreendeu mais?",
  "hashtags": "#gta6 #gtavi #curiosidades",
  "destaques": ["reflexo", "Vice City"]
}
```
Opcional: `"voz"` (padrão `pt-BR-AntonioNeural`; alternativa `pt-BR-FranciscaNeural`), `"velocidade"` (`"+12%"`),
`"material"` (lista de arquivos da pasta material).

## 4. Métricas e `relatorio`
O `historico.csv` tem uma linha por corte com `tipo`, `nota`, `gancho` (fórmula do título + `flash` se teve
flash-forward), `comentarios` e `congela`, e colunas pras métricas que o Vini preenche (no app, aba Histórico):
`views_tiktok`, `views_shorts`, `views_reels`, `retencao_%`, `ig_taxa_pulo` (Instagram: taxa de pulo, menor é
melhor), `ig_compartilhamentos`, `tt_pct_completo` (TikTok: % que viu até o fim), `tt_origem_paravoce` (TikTok: %
das views vindas do Para Você; se cair, o vídeo foi tratado como repost), `yt_visualizado_vs_deslizado` (Shorts:
% que ficou em vez de deslizar), `yt_views_engajadas`.
`relatorio` dá a cada vídeo uma nota 0–100 (posição média em cada métrica preenchida) e mostra quais tipos de
momento, fórmulas de gancho, quantidade de comentários, congela e duração foram melhor. Precisa de 3+ vídeos com
métricas. Use o resultado pra escolher os próximos momentos e escrever os próximos títulos e comentários.

## Problemas comuns
- "NÃO DÁ PRA BAIXAR" / "AINDA ESTÁ AO VIVO": repita a mensagem e ofereça outra live (`buscar`).
- Erro de download: `instalar` (atualiza o baixador) e repita o comando.
- "FALTOU N corte(s)" no fim do `fazer`: o YouTube recusou o trecho (403, costuma ser passageiro). Os outros cortes já
  estão prontos. Espere uns minutos e rode só os que faltaram com o comando que ele mostra (`fazer NOME --so 3`).
  **Nunca** rode `fazer NOME` inteiro de novo: ele refaz os prontos com outro número (duplicados).
- Corte ruim: tire o momento do `momentos.json`, rode `escolher` e `fazer` de novo.
- Logo desfocado errado (ou faltou desfocar): o `fazer` mostra as áreas em "logos desfocados"; se estragou o vídeo,
  ponha `"desfocar_overlay": false` no config e rode `fazer` de novo.
- "aviso: não consegui baixar o chat": segue sem ele; rodar `preparar` de novo tenta outra vez.
- Legenda errando nomes: acrescente o nome em `"vocabulario"` no `~/vnz-cortes/config.json`; se continuar ruim, troque
  `"modelo_whisper"` para `"medium"` no mesmo arquivo (mais lento, mais preciso) e rode `fazer` de novo.
- PC lento: tudo roda no computador; live de 10 h leva bastante na transcrição. É normal.

## Regras do canal
- **Permissão de cortes do Coringa: ainda não confirmada.** A descrição do canal dele não fala de cortes (só de
  contato comercial: agencia@loud.gg). Até o Vini confirmar com ele ou com a LOUD, lembre disso quando ele for postar.
- O `.txt` sempre traz o crédito com link e minuto: mantenha no post. Desfocar logo de overlay não tira o crédito.
- Não poste nada sozinho: entregue os arquivos e o texto; quem posta é o Vini.
- Não use música nem efeito sonoro com direitos autorais no vídeo; se quiser música, adicione pelo próprio app na hora
  de postar (biblioteca do TikTok/Instagram/YouTube).
