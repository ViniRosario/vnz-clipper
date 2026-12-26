# VNZ Clipper — notas pro Claude Code

- Dono: Vini (estudante de CC). Fale em português do Brasil.
- Quatro partes: `.claude/skills/vnz-cortes` (skill de cortes, Python), `postador/` (Python), `app/` (FastAPI + front) e
  `clipper/` (modo automático, Python: BUSCAR, ESCOLHER, EDITAR, POSTAR). O `clipper/` só comanda as outras três: não
  duplique nele a lógica de edição ou de postagem.
- A skill grava em `PASTA_CORTES\AAAA-MM-DD\NN - TITULO.mp4` + `_ig.mp4` + `.json` + `.txt` + `historico.csv`. App e
  postador trabalham em cima dessa pasta.
- O `.json` é a ficha do corte (fonte, trecho, nota, legenda, aprovação). É gravado antes do `.txt`, porque o `.txt` avisa
  que o corte está pronto. Corte com ficha `pendente` nunca pode ser postado sozinho.
- Cada rede no postador tem `postar(corte, agendar_para=None) -> str`. Mantenha essa interface.
- Config em dois níveis, lida por `clipper/config.py` (`config.ler()` devolve tudo junto, com os nomes de sempre):
  `config.yaml` (global: modo e postagem; fora do Git; modelo em `config.example.yaml`) e um preset por nicho em
  `presets/NOME.yaml` (fontes, escolha, aprovação; fora do Git; modelo em `presets/exemplos/modelo.yaml`, validado por
  `clipper/presets.py`). Chave global nova entra no `GLOBAL` e no `config.example.yaml`; chave de preset entra no
  `presets.PADRAO` e no `modelo.yaml`. Testes conferem que modelo e padrão são iguais. Nada de canal, nome ou
  hashtag de criador no código: isso é do preset. Plano da mudança pra app genérico: `docs/plano-generico.md`.
- O modo automático começa em `manual` e com aprovação ligada. Não mude esses padrões.
- Banco do automático em `~\vnz-cortes\clipper.db`, fora do OneDrive de propósito. Logs em `~\vnz-cortes\logs`.
- Testes (na raiz): `app\backend\.venv\Scripts\python -X utf8 -m unittest discover -s tests -t .`. Nenhum teste pode falar
  com o Buffer: use redes de mentira, como em `tests/test_postagem.py`.
- Segredos só no `.env` (modelo em `.env.example`). Repo público: nunca commitar tokens.
