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

O topo do app mostra ✓/✗ pra Skill, Claude e Buffer.

## Telas
- **Novo corte**: cola o link (ou busca as últimas lives e vídeos do Coringa) → o app baixa, transcreve e o Claude sugere momentos →
  você marca quais viram vídeo, ajusta o título e manda montar.
- **Automático**: troca entre **Manual** e **Automático**, liga/desliga a aprovação, roda o modo automático na hora
  ("Rodar agora") e mostra os cortes esperando você **aprovar ou descartar**, a fila de hoje e a reserva (momentos bons
  guardados pros próximos dias). No Automático, aprovar já agenda no próximo horário livre. O que você muda aqui fica no
  `config.yaml` da raiz. Pra rodar todo dia sozinho, veja o `README.md` da raiz.
- **Cortes do dia**: assiste, edita título/legenda/hashtags, posta agora, agenda num horário ou descarta
  (vai pra `descartados`, não apaga). "Agendar os que faltam do dia" põe eles nos próximos horários livres, com as
  regras da postagem automática.
- **Postagens**: liga a **postagem automática** (todo corte pronto, inclusive os feitos à mão, vai sozinho pro próximo
  horário livre, sem cara de spam: poucos por dia, distância entre eles, minuto sorteado por rede; regras em `postador/README.md`), mostra a
  fila com os horários e o status de cada post no Buffer (agendado / publicado / erro) com o link. A postagem
  automática só roda com o app aberto.
- **Histórico**: anota views e retenção; o Claude lê isso pra repetir o que funcionou.
- **Tarefas** (lateral): progresso ao vivo e log de cada etapa. Edição roda uma por vez; postagem tem fila própria.
  Se o YouTube recusar o trecho de algum corte, os outros saem e aparece **"Refazer os que faltaram"**: monta só
  esses, sem repetir os prontos.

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
