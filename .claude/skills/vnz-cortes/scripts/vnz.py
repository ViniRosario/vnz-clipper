#!/usr/bin/env python3
"""VNZ Cortes: fábrica de cortes verticais de GTA 6 focada em retenção.

Comandos (use o atalho:  Windows  & "$HOME\\vnz-cortes\\vnz.cmd" COMANDO   |   Mac/Linux  ~/vnz-cortes/vnz COMANDO)
  instalar                         instala/atualiza tudo (Python do app, ffmpeg, detector de rosto, baixador)
  pasta [CAMINHO]                  mostra ou muda a pasta onde os cortes prontos são salvos
  buscar [--termo "gta 6"]         acha lives/vídeos longos recentes de GTA 6 que já acabaram
  preparar LINK [--idioma pt]      baixa o áudio, transcreve e marca os trechos mais quentes (candidatos.txt)
  escolher NOME [--manter 3]       lê momentos.json (escrito pela IA), tira sobreposição e fica com os melhores
  fazer NOME                       monta os cortes de reação (corte seco, gancho, zoom, legenda, título)
  narrar ROTEIRO.json [--audio F]  monta um vídeo de curiosidade narrado (voz IA ou sua voz) sobre gameplay
  material LINK|ARQUIVO            guarda um vídeo de gameplay/trailer na pasta de material do modo curiosidade
  status                           mostra o que já foi feito hoje e o que está em andamento
"""
import argparse
import csv
import datetime as dt
import json
import os
import random
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

AQUI = Path(__file__).resolve().parent
SKILL = AQUI.parent
FONTES = SKILL / "fontes"
CASA = Path.home() / "vnz-cortes"
VENV = CASA / "ambiente"
VENV_PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
TRABALHO = CASA / "trabalho"
MATERIAL = CASA / "material"
MODELOS = CASA / "modelos"
CONFIG = CASA / "config.json"
YUNET = MODELOS / "face_detection_yunet_2023mar.onnx"
YUNET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
             "face_detection_yunet_2023mar.onnx")
PACOTES = ["faster-whisper", "opencv-python-headless", "numpy", "yt-dlp[default]", "certifi",
           "static-ffmpeg", "deno", "edge-tts",
           "av<16"]  # av 16+ tirou o metadata_errors que o faster-whisper 1.2 usa (TypeError ao ler o áudio)
PASTA_PADRAO = r"D:\Criada por mim\Work\GTA 6 Curiosidades" if os.name == "nt" else str(CASA / "prontos")

# ---- tela 1080x1920 e zonas seguras (TikTok/Reels/Shorts cobrem o topo ~220px, a base ~420px e a direita ~140px)
L, A = 1080, 1920
CAM_H = 700                       # faixa da câmera do streamer (em cima)
JOGO_H = A - CAM_H                # faixa do jogo (embaixo)
Y_TITULO = 300                    # título-gancho: logo abaixo da zona do topo
FORMATO = "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b"

# ---- ritmo (o que segura o espectador)
PAUSA_MAX = 0.45                  # silêncio maior que isso entre falas vira corte seco
FOLGA = 0.12                      # quanto de respiro fica antes/depois de cada fala
ZOOM = 1.12                       # zoom de "punch-in" alternado a cada corte (quebra de padrão)
TROCA_CENA = (2.2, 3.4)           # modo curiosidade: troca de cena a cada 2,2–3,4 s


# =============================================================== utilidades
def cfg():
    padrao = {"pasta_saida": PASTA_PADRAO, "modelo_whisper": "small", "voz": "pt-BR-AntonioNeural",
              "velocidade_voz": "+12%", "marca": "@vnzcortes7", "estilo": "tweet", "nome_canal": "VnZ Cortes",
              "idioma": "pt", "tema": "gta 6",
              "vocabulario": "GTA 6, GTA VI, Vice City, Leonida, Lucia, Jason, Rockstar, Port Gellhorn, Grassrivers"}
    if CONFIG.exists():
        padrao.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    return padrao


def salvar_cfg(c):
    CASA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")


def slug(txt, limite=50):
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", txt).strip("-").lower()[:limite] or "video"


def nome_arquivo(txt, limite=60):
    txt = re.sub(r'[<>:"/\\|?*\n\r\t]+', "", txt).strip()
    return txt[:limite].strip() or "corte"


def seg(v):
    """'01:02:03' / '62:03' / 3723.5 → segundos."""
    if isinstance(v, (int, float)):
        return float(v)
    p = [float(x) for x in str(v).strip().replace(",", ".").split(":")]
    s = 0.0
    for x in p:
        s = s * 60 + x
    return s


def hms(s):
    s = max(0, int(round(s)))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def tem(p):
    return shutil.which(p) is not None


def garantir_ffmpeg():
    if tem("ffmpeg") and tem("ffprobe"):
        return True
    try:
        import static_ffmpeg
        static_ffmpeg.add_paths(weak=True)
    except Exception:
        return False
    return tem("ffmpeg") and tem("ffprobe")


