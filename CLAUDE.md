# VNZ Clipper — notas pro Claude Code

- Dono: Vini (estudante de CC). Fale em português do Brasil.
- Três partes: `.claude/skills/vnz-cortes` (skill de cortes, Python), `postador/` (Python), `app/` (FastAPI + front).
- A skill grava em `PASTA_CORTES\AAAA-MM-DD\NN - TITULO.mp4` + `.txt` + `historico.csv`. App e postador só leem essa pasta.
- Cada rede no postador tem `postar(corte, agendar_para=None) -> str`. Mantenha essa interface.
- Segredos só no `.env` (modelo em `.env.example`). Repo público: nunca commitar tokens.
