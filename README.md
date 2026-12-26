# VNZ Clipper

Tudo do canal **VNZ Cortes** (@vnzcortes7: TikTok, Instagram, YouTube) num lugar só.
Meta: 3 cortes por dia das lives e vídeos do Coringa (LOUD Coringa).

```
.claude/skills/vnz-cortes/   skill do Claude Code que faz os cortes (baixa, transcreve, monta o vertical)
app/                         interface pra pedir cortes e aprovar/postar (FastAPI + front)
postador/                    agenda os cortes no TikTok, Instagram e YouTube pelo Buffer
clipper/                     modo automático: acha, escolhe, monta e agenda os cortes do dia sozinho
docs/                        política de privacidade (GitHub Pages)
scripts/                     utilitários (ligar a skill, agendar o modo automático)
```

Fluxo: **pedir no app → skill gera `.mp4` + `.txt` em `PASTA_CORTES\AAAA-MM-DD\` → aprovar no app → postador publica.**

## Primeiros passos (Windows)

1. Clonar:
   ```powershell
   git clone https://github.com/ViniRosario/vnz-clipper.git
   cd vnz-clipper
   ```
2. Ligar a skill no Claude Code (cria um link em `%USERPROFILE%\.claude\skills\vnz-cortes` apontando pro repo):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\ligar-skill.ps1
   ```
   Abrindo o repo no VS Code, o Claude Code já acha a skill sozinho (`.claude/skills`). O link é pra usar em qualquer pasta.
