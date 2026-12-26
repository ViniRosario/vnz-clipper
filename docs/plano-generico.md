# Plano: de "cortes do Coringa" para clipper genérico com presets

Status: aprovado em 2026-12-25. Feito: etapas 1 (motor de presets), 2 (textos e IA do preset), 3 (fontes e fila),
4 (tratamento curto), 5 (estilo por preset), 6 (publicação por preset e padrão automático), 7 (operação contínua)
8 (telas do app) e 9 (validação: testes ponta a ponta dos três tipos e rodada real com `--simular`; o post de teste
ficou pronto como `vnz_postador teste` e espera uma conta de teste conectada no Buffer).

## 1. Diagnóstico do projeto atual

### O que está preso ao Coringa (sai do código e vira preset)

| Onde | O que |
|---|---|
| `.claude/skills/vnz-cortes/SKILL.md` | O texto inteiro de "como escolher momentos", "títulos", tipos de momento (`surto`, `resposta ao chat`...), fórmulas "Coringa não acreditou...", hashtags `#coringa #loudcoringa`, regra da permissão. Esse arquivo é mandado inteiro pro Claude como "regras do canal". |
| `app/backend/escolha_ia.py` | Instrução fixa: "estilo tweet", "hashtags começando por #coringa", "nota 85 ou mais", "CANDIDATOS DA LIVE". |
| `scripts/vnz.py` (skill) | `CANAIS_PADRAO` (@LOUDCoringa, twitch/coringa), `PASTA_PADRAO` ("GTA 6 Curiosidades"), `marca` @vnzcortes7, `nome_canal`, `hashtags_padrao`, `vocabulario` ("Coringa, LOUD, GTA, Free Fire"), `buscar` com termo padrão "coringa", `texto_post` com `#coringa` obrigatória e "Segue o @vnzcortes7", `tipo_gancho` que reconhece "coringa/loud", `GTA 6` tratado em `quebrar_titulo` e `frase`, crédito "Rockstar Games" no `narrar`. |
| `vnz.py` layout | Estilo "tweet" com câmera em cima e jogo embaixo (`CAM_H`, `JOGO_H`): pensado pra streamer com facecam. Não serve pra meme nem podcast. |
| `clipper/config.py` e `config.example.yaml` | `canais` do Coringa no `PADRAO`, `tema` "gta 6", um único conjunto de regras pra tudo. |
| `clipper/buscar.py` | Só sabe ler canal do YouTube (abas `/streams` e `/videos`) e clipes da Twitch. Duração mínima de 180 s (corta qualquer meme). Filtro de "videoclipe/trailer". |
| `clipper/escolher.py` | `PEDIR = {"live": 5, "video": 3, "clipe": 1}` e `DUR_CORTE = (8, 180)` fixos; sempre passa por "transcrever + picos + Claude". |
| `postador/` | Uma conta por rede (um canal do Buffer de cada); `BAHIA` fixo como fuso; rodapé "Segue o @vnzcortes7". |
| `app/frontend` | "Lives e vídeos do Coringa", estilo "Tweet (do canal)". |
| `docs/privacidade.html` | Cita o canal VNZ Cortes (isso pode continuar: é o dono do app). |

### O que dá pra reaproveitar (quase tudo da parte pesada)

- **Edição** (`vnz.py`): download só do trecho com tentativas, transcrição com faster-whisper (GPU), legenda palavra a palavra com destaques, corte seco de silêncio, zoom alternado, gancho flash-forward, desfoque de logo de terceiros, `loudnorm` -14 LUFS, versão `_ig` sem borda. Isso é genérico; só os valores padrão são do canal.
- **Detecção de picos** (`preparar`): volume, ritmo da fala, palavras de surto, chat do replay, comentários com minutagem, heatmap "mais repetidos". Serve pra live e podcast de qualquer pessoa.
- **Banco SQLite** (`clipper/banco.py`): deduplicação de trecho (margem de 20 s), reserva de momentos, falhas com limite de 3 tentativas.
- **Fila por etapas** (`clipper/auto.py`): BUSCAR → ESCOLHER → EDITAR → POSTAR, cada uma isolada, log diário, trava entre programas.
- **Ficha `.json` + `.txt`** e a regra "pendente não posta".
- **Postador**: cliente do Buffer (upload, agendar, ver status), interface `postar(corte, agendar_para=None)`, planejador de horários com espaçamento, variação de minuto, limite por dia, validade.
- **App**: tarefas em segundo plano, aprovação, histórico com métricas, abas de postagem.
- **Testes**: 13 arquivos, com redes de mentira.

## 2. Arquitetura proposta

Mesma stack (Python, FastAPI, SQLite, ffmpeg, faster-whisper, yt-dlp, Claude Code `claude -p`, Buffer). Muda a
organização: o conteúdo sai do código e entra em **presets**.

