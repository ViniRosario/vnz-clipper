# app/

Interface local do VNZ Clipper: pedir cortes, escolher momentos, revisar, postar/agendar e anotar métricas.
Roda só no PC (http://127.0.0.1:8765), nada fica exposto na internet.

## Abrir
Dois cliques em `app\abrir.cmd` (ou no atalho "VNZ Clipper" da Área de Trabalho). Na 1ª vez ele instala o que
precisa. A janela preta é o servidor: feche ela pra desligar o app.

## Antes do 1º uso
- **Skill de cortes** instalada (`.claude\skills\vnz-cortes\instalar.ps1`).
- **Claude Code** de linha de comando (é ele que escolhe os momentos e escreve título/legenda, usando sua
  assinatura do Claude). No PowerShell:
  ```powershell
  irm https://claude.ai/install.ps1 | iex
  claude        # 1ª vez: faz login na sua conta; depois pode fechar
  ```
- **Buffer**: `BUFFER_ACCESS_TOKEN` no `.env` da raiz (veja `postador/README.md`).

O topo do app só mostra ✗ quando falta alguma coisa (Skill, Claude ou Buffer).

## Telas
São três abas. O modo automático e os presets ficam **escondidos** enquanto o automático está desligado (o app fica só
com "cole o link e corte"). Pra ver, marque "Mostrar o modo automático e os presets" em Configurar › Postagem. Com o
automático ligado, eles sempre aparecem. O link que você cola nunca usa preset: qualquer tamanho, o Claude acha os
melhores momentos.
- **Início**: o que está acontecendo agora e o que espera você.
  Embaixo do link, o bloco **Automático** tem dois cartões: **Cortar lives** (canais do YouTube ou da Twitch; acha
  os melhores momentos) e **Repostar Shorts** (canais do YouTube; o Short inteiro, com o cabeçalho tweet e o seu @).
  Cada cartão é um preset por baixo (o primeiro com tratamento longo ou curto; cria se não tiver). Ligar um cartão
  liga a postagem sem aprovação desse preset, põe o `modo: automatico` e, se faltar, o worker no Agendador do
  Windows (`scripts\agendar-auto.ps1`). Os dois desligados voltam pro manual.
  - Em cima: se está em **Manual** ou **Automático** (troca ali), quando roda sozinho, os presets ligados (e se cada um
    posta direto ou espera aprovação) e o botão **Rodar agora**. Se algo impede o automático de funcionar (nenhum
    preset ligado, falta a chave do Buffer, o Windows não agenda), aparece um aviso amarelo.
  - **Cortar uma live ou vídeo** (sempre visível): cola o link, ou pesquisa nos canais dos presets → o app baixa,
    transcreve e o Claude sugere momentos. O botão "+ Cortar uma live" da aba Cortes traz pra cá.
  - **Esperando você**: os momentos de uma live que você mandou preparar (marca quais viram vídeo e manda montar) e os
    cortes que esperam **aprovar ou descartar**. No Automático, aprovar já agenda no próximo horário livre.
  - **Deu erro**: vídeo, montagem ou envio que falhou, com "Tentar de novo".
  - **Como está a fila do automático** (fechado por padrão): números por etapa, o que foi escolhido hoje e a reserva.
- **Cortes**: tudo que já foi cortado.
  - **Por dia**: assiste, edita título/legenda/hashtags (salva sozinho ao sair do campo), posta agora, agenda ou
    descarta (vai pra `descartados`, não apaga). Filtra por situação. "Agendar os que faltam do dia" põe eles nos
    próximos horários livres.
  - **Publicados**: o status de cada post no Buffer (agendado / publicado / erro) com o link.
  - **Desempenho**: anota views e retenção; o Claude lê isso pra repetir o que funcionou.
- **Configurar**:
  - **Presets**: liga/desliga cada nicho e a aprovação dele; **Editar** abre um formulário (fontes, texto, visual). Contas
    do Buffer, cadência e ajustes finos ficam em "Editar o arquivo (avançado)".
  - **Postagem**: horários e limites (valem pra tudo) e se os cortes feitos à mão vão sozinhos pro Buffer (só com o app
    aberto; regras em `postador/README.md`).
- **Rodando** (lateral, só aparece quando tem tarefa): progresso ao vivo e detalhes de cada etapa. Edição roda uma por
  vez; postagem tem fila própria. Se o YouTube recusar o trecho de algum corte, os outros saem e aparece **"Refazer os
  que faltaram"**: monta só esses, sem repetir os prontos.

## Código
```
backend/
  main.py        # rotas /api/* e serve o frontend
  tarefas.py     # filas em segundo plano (edição e postagem) + log ao vivo da skill
  escolha_ia.py  # chama o Claude Code (claude -p) com a SKILL.md + candidatos.txt -> momentos.json
                 # o modo automático em si fica em ../clipper
frontend/        # HTML + CSS + JS puros (sem build)
abrir.cmd        # liga o servidor e abre o navegador
```
