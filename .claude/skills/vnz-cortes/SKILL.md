---
name: vnz-cortes
description: Fábrica de cortes verticais de reação de streamer do canal VNZ Cortes (@vnzcortes7 no TikTok, Shorts e Reels), focada em retenção, com GTA 6 como tema principal. Use quando o Vini pedir "faz os cortes de hoje", "corta essa live", "acha lives de GTA 6", colar um link de live/vídeo pedindo cortes, ou pedir títulos, ganchos e legendas pros posts.
---

# VNZ Cortes — cortes de reação de streamer com retenção

Canal: **@vnzcortes7** (mesmo @ no TikTok, Instagram e YouTube). O canal posta cortes de lives, podcasts,
entrevistas e games, com momentos virais e reações. **Foco: reação de streamer**, tema principal GTA 6
(mude o tema padrão da busca em `~/vnz-cortes/config.json`, campo `"tema"`).
Meta: **3 vídeos por dia**, prontos pra postar pelo computador (TikTok Studio, YouTube Studio, Meta Business Suite).
Fale com o Vini em português do Brasil, simples e direto. Ele não é programador: nunca peça pra ele editar código.

Você faz a parte criativa (escolher momentos, escrever gancho, título, roteiro e legenda). Os scripts fazem o resto
(baixar, transcrever, cortar silêncio, montar o vertical, legenda animada, normalizar áudio, salvar e registrar).

## Comando único

Todo comando roda pelo atalho (criado pelo instalador):
- Windows (PowerShell): `& "$HOME\vnz-cortes\vnz.cmd" COMANDO`
- Mac/Linux: `~/vnz-cortes/vnz COMANDO`

Se o atalho não existir, instale (seção 0). Não crie ambiente Python nem instale pacote na mão.
Passos longos (`preparar`, `fazer`, `narrar`): rode **em segundo plano** (Bash com `run_in_background`) e acompanhe a
saída. Se cair por tempo, rode o mesmo comando de novo: nada recomeça do zero (áudio e transcrição ficam salvos).

Saída: `pasta_saida\AAAA-MM-DD\NN - TÍTULO.mp4` + `.txt` (título do Shorts, legenda TikTok/Reels, pergunta pra fixar,
hashtags, crédito). Pasta padrão no Windows: `D:\Criada por mim\Work\GTA 6 Curiosidades`. Mudar: `pasta "CAMINHO"`.
Tudo vai também pro `historico.csv` dessa pasta (uma linha por vídeo, com colunas vazias pras views/retenção).

## 0. Instalar / atualizar
Windows: `powershell -ExecutionPolicy Bypass -File "$HOME\.claude\skills\vnz-cortes\instalar.ps1"`
Mac/Linux: `python3 ~/.claude/skills/vnz-cortes/scripts/vnz.py instalar`
Quando aparecer **TUDO PRONTO**, diga onde os vídeos vão ser salvos.

## 1. "Faz os cortes de hoje" (rotina diária)
1. `status` → quantos dos 3 de hoje já existem. Leia `historico.csv` (últimos 30 dias) pra **não repetir tema nem
   trecho**, e veja quais linhas têm views preenchidas: repita o formato/tipo de gancho que mais performou.
2. Complete o que falta pra 3 com cortes de reação (seção 2). Prefira tirar os 3 de 1–2 lives fortes do dia
   (lives de GTA 6 bombando > lives mornas). Só use a seção 3 se o Vini pedir.
3. No fim, liste os arquivos e sugira horários de postagem (padrão: 12h, 18h e 21h, horário da Bahia), um vídeo por
   horário, o mesmo vídeo nas 3 redes.

## 2. Corte de live/vídeo de streamer
1. Sem link: `buscar` (ou `buscar --termo "gta 6 trailer reação"`). Mostre título, canal, duração, views; pergunte
   qual cortar (ou pegue a 1ª se ele já pediu pra ir direto).
2. `preparar LINK` (segundo plano). Ao aparecer **PRONTO PRA ESCOLHER**, leia **só** o `candidatos.txt` indicado.
   Para a live inteira (mais lento), leia os `blocos/bloco_NN.txt`.
3. Escreva `momentos.json` na mesma pasta com uns 2 momentos a mais do que o pedido (formato abaixo).
4. `escolher NOME --manter N` → `fazer NOME` (segundo plano) até **CORTES PRONTOS**.