def rodar(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def ytdlp():
    local = Path(sys.executable).parent / ("yt-dlp.exe" if os.name == "nt" else "yt-dlp")
    cmd = [str(local)] if local.exists() else [sys.executable, "-m", "yt_dlp"]
    deno = Path(sys.executable).parent / ("deno.exe" if os.name == "nt" else "deno")
    if deno.exists():
        cmd += ["--js-runtimes", f"deno:{deno}"]
    elif tem("deno") or tem("node"):
        cmd += ["--js-runtimes", "deno" if tem("deno") else "node"]
    return cmd


def duracao(arq):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(arq)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def ler_json_tolerante(arq):
    """Aceita o JSON da IA mesmo com vírgula sobrando, comentário ou texto em volta."""
    t = Path(arq).read_text(encoding="utf-8-sig")
    t = re.sub(r"```(json)?", "", t)
    ini, fim = min([i for i in (t.find("["), t.find("{")) if i >= 0] or [0]), max(t.rfind("]"), t.rfind("}"))
    t = t[ini:fim + 1]
    t = re.sub(r"//[^\n]*", "", t)
    t = re.sub(r",\s*([\]}])", r"\1", t)
    return json.loads(t)


def pasta_do_dia():
    p = Path(cfg()["pasta_saida"]) / dt.date.today().isoformat()
    p.mkdir(parents=True, exist_ok=True)
    return p


def proximo_numero(pasta):
    nums = [int(m.group(1)) for f in pasta.glob("*.mp4") if (m := re.match(r"(\d+)", f.name))]
    return max(nums, default=0) + 1


def registrar(linha):
    """historico.csv na pasta de saída: evita repetir tema/trecho e guarda espaço pras métricas."""
    arq = Path(cfg()["pasta_saida"]) / "historico.csv"
    novo = not arq.exists()
    campos = ["data", "arquivo", "modo", "titulo", "fonte", "inicio", "fim", "duracao_s",
              "views_tiktok", "views_shorts", "views_reels", "retencao_%", "obs"]
    with open(arq, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        if novo:
            w.writeheader()
        w.writerow({k: linha.get(k, "") for k in campos})


# =============================================================== instalar
def no_ambiente():
    if VENV_PY.exists() and Path(sys.prefix).resolve() != VENV.resolve() and sys.argv[1:2] != ["instalar"]:
        cmd = [str(VENV_PY), __file__, *sys.argv[1:]]
        if os.name == "nt":  # no Windows o execv não põe aspas: caminho com espaço quebra
            sys.exit(subprocess.call(cmd))
        os.execv(cmd[0], cmd)


def instalar(_a):
    print("Conferindo o que o computador precisa…\n")
    if sys.version_info < (3, 10):
        print("  ✗ Precisa do Python 3.10 ou mais novo.  Windows:  winget install -e --id Python.Python.3.12")
        sys.exit(1)
    CASA.mkdir(parents=True, exist_ok=True)
    for p in (TRABALHO, MATERIAL, MODELOS):
        p.mkdir(parents=True, exist_ok=True)
    if not VENV_PY.exists():
        print("  … criando o ambiente do app em", VENV)
        rodar([sys.executable, "-m", "venv", VENV])
    print("  … instalando/atualizando pacotes (pode levar uns minutos na 1ª vez)")
    rodar([VENV_PY, "-m", "pip", "install", "-q", "--upgrade", "pip"])
    rodar([VENV_PY, "-m", "pip", "install", "-q", "--upgrade", *PACOTES])
    print("  ✓ pacotes")
    r = subprocess.run([VENV_PY, "-c", "import static_ffmpeg,shutil,sys;static_ffmpeg.add_paths(weak=True);"
                        "sys.exit(0 if shutil.which('ffmpeg') else 1)"])
    print("  ✓ ffmpeg" if r.returncode == 0 else "  ✗ ffmpeg não baixou: confira a internet e rode instalar de novo")
    if not YUNET.exists():
        print("  … baixando o detector de rosto (0,2 MB)")
        rodar([VENV_PY, "-c", f"import urllib.request,certifi,ssl;"
               f"ctx=ssl.create_default_context(cafile=certifi.where());"
               f"open(r'{YUNET}','wb').write(urllib.request.urlopen(r'{YUNET_URL}',context=ctx).read())"])
    print("  ✓ detector de rosto")
    # atalho
    if os.name == "nt":
        (CASA / "vnz.cmd").write_text(f'@echo off\r\n"{VENV_PY}" "{Path(__file__).resolve()}" %*\r\n', encoding="utf-8")
    else:
        sh = CASA / "vnz"
        sh.write_text(f'#!/bin/sh\nexec "{VENV_PY}" "{Path(__file__).resolve()}" "$@"\n', encoding="utf-8")
        sh.chmod(0o755)
    c = cfg()
    salvar_cfg(c)
    Path(c["pasta_saida"]).mkdir(parents=True, exist_ok=True)
    print(f"\n  Cortes prontos vão para: {c['pasta_saida']}")
    print("\nTUDO PRONTO")


def pasta(a):
    c = cfg()
    if a.caminho:
        c["pasta_saida"] = a.caminho
        salvar_cfg(c)
        Path(a.caminho).mkdir(parents=True, exist_ok=True)
    print("Pasta de saída:", c["pasta_saida"])


# =============================================================== buscar
def buscar(a):
    termo = a.termo or cfg().get("tema") or "gta 6"
    n = a.quantas

    def procurar(busca):
        r = subprocess.run(ytdlp() + ["--flat-playlist", "--dump-json", "--no-warnings", busca],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        achados = []
        for linha in r.stdout.splitlines():
            try:
                v = json.loads(linha)
            except json.JSONDecodeError:
                continue
            if v.get("live_status") in ("is_live", "is_upcoming"):
                continue
            if (v.get("duration") or 0) < a.min_minutos * 60:
                continue
            achados.append(v)
        return achados

    # 1º: mais recentes; se não vier nada (a busca por data do YouTube às vezes volta vazia), por relevância
    vistos = procurar(f"ytsearchdate{n * 4}:{termo} live") or procurar(f"ytsearch{n * 4}:{termo} reagindo")
    vistos.sort(key=lambda v: v.get("view_count") or 0, reverse=True)
    if getattr(a, "json", False):
        print(json.dumps([{"titulo": v.get("title"), "canal": v.get("channel") or v.get("uploader"),
                           "duracao": v.get("duration") or 0, "views": v.get("view_count"),
                           "url": f"https://www.youtube.com/watch?v={v.get('id')}",
                           "thumb": f"https://i.ytimg.com/vi/{v.get('id')}/mqdefault.jpg"} for v in vistos[:n]],
                         ensure_ascii=False))
        return
    if not vistos:
        print("Não achei nada longo e recente com esse termo. Tente outro termo com --termo.")
        return
    for i, v in enumerate(vistos[:n], 1):
        print(f"{i}. {v.get('title')}\n   canal: {v.get('channel') or v.get('uploader')} | "
              f"duração: {hms(v.get('duration') or 0)} | views: {v.get('view_count') or '?'}\n"
              f"   https://www.youtube.com/watch?v={v.get('id')}")


# =============================================================== preparar (live → candidatos)
def info_video(url):
    r = subprocess.run(ytdlp() + ["--dump-json", "--no-playlist", "--no-warnings", url],
                       capture_output=True, text=True)
    if r.returncode != 0:
        erro = (r.stderr or "").lower()
        if "live event" in erro or "is live" in erro:
            print("AINDA ESTÁ AO VIVO: espere a live acabar pra cortar.")
        else:
            print("NÃO DÁ PRA BAIXAR esse vídeo (o site bloqueou: idade, membros ou privado).")
            print((r.stderr or "").strip().splitlines()[-1:] or "")
        sys.exit(2)
    return json.loads(r.stdout.splitlines()[0])


def volume_por_segundo(audio):
    """dB por segundo do áudio inteiro, lendo em blocos (não estoura a memória em live de 10 h)."""
    import numpy as np
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(audio), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         stdout=subprocess.PIPE)
    db = []
    while True:
        b = p.stdout.read(16000)
        if not b:
            break
        x = np.frombuffer(b, dtype=np.int16).astype(np.float32) / 32768
        db.append(20 * np.log10(np.sqrt(np.mean(x * x)) + 1e-6))
    p.wait()
    return db


def whisper(audio, idioma=None, modelo=None, inicio=None, fim=None):
    """Palavras com tempo: [(ini, fim, palavra)]."""
    from faster_whisper import WhisperModel
    modelo = modelo or cfg()["modelo_whisper"]
    local = MODELOS / f"faster-whisper-{modelo}"
    if (local / "model.bin").exists():   # cópia local: não depende do Hugging Face (que às vezes dá erro 429)
        modelo = str(local)
    kw = {}
    if inicio is not None:
        kw["clip_timestamps"] = [inicio, fim]

    def transcrever(device, tipo):
        m = WhisperModel(modelo, device=device, compute_type=tipo)
        segs, info = m.transcribe(str(audio), language=idioma, word_timestamps=True, vad_filter=True,
                                  condition_on_previous_text=False,
                                  initial_prompt=cfg().get("vocabulario") or None, **kw)
        palavras, total, ult = [], info.duration or 1, -1
        for s in segs:
            for w in s.words or []:
                if w.word.strip():
                    palavras.append((round(w.start, 2), round(w.end, 2), w.word.strip()))
            pct = int(s.end / total * 100)
            if pct // 5 != ult // 5:
                ult = pct
                print(f"   transcrevendo… {pct}%", flush=True)
        return palavras

    # placa NVIDIA sem as bibliotecas CUDA (cublas/cudnn) só falha no meio da transcrição: aí refaz na CPU
    try:
        return transcrever("cuda", "float16")
    except Exception as e:
        if "cuda" in str(e).lower() or "dll" in str(e).lower() or "cublas" in str(e).lower():
            print("   (placa de vídeo sem CUDA: transcrevendo pelo processador)", flush=True)
        return transcrever("cpu", "int8")


def frases(palavras, pausa=0.8, max_dur=12):
    out, atual = [], []
    for w in palavras:
        if atual and (w[0] - atual[-1][1] > pausa or w[1] - atual[0][0] > max_dur or atual[-1][2][-1:] in ".?!"):
            out.append(atual)
            atual = []
        atual.append(w)
    if atual:
        out.append(atual)
    return [(f[0][0], f[-1][1], " ".join(x[2] for x in f)) for f in out]


GATILHOS = re.compile(r"\b(caralho|porra|meu deus|n[aã]o acredito|olha isso|mano|que isso|absurdo|insano|"
                      r"what|oh my god|no way|holy|wtf|bro)\b", re.I)


def preparar(a):
    garantir_ffmpeg()
    info = info_video(a.link)
    nome = slug(f"{info.get('channel') or info.get('uploader') or 'live'}-{info.get('id')}")
    pasta = TRABALHO / nome
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "info.json").write_text(json.dumps({
        "url": info.get("webpage_url") or a.link, "titulo": info.get("title"), "canal": info.get("channel")
        or info.get("uploader"), "id": info.get("id"), "duracao": info.get("duration")}, ensure_ascii=False,
        indent=2), encoding="utf-8")
    print(f"Live: {info.get('title')}  ({hms(info.get('duration') or 0)})\nNOME: {nome}")
    audio = next(iter(pasta.glob("audio.*")), None)
    if not audio:
        print("1/3 baixando só o áudio…", flush=True)
        rodar(ytdlp() + ["-f", "ba[ext=m4a]/ba/b", "--no-playlist", "--no-warnings", "-q",
                         "-o", pasta / "audio.%(ext)s", a.link])
        audio = next(iter(pasta.glob("audio.*")))
    trans = pasta / "transcricao.json"
    if not trans.exists():
        print("2/3 transcrevendo (live longa demora; deixe rodando)…", flush=True)
        p = whisper(audio, a.idioma or cfg()["idioma"])
        trans.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    palavras = [tuple(x) for x in json.loads(trans.read_text(encoding="utf-8"))]
    print("3/3 achando os picos de reação…", flush=True)
    db = volume_por_segundo(audio)
    import numpy as np
    base = float(np.median(db)) if db else -30
    fr = frases(palavras)

    def marca(s, e):
        trecho = db[int(s):int(e) + 1] or [base]
        alto = max(trecho) - base
        return alto

    # nota de "calor" por janela de 60 s: volume acima do normal + fala acelerada + palavras de surto
    dur = len(db)
    calor = []
    for ini in range(0, max(1, dur - 30), 15):
        fim = ini + 60
        jan = [f for f in fr if ini <= f[0] < fim]
        n_pal = sum(len(f[2].split()) for f in jan)
        alto = max(db[ini:fim] or [base]) - base
        grit = sum(len(GATILHOS.findall(f[2])) for f in jan)
        calor.append((alto * 1.0 + n_pal / 25 + grit * 2.5, ini))
    calor.sort(reverse=True)
    escolhidas = []
    for nota, ini in calor:
        if all(abs(ini - e) > 150 for e in escolhidas):
            escolhidas.append(ini)
        if len(escolhidas) >= a.trechos:
            break
    linhas = [f"# {info.get('title')} | {info.get('channel') or info.get('uploader')} | {a.link}",
              "# [ALTO +XdB] = bem mais alto que o normal da live (grito, susto, surto)", ""]
    for k, ini in enumerate(sorted(escolhidas), 1):
        s, e = max(0, ini - 45), ini + 105
        linhas.append(f"===== TRECHO {k}  ({hms(s)} – {hms(e)}) =====")
        for f in fr:
            if s <= f[0] < e:
                alto = marca(f[0], f[1])
                tag = f" [ALTO +{alto:.0f}dB]" if alto >= 8 else ""
                linhas.append(f"[{hms(f[0])}]{tag} {f[2]}")
        linhas.append("")
    (pasta / "candidatos.txt").write_text("\n".join(linhas), encoding="utf-8")
    # transcrição completa em blocos de 10 min, para quem quiser ler a live inteira
    (pasta / "blocos").mkdir(exist_ok=True)
    for b in range(0, max(1, dur), 600):
        txt = [f"[{hms(f[0])}]{' [ALTO +%ddB]' % marca(f[0], f[1]) if marca(f[0], f[1]) >= 8 else ''} {f[2]}"
               for f in fr if b <= f[0] < b + 600]
        (pasta / "blocos" / f"bloco_{b // 600:02d}.txt").write_text("\n".join(txt), encoding="utf-8")
    print(f"\nPRONTO PRA ESCOLHER\nLeia: {pasta / 'candidatos.txt'}\nEscreva: {pasta / 'momentos.json'}")


# =============================================================== escolher
def escolher(a):
    pasta = TRABALHO / a.nome
    arq = pasta / "momentos.json"
    if not arq.exists():
        print(f"Falta o arquivo {arq}")
        sys.exit(1)
    ms = ler_json_tolerante(arq)
    bons = []
    for m in ms:
        try:
            m["_s"], m["_e"] = seg(m["inicio"]), seg(m["fim"])
        except (KeyError, ValueError):
            continue
        d = m["_e"] - m["_s"]
        if d < 8 or d > 180 or int(m.get("nota", 0)) < 60 or not m.get("titulo"):
            continue
        bons.append(m)
    bons.sort(key=lambda m: -int(m.get("nota", 0)))
    final = []
    for m in bons:
        if all(m["_e"] <= f["_s"] or m["_s"] >= f["_e"] for f in final):
            final.append(m)
        if len(final) >= a.manter:
            break
    for m in final:
        m.pop("_s"), m.pop("_e")
    (pasta / "escolhidos.json").write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Fiquei com {len(final)} de {len(ms)} momentos:")
    for i, m in enumerate(final, 1):
        print(f"  {i}. [{m['inicio']}–{m['fim']}] nota {m.get('nota')} — {m['titulo']}")
    print("\nPRONTO PRA FAZER")


# =============================================================== edição de retenção
def db_janelas(video, passo=0.05):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                       capture_output=True, check=True)
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768
    n = int(8000 * passo)
    k = len(x) // n
    if k == 0:
        return np.array([-60.0]), passo
    x = x[:k * n].reshape(k, n)
    return 20 * np.log10(np.sqrt((x * x).mean(axis=1)) + 1e-6), passo