3. Instalar as dependências da skill (ffmpeg, yt-dlp, whisper, venv em `~\vnz-cortes`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File "$HOME\.claude\skills\vnz-cortes\instalar.ps1"
   ```
4. Segredos: `copy .env.example .env` e preencha. O `.env` e o `client_secret*.json` estão no `.gitignore`.
5. Postador:
   ```powershell
   cd postador; python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
   .venv\Scripts\python -m vnz_postador canais      # confere a chave do Buffer
   .venv\Scripts\python -m vnz_postador agendar     # agenda os cortes de hoje às 12h, 18h e 21h
   ```
   Detalhes em `postador/README.md`.
6. App (backend):
   ```powershell
   cd app\backend; python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
   .venv\Scripts\uvicorn main:app --reload
   ```

## Modo automático

BUSCAR → ESCOLHER → EDITAR → POSTAR. Num config novo ele já vem em **Automático** e sem aprovação (o corte vai sozinho
pro Buffer). Pra rodar todo dia:

1. No app, aba **Automático**: confira o modo. Quer ver cada corte antes de postar? Ligue a aprovação ali (ou ponha
   `auto_publish: off` no preset), e o corte espera você aprovar. Com vários presets, a aprovação é de cada um: na
   coluna Revisão da fila ou na aba **Presets**.
2. Na raiz do repo, agende no Windows (uma vez só):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1                # uma volta a cada 30 min
   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Minutos 60    # outro intervalo
   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Hora 09:00    # do jeito antigo: 1 rodada por dia
   powershell -ExecutionPolicy Bypass -File scripts\agendar-auto.ps1 -Remover       # para de rodar sozinho
   ```
   Cada volta (`python -m clipper.worker`) pega links e pastas novos, escolhe, monta e posta o que falta do dia; os
   canais só a cada `buscar_cada_h` horas (6). Uma volta ainda rodando faz a próxima ser pulada.
3. Preset em revisão: todo dia, aprove ou descarte os cortes na mesma aba. O aprovado vai pro próximo horário livre
   no Buffer.

Volta sem nada novo leva segundos; com cortes pra montar, de 10 a 30 min. Precisa do PC ligado e com você logado; se estava desligado na hora, ela roda quando
ligar. Depois de agendado no Buffer, o post sai mesmo com o PC desligado. Voltar pra **Manual** faz a rodada parar.

No app:
- Aba **Presets**: todos os presets (até os desligados e os com erro), com botões pra ligar/desligar e ligar a
  revisão, um editor do arquivo (conferido antes de gravar: com erro, nada muda) e Criar preset (nasce desligado, a
  partir do modelo comentado).
- Aba **Automático**: a fila por etapa de cada preset (na fila, na reserva, pra montar hoje, esperando você,
  esperando horário, agendados, e como foi a última busca, escolha e montagem), os cortes esperando aprovação
  (filtro por preset) e o painel de falhas: vídeo, montagem ou envio que falhou, com o erro e o botão **Tentar de
  novo**, que zera a espera e as tentativas.

Pelo terminal, na raiz do repo:

```powershell
python -m clipper.auto                 # faz tudo (só posta no modo Automático, e só os aprovados)
python -m clipper.auto --simular       # faz tudo, mas em POSTAR só mostra os horários
python -m clipper.auto --ate buscar    # só atualiza a lista de vídeos e mostra os melhores (~2 min)
python -m clipper.auto --ate escolher  # para antes de montar (--ate editar: antes de postar)
```

O modo manual (app e skill) continua igual, e o automático nunca posta um corte que você montou à mão.

- Os cortes saem na mesma pasta do modo manual, com uma ficha `NN - TITULO.json` (fonte, trecho, nota, legenda,
  aprovação).
- **Aprovação por preset**: com `auto_publish: on` (o padrão) o corte já nasce aprovado e vai sozinho pro Buffer. Com
  `off` (modo revisão) ele nasce `pendente` e fica fora da postagem automática e do "Agendar os que faltam do dia" até
  você aprovar na aba **Automático** do app.
- Quem já usava antes dos presets não muda nada ao atualizar: o que faltava no config antigo continua valendo manual e
  com aprovação. Config quebrado também: o app segue em manual e com aprovação até você corrigir.
- Corte descartado nunca volta, e a próxima rodada traz outro no lugar.
- Se um corte não sair, os outros seguem; ele é tentado de novo na próxima rodada, até 3 vezes.
- Se uma rede falhar, as outras seguem; só ela é tentada de novo na próxima rodada.

- **Novos**: lives e vídeos do Coringa dos últimos 7 dias. **Acervo**: o canal inteiro e os clipes mais vistos da
  Twitch, do melhor pro pior por views, likes, comentários e "momentos mais repetidos".
- Em live longa só os 12 picos são transcritos (volume, chat, comentários e momentos mais repetidos).
- Nunca repete trecho: tudo fica em `~\vnz-cortes\clipper.db`, junto com os cortes manuais do `historico.csv`.
- Momento bom que sobra fica na reserva e entra nos próximos dias.
- Cada nicho de cortes é um **preset** em `presets\NOME.yaml`: fontes (canais, links soltos e pastas do PC
  monitoradas), cortes por dia, nota mínima, tom e regras dos textos, hashtags, crédito e se o corte espera aprovação
  (`auto_publish: off` = modo revisão). Modelo comentado em `presets\exemplos\modelo.yaml`; o do Coringa em
  `presets\exemplos\lives-coringa.yaml`. Vários presets podem ficar ativos: cada um tem a própria cota do dia.
- Vídeo ou corte que falha espera 5 min, 30 min e 2 h antes de tentar de novo; na 3ª falha sai da fila.
- Postagem por preset (`publicacao` no preset): `contas` diz em qual canal do Buffer cada rede posta (nome ou id; vazio
  = a conta padrão) e `cadencia` troca redes, horários, posts por dia e distância daquele preset. Os limites valem por
  conta + rede: presets na mesma conta dividem os horários. Rede que falha no envio espera 15 min, 1 h e 4 h antes de
  tentar sozinha (o botão do app tenta na hora); depois de 5 falhas só vai pelo botão. Os pedidos ao Buffer têm 1 s de
  intervalo e, se ele limitar, espera o tempo que ele pedir (até 2 min) e tenta de novo.
- `tratamento: curto` (memes, clipes): o vídeo vai inteiro, sem corte seco nem gancho, mantendo o timing. Antes confere
  duração (`duracao_min`/`duracao_max`) e resolução (`altura_min`); o que não serve sai da fila. Exemplo em
  `presets\exemplos\memes.yaml`. Pra podcasts (episódios longos, layout desfocado): `presets\exemplos\podcasts.yaml`.
- Seção `estilo` do preset: layout (`tweet`, `classico`, `tela_cheia`, `desfocado` ou `template` com uma imagem sua),
  logo do tweet, legenda, título na tela, corte seco, volume normalizado, marca d'água (texto ou imagem) e a capa
  (`auto` escolhe o quadro mais nítido do começo; vai pra ficha como `capa_ms` e o postador manda pro Buffer).
- O que vale pra todos (modo, horários de postagem, redes) fica no `config.yaml`: o app cria na primeira mudança, ou
  `copy config.example.yaml config.yaml`. Um `config.yaml` de antes dos presets vira `presets\principal.yaml` sozinho
  (o antigo fica em `config.yaml.antes-dos-presets`).
- O que aconteceu em cada rodada: `~\vnz-cortes\logs\auto-AAAA-MM-DD.log`. Resumo por etapa e preset (deu certo,
  erro, quanto tempo) em `~\vnz-cortes\logs\eventos-AAAA-MM.jsonl`.
- Alertas: etapa que falha, corte esperando aprovação, pouco espaço no disco (`espaco_minimo_gb`) e config com erro
  aparecem na aba Automático, como notificação do Windows e, com `ALERTA_WEBHOOK` no `.env`, num webhook (Discord ou
  Slack). O mesmo problema só avisa de novo depois de 6 h, ou quando volta depois de resolvido.
- Limpeza (uma vez por dia): pasta de trabalho parada há 7 dias é apagada (a de corte na reserva só perde os downloads)
  e log com mais de 30 dias também. Os cortes prontos nunca são apagados.
- Lives com restrição de idade são puladas (o YouTube só libera com login).

**Antes de ligar uma conta nova: post de teste.** Crie uma conta separada (ex.: um canal do YouTube só pra teste),
conecte no Buffer e mande um corte pronto só pra ela:

```
cd postador
..\app\backend\.venv\Scripts\python -m vnz_postador canais
..\app\backend\.venv\Scripts\python -m vnz_postador teste "CAMINHO\01 - TITULO.mp4" --conta NOME_DO_CANAL_DE_TESTE --redes youtube
```

O `teste` recusa o canal padrão e os canais dos presets ligados, e não marca o corte como postado (ele continua indo
pra conta de verdade no horário dele). Pra ver tudo sem postar: `python -m clipper.worker --simular` (uma volta
inteira; em POSTAR só mostra os horários).

Testes: `app\backend\.venv\Scripts\python -m unittest discover -s tests -t .`

## Política de privacidade

`docs/privacidade.html`, publicada pelo GitHub Pages (veja `docs/README.md`).

## Regras

- Nunca commitar `.env`, tokens ou `client_secret.json`. Este repo é público.
- Vídeos ficam na `PASTA_CORTES` (fora do repo).