### Como escolher momentos (seja rigoroso)
Vale corte: primeira reação a algo do jogo; detalhe/descoberta que ninguém viu; surto, grito, susto; falha ou bug
engraçado; opinião forte/polêmica; teoria ou vazamento explicado de forma curta; piada que fecha sozinha.
Jogue fora: o que precisa de contexto anterior; começo com enrolação ("então…", "tipo assim", "voltando…");
leitura de doação, propaganda, papo sobre a própria live; trecho com fala picada.
Nota 0–100: 90+ = para o dedo de qualquer um; abaixo de 60 nem escreva. Não invente pra encher.

### Regras de retenção (o script aplica parte; você decide o resto)
- **0–2 s decidem tudo.** O `inicio` é no máximo 1 s antes da 1ª frase forte. Nunca abra com contexto.
- **Gancho flash-forward** (`gancho`): se o pico (grito/revelação) vem depois de 5 s, marque 1,5–3 s desse pico; o
  vídeo abre com ele (zoom forte) e depois volta pro início. Use em quase todo corte de reação.
- **Duração:** mire 20–40 s (completam mais). Até 60 s se a história segurar. Só passe de 61 s de propósito
  (TikTok só paga no programa de recompensas vídeo com mais de 1 min) e nunca com trecho morno.
- **Final em loop:** termine logo após a reação/conclusão, sem despedida. Melhor ainda se a última frase "encaixar" na
  primeira (o espectador revê sem perceber).
- **Uma ideia por vídeo.** Se tem duas, são dois cortes.
- O script já faz: corte seco de silêncio (mantém grito/risada), zoom alternado a cada corte, legenda de 1–3 palavras
  com a palavra falada em amarelo e números/destaques em verde, título fixo na zona segura, áudio em −14 LUFS.
- **Estilo do canal = "tweet"** (padrão do `fazer`): fundo branco, cabeçalho com logo (`marca/logo.png`), "VnZ Cortes"
  e @vnzcortes7, título em frase normal (não caixa alta) e o vídeo num cartão de cantos arredondados (câmera em cima,
  jogo embaixo, @ no topo do jogo, barra amarela de progresso). `fazer NOME --estilo classico` volta pro tela cheia;
  pra mudar o padrão, `"estilo"` no `~/vnz-cortes/config.json`. O `narrar` (curiosidades) continua tela cheia.

### Títulos (texto no vídeo) e post
- `titulo`: até ~45 letras, cria curiosidade sem entregar o final. No estilo tweet ele aparece como frase normal
  (a 1ª letra maiúscula), igual um tweet: "Ele não acreditou no valor do primeiro banco". Fórmulas que funcionam:
  "ELE NÃO ESPERAVA ISSO NO GTA 6", "NINGUÉM VIU ESSE DETALHE NO TRAILER", "[STREAMER] SURTOU COM…",
  "ISSO MUDA TUDO NO GTA 6", "O ERRO QUE A ROCKSTAR DEIXOU…". Use nome do streamer quando ele é conhecido.
- **Checagem do gancho (faça em todo `titulo` antes de entregar; dê 0–5 e reescreva se tirar menos de 4):**
  1. **Tamanho:** 5 a 12 palavras.
  2. **Começa forte:** a parte que prende vem nas 3 primeiras palavras (nome do streamer, número, "Ninguém",
     "Nunca", "Ele não…"). Nada de abrir com "Então", "Olha", "Galera", "Gente", "Vocês viram".
  3. **Concreto:** tem um nome, número ou coisa específica ("primeiro banco", "40 segundos", "Vice City"),
     não algo vago ("isso aqui", "uma coisa").
  4. **Algo em jogo:** surpresa, perda, erro, exagero ou contraste ("perdeu o som bem na estreia").
  5. **Não entrega o final:** a pessoa precisa assistir pra saber o que aconteceu.
  Escreva 3 opções de gancho de fórmulas diferentes, dê a nota de cada uma e fique com a maior.
- `titulo_youtube`: frase normal com a palavra-chave no começo ("GTA 6: …"), até 70 letras.
- `post` (legenda do TikTok e do Reels), regras:
  - **Os primeiros 125 caracteres decidem:** é só isso que aparece antes do "mais". A frase que puxa o clique
    ou o comentário tem que caber aí. Nunca comece repetindo o título do vídeo.
  - 1–2 frases + **uma pergunta só** no fim (um pedido por post: comentar OU salvar OU seguir, nunca os três).
  - Até 4 emojis a cada 100 letras. **Nenhum link** na legenda (o crédito com link fica no fim, depois das
    hashtags, e já vem pronto no `.txt`).
