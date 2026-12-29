---
name: vnz-cortes
description: Fábrica de cortes verticais (TikTok, Shorts e Reels) de lives, podcasts e vídeos de qualquer criador, focada em retenção e em sair como conteúdo original (gancho, título próprio, corte seco, legenda precisa, versão sem borda pro Instagram). Cada nicho é um preset do VNZ Clipper (canais, tom, regras, hashtags, crédito). Use quando o Vini pedir "faz os cortes de hoje", "corta essa live", "acha lives de [criador]", colar um link de live/vídeo pedindo cortes, pedir títulos, ganchos e legendas pros posts, ou perguntar o que está performando melhor.
---

# VNZ Cortes — cortes com retenção, de qualquer nicho

Quem é o criador, de onde vêm os vídeos, o tom dos textos, as fórmulas de título, os tipos de momento, as hashtags,
o crédito e o @ do canal vêm do **preset** do nicho (pasta `presets\` do VNZ Clipper; modelo comentado em
`presets\exemplos\modelo.yaml`, exemplo completo em `presets\exemplos\lives-coringa.yaml`). As regras aqui valem pra
todos os nichos; quando o preset diz outra coisa, **vale o preset**.
- O app e o modo automático passam o preset sozinhos (`--preset ARQUIVO.json` no `preparar` e no `buscar`). O
  `preparar` guarda uma cópia (`preset.json`) na pasta de trabalho e o `fazer` usa ela.
- Trabalhando à mão sem preset vale o `~/vnz-cortes/config.json` (campos `canais`, `marca`, `nome_canal`,
  `hashtags_padrao`, `vocabulario`, `credito`, `rodape`).

**Qualidade antes de volume:** se no dia não tiver momentos com a nota mínima do preset (padrão **85**), entregue
menos e diga por quê. Fale com o Vini em português do Brasil, simples e direto. Ele não é programador: nunca peça pra
ele editar código.

Você faz a parte criativa (escolher momentos, escrever gancho, título e legenda do post).
Os scripts fazem o resto (baixar, transcrever, ler o chat, cortar silêncio, montar o vertical, legenda animada,
desfocar logo de terceiros, normalizar áudio, salvar e registrar).

### O vídeo não para e não tem comentário por cima
O Vini pediu (22/12/2026) pra tirar as pausas no meio do vídeo (`congela`) e as caixas de comentário do canal
(`comentarios`). **Não escreva esses dois campos.** O script ignora os dois, mesmo em `momentos.json` antigo; só
voltam se o Vini pedir (`"comentarios_tela": true` e `"congela": true` no config).
TikTok, Instagram e YouTube podem recomendar menos o vídeo reaproveitado sem contribuição original. Sem os
comentários, essa parte depende do título, do gancho, do corte e do texto do post: capriche neles.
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
- `NN - TÍTULO.txt`: diz qual arquivo vai em qual rede + título do Shorts, legenda, pergunta pra fixar, hashtags,
  crédito e rodapé do preset;
- `NN - TÍTULO.json`: ficha do corte (fonte, trecho, nota, se foi feito à mão ou pelo modo automático e se já foi
  aprovado). Não apague: é ela que segura a postagem de um corte automático sem aprovação.

Mudar a pasta de saída: `pasta "CAMINHO"`. Tudo vai também pro `historico.csv` dessa pasta (uma linha por corte, com
colunas pras métricas; seção 4).

## 0. Instalar / atualizar
Windows: `powershell -ExecutionPolicy Bypass -File "$HOME\.claude\skills\vnz-cortes\instalar.ps1"`
Mac/Linux: `python3 ~/.claude/skills/vnz-cortes/scripts/vnz.py instalar`
Quando aparecer **TUDO PRONTO**, diga onde os vídeos vão ser salvos.

## 1. "Faz os cortes de hoje" (rotina diária)
1. `status` → quantos dos cortes de hoje já existem. Rode `relatorio` e leia o `historico.csv` (últimos 30 dias)
   pra **não repetir tema nem trecho** e repetir o tipo de momento e gancho que mais performou.
2. Complete o que falta com cortes (seção 2). Prefira tirar os cortes de 1–2 vídeos fortes e recentes dos canais do
   preset (muita view, chat agitado). Só use a seção 3 se o Vini pedir.
3. Só entra momento com a **nota mínima do preset**. Se não tiver, entregue menos e diga que o material estava morno.
4. No fim, liste os arquivos (qual vai em qual rede) e sugira horários de postagem (os do `config.yaml`), um corte
   por horário.

## 2. Corte de live/vídeo
1. Sem link: `buscar --preset ARQUIVO` (lista primeiro as lives e depois os vídeos mais recentes dos canais do
   preset; `buscar --termo "..."` busca no YouTube inteiro). Mostre título, duração, views; pergunte qual cortar (ou
   pegue a 1ª se ele já pediu pra ir direto).
2. `preparar LINK --preset ARQUIVO` (segundo plano). Em live do YouTube ele baixa **o replay do chat** e os
   comentários mais curtidos em paralelo com a transcrição, e usa isso pra achar os picos (na Twitch não dá: ele avisa
   e segue só com o áudio). Ao aparecer **PRONTO PRA ESCOLHER**, leia **só** o `candidatos.txt` indicado e o
   `preset.json` da mesma pasta (regras do nicho). Para o vídeo inteiro (mais lento), leia os `blocos/bloco_NN.txt`.
   Marcas no texto: `[ALTO +XdB]` grito/susto; `[CHAT xN]` o chat ficou N vezes mais rápido logo depois da fala
   (a plateia reagiu); `[CITADO Nx]` esse minuto foi citado nos comentários do vídeo. O cabeçalho de cada trecho
   mostra o ritmo do chat e quanto o trecho é "mais repetido" no YouTube. **Peso alto pra `[CHAT x3]`+ e `[CITADO]`.**
   Vídeo longo (3 h+) com pressa: `preparar LINK --picos 12` transcreve só os 12 picos (minutos em vez de horas).
   Preset com `tratamento: curto` (memes, clipes): use `curto LINK --preset ARQUIVO` no lugar do `preparar`. O vídeo
   vai inteiro: o momento é um só, de `00:00:00` até o fim, e você só escreve título, post, hashtags e nota (sem
   gancho nem congela; o `fazer` não corta silêncio, pra não estragar o timing da piada). Saída "NÃO SERVE: ..." =
   duração ou resolução fora do preset: pule o vídeo. Arquivo do PC também vale no lugar do link.
   Nesse modo não existe `blocos/`: se o Vini quiser o vídeo inteiro, rode sem `--picos`.
3. Escreva `momentos.json` na mesma pasta com uns 2 momentos a mais do que o pedido (formato abaixo).
4. `escolher NOME --manter N` (fica só com nota 85+; `--nota-min 75` baixa o corte se o Vini ou o preset pedir) →
   `fazer NOME` (segundo plano) até **CORTES PRONTOS**. Se o `escolher` disser **NADA PRA FAZER**, ofereça outro vídeo.

### Como escolher momentos (seja rigoroso)
Vale corte (o preset pode trocar ou completar a lista): história engraçada ou absurda; surto, grito, susto, risada
descontrolada; resposta afiada; opinião forte/polêmica; momento com convidado; valor alto, compra ou aposta; reação a
algo inesperado; falha engraçada; piada que fecha sozinha; frase de impacto que se sustenta sozinha (podcast).
Jogue fora: o que precisa de contexto anterior; começo com enrolação ("então…", "tipo assim", "voltando…");
leitura de doação, propaganda, papo sobre a própria live; trecho com fala picada.
Nota 0–100: 90+ = para o dedo de qualquer um; **85 = mínimo padrão**; abaixo de 60 nem escreva. Não invente pra
encher. Chat explodindo (`[CHAT x3]`+) é sinal forte, mas o trecho ainda tem que fechar sozinho.
Use `tipo` sempre com um dos `tipos` do preset (o `relatorio` agrupa por ele). Sem lista no preset: `história`,
`surto`, `resposta ao chat`, `opinião`, `convidado`, `valor/compra`, `reação`, `falha em jogo`, `piada`.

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
  desfoque de logo/patrocinador/QR code fixo fora da câmera (`"desfocar_overlay": false` desliga; em gameplay o
  minimapa fixo pode ser desfocado junto) e as duas versões (tweet + `_ig` tela cheia; `"versao_ig": false` desliga).
- **Estilo "tweet"** (padrão do `fazer`, pro TikTok e Shorts): fundo branco, cabeçalho com o logo do preset
  (`estilo.logo`; sem preset, `marca/logo.png`), nome do canal e @ do preset, título em frase normal e o vídeo num
  cartão de cantos arredondados (câmera em cima, conteúdo embaixo, @ no topo do conteúdo, barra amarela de
  progresso). O `narrar` (curiosidades) continua tela cheia.
- O layout vem do preset (`estilo.layout`): `tweet`, `classico` (câmera em cima, jogo embaixo), `tela_cheia`,
  `desfocado` (o vídeo inteiro sobre ele mesmo desfocado), `template` (o vídeo inteiro sobre uma imagem) ou `preto`
  (de ponta a ponta, laterais cortadas até 4:3, no fundo preto). `marca_dagua_canto: video_baixo_esquerda` põe a
  imagem da marca d'água no canto de baixo à esquerda do vídeo (desfocado, template e preto).
  `fazer NOME --estilo X` vale mais que o preset. Só o `tweet` faz também o `_ig.mp4`; os outros vão pras 3 redes.
- O preset também liga e desliga legenda, título na tela, corte seco (`cortar_silencio`), volume normalizado e a
  marca d'água (texto ou imagem no canto). A capa sai sozinha (`capa: auto` = o quadro mais nítido do começo) e
  vai pra ficha como `capa_ms`.

### Títulos (texto no vídeo) e post
- `titulo`: até ~45 letras, cria curiosidade sem entregar o final. Aparece como frase normal (a 1ª letra maiúscula).
  As fórmulas de cada nicho ficam nas `regras` do preset (ex.: começar pelo nome do criador). Varie a fórmula: o
  `relatorio` compara nome / número / negação / pergunta / afirmação.
- **Checagem do gancho (faça em todo `titulo` antes de entregar; dê 0–5 e reescreva se tirar menos de 4):**
  1. **Tamanho:** 5 a 12 palavras.
  2. **Começa forte:** a parte que prende vem nas 3 primeiras palavras (nome do criador, número, "Ninguém",
     "Nunca", "Ele não…"). Nada de abrir com "Então", "Olha", "Galera", "Gente", "Vocês viram".
  3. **Concreto:** tem um nome, número ou coisa específica ("primeiro carro", "40 mil", "Japão"),
     não algo vago ("isso aqui", "uma coisa").
  4. **Algo em jogo:** surpresa, perda, erro, exagero ou contraste ("perdeu tudo no último segundo").
  5. **Não entrega o final:** a pessoa precisa assistir pra saber o que aconteceu.
  Escreva 3 opções de gancho de fórmulas diferentes, dê a nota de cada uma e fique com a maior.
- `titulo_youtube`: frase normal, até 70 letras (o preset pode dar a fórmula).
- `post` (legenda do TikTok e do Reels), no `tom` do preset:
  - **Os primeiros 125 caracteres decidem:** é só isso que aparece antes do "mais". A frase que puxa o clique
    ou o comentário tem que caber aí. Nunca comece repetindo o título do vídeo.
  - 1–2 frases + **uma pergunta só** no fim (um pedido por post: comentar OU salvar OU seguir, nunca os três).
  - Até 4 emojis a cada 100 letras. **Nenhum link** na legenda (o crédito com link fica no fim, depois das
    hashtags, e já vem pronto no `.txt`).
- `pergunta`: pergunta fácil de responder em uma palavra ou número (gera comentário). Diferente da do `post`.
- `hashtags`: **1 ou 2 do assunto** do corte (`#japao`, `#carros`, `#humor`…). As `hashtags_base` do preset entram
  sozinhas na frente. Nada de hashtag de trailer nem genérica tipo `#fyp`.
- O `.txt` já fecha com o crédito (com link e minuto) e o rodapé do preset.
- `destaques`: palavras que ficam verdes na legenda (nomes, números, valores). **Escreva com a grafia certa**, mesmo
  que o `candidatos.txt` traga errado ("Vespec" → "V-Spec"): o script usa essa lista pra acertar os nomes na legenda.

Formato de `momentos.json` (exemplo completo):
```json
[{
  "inicio": "01:12:03", "fim": "01:12:35", "nota": 90, "tipo": "valor/compra",
  "gancho": {"inicio": "01:12:21", "fim": "01:12:23"},
  "titulo": "Ele não acreditou no preço do carro no Japão",
  "titulo_youtube": "O preço desse carro no leilão do Japão chocou ele",
  "post": "Ele achou que ia ser barato… 😳 Você pagaria isso num carro?",
  "pergunta": "Qual carro você compraria no Japão?",
  "hashtags": "#japao #carros",
  "destaques": ["Japão", "R34"],
  "porque": "reação forte ao valor; chat x4 logo depois; fecha sozinho sem contexto"
}]
```
Obrigatórios: `inicio`, `fim`, `nota`, `titulo`. O resto é opcional, mas `tipo`, `post`, `pergunta` e
`hashtags` devem vir sempre.

## 3. Curiosidade narrada (extra, só se o Vini pedir)
Precisa de material de vídeo em `~/vnz-cortes/material` (`material LINK` baixa um vídeo; `material ARQUIVO` copia um
seu). Os cortes de cena trocam a cada 2–3 s com zoom alternado.
1. Pesquise o fato na web (fontes confiáveis). **Nunca invente**.
2. Escreva o roteiro em `~/vnz-cortes/trabalho/curiosidades/ROTEIRO.json` e rode `narrar ROTEIRO.json` (voz IA
   pt-BR) ou `narrar ROTEIRO.json --audio minha_voz.m4a` (só se o Vini mandar um áudio).

Estrutura do roteiro (60–110 palavras ≈ 25–45 s):
1. **Gancho (1ª frase, até 10 palavras)**: afirmação ou pergunta que gera "como assim?". Nada de "Fala galera".
2. **Promessa**: "e o terceiro é o mais absurdo".
3. **Fatos** curtos, um por frase, com número concreto quando der.
4. **Fecho em loop / CTA leve**: frase que puxa comentário ou reconecta com o gancho.

```json
{
  "titulo": "3 DETALHES DO MAPA QUE NINGUÉM PERCEBEU",
  "narracao": "Você reparou no reflexo da água na cidade? ...",
  "post": "Qual desses você já tinha visto? 👀",
  "titulo_youtube": "3 detalhes escondidos no mapa",
  "pergunta": "Qual detalhe te surpreendeu mais?",
  "hashtags": "#games #curiosidades",
  "credito": "🎮 Imagens: (de quem são as imagens)",
  "destaques": ["reflexo"]
}
```
Opcional: `"voz"` (padrão `pt-BR-AntonioNeural`; alternativa `pt-BR-FranciscaNeural`), `"velocidade"` (`"+12%"`),
`"material"` (lista de arquivos da pasta material).

## 4. Métricas e `relatorio`
O `historico.csv` tem uma linha por corte com `tipo`, `nota`, `gancho` (fórmula do título + `flash` se teve
flash-forward), `comentarios` e `congela` (só nos vídeos antigos), e colunas pras métricas que o Vini preenche (no app, aba Histórico):
`views_tiktok`, `views_shorts`, `views_reels`, `retencao_%`, `ig_taxa_pulo` (Instagram: taxa de pulo, menor é
melhor), `ig_compartilhamentos`, `tt_pct_completo` (TikTok: % que viu até o fim), `tt_origem_paravoce` (TikTok: %
das views vindas do Para Você; se cair, o vídeo foi tratado como repost), `yt_visualizado_vs_deslizado` (Shorts:
% que ficou em vez de deslizar), `yt_views_engajadas`.
`relatorio` dá a cada vídeo uma nota 0–100 (posição média em cada métrica preenchida) e mostra quais tipos de
momento, fórmulas de gancho, quantidade de comentários, congela e duração foram melhor. Precisa de 3+ vídeos com
métricas. Use o resultado pra escolher os próximos momentos e escrever os próximos títulos.

## Problemas comuns
- "NÃO DÁ PRA BAIXAR" / "AINDA ESTÁ AO VIVO": repita a mensagem e ofereça outro vídeo (`buscar`).
- Erro de download: `instalar` (atualiza o baixador) e repita o comando.
- "FALTOU N corte(s)" no fim do `fazer`: o YouTube recusou o trecho (403, costuma ser passageiro). Os outros cortes já
  estão prontos. Espere uns minutos e rode só os que faltaram com o comando que ele mostra (`fazer NOME --so 3`).
  **Nunca** rode `fazer NOME` inteiro de novo: ele refaz os prontos com outro número (duplicados).
- Corte ruim: tire o momento do `momentos.json`, rode `escolher` e `fazer` de novo.
- Logo desfocado errado (ou faltou desfocar): o `fazer` mostra as áreas em "logos desfocados"; se estragou o vídeo,
  ponha `"desfocar_overlay": false` no config e rode `fazer` de novo.
- "aviso: não consegui baixar o chat": segue sem ele; rodar `preparar` de novo tenta outra vez.
- Legenda errando nomes: acrescente o nome no `vocabulario` do preset; a legenda do vídeo usa o `"modelo_legenda"`
  (`large-v3-turbo`) e a busca de momentos o `"modelo_whisper"` (padrão `small`; com placa NVIDIA use
  `large-v3-turbo` nos dois, é até mais rápido). Se ainda errar, tente `"modelo_legenda": "large-v3"` (mais lento) e
  rode `fazer` de novo.
- Lento: com placa NVIDIA a transcrição roda nela (`"whisper_dispositivo": "auto"` no config). Se aparecer "placa de
  vídeo sem CUDA", rode `instalar`, que põe as bibliotecas e religa a placa. Sem placa, live de 10 h demora mesmo.

## Regras
- **Direitos:** cortar e postar conteúdo de outra pessoa sem permissão pode dar strike e derrubar a conta; crédito na
  legenda não dá direito de uso. Lembre o Vini disso quando o nicho não tiver permissão confirmada (o preset pode
  anotar isso nas `regras`).
- O `.txt` sempre traz o crédito com link e minuto: mantenha no post. Desfocar logo de overlay não tira o crédito.
- Trabalhando à mão (nesta skill), não poste nada sozinho: entregue os arquivos e o texto. A postagem automática é do
  VNZ Clipper, seguindo o preset.
- Não use música nem efeito sonoro com direitos autorais no vídeo; se quiser música, adicione pelo próprio app na hora
  de postar (biblioteca do TikTok/Instagram/YouTube).
