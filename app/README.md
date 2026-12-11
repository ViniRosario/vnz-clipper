# app/

Interface pra pedir cortes e ver/aprovar/postar o que a skill gerou.

Sugestão de stack (tudo local no PC):
- `backend/`: Python + FastAPI. Chama a skill (`vnz.cmd preparar/escolher/fazer`) e o `postador`,
  lista os cortes da pasta do dia e o `historico.csv`.
- `frontend/`: Vite + React (ou só HTML + htmx, se quiser começar mais simples).

Telas mínimas: colar link da live -> ver momentos sugeridos -> escolher -> ver os 3 do dia -> postar/agendar.