- `pergunta`: pergunta fácil de responder em uma palavra ou número (gera comentário). Diferente da do `post`.
- `hashtags`: **4–5** (mais que isso não ajuda e parece spam). Em GTA 6, sempre `#gta6`; ex.:
  `#gta6 #gtavi #cortes #nomedostreamer`. Inclua o nome do streamer como hashtag (quem segue o streamer procura
  por ele).
- O `.txt` já fecha com "Segue o @vnzcortes7 pra mais cortes" e o crédito com link e minuto da live.
- `destaques`: palavras que ficam verdes na legenda (nomes, números, "Vice City").

Formato de `momentos.json`:
```json
[{
  "inicio": "01:12:03", "fim": "01:12:35", "nota": 88, "tipo": "primeira reação",
  "gancho": {"inicio": "01:12:21", "fim": "01:12:23"},
  "titulo": "ELE NÃO ACREDITOU NO TAMANHO DO MAPA",
  "titulo_youtube": "GTA 6: o tamanho do mapa deixou ele sem palavras",
  "post": "O mapa do GTA 6 é MAIOR do que a gente imaginava 😳 Você jogaria tudo?",
  "pergunta": "Quanto tempo você acha que leva pra atravessar o mapa?",
  "hashtags": "#gta6 #gtavi #gta6trailer #cortes #streamer",
  "destaques": ["mapa", "Vice City"],
  "porque": "grita ao ver o mapa; fecha sozinho sem contexto"
}]
```

## 3. Curiosidade narrada (extra, só se o Vini pedir)
Precisa de material de gameplay/trailer em `~/vnz-cortes/material` (`material LINK` baixa um vídeo; `material ARQUIVO`
copia um seu). Os cortes de cena trocam a cada 2–3 s com zoom alternado.
1. Pesquise o fato na web (fontes confiáveis: Rockstar, Rockstar Newswire, imprensa de games). **Nunca invente**;
   se for rumor/vazamento, diga "segundo vazamentos" na narração.
2. Escreva o roteiro em `~/vnz-cortes/trabalho/curiosidades/ROTEIRO.json` e rode `narrar ROTEIRO.json` (voz IA
   pt-BR) ou `narrar ROTEIRO.json --audio minha_voz.m4a` (o Vini grava; a legenda sai da voz dele).

Estrutura do roteiro (60–110 palavras ≈ 25–45 s):
1. **Gancho (1ª frase, até 10 palavras)**: afirmação ou pergunta que gera "como assim?". Nada de "Fala galera".
2. **Promessa**: "e o terceiro é o mais absurdo".
3. **Fatos** curtos, um por frase, com número concreto quando der.
4. **Fecho em loop / CTA leve**: frase que puxa comentário ou reconecta com o gancho.

```json
{
  "titulo": "3 DETALHES DO GTA 6 QUE NINGUÉM PERCEBEU",
  "narracao": "Você viu o reflexo na água do trailer do GTA 6? ...",
  "post": "Qual desses você já tinha visto? 👀",
  "titulo_youtube": "GTA 6: 3 detalhes escondidos no trailer",
  "pergunta": "Qual detalhe te surpreendeu mais?",
  "hashtags": "#gta6 #gtavi #curiosidades #rockstargames",
  "destaques": ["reflexo", "Vice City"]
}
```
Opcional: `"voz"` (padrão `pt-BR-AntonioNeural`; alternativa `pt-BR-FranciscaNeural`), `"velocidade"` (`"+12%"`),
`"material"` (lista de arquivos da pasta material).

## Problemas comuns
- "NÃO DÁ PRA BAIXAR" / "AINDA ESTÁ AO VIVO": repita a mensagem e ofereça outra live (`buscar`).
- Erro de download: `instalar` (atualiza o baixador) e repita o comando.
- Corte ruim: tire o momento do `momentos.json`, rode `escolher` e `fazer` de novo.
- Legenda errando nomes: acrescente o nome em `"vocabulario"` no `~/vnz-cortes/config.json`; se continuar ruim, troque
  `"modelo_whisper"` para `"medium"` no mesmo arquivo (mais lento, mais preciso) e rode `fazer` de novo.
- PC lento: tudo roda no computador; live de 3 h pode levar bastante na transcrição. É normal.

## Regras do canal
- Corte só de streamers que liberam cortes; o `.txt` já traz o crédito com link e minuto: mantenha no post.
- Não poste nada sozinho: entregue os arquivos e o texto; quem posta é o Vini.
- Não use música com direitos autorais no vídeo; se quiser música, adicione pelo próprio app na hora de postar
  (biblioteca do TikTok/Instagram/YouTube).
