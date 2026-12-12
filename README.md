# VNZ Clipper

Tudo do canal **VNZ Cortes** (@vnzcortes7: TikTok, Instagram, YouTube) num lugar só.
Meta: 3 cortes por dia das lives e vídeos do Coringa (LOUD Coringa).

```
.claude/skills/vnz-cortes/   skill do Claude Code que faz os cortes (baixa, transcreve, monta o vertical)
app/                         interface pra pedir cortes e aprovar/postar (FastAPI + front)
postador/                    agenda os cortes no TikTok, Instagram e YouTube pelo Buffer
docs/                        política de privacidade (GitHub Pages)
scripts/                     utilitários (ligar a skill, etc.)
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

## Política de privacidade

`docs/privacidade.html`, publicada pelo GitHub Pages (veja `docs/README.md`).

## Regras

- Nunca commitar `.env`, tokens ou `client_secret.json`. Este repo é público.
- Vídeos ficam na `PASTA_CORTES` (fora do repo).