```
config.yaml                 global: modo, fuso, pasta, limpeza, alertas
presets/                    um arquivo por nicho (criar nicho = criar arquivo ou usar a tela do app)
  lives-coringa.yaml        o que existe hoje, migrado, pra não perder nada
  memes.yaml
  podcasts.yaml
clipper/
  presets.py                lê e valida presets (motor de presets)
  fontes/                   adaptadores de entrada, todos devolvem "itens" iguais
    canal.py                canal do YouTube (lives + vídeos) e clipes da Twitch (o buscar.py de hoje)
    links.py                lista de links diretos (VOD, vídeo, post)
    pasta.py                pasta local monitorada (arquivos novos entram sozinhos)
  fila.py                   fila persistente: cada item anda por etapas, com tentativas e próxima tentativa
  tratar_longo.py           live/podcast: picos + transcrição + Claude escolhe os momentos (o escolher.py de hoje)
  tratar_curto.py           meme/clipe: valida duração e qualidade, mantém o timing, só adapta o formato
  metadados.py              monta o pedido ao Claude com o tom e as regras do preset, por rede
  editar.py                 chama o motor de edição com o estilo do preset
  publicar.py               agenda por conta/rede respeitando cadência, espaçamento e limite de requisição
  limpeza.py                apaga temporários e, depois de publicado, os vídeos antigos
  alertas.py                status no app + notificação do Windows (+ webhook opcional)
  worker.py                 uma "volta" da fila; o Agendador do Windows chama a cada N minutos
.claude/skills/vnz-cortes/  motor de edição (vnz.py), agora recebendo o estilo por arquivo
postador/                   redes continuam com postar(corte, agendar_para=None); ganha "conta"
app/                        telas novas: Presets, Fila (por etapa), Aprovação por preset, Alertas
```

### Como fica um preset (exemplo)

```yaml
nome: memes
ativo: true
fontes:
  - pasta: "D:\\Memes\\entrada"            # arquivo novo aqui entra sozinho
  - links: ["https://..."]
tratamento: curto                        # curto = mantém o timing; longo = acha os melhores momentos
duracao: {min: 4, max: 90}
cortes_por_dia: 4
nota_minima: 70                          # só no longo
estilo:
  layout: desfocado                      # tweet | tela_cheia | desfocado | template
  template: null                         # imagem de fundo/moldura, se layout: template
  legenda: on
  titulo_na_tela: on
  cortar_silencio: off                   # meme não perde o timing
  normalizar_audio: on
  marca_dagua: "@meucanal"               # vazio = sem
  versao_ig: on
texto:
  tom: "engraçado e casual, gíria leve, nada de explicar a piada"
  regras: "título até 40 letras; 1 pergunta no fim; sem link"
  hashtags_base: "#memes #humor"
  credito: "Créditos: {canal}"           # {canal}, {link}, {minuto}
  idioma: pt
publicacao:
  conta: memes                           # aponta pra canais do Buffer no .env (BUFFER_CANAL_MEMES_TIKTOK...)
  redes: [tiktok, instagram, youtube]
  horarios: "11:00,15:00,19:00,22:00"
  posts_por_dia: 4
  intervalo_h: 2
  auto_publish: true                     # false = modo revisão: fica na fila de aprovação só esse preset
```

Tudo que não estiver no preset herda de um padrão. O `lives-coringa.yaml` recebe as regras que hoje estão na
SKILL.md, então o canal atual continua igual.

### Pipeline (fila contínua)

Cada item (vídeo de fonte) e cada corte guardam etapa, tentativas e `proxima_tentativa`:

```
ingerido → analisado → escolhido → renderizado → [revisão] → agendado → publicado → limpo
                                              ↘ falhou (depois de 3 tentativas, com o motivo)
```

- **Deduplicação**: id da URL (como hoje) + hash do arquivo para fonte local + margem de trecho já usado. Um corte
  nunca é agendado duas vezes na mesma conta/rede (registro por conta+rede).
- **Erro temporário** (429, rede caiu, YouTube "not a bot", Buffer processando): tenta de novo com espera crescente
  (5 min, 30 min, 2 h). Erro definitivo (vídeo privado, idade): marca e segue.
- **Um preset com problema não para os outros.**
- **Worker**: o Agendador do Windows roda `python -m clipper.worker` a cada 15–30 min (com trava). É mais robusto
  que um programa ligado o tempo todo: se travar ou o PC reiniciar, a próxima volta continua de onde parou.
- **Capa**: escolhe o quadro com rosto/maior nitidez perto do gancho e manda o `thumbnailOffset` pro Buffer.
- **Limpeza**: trabalho (áudio, trechos) apagado assim que o corte fica pronto; vídeo final apagado N dias depois
  de publicado (o Buffer/rede já têm a cópia); limite de espaço em disco com aviso.

## 3. O que depende de você (configuração manual)

**Obrigatório**
1. **Buffer**: chave da API no `.env` (já existe) e cada conta conectada como canal no Buffer. Para contas separadas
   por nicho, cada uma é um canal a mais. O plano grátis tem poucos canais e poucos posts na fila por canal (hoje o
   código conta com 10): com vários nichos, quase certo que precisa do plano pago. Confira os limites atuais no site.
2. **Instagram**: conta profissional (criador ou empresa) conectada no Buffer. **TikTok**: via Buffer posta sozinho,
   mas não dá pra pôr som da biblioteca do TikTok pela API.