def cortes_secos(palavras, s, e, db, passo):
    """Mantém a fala e as reações altas; corta só silêncio de verdade (pausa > PAUSA_MAX E volume baixo).
    Assim grito/risada sem palavra NÃO é cortado."""
    import numpy as np
    ws = [w for w in palavras if w[1] > s and w[0] < e]
    if not ws:
        return [(s, e)]
    limiar = float(np.median(db)) - 8
    blocos = [[max(s, ws[0][0] - FOLGA), min(e, ws[0][1] + FOLGA)]]
    for w in ws[1:]:
        a, b = max(s, w[0] - FOLGA), min(e, w[1] + FOLGA)
        gap_ini, gap_fim = blocos[-1][1], a
        silencioso = True
        if gap_fim - gap_ini > 0:
            jan = db[int(gap_ini / passo):int(gap_fim / passo) + 1]
            silencioso = len(jan) == 0 or float(np.percentile(jan, 80)) < limiar
        if gap_fim - gap_ini > PAUSA_MAX - 2 * FOLGA and silencioso:
            blocos.append([a, b])
        else:
            blocos[-1][1] = max(blocos[-1][1], b)
    # a reação depois da última fala (grito/risada) fica: estende o fim enquanto o áudio estiver alto
    fim = blocos[-1][1]
    i = int(fim / passo)
    while i < len(db) and fim < e and db[i] >= limiar:
        fim += passo
        i += 1
    blocos[-1][1] = min(e, fim + 0.1)
    return [(round(a, 3), round(b, 3)) for a, b in blocos if b - a > 0.15]


