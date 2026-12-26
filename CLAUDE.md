# VNZ Clipper — notas pro Claude Code

- Dono: Vini (estudante de CC). Fale em português do Brasil.
- Quatro partes: `.claude/skills/vnz-cortes` (skill de cortes, Python), `postador/` (Python), `app/` (FastAPI + front) e
  `clipper/` (modo automático, Python: BUSCAR, ESCOLHER, EDITAR, POSTAR). O `clipper/` só comanda as outras três: não
  duplique nele a lógica de edição ou de postagem.
- A skill grava em `PASTA_CORTES\AAAA-MM-DD\NN - TITULO.mp4` + `_ig.mp4` + `.json` + `.txt` + `historico.csv`. App e
  postador trabalham em cima dessa pasta.
- O `.json` é a ficha do corte (fonte, trecho, nota, legenda, aprovação). É gravado antes do `.txt`, porque o `.txt` avisa
  que o corte está pronto. Corte com ficha `pendente` nunca pode ser postado sozinho.
- Cada rede no postador tem `postar(corte, agendar_para=None) -> str`. Mantenha essa interface. A conta vem do
  preset do corte (`corte.conta(rede)`, pela ficha); os limites do planejador valem por conta + rede. Todo pedido ao
  Buffer passa por `buffer._pedir` (intervalo mínimo e espera no 429).
- Config em dois níveis, lida por `clipper/config.py` (`config.ler()` devolve tudo junto, com os nomes de sempre):
  `config.yaml` (global: modo e postagem; fora do Git; modelo em `config.example.yaml`) e um preset por nicho em
  `presets/NOME.yaml` (fontes, tratamento, escolha, texto, estilo, aprovação; fora do Git; modelo em
  `presets/exemplos/modelo.yaml`, validado por `clipper/presets.py`). Chave global nova entra no `GLOBAL` e no
  `config.example.yaml`; chave de preset entra no `presets.PADRAO` e no `modelo.yaml`. Testes conferem que modelo e padrão são iguais. Nada de canal, nome ou
  hashtag de criador no código: isso é do preset. Plano da mudança pra app genérico: `docs/plano-generico.md`.
- Padrão: `modo: automatico` e `auto_publish: on` (o corte já sai aprovado). A revisão é por preset
  (`auto_publish: off`). Não mude esses padrões. Mas o que é inseguro fica em manual e com aprovação: config de antes
  dos presets (`config.ANTIGOS`, na migração) e config quebrado (`config.SEGURO`, no app). Corte feito à mão só vai
  sozinho com `postagem_automatica: on` (padrão off).
- Vários presets podem ficar ativos: `config.ler_todos()` dá uma config por preset e a rodada passa por todos.
  Cada vídeo do banco é de um preset (coluna `preset`).
- Banco do automático em `~\vnz-cortes\clipper.db`, fora do OneDrive de propósito. Logs em `~\vnz-cortes\logs`.
- Operação contínua: o Agendador chama `clipper.worker` a cada `volta_min`; cada etapa chama `ev(...)` (evento em
  `logs\eventos-AAAA-MM.jsonl` e, se falhou, `alertas.alertar`). Alerta nunca pode derrubar a volta. A limpeza só
  apaga `~\vnz-cortes\trabalho` e logs, nunca a PASTA_CORTES. Testes não podem mostrar notificação nem chamar webhook.
- O app lê presets, fila por etapa e falhas por `clipper/painel.py` (só leitura). Mudar preset pelo app é com
  `presets.trocar` (mantém os comentários) e sempre conferido antes de gravar; nome de arquivo passa por
  `painel.arquivo_preset` (nada de caminho).
- Post de teste: `vnz_postador teste VIDEO --conta CANAL` (`acoes.postar_teste`). Nunca vai pro canal padrão nem pros
  dos presets ativos e não entra no `postados.json`. Fluxo dos três tipos de preset: `tests/test_ponta_a_ponta.py`.
- Testes (na raiz): `app\backend\.venv\Scripts\python -X utf8 -m unittest discover -s tests -t .`. Nenhum teste pode falar
  com o Buffer: use redes de mentira, como em `tests/test_postagem.py`.
- Segredos só no `.env` (modelo em `.env.example`). Repo público: nunca commitar tokens.