3. **Claude Code instalado e logado** neste PC (é ele que escolhe os momentos e escreve títulos). Usa os limites da
   sua assinatura; com muitos presets e o worker rodando o dia inteiro, pode bater limite. Alternativa: chave da API
   da Anthropic no `.env` (paga por uso).
4. **PC ligado** para buscar, escolher e editar (editar vídeo é pesado). Depois de agendado no Buffer, o post sai
   com o PC desligado.
5. Pastas das fontes locais e a `PASTA_CORTES` (já existe).

**Se quiser postar sem o Buffer** (não recomendo agora): YouTube Data API (OAuth, cota diária que dá poucos uploads
por dia, e app não verificado só posta privado), TikTok Content Posting API (precisa de auditoria; antes dela só
posta privado) e Instagram Graph API (app na Meta com revisão). A arquitetura deixa isso plugável depois, com a
mesma interface `postar(corte, agendar_para=None)`.

**Direitos autorais e termos de uso (o maior risco do modo 100% automático)**
- Postar conteúdo de terceiros sem permissão pode dar strike, derrubar a conta e, no YouTube, tirar da monetização.
  Crédito na legenda não dá direito de uso. A permissão de cortes do Coringa **ainda não foi confirmada**.
- TikTok, YouTube e Instagram reduzem o alcance de conteúdo reaproveitado sem contribuição original. Meme baixado e
  repostado igual é o caso mais arriscado: o tratamento curto vai adaptar formato, mas não torna o conteúdo seu.
- Baixar vídeo do YouTube/Twitch com yt-dlp vai contra os termos dessas plataformas (é o que o app já faz hoje).
- Por isso a chave de revisão por preset importa: nicho com fonte duvidosa pode ficar em revisão enquanto o resto
  roda sozinho.

## 4. Mudança nas regras do projeto

O `CLAUDE.md` diz hoje: "O modo automático começa em `manual` e com aprovação ligada. Não mude esses padrões." O
pedido novo inverte isso (automático por padrão, revisão opcional por preset). A proposta:

- `modo: automatico` e `auto_publish: true` passam a ser o padrão, e o `CLAUDE.md` é atualizado para dizer isso.
  (Feito. Config de antes dos presets e config quebrado continuam em manual e com aprovação.)
- Continua valendo: corte com ficha `pendente` (preset em revisão) nunca é postado sozinho.
- Sugestão: o preset `lives-coringa` já nasce com `auto_publish: false` até a permissão ser confirmada.

## 5. Plano em etapas

Cada etapa termina com os testes passando e o app abrindo; nenhuma quebra o fluxo de hoje até a etapa que o
substitui. Um commit por etapa.

1. **Motor de presets.** `presets/`, `clipper/presets.py` com validação e herança de padrão, `config.yaml` só com o
   global (modo, fuso, pastas, limpeza). Migra o que existe para `presets/lives-coringa.yaml`. Testes de validação.
   O comportamento ainda é o de hoje, agora lido do preset.
2. **Textos e IA genéricos.** `metadados.py` monta o pedido com tom, regras, hashtags e crédito do preset; a
   SKILL.md vira genérica (as regras do Coringa vão pro preset); `vnz.py` sem nenhum padrão do canal (marca,
   hashtags, vocabulário e crédito vêm do preset). Título, legenda e hashtags por rede.
3. **Fontes e fila persistente.** Adaptadores `canal`, `links`, `pasta`; banco ganha itens/cortes por preset, etapa,
   tentativas, próxima tentativa e hash; migração automática do `clipper.db` atual sem perder o histórico.
4. **Tratamento curto (memes).** Validação de duração/resolução/áudio, sem procurar momentos, mantendo o timing.
5. **Estilo por preset no render.** Layouts `tela_cheia`, `desfocado` (fundo desfocado do próprio vídeo) e
   `template`, além do `tweet` atual; liga/desliga legenda, título, corte de silêncio, normalização, marca d'água;
   escolha automática da capa.
6. **Publicação por preset.** Contas por nicho (canais do Buffer por conta), cadência por preset, espaçamento por
   conta+rede, novas tentativas com espera, respeito ao limite de requisições, `auto_publish` por preset. Padrão
   automático + atualização do `CLAUDE.md`.
7. **Operação contínua.** `worker.py` em voltas a cada N min pelo Agendador do Windows, log por etapa e por preset,
   alertas (app + notificação do Windows; webhook opcional no `.env`), limpeza de disco.
8. **App.** Tela de presets (criar/editar/ligar/desligar sem mexer em arquivo), fila por etapa, aprovação filtrada
   por preset, painel de status e falhas.
9. **Validação ponta a ponta.** Testes de fluxo com redes de mentira para os três tipos (live, podcast, meme);
   rodada real com `--simular`; depois um post real numa conta de teste antes de ligar nas contas de verdade.

Etapas 1 a 3 são a base e vêm nessa ordem. 4 e 5 podem ser feitas juntas. 6 depende de 1. 7 e 8 vêm depois de 6.