def remapear(palavras, segmentos):
    """Leva os tempos das palavras para a linha do tempo do vídeo editado."""
    out, o = [], 0.0
    for a, b in segmentos:
        for w in palavras:
            if a <= w[0] < b:
                out.append((o + w[0] - a, o + min(w[1], b) - a, w[2]))
        o += b - a
    return out, o


def _t(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _limpo(txt):
    return txt.replace("{", "(").replace("}", ")").replace("\\", "/").strip()


def quebrar_titulo(titulo, max_ch=20):
    """Quebra o título em linhas equilibradas (sem palavra órfã) e mantém 'GTA 6' junto."""
    t = re.sub(r"\b(GTA)\s+(6|VI)\b", "\\1\u00a0\\2", _limpo(titulo).upper())
    pal = t.split(" ")
    n = max(1, min(3, -(-len(t) // max_ch)))
    alvo = len(t) / n
    linhas, atual = [], ""
    for p in pal:
        if atual and len(atual) + 1 + len(p) / 2 > alvo and len(linhas) < n - 1:
            linhas.append(atual)
            atual = p
        else:
            atual = f"{atual} {p}".strip()
    linhas.append(atual)
    return "\\N".join(l.replace("\u00a0", " ") for l in linhas)


def escrever_ass(caminho, titulo, palavras, dur, y_leg, destaques=(), marca="", y_titulo=Y_TITULO, tweet=None):
    """Título-gancho fixo no topo (zona segura) + legenda de 1–3 palavras com a palavra falada em amarelo e
    um 'pop' de escala. Palavras de destaque (números, nomes) ficam verdes e maiores.
    tweet = {geo, topo_jogo, fonte, nome}: cabeçalho de tweet, título em frase normal, @ no topo do jogo e
    barra amarela de progresso na base do cartão."""
    dest = {d.lower() for d in destaques}
    tam_leg = 72 if tweet else 92
    linhas = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {L}", f"PlayResY: {A}", "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        "Style: Titulo,Montserrat ExtraBold,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,3,"
        "16,0,8,90,150,0,1",
        f"Style: Leg,Montserrat ExtraBold,{tam_leg},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,"
        "0,0,1,8,4,5,90,150,0,1",
        "Style: Marca,Montserrat ExtraBold,30,&H60FFFFFF,&H60FFFFFF,&H90000000,&H00000000,0,0,0,0,100,100,2,0,1,"
        "2,0,8,0,0,0,1",
    ]
    if tweet:
        f = tweet["fonte"]
        linhas += [
            f"Style: Nome,{f},42,&H00000000,&H00000000,&H00FFFFFF,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1",
            f"Style: Arroba,{f},34,&H00727272,&H00727272,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1",
            f"Style: TitTw,{f},56,&H00000000,&H00000000,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
            "Style: Barra,Arial,20,&H0000E1FF,&H0000E1FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
        ]
    linhas += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    if tweet:
        g = tweet["geo"]
        nome = _limpo(tweet.get("nome") or "VnZ Cortes")
        arroba = _limpo(marca or "@vnzcortes7")
        tit = "\\N".join(linhas_tweet(titulo)) if titulo else ""
        linhas += [
            f"Dialogue: 2,{_t(0)},{_t(dur)},Nome,,0,0,0,,{{\\an4\\pos(180,76)}}{nome}",
            f"Dialogue: 2,{_t(0)},{_t(dur)},Arroba,,0,0,0,,{{\\an4\\pos(180,120)}}{arroba}",
            f"Dialogue: 2,{_t(0)},{_t(dur)},TitTw,,0,0,0,,{{\\an7\\pos(56,{TW_TIT_Y})}}{tit}",
            f"Dialogue: 1,{_t(0)},{_t(dur)},Marca,,0,0,0,,{{\\an8\\pos({L // 2},{int(tweet['topo_jogo']) + 14})}}"
            f"{arroba.upper()}",
        ]
        # barra de progresso: retângulo amarelo cujo recorte (clip) cresce da esquerda pra direita no vídeo todo
        x0, x1 = g["x"] + 14, g["x"] + g["w"] - 14
        y1 = g["y"] + g["h"] - 4
        y0 = y1 - 10
        linhas.append(f"Dialogue: 3,{_t(0)},{_t(dur)},Barra,,0,0,0,,"
                      f"{{\\an7\\pos(0,0)\\clip({x0},{y0},{x0},{y1})\\t(\\clip({x0},{y0},{x1},{y1}))\\p1}}"
                      f"m {x0} {y0} l {x1} {y0} {x1} {y1} {x0} {y1}{{\\p0}}")
        titulo, marca = "", ""   # já desenhados no formato tweet
    if titulo:
        # entra com um "pop" (escala 115%→100%) para chamar o olho no 1º segundo
        linhas.append(f"Dialogue: 2,{_t(0)},{_t(dur)},Titulo,,0,0,0,,"
                      f"{{\\an5\\pos(525,{y_titulo})\\fscx115\\fscy115\\t(0,180,\\fscx100\\fscy100)}}"
                      f"{quebrar_titulo(titulo)}")
    if marca:
        linhas.append(f"Dialogue: 1,{_t(0)},{_t(dur)},Marca,,0,0,0,,{{\\an5\\pos(525,{y_titulo + 120})}}{_limpo(marca)}")
    # grupos curtos: quebra em pausa, pontuação ou a cada 3 palavras (no máx. ~16 letras por tela)
    grupos, g = [], []
    for w in palavras:
        if g and (len(g) >= 3 or w[0] - g[-1][1] > 0.35 or g[-1][2][-1:] in ".?!,"
                  or sum(len(x[2]) for x in g) + len(w[2]) > 16):
            grupos.append(g)
            g = []
        g.append(w)
    if g:
        grupos.append(g)
    for gi, grupo in enumerate(grupos):
        prox = grupos[gi + 1][0][0] if gi + 1 < len(grupos) else dur
        for k, (s, e, _) in enumerate(grupo):
            fim = grupo[k + 1][0] if k + 1 < len(grupo) else min(prox, e + 0.4)
            partes = []
            for j, (_, _, w) in enumerate(grupo):
                limpo = _limpo(w).upper().strip(",.")
                chave = re.sub(r"\W", "", w.lower())
                cor = "&H00FFFFFF&"
                if chave in dest or re.search(r"\d", w):
                    cor = "&H0055FF7A&"           # verde: número/nome importante
                if j == k:
                    cor = "&H0000E1FF&"           # amarelo: palavra que está sendo dita
                partes.append(f"{{\\c{cor}}}{limpo}")
            pop = "\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)" if k == 0 else ""
            linhas.append(f"Dialogue: 0,{_t(s)},{_t(max(fim, s + 0.08))},Leg,,0,0,0,,"
                          f"{{\\an5\\pos(525,{y_leg}){pop}}}{' '.join(partes)}")
    Path(caminho).write_text("\n".join(linhas) + "\n", encoding="utf-8")


# =============================================================== layout (câmera em cima, jogo embaixo)
def achar_camera(video):
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(str(video))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    if not YUNET.exists() or W == 0:
        return W, H, None
    esc = 960 / W
    det = cv2.FaceDetectorYN.create(str(YUNET), "", (960, int(H * esc)), 0.75)
    caixas = []
    for k in range(16):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (k + 0.5) / 16))
        ok, q = cap.read()
        if not ok:
            continue
        _, rostos = det.detect(cv2.resize(q, (960, int(H * esc))))
        for r in rostos if rostos is not None else []:
            if r[14] >= 0.75 and r[3] / esc > H * 0.05:
                caixas.append([v / esc for v in r[:4]])
    cap.release()
    if len(caixas) < 4:
        return W, H, None
    c = np.array(caixas)
    centros = c[:, :2] + c[:, 2:] / 2
    med = np.median(centros, axis=0)
    perto = c[np.linalg.norm(centros - med, axis=1) < W * 0.08]
    if len(perto) < 4:
        return W, H, None
    rosto = np.median(perto, axis=0)
    if rosto[3] > H * 0.14:      # rosto grande = live só de câmera/podcast: usa a imagem inteira
        return W, H, None
    return W, H, rosto


def _par(v):
    return max(2, int(v) // 2 * 2)


def filtro_layout(W, H, rosto, entrada="[0:v]", saida="[base]"):
    if rosto is None:
        # sem câmera: jogo grande no meio (cortando as bordas) sobre o próprio jogo desfocado
        gh = 1020
        return (f"{entrada}split=2[a][b];[a]scale={L}:{A}:force_original_aspect_ratio=increase,crop={L}:{A},"
                f"boxblur=28:2,eq=brightness=-0.12[bg];"
                f"[b]scale=-2:{gh},crop={L}:{gh}[fg];[bg][fg]overlay=0:(H-h)/2-60,setsar=1{saida}"), 1430, Y_TITULO
    fx, fy, fw, fh = rosto
    cw = min(W, max(fw * 3.4, 220))
    ch = cw * CAM_H / L
    if ch > H:
        ch, cw = H, H * L / CAM_H
    cx = min(max(fx + fw / 2 - cw / 2, 0), W - cw)
    cy = min(max(fy + fh * 0.6 - ch / 2, 0), H - ch)
    gw = min(W, H * L / JOGO_H)
    gx = (W - gw) / 2
    return (f"{entrada}split=2[a][b];[a]crop={_par(cw)}:{_par(ch)}:{_par(cx)}:{_par(cy)},scale={L}:{CAM_H},setsar=1[cam];"
            f"[b]crop={_par(gw)}:{_par(H)}:{_par(gx)}:0,scale={L}:{JOGO_H},setsar=1[jogo];"
            f"[cam][jogo]vstack=inputs=2{saida}"), CAM_H + 520, CAM_H


# =============================================================== estilo "tweet" (o do canal)
# Fundo branco, cabeçalho de tweet (logo, nome, @), título em frase normal e o vídeo num cartão de cantos
# arredondados: câmera em cima, jogo embaixo, @ no topo do jogo e barra amarela de progresso na base.
LOGO = SKILL / "marca" / "logo.png"
TW_X, TW_BASE = 79, 1894          # cartão: margem lateral e borda de baixo
TW_RAIO = 38
TW_CAM_H = 578                    # câmera dentro do cartão
TW_TIT_Y, TW_TIT_LINHA, TW_TIT_CH = 170, 72, 38   # título: topo, altura da linha, letras por linha


def linhas_tweet(titulo):
    """Quebra o título do tweet (frase normal, não caixa alta) em até 3 linhas de ~38 letras."""
    linhas, atual = [], ""
    for p in _limpo(frase(titulo)).split():
        if atual and len(atual) + 1 + len(p) > TW_TIT_CH and len(linhas) < 2:
            linhas.append(atual)
            atual = p
        else:
            atual = f"{atual} {p}".strip()
    return linhas + [atual]


def geo_tweet(titulo):
    """Medidas do cartão para este título (título de 1 linha dá mais espaço pro jogo)."""
    n = len(linhas_tweet(titulo))
    topo = _par(TW_TIT_Y + n * TW_TIT_LINHA + 24)
    w, h = _par(L - 2 * TW_X), _par(TW_BASE - topo)
    return {"x": TW_X, "y": topo, "w": w, "h": h, "cam_h": TW_CAM_H, "linhas": n}


def moldura_tweet(geo, destino):
    """PNG 1080x1920: branco por cima de tudo, com um buraco de cantos arredondados pro vídeo e o logo redondo."""
    import cv2
    import numpy as np
    m = np.full((A, L, 4), 255, np.uint8)
    furo = np.zeros((A, L), np.uint8)
    x0, y0, x1, y1, r = geo["x"], geo["y"], geo["x"] + geo["w"] - 1, geo["y"] + geo["h"] - 1, TW_RAIO
    cv2.rectangle(furo, (x0 + r, y0), (x1 - r, y1), 255, -1)
    cv2.rectangle(furo, (x0, y0 + r), (x1, y1 - r), 255, -1)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
        cv2.circle(furo, (cx, cy), r, 255, -1, cv2.LINE_AA)
    m[..., 3] = 255 - furo
    if LOGO.exists():
        d, cx, cy = 104, 108, 96
        logo = cv2.imdecode(np.fromfile(str(LOGO), np.uint8), cv2.IMREAD_COLOR)
        logo = cv2.resize(logo, (d, d), interpolation=cv2.INTER_AREA)
        circ = np.zeros((d, d), np.uint8)
        cv2.circle(circ, (d // 2, d // 2), d // 2 - 1, 255, -1, cv2.LINE_AA)
        a = circ[..., None] / 255.0
        area = m[cy - d // 2:cy + d // 2, cx - d // 2:cx + d // 2]
        area[..., :3] = (logo * a + area[..., :3] * (1 - a)).astype(np.uint8)
    ok, buf = cv2.imencode(".png", m)
    buf.tofile(str(destino))


def analisar_tela(video, rosto):
    """Acha (1) a caixa da câmera do streamer e (2) as faixas pretas de cima/baixo do vídeo.

    A borda da caixa da câmera é uma linha que fica PARADA o vídeo todo, enquanto jogo e streamer mudam. Então:
    pega 16 quadros, calcula as bordas de cada um e fica só com as que aparecem em todos (mínimo). Do rosto pra
    fora, a primeira linha fixa forte em cada direção é a borda da caixa.
    Devolve {"cam": (x, y, w, h) ou None, "y0": topo do conteúdo, "y1": base do conteúdo} em pixels do vídeo."""
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(str(video))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    esc = 960 / W
    qs = []
    for k in range(16):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * (k + 0.5) / 16))
        ok, q = cap.read()
        if ok:
            qs.append(cv2.cvtColor(cv2.resize(q, (960, int(H * esc))), cv2.COLOR_BGR2GRAY).astype(np.float32))
    cap.release()
    out = {"cam": None, "y0": 0, "y1": H}
    if len(qs) < 6:
        return out
    pilha = np.stack(qs)
    h, w = pilha.shape[1:]
    # faixas pretas: linhas com 75%+ dos pixels quase pretos (o chat/contador escrito em cima da faixa não conta)
    escura = (np.median(pilha, axis=0) < 20).mean(axis=1) > 0.75
    y0 = 0
    while y0 < h // 4 and escura[y0]:
        y0 += 1
    y1 = h
    while y1 > h * 3 // 4 and escura[y1 - 1]:
        y1 -= 1
    out["y0"], out["y1"] = int(y0 / esc), int(y1 / esc)
    if rosto is None:
        return out
    vert = np.min([np.abs(cv2.Sobel(q, cv2.CV_32F, 1, 0, ksize=3)) for q in qs], axis=0)
    hor = np.min([np.abs(cv2.Sobel(q, cv2.CV_32F, 0, 1, ksize=3)) for q in qs], axis=0)
    fx, fy, fw, fh = [v * esc for v in rosto]
    cx, cy = fx + fw / 2, fy + fh / 2
    b0, b1 = int(max(y0, cy - fh)), int(min(y1, cy + fh))
    col = vert[b0:b1].mean(axis=0)
    lim = max(25.0, float(np.median(col)) * 4)

    def primeira(perfil, ini, fim, passo, limite):
        for i in range(int(ini), int(fim), passo):
            if perfil[i] > limite:
                return i
        return None

    # começa a busca perto do centro do rosto: a cabeça às vezes encosta na borda da caixa
    esq = primeira(col, cx - fw * 0.5, -1, -1, lim)
    dir_ = primeira(col, cx + fw * 0.5, w, 1, lim)
    esq = 0 if esq is None else esq
    dir_ = w - 1 if dir_ is None else dir_
    lin = hor[:, esq:dir_ + 1].mean(axis=1)
    lim_h = max(25.0, float(np.median(lin)) * 4)
    topo = primeira(lin, cy - fh * 0.3, y0 - 1, -1, lim_h)
    base = primeira(lin, cy + fh * 0.5, y1, 1, lim_h)
    topo = y0 if topo is None else topo
    base = y1 - 1 if base is None else base
    bw, bh = dir_ - esq, base - topo
    # sanidade: caixa contém o rosto, nem minúscula nem a tela toda, formato de câmera
    if (bw * bh < 0.03 * w * h or bw * bh > 0.6 * w * h or not 0.6 < bw / max(bh, 1) < 2.6
            or not (esq < cx < dir_ and topo < cy < base)):
        return out
    m = 3  # tira a própria linha da borda
    out["cam"] = (int((esq + m) / esc), int((topo + m) / esc), int((bw - 2 * m) / esc), int((bh - 2 * m) / esc))
    return out


def filtro_tweet(W, H, rosto, geo, tela=None, entrada="[0:v]", saida="[base]"):
    """Monta só o miolo do cartão (geo w x h). Devolve (filtro, y da legenda, y do topo do jogo) na tela cheia.
    tela = analisar_tela(): recorta a caixa exata da câmera e ignora as faixas pretas do vídeo."""
    pw, ph = geo["w"], geo["h"]
    tela = tela or {"cam": None, "y0": 0, "y1": H}
    gy0, gh = tela["y0"], tela["y1"] - tela["y0"]
    if rosto is None:
        # sem câmera: jogo inteiro na largura do cartão, sobre ele mesmo desfocado
        return (f"{entrada}crop={W}:{_par(gh)}:0:{_par(gy0)},split=2[a][b];"
                f"[a]scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},"
                f"boxblur=28:2,eq=brightness=-0.12[bg];[b]scale={pw}:-2[fg];"
                f"[bg][fg]overlay=0:(H-h)/2,setsar=1{saida}"), geo["y"] + ph / 2 + pw * 9 / 16 * 0.3, geo["y"]
    cam_h = geo["cam_h"]
    jogo_h = ph - cam_h
    if tela["cam"]:
        cx, cy, cw, ch = tela["cam"]
        cam = (f"crop={_par(cw)}:{_par(ch)}:{_par(cx)}:{_par(cy)},"
               f"scale={pw}:{cam_h}:force_original_aspect_ratio=increase,crop={pw}:{cam_h}")
    else:
        fx, fy, fw, fh = rosto
        cw = min(W, max(fw * 4.0, 220))   # um pouco mais aberto que o clássico: aparece ombro e cadeira
        ch = cw * cam_h / pw
        if ch > H:
            ch, cw = H, H * pw / cam_h
        cx = min(max(fx + fw / 2 - cw / 2, 0), W - cw)
        cy = min(max(fy + fh * 0.6 - ch / 2, 0), H - ch)
        cam = f"crop={_par(cw)}:{_par(ch)}:{_par(cx)}:{_par(cy)},scale={pw}:{cam_h}"
    gw = min(W, gh * pw / jogo_h)
    gx = (W - gw) / 2
    topo_jogo = geo["y"] + cam_h
    return (f"{entrada}split=2[a][b];[a]{cam},setsar=1[cam];"
            f"[b]crop={_par(gw)}:{_par(gh)}:{_par(gx)}:{_par(gy0)},scale={pw}:{jogo_h},setsar=1[jogo];"
            f"[cam][jogo]vstack=inputs=2{saida}"), topo_jogo + jogo_h * 0.5, topo_jogo


def fontes_tweet(pasta_fontes):
    """Segoe UI (a fonte do 'tweet') vem do próprio Windows, copiada só pra pasta de trabalho (não vai pro repo)."""
    for nome in ("segoeui.ttf", "segoeuib.ttf"):
        f = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / nome
        if f.exists():
            shutil.copy2(f, Path(pasta_fontes) / nome)
    return "Segoe UI" if (Path(pasta_fontes) / "segoeui.ttf").exists() else "Montserrat ExtraBold"


def montar(video, segmentos, ass_nome, saida, layout, cwd, flash=0, tweet=None):
    """Corta os pedaços, alterna zoom (punch-in) a cada corte, junta, põe legenda e normaliza o áudio.
    tweet = (geo, moldura.png): o zoom mexe só no cartão, que depois vai pra tela branca com a moldura por cima."""
    filtro_base = layout[0]
    bw, bh = (tweet[0]["w"], tweet[0]["h"]) if tweet else (L, A)
    n = len(segmentos)
    partes = [filtro_base, f"[base]split={n}" + "".join(f"[v{i}]" for i in range(n)),
              f"[0:a]aresample=48000,asplit={n}" + "".join(f"[a{i}]" for i in range(n))]
    cat = ""
    for i, (a, b) in enumerate(segmentos):
        z = ""
        if i % 2 == 1:
            z = f",crop=iw/{ZOOM}:ih/{ZOOM},scale={bw}:{bh}"
        if i < flash:  # gancho flash-forward: zoom forte + leve brilho pra marcar que é "o que vem aí"
            z = f",crop=iw/1.18:ih/1.18,scale={bw}:{bh},eq=saturation=1.25:contrast=1.08"
        d = b - a
        partes.append(f"[v{i}]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS{z},setsar=1,fps=30[vv{i}]")
        partes.append(f"[a{i}]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,"
                      f"afade=t=in:d=0.02,afade=t=out:st={max(0, d - 0.03):.3f}:d=0.03[aa{i}]")
        cat += f"[vv{i}][aa{i}]"
    partes.append(f"{cat}concat=n={n}:v=1:a=1[vc][ac]")
    entradas = ["-i", video]
    if tweet:
        geo, moldura = tweet
        entradas += ["-i", moldura]
        partes.append(f"[vc]pad={L}:{A}:{geo['x']}:{geo['y']}:white[pd];[pd][1:v]overlay=0:0[vm]")
        partes.append(f"[vm]format=yuv420p,ass={ass_nome}:fontsdir=fontes[v]")
    else:
        partes.append(f"[vc]format=yuv420p,ass={ass_nome}:fontsdir=fontes[v]")
    partes.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
    rodar(["ffmpeg", "-y", "-v", "error", "-stats", *entradas, "-filter_complex", ";".join(partes),
           "-map", "[v]", "-map", "[aout]", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
           "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-movflags", "+faststart", saida], cwd=cwd)


def baixar_trecho(url, s, e, destino):
    print(f"   baixando só {hms(s)}–{hms(e)}…", flush=True)
    try:
        rodar(ytdlp() + ["-f", FORMATO, "--no-playlist", "--no-warnings", "-q", "--download-sections",
                         f"*{s:.2f}-{e:.2f}", "--force-keyframes-at-cuts", "--merge-output-format", "mp4",
                         "-o", destino, url], timeout=1800)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        pass
    if Path(destino).exists() and duracao(destino) > 1:
        return
    print("   tentando de outro jeito…", flush=True)
    r = subprocess.run(ytdlp() + ["-f", FORMATO, "-g", "--no-playlist", "--no-warnings", url],
                       capture_output=True, text=True)
    links = [x for x in r.stdout.split() if x.startswith("http")]
    entrada = []
    for lk in links[:2]:
        entrada += ["-ss", f"{s:.2f}", "-t", f"{e - s:.2f}", "-i", lk]
    if not entrada:
        raise SystemExit("NÃO DÁ PRA BAIXAR esse trecho.")
    mapa = ["-map", "0:v:0", "-map", "1:a:0"] if len(links) > 1 else []
    rodar(["ffmpeg", "-y", "-v", "error", *entrada, *mapa, "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "18", "-c:a", "aac", destino])


def frase(t):
    t = t.strip()
    if t.isupper():
        t = t.capitalize()
    return re.sub(r"\bgta\b", "GTA", t, flags=re.I)


def texto_post(m, credito):
    gta = "gta" in (cfg().get("tema") or "").lower()
    tags = m.get("hashtags") or ("#gta6 #gtavi #gta6trailer #cortes #streamer" if gta else "#cortes #streamer #lives")
    if gta and "#gta6" not in tags:
        tags = "#gta6 " + tags
    return (f"TÍTULO (YouTube Shorts, até 100 letras):\n{m.get('titulo_youtube') or frase(m['titulo'])} #shorts\n\n"
            f"LEGENDA (TikTok / Reels):\n{m.get('post') or frase(m['titulo'])}\n\n"
            f"PERGUNTA PRA FIXAR NOS COMENTÁRIOS:\n{m.get('pergunta') or 'O que você achou? Comenta aí 👇'}\n\n"
            f"HASHTAGS:\n{tags}\n\n{credito}\n🔔 Segue o @vnzcortes7 pra mais cortes\n")


def fazer(a):
    garantir_ffmpeg()
    pasta = TRABALHO / a.nome
    info = json.loads((pasta / "info.json").read_text(encoding="utf-8"))
    escolhidos = json.loads((pasta / "escolhidos.json").read_text(encoding="utf-8"))
    (pasta / "fontes").mkdir(exist_ok=True)
    for f in FONTES.glob("*.ttf"):
        shutil.copy2(f, pasta / "fontes" / f.name)
    saida_dia = pasta_do_dia()
    c = cfg()
    estilo = getattr(a, "estilo", None) or c.get("estilo", "tweet")
    fonte_tw = fontes_tweet(pasta / "fontes") if estilo == "tweet" else None
    for i, m in enumerate(escolhidos, 1):
        s, e = seg(m["inicio"]), seg(m["fim"])
        g = m.get("gancho") or {}
        gs, ge = (seg(g["inicio"]), seg(g["fim"])) if g.get("inicio") and g.get("fim") else (None, None)
        if gs is not None and (ge - gs > 3.5 or ge <= gs):
            ge = gs + 3.0
        ini_dl = min(s, gs if gs is not None else s) - 1.5
        fim_dl = max(e, ge if ge is not None else e) + 2.0
        ini_dl = max(0, ini_dl)
        print(f"\n[{i}/{len(escolhidos)}] {m['titulo']}")
        bruto = pasta / f"trecho_{i:02d}.mp4"
        if not bruto.exists() or duracao(bruto) < 1:
            baixar_trecho(info["url"], ini_dl, fim_dl, str(bruto))
        off = ini_dl
        print("   ouvindo o trecho pra legenda exata…", flush=True)
        palavras = whisper(bruto, cfg()["idioma"])
        db, passo = db_janelas(bruto)
        segmentos = cortes_secos(palavras, s - off, e - off, db, passo)
        flash = 0
        if gs is not None:
            segmentos = [(gs - off, ge - off)] + segmentos
            flash = 1
        pal_edit, dur = remapear(palavras, segmentos)
        W, H, rosto = achar_camera(bruto)
        ass = pasta / f"legenda_{i:02d}.ass"
        if estilo == "tweet":
            geo = geo_tweet(m["titulo"])
            moldura = f"moldura_{i:02d}.png"
            moldura_tweet(geo, pasta / moldura)
            tela = analisar_tela(bruto, rosto)
            print(f"   câmera: {'caixa ' + str(tela['cam']) if tela['cam'] else 'pelo rosto'}; "
                  f"conteúdo y {tela['y0']}–{tela['y1']}", flush=True)
            layout = filtro_tweet(W, H, rosto, geo, tela)
            escrever_ass(ass, m["titulo"], pal_edit, dur, layout[1], m.get("destaques", []), c.get("marca", ""),
                         tweet={"geo": geo, "topo_jogo": layout[2], "fonte": fonte_tw, "nome": c.get("nome_canal")})
            tweet = (geo, moldura)
        else:
            layout = filtro_layout(W, H, rosto)
            escrever_ass(ass, m["titulo"], pal_edit, dur, layout[1],
                         m.get("destaques", []), c.get("marca", ""), layout[2])
            tweet = None
        n = proximo_numero(saida_dia)
        base = f"{n:02d} - {nome_arquivo(m['titulo'])}"
        mp4 = saida_dia / f"{base}.mp4"
        print(f"   montando ({dur:.0f}s, {len(segmentos)} cortes secos, estilo {estilo}, "
              f"{'câmera em cima' if rosto is not None else 'jogo no meio'})…", flush=True)
        montar(bruto.name, segmentos, ass.name, mp4, layout, pasta, flash, tweet)
        credito = f"🎥 Créditos: {info.get('canal')} — {info.get('url')}&t={int(s)}s"
        (saida_dia / f"{base}.txt").write_text(texto_post(m, credito), encoding="utf-8")
        registrar({"data": dt.date.today().isoformat(), "arquivo": mp4.name, "modo": "reacao",
                   "titulo": m["titulo"], "fonte": info.get("url"), "inicio": m["inicio"], "fim": m["fim"],
                   "duracao_s": round(dur)})
        print(f"   ✓ {mp4}")
    print(f"\nCORTES PRONTOS em {saida_dia}")


# =============================================================== modo curiosidade (narrado)
def tts(texto, mp3, voz, velocidade):
    import asyncio
    import edge_tts

    async def go():
        com = edge_tts.Communicate(texto, voz, rate=velocidade, boundary="WordBoundary")
        palavras = []
        with open(mp3, "wb") as f:
            async for ch in com.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    ini = ch["offset"] / 1e7
                    palavras.append((round(ini, 3), round(ini + ch["duration"] / 1e7, 3), ch["text"]))
        return palavras
    return asyncio.run(go())


def material(a):
    MATERIAL.mkdir(parents=True, exist_ok=True)
    if Path(a.fonte).exists():
        shutil.copy2(a.fonte, MATERIAL / Path(a.fonte).name)
        print("✓ guardado em", MATERIAL)
        return
    rodar(ytdlp() + ["-f", "bv*[height<=1080]/b", "--no-playlist", "--no-warnings", "-q",
                     "-o", MATERIAL / "%(title).60s-%(id)s.%(ext)s", a.fonte])
    print("✓ guardado em", MATERIAL)


def narrar(a):
    garantir_ffmpeg()
    r = ler_json_tolerante(a.roteiro)
    c = cfg()
    nome = slug(r["titulo"])
    pasta = TRABALHO / "curiosidades" / nome
    (pasta / "fontes").mkdir(parents=True, exist_ok=True)
    for f in FONTES.glob("*.ttf"):
        shutil.copy2(f, pasta / "fontes" / f.name)
    texto = r["narracao"] if isinstance(r["narracao"], str) else " ".join(r["narracao"])
    if a.audio:
        voz = pasta / ("voz" + Path(a.audio).suffix)
        shutil.copy2(a.audio, voz)
        print("ouvindo sua narração…", flush=True)
        palavras = whisper(voz, c["idioma"])
    else:
        voz = pasta / "voz.mp3"
        print("gerando a narração…", flush=True)
        palavras = tts(texto, voz, r.get("voz") or c["voz"], r.get("velocidade") or c["velocidade_voz"])
    dur = duracao(voz) + 0.15
    videos = [p for p in MATERIAL.glob("*") if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov")]
    if r.get("material"):
        videos = [MATERIAL / x if not Path(x).is_absolute() else Path(x) for x in r["material"]] or videos
    videos = [v for v in videos if v.exists() and duracao(v) > 12]
    if not videos:
        raise SystemExit(f"Sem material de gameplay. Ponha vídeos em {MATERIAL} (ou rode: material LINK).")
    # cenas: troca a cada 2,2–3,4 s, nunca repete o mesmo pedaço; zoom alternado
    cenas, t = [], 0.0
    usados = []
    while t < dur:
        d = min(random.uniform(*TROCA_CENA), dur - t + 0.05)
        v = random.choice(videos)
        tot = duracao(v)
        for _ in range(20):
            ini = random.uniform(min(5, tot * 0.05), max(6, tot - d - 5))
            if all(not (u[0] == v and abs(u[1] - ini) < 6) for u in usados):
                break
        usados.append((v, ini))
        cenas.append((v, ini, d))
        t += d
    entradas, partes, cat = [], [], ""
    for i, (v, ini, d) in enumerate(cenas):
        entradas += ["-ss", f"{ini:.2f}", "-t", f"{d:.3f}", "-i", str(v)]
        z = f",crop=iw/{ZOOM}:ih/{ZOOM}" if i % 2 else ""
        partes.append(f"[{i}:v]scale={L}:{A}:force_original_aspect_ratio=increase,crop={L}:{A}{z},"
                      f"scale={L}:{A},setsar=1,fps=30,trim=0:{d:.3f},setpts=PTS-STARTPTS[c{i}]")
        cat += f"[c{i}]"
    k = len(cenas)
    entradas += ["-i", str(voz)]
    partes.append(f"{cat}concat=n={k}:v=1:a=0[vc]")
    partes.append("[vc]format=yuv420p,ass=legenda.ass:fontsdir=fontes[v]")
    partes.append(f"[{k}:a]aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11,apad=pad_dur=0.2[aout]")
    escrever_ass(pasta / "legenda.ass", r["titulo"], palavras, dur, 1180, r.get("destaques", []), c.get("marca", ""))
    saida_dia = pasta_do_dia()
    n = proximo_numero(saida_dia)
    base = f"{n:02d} - {nome_arquivo(r['titulo'])}"
    mp4 = saida_dia / f"{base}.mp4"
    print(f"montando ({dur:.0f}s, {k} cenas)…", flush=True)
    rodar(["ffmpeg", "-y", "-v", "error", "-stats", *entradas, "-filter_complex", ";".join(partes),
           "-map", "[v]", "-map", "[aout]", "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", mp4], cwd=pasta)
    (saida_dia / f"{base}.txt").write_text(texto_post(r, "🎮 Imagens: Rockstar Games (GTA VI)"), encoding="utf-8")
    registrar({"data": dt.date.today().isoformat(), "arquivo": mp4.name, "modo": "curiosidade",
               "titulo": r["titulo"], "fonte": "narrado", "duracao_s": round(dur)})
    print(f"✓ {mp4}\nCORTES PRONTOS em {saida_dia}")


# =============================================================== status
def status(_a):
    c = cfg()
    hoje = Path(c["pasta_saida"]) / dt.date.today().isoformat()
    feitos = sorted(hoje.glob("*.mp4")) if hoje.exists() else []
    print(f"Hoje ({dt.date.today():%d/%m}): {len(feitos)} de 3 vídeos prontos em {hoje}")
    for f in feitos:
        print("  •", f.name)
    if TRABALHO.exists():
        for p in sorted(TRABALHO.iterdir()):
            if p.is_dir() and p.name != "curiosidades":
                etapa = ("feito" if (p / "escolhidos.json").exists() and any(p.glob("legenda_*.ass")) else
                         "escolhido" if (p / "escolhidos.json").exists() else
                         "pronto pra escolher" if (p / "candidatos.txt").exists() else "preparando")
                print(f"  live {p.name}: {etapa}")


# =============================================================== CLI
def main():
    no_ambiente()
    garantir_ffmpeg()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("instalar").set_defaults(f=instalar)
    p = sub.add_parser("pasta")
    p.add_argument("caminho", nargs="?")
    p.set_defaults(f=pasta)
    p = sub.add_parser("buscar")
    p.add_argument("--termo")
    p.add_argument("--quantas", type=int, default=8)
    p.add_argument("--min-minutos", type=int, default=10)
    p.add_argument("--json", action="store_true", help="saída em JSON (pro app)")
    p.set_defaults(f=buscar)
    p = sub.add_parser("preparar")
    p.add_argument("link")
    p.add_argument("--idioma")
    p.add_argument("--trechos", type=int, default=12)
    p.set_defaults(f=preparar)
    p = sub.add_parser("escolher")
    p.add_argument("nome")
    p.add_argument("--manter", type=int, default=3)
    p.set_defaults(f=escolher)
    p = sub.add_parser("fazer")
    p.add_argument("nome")
    p.add_argument("--estilo", choices=["tweet", "classico"],
                   help="tweet = cartão branco do canal (padrão); classico = vídeo em tela cheia")
    p.set_defaults(f=fazer)
    p = sub.add_parser("narrar")
    p.add_argument("roteiro")
    p.add_argument("--audio")
    p.set_defaults(f=narrar)
    p = sub.add_parser("material")
    p.add_argument("fonte")
    p.set_defaults(f=material)
    sub.add_parser("status").set_defaults(f=status)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
