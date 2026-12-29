#!/usr/bin/env python3
"""VNZ Cortes: fábrica de cortes verticais de lives, podcasts e vídeos, focada em retenção.

O nicho (canais, @, hashtags, crédito, vocabulário) vem do preset: --preset ARQUIVO.json no preparar e no buscar
(o app e o modo automático passam sozinhos). O preparar guarda uma cópia na pasta de trabalho e o fazer usa ela.
Sem preset vale o ~/vnz-cortes/config.json.

Comandos (use o atalho:  Windows  & "$HOME\\vnz-cortes\\vnz.cmd" COMANDO   |   Mac/Linux  ~/vnz-cortes/vnz COMANDO)
  instalar                         instala/atualiza tudo (Python do app, ffmpeg, detector de rosto, baixador)
  pasta [CAMINHO]                  mostra ou muda a pasta onde os cortes prontos são salvos
  buscar [--termo "algo"]          últimas lives/vídeos dos canais do preset; com --termo, busca no YouTube
  preparar LINK [--idioma pt]      baixa o áudio, transcreve e marca os trechos mais quentes (candidatos.txt);
                                   --picos 12: em live longa, transcreve só os 12 picos (minutos em vez de horas)
  escolher NOME [--manter 3]       lê momentos.json (escrito pela IA), tira sobreposição e fica com os de nota 85+
  fazer NOME                       monta os cortes (corte seco, gancho, legenda, título):
                                   NN - TITULO.mp4 (TikTok/Shorts) e NN - TITULO_ig.mp4 (Instagram, tela cheia)
  narrar ROTEIRO.json [--audio F]  monta um vídeo de curiosidade narrado (voz IA ou sua voz) sobre gameplay
  material LINK|ARQUIVO            guarda um vídeo de gameplay/trailer na pasta de material do modo curiosidade
  status                           mostra o que já foi feito hoje e o que está em andamento
  relatorio                        lê o historico.csv e diz que tipo de momento, gancho e comentário performou melhor
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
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
PACOTES_NVIDIA = ["nvidia-cublas-cu12", "nvidia-cudnn-cu12>=9,<10"]   # só em PC com placa NVIDIA (~1 GB)
CANAIS_PADRAO = []                # os canais vêm do preset (ou do "canais" do config.json)
PASTA_PADRAO = str(CASA / "prontos")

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
DUR_COMENT = 2.0                  # quanto tempo cada comentário do canal fica na tela
ANTES_PICO, DEPOIS_PICO = 45, 105 # cada trecho quente da live: 45 s antes e 105 s depois do começo do pico
ZOOM_CONGELA = 1.8                # zoom no quadro congelado (na câmera, quando tem)


# =============================================================== utilidades
_PRESET = {}       # preset.json do nicho (vem do app ou do modo automático): vale mais que o config.json


def cfg():
    padrao = {"pasta_saida": PASTA_PADRAO, "modelo_whisper": "small", "voz": "pt-BR-AntonioNeural",
              "velocidade_voz": "+12%", "marca": "", "estilo": "tweet", "nome_canal": "",
              "idioma": "pt", "canais": CANAIS_PADRAO, "hashtags_padrao": "",
              "versao_ig": False, "desfocar_overlay": True, "template": "", "logo": "", "legenda": True,
              "titulo_na_tela": True, "cortar_silencio": True, "normalizar_audio": True, "marca_dagua": "",
              "marca_dagua_largura": 220, "marca_dagua_canto": "cima_direita", "capa": "auto",
              "comentarios_tela": False, "congela": False,   # o Vini pediu pra tirar os dois em 22/12/2026
              "modelo_legenda": "large-v3-turbo",   # só a legenda dos cortes; a live inteira usa o modelo_whisper
              "vocabulario": "", "credito": "🎥 Créditos: {canal} — {link}", "rodape": ""}
    if CONFIG.exists():
        padrao.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    # com preset, a identidade do canal vem só dele (vazio = vazio): um preset de memes não herda o @ ou as
    # hashtags de outro nicho que estejam no config.json. Pasta e modelos do whisper continuam do config.json.
    padrao.update({k: v for k, v in _PRESET.items() if v is not None})
    if os.environ.get("VNZ_SAIDA"):   # só pra teste: manda os vídeos e o historico.csv pra outra pasta
        padrao["pasta_saida"] = os.environ["VNZ_SAIDA"]
    return padrao


def usar_preset(pasta=None, arquivo=None):
    """Liga o preset do nicho nesta execução. arquivo: o --preset (o preparar copia pra pasta de trabalho, e o fazer
    acha lá depois). Sem nenhum dos dois, fica o config.json."""
    if arquivo and pasta:
        Path(pasta).mkdir(parents=True, exist_ok=True)
        shutil.copy2(arquivo, Path(pasta) / "preset.json")
    origem = Path(pasta) / "preset.json" if pasta else None
    if arquivo and not pasta:
        origem = Path(arquivo)
    if origem and origem.exists():
        _PRESET.clear()
        _PRESET.update(json.loads(origem.read_text(encoding="utf-8-sig")))   # tem links: o tolerante corta o //


def preencher(modelo, **valores):
    """"Créditos: {canal} — {link}" com os valores (sem quebrar se o texto tiver outra chave entre chaves)."""
    for k, v in valores.items():
        modelo = modelo.replace("{" + k + "}", str(v or ""))
    return modelo


def termos_vocabulario():
    return [x.strip() for x in str(cfg().get("vocabulario") or "").split(",") if x.strip()]


def salvar_cfg(c):
    CASA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")


def lembrar_cfg(chave, valor):
    """Grava só uma chave no config.json (sem levar os padrões nem o VNZ_SAIDA de teste junto)."""
    c = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    c[chave] = valor
    salvar_cfg(c)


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


# colunas do historico.csv. Métricas: +1 = quanto maior melhor, -1 = quanto menor melhor (relatorio)
METRICAS = {"views_tiktok": 1, "views_shorts": 1, "views_reels": 1, "retencao_%": 1,
            "ig_taxa_pulo": -1, "ig_compartilhamentos": 1, "tt_pct_completo": 1, "tt_origem_paravoce": 1,
            "yt_visualizado_vs_deslizado": 1, "yt_views_engajadas": 1}
CAMPOS_HIST = ["data", "arquivo", "modo", "titulo", "fonte", "inicio", "fim", "duracao_s",
               "tipo", "nota", "gancho", "comentarios", "congela", *METRICAS, "obs"]


def ler_historico():
    """(arquivo, colunas, linhas) do historico.csv; um CSV antigo é reescrito com as colunas novas (sem perder
    nada: coluna que não conheço vai pro fim)."""
    arq = Path(cfg()["pasta_saida"]) / "historico.csv"
    if not arq.exists():
        return arq, list(CAMPOS_HIST), []
    with open(arq, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f, delimiter=";")
        linhas, cab = list(r), list(r.fieldnames or [])
    campos = list(CAMPOS_HIST) + [k for k in cab if k and k not in CAMPOS_HIST]
    if cab != campos:
        with open(arq, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows({k: l.get(k) or "" for k in campos} for l in linhas)
    return arq, campos, linhas


def registrar(linha):
    """historico.csv na pasta de saída: evita repetir tema/trecho e guarda espaço pras métricas.
    Mesmo dia + mesmo arquivo (corte descartado no app e refeito com o mesmo número) troca a linha velha: senão o
    app grava as métricas na linha do vídeo descartado."""
    arq, campos, linhas = ler_historico()
    chave = (linha.get("data"), linha.get("arquivo"))
    if any((l.get("data"), l.get("arquivo")) == chave for l in linhas):
        linhas = [l for l in linhas if (l.get("data"), l.get("arquivo")) != chave] + [linha]
        with open(arq, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows({k: l.get(k) or "" for k in campos} for l in linhas)
        return
    novo = not arq.exists()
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
    if tem("nvidia-smi"):
        print("  … placa NVIDIA encontrada: instalando as bibliotecas dela (~1 GB na 1ª vez)")
        if subprocess.run([VENV_PY, "-m", "pip", "install", "-q", "--upgrade", *PACOTES_NVIDIA]).returncode == 0:
            lembrar_cfg("whisper_dispositivo", "auto")
            print("  ✓ transcrição pela placa de vídeo")
        else:
            print("  ✗ não deu: a transcrição segue pelo processador (mais lenta)")
    r = subprocess.run([VENV_PY, "-c", "import static_ffmpeg,shutil,sys;static_ffmpeg.add_paths(weak=True);"
                        "sys.exit(0 if shutil.which('ffmpeg') else 1)"])
    print("  ✓ ffmpeg" if r.returncode == 0 else "  ✗ ffmpeg não baixou: confira a internet e rode instalar de novo")
    if not YUNET.exists():
        print("  … baixando o detector de rosto (0,2 MB)")
        rodar([VENV_PY, "-c", f"import urllib.request,certifi,ssl;"
               f"ctx=ssl.create_default_context(cafile=certifi.where());"
               f"open(r'{YUNET}','wb').write(urllib.request.urlopen(r'{YUNET_URL}',context=ctx).read())"])
    print("  ✓ detector de rosto")
    modelo = cfg()["modelo_legenda"]
    local = MODELOS / f"faster-whisper-{modelo}"
    if modelo and not (local / "model.bin").exists():
        print(f"  … baixando o modelo da legenda ({modelo}, até uns 3 GB; demora na 1ª vez)")
        ok = subprocess.run([VENV_PY, "-c", "import sys;from faster_whisper import download_model;"
                             "download_model(sys.argv[1], output_dir=sys.argv[2])", modelo, str(local)]).returncode == 0
        print("  ✓ modelo da legenda" if ok else "  ✗ modelo da legenda não baixou: rode instalar de novo depois")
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
    if a.caminho:
        lembrar_cfg("pasta_saida", a.caminho)
        Path(a.caminho).mkdir(parents=True, exist_ok=True)
    print("Pasta de saída:", cfg()["pasta_saida"])


# =============================================================== buscar
def link_video(v):
    u = v.get("webpage_url") or v.get("url") or ""
    if "twitch" in u or "twitch" in str(v.get("ie_key") or "").lower():
        return u
    return f"https://www.youtube.com/watch?v={v.get('id')}"


def buscar(a):
    if getattr(a, "preset", None):
        usar_preset(arquivo=a.preset)
    canais = cfg().get("canais") or []
    termo = a.termo or cfg().get("nome_canal") or ""
    n = a.quantas
    avisos = []

    def procurar(busca, extra=()):
        r = subprocess.run(ytdlp() + ["--flat-playlist", "--dump-json", "--no-warnings", *extra, busca],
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

    if canais and not a.termo:
        # canais do preset: primeiro as lives (YouTube /streams, Twitch lives salvas), depois os vídeos
        lives, videos = [], []
        for c in canais:
            c = c.rstrip("/")
            if "twitch.tv" in c:
                achou = procurar(f"{c}/videos?filter=archives&sort=time", ["--playlist-end", str(n)])
                if not achou:
                    avisos.append(f"Twitch ({c}): nenhuma live salva lá agora; as lives estão no YouTube.")
                lives += achou
            else:
                lives += procurar(f"{c}/streams", ["--playlist-end", str(n)])
                videos += procurar(f"{c}/videos", ["--playlist-end", str(n)])
        vistos = lives + videos
    elif not termo:
        avisos.append("O preset não tem canais: escreva um termo pra buscar no YouTube.")
        vistos = []
    else:
        # 1º: mais recentes; se não vier nada (a busca por data do YouTube às vezes volta vazia), por relevância
        vistos = procurar(f"ytsearchdate{n * 4}:{termo}") or procurar(f"ytsearch{n * 4}:{termo}")
        vistos.sort(key=lambda v: v.get("view_count") or 0, reverse=True)
    for v in vistos:
        v["_link"] = link_video(v)
        v["_canal"] = v.get("channel") or v.get("uploader") or v.get("playlist_uploader") or ""
    if getattr(a, "json", False):
        for x in avisos:
            print(x, file=sys.stderr)
        print(json.dumps([{"titulo": v.get("title"), "canal": v["_canal"],
                           "duracao": v.get("duration") or 0, "views": v.get("view_count"), "url": v["_link"],
                           "thumb": f"https://i.ytimg.com/vi/{v.get('id')}/mqdefault.jpg" if "youtube" in v["_link"]
                           else ((v.get("thumbnails") or [{}])[-1].get("url") or "")} for v in vistos[:n * 2]],
                         ensure_ascii=False))
        return
    for x in avisos:
        print("aviso:", x)
    if not vistos:
        print("Não achei nada longo e recente. Tente um termo com --termo.")
        return
    for i, v in enumerate(vistos[:n * 2], 1):
        print(f"{i}. {v.get('title')}\n   canal: {v['_canal']} | "
              f"duração: {hms(v.get('duration') or 0)} | views: {v.get('view_count') or '?'}\n"
              f"   {v['_link']}")


# =============================================================== preparar (live → candidatos)
def eh_local(link):
    """Arquivo do PC (pasta monitorada) em vez de link."""
    return not re.match(r"https?://", str(link)) and Path(link).is_file()


def info_local(arq):
    """O mesmo formato do info do yt-dlp, pra um vídeo do PC."""
    arq = Path(arq).resolve()
    st = arq.stat()
    return {"id": f"{slug(arq.stem, 30)}-{st.st_size % 1000003:x}", "title": arq.stem, "duration": duracao(arq),
            "webpage_url": str(arq), "channel": "", "uploader": "", "extractor_key": "local"}


def info_video(url):
    if eh_local(url):
        return info_local(url)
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


_WHISPER = {}          # modelo carregado uma vez por execução (fazer com 3 cortes não carrega 3 vezes)
_SEM_CUDA = False      # a placa já falhou nesta execução: não tenta de novo


# frases que o whisper inventa no silêncio do fim (aprendeu com legenda de vídeo): "Obrigada.", "Legendas pela
# comunidade Amara.org". Só vale quando são a última frase inteira do trecho.
INVENTADA = re.compile(r"\W*(obrigad[oa]|(muito )?obrigad[oa] por assistir|tchau|legendas? (pela|por|em).*|"
                       r".*amara\.org.*|inscreva-se.*)\W*", re.I)


def achar_cuda():
    """As DLLs da NVIDIA instaladas pelo pip ficam fora do PATH: sem isso o whisper não acha a placa no Windows."""
    if os.name != "nt":
        return
    for d in Path(sys.prefix, "Lib", "site-packages", "nvidia").glob("*/bin"):
        if str(d) not in os.environ["PATH"]:
            os.environ["PATH"] = f"{d}{os.pathsep}{os.environ['PATH']}"


def juntar_palavras(ws):
    """O whisper separa "V-Spec" em "V" + "-Spec" e "30.000" em pedaços. Pedaço sem espaço na frente é continuação da
    palavra anterior: junta, senão a legenda mostra "V -SPEC"."""
    out = []
    for ini, fim, p in ws:
        if not p.strip():
            continue
        if out and not p[0].isspace():
            out[-1] = (out[-1][0], round(fim, 2), out[-1][2] + p.strip())
        else:
            out.append((round(ini, 2), round(fim, 2), p.strip()))
    return out


def whisper(audio, idioma=None, modelo=None, inicio=None, fim=None, nomes=()):
    """Palavras com tempo: [(ini, fim, palavra)]. nomes: grafias certas que devem aparecer nesse trecho."""
    global _SEM_CUDA
    from faster_whisper import WhisperModel
    modelo = modelo or cfg()["modelo_whisper"]
    local = MODELOS / f"faster-whisper-{modelo}"
    if (local / "model.bin").exists():   # cópia local: não depende do Hugging Face (que às vezes dá erro 429)
        modelo = str(local)
    kw = {}
    if inicio is not None:
        kw["clip_timestamps"] = [inicio, fim]

    prompt = ", ".join(x for x in [cfg().get("vocabulario"), *nomes] if x) or None
    eco = re.sub(r"\W+", " ", (prompt or "").lower()).strip()[:25]

    def transcrever(device, tipo):
        if (modelo, device) not in _WHISPER:
            _WHISPER[(modelo, device)] = WhisperModel(modelo, device=device, compute_type=tipo)
        m = _WHISPER[(modelo, device)]
        segs, info = m.transcribe(str(audio), language=idioma, word_timestamps=True, vad_filter=True,
                                  condition_on_previous_text=False, initial_prompt=prompt, **kw)
        palavras, total, ult, ultima = [], info.duration or 1, -1, None
        for s in segs:
            if eco and eco in re.sub(r"\W+", " ", s.text.lower()):
                continue          # em música/silêncio o modelo às vezes "repete" o vocabulário: não é fala
            novas = juntar_palavras([(w.start, w.end, w.word) for w in s.words or []])
            palavras += novas
            ultima = (s.text, len(novas))
            pct = int(s.end / total * 100)
            if pct // 5 != ult // 5:
                ult = pct
                print(f"   transcrevendo… {pct}%", flush=True)
        if ultima and ultima[1] and INVENTADA.fullmatch(ultima[0]):
            del palavras[-ultima[1]:]
        return palavras

    # Placa NVIDIA sem as bibliotecas CUDA (cublas/cudnn) só falha no meio da transcrição: aí refaz na CPU.
    # Depois de falhar uma vez, NUNCA tenta a placa de novo: a 2ª tentativa no mesmo processo não dá erro, TRAVA
    # pra sempre (o fazer com 2+ cortes parava no 2º). E o config guarda "whisper_dispositivo": "cpu" pras
    # próximas vezes (o `instalar` põe as bibliotecas e volta pra "auto").
    if _SEM_CUDA or cfg().get("whisper_dispositivo", "auto") == "cpu":
        return transcrever("cpu", "int8")
    achar_cuda()
    try:
        return transcrever("cuda", "float16")
    except Exception as e:
        _SEM_CUDA = True
        _WHISPER.pop((modelo, "cuda"), None)
        if "out of memory" in str(e).lower():     # jogo aberto ocupando a placa: só desta vez
            print("   (placa de vídeo sem memória livre: desta vez vai pelo processador)", flush=True)
        elif "cuda" in str(e).lower() or "dll" in str(e).lower() or "cublas" in str(e).lower():
            print("   (placa de vídeo sem CUDA: transcrevendo pelo processador daqui pra frente)", flush=True)
            lembrar_cfg("whisper_dispositivo", "cpu")
        return transcrever("cpu", "int8")


def ouvir_legenda(audio, nomes=()):
    """Transcrição da legenda que aparece no vídeo: modelo mais preciso. Sem ele (internet caiu na hora de baixar,
    pouca memória), usa o modelo normal em vez de perder o corte."""
    c = cfg()
    try:
        return whisper(audio, c["idioma"], c.get("modelo_legenda"), nomes=nomes)
    except Exception as e:
        if c.get("modelo_legenda") in (None, c["modelo_whisper"]):
            raise
        print(f"   (modelo {c['modelo_legenda']} não abriu: {str(e)[:120]}; legenda pelo {c['modelo_whisper']}, "
              f"confira o texto)", flush=True)
        return whisper(audio, c["idioma"], nomes=nomes)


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


# ---- sinais da plateia: chat do replay, minutagens nos comentários e "mais repetidos" do YouTube
RE_TEMPO = re.compile(r"(?<![\d:])(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?![\d:])")
LAG_CHAT = 8                      # o chat reage uns segundos depois do que acontece na live


def eh_youtube(info):
    return "youtube" in str(info.get("extractor_key") or info.get("extractor") or "").lower()


def iniciar_sinais(info, pasta, link):
    """Começa a baixar (em paralelo com a transcrição) o replay do chat, se for live do YouTube, e os ~400
    comentários mais curtidos. Devolve os processos."""
    if (pasta / "sinais.json").exists() or not eh_youtube(info):
        return []
    quieto = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    procs = []
    if "live_chat" in (info.get("subtitles") or {}) and not (pasta / "chat.live_chat.json").exists():
        procs.append(subprocess.Popen(ytdlp() + ["--skip-download", "--write-subs", "--sub-langs", "live_chat",
                                                 "--no-warnings", "-q", "-o", str(pasta / "chat"), link], **quieto))
    if not (pasta / "comentarios.info.json").exists():
        procs.append(subprocess.Popen(ytdlp() + ["--skip-download", "--write-info-json", "--write-comments",
                                                 "--no-warnings", "-q", "--extractor-args",
                                                 "youtube:max_comments=400,all,0,0;comment_sort=top",
                                                 "-o", str(pasta / "comentarios"), link], **quieto))
    return procs


def contar_chat(arq, dur):
    """Mensagens do chat por segundo da live (lê o arquivo linha a linha: o de uma live de 10 h tem ~60 MB)."""
    por_seg = [0] * (int(dur) + 120)
    with open(arq, encoding="utf-8", errors="replace") as f:
        for linha in f:
            if "addChatItemAction" not in linha:
                continue
            mm = re.search(r'"videoOffsetTimeMsec":\s*"(\d+)"', linha)
            if mm and int(mm.group(1)) // 1000 < len(por_seg):
                por_seg[int(mm.group(1)) // 1000] += linha.count('"addChatItemAction"')
    return por_seg


def minutagens(comentarios, dur):
    """[(segundo, peso)] de cada minutagem citada nos comentários ("1:23:45 kkkk"); peso cresce com as curtidas."""
    out = []
    for c in comentarios:
        peso = round(1 + math.log1p(c.get("like_count") or 0), 2)
        for h, mi, se in RE_TEMPO.findall(c.get("text") or ""):
            t = int(h or 0) * 3600 + int(mi) * 60 + int(se)
            if int(se) < 60 and 0 < t <= dur:
                out.append([t, peso])
    return out


def juntar_sinais(info, pasta, procs, espera=900):
    """Espera os downloads (até 15 min depois da transcrição) e resume tudo em sinais.json."""
    arq = pasta / "sinais.json"
    if arq.exists():
        return json.loads(arq.read_text(encoding="utf-8"))
    out = {"chat": [], "citados": [], "calor": info.get("heatmap") or [], "avisos": []}
    if procs and any(pr.poll() is None for pr in procs):
        print("   esperando o chat/comentários terminarem de baixar…", flush=True)
    limite, cortado = time.time() + espera, False
    for pr in procs:
        try:
            pr.wait(timeout=max(1, limite - time.time()))
        except subprocess.TimeoutExpired:
            pr.kill()
            cortado = True
    dur = info.get("duration") or 0
    if not eh_youtube(info):
        out["avisos"].append("fonte fora do YouTube (Twitch etc.): sem chat e sem comentários, segui só com o "
                             "áudio e a fala")
    else:
        f = pasta / "chat.live_chat.json"
        if f.exists():
            out["chat"] = contar_chat(f, dur)
        elif "live_chat" in (info.get("subtitles") or {}):
            out["avisos"].append("não consegui baixar o chat do replay; segui sem ele")
        else:
            out["avisos"].append("sem replay do chat (vídeo normal, não é live)")
        j = pasta / "comentarios.info.json"
        if j.exists():
            out["citados"] = minutagens(json.loads(j.read_text(encoding="utf-8")).get("comments") or [], dur)
        if cortado:
            out["avisos"].append("chat/comentários demoraram demais e ficaram de fora (rode preparar de novo)")
    if not cortado:
        arq.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def vale_picos(dur, picos):
    """--picos só compensa em live longa; num vídeo curto os picos somados dariam quase o vídeo inteiro."""
    return bool(picos) and dur > 1.3 * picos * (ANTES_PICO + DEPOIS_PICO)


def espalhar_picos(calor, n):
    """Os n inícios mais quentes de [(nota, início)], sem um cair dentro da janela do outro."""
    inicios = []
    for _, ini in sorted(calor, reverse=True):
        if len(inicios) >= n:
            break
        if all(abs(ini - x) > ANTES_PICO + DEPOIS_PICO for x in inicios):
            inicios.append(ini)
    return inicios


def janela_do_pico(ini, dur):
    return max(0, ini - ANTES_PICO), min(dur, ini + DEPOIS_PICO)


def transcrever_picos(audio, janelas, pasta, idioma):
    """Transcreve só esses trechos, com os tempos da live. Recorta cada um num wav: dar a live inteira pro whisper
    com clip_timestamps carrega as 10 h na memória e ainda desliga o filtro de silêncio."""
    palavras, wav = [], pasta / "pico.wav"
    for k, (s, e) in enumerate(sorted(janelas), 1):
        print(f"   pico {k}/{len(janelas)} ({hms(s)})", flush=True)
        rodar(["ffmpeg", "-y", "-v", "error", "-ss", s, "-t", e - s, "-i", audio, "-vn", "-ac", "1", "-ar", "16000", wav])
        palavras += [(round(a + s, 2), round(b + s, 2), p) for a, b, p in whisper(wav, idioma)]
    wav.unlink(missing_ok=True)
    return palavras


NAO_SERVE = 3          # código de saída do `curto` quando o vídeo não passa na checagem (não adianta tentar de novo)


def nao_serve(motivo):
    print(f"NÃO SERVE: {motivo}", flush=True)
    sys.exit(NAO_SERVE)


def sondar(arq):
    """Largura, altura e se tem áudio, pelo ffprobe."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json",
                        str(arq)], capture_output=True, text=True)
    try:
        streams = json.loads(r.stdout or "{}").get("streams") or []
    except ValueError:
        streams = []
    v = next((s for s in streams if s.get("codec_type") == "video" and s.get("width")), None)
    return {"largura": v["width"] if v else 0, "altura": v["height"] if v else 0,
            "tem_audio": any(s.get("codec_type") == "audio" for s in streams)}


def checar_curto(dur, sonda, c):
    """O motivo pra recusar um vídeo do tratamento curto, ou "" se ele serve."""
    dmin, dmax, amin = c.get("duracao_min") or 3, c.get("duracao_max") or 90, c.get("altura_min") or 0
    if not sonda["altura"]:
        return "não achei imagem no arquivo"
    if not dmin <= dur <= dmax:
        return f"tem {dur:.0f}s; o preset aceita de {dmin} a {dmax}s"
    lado = min(sonda["largura"], sonda["altura"])        # vertical ou deitado, o lado menor é a "resolução"
    if lado < amin:
        return f"resolução baixa ({sonda['largura']}x{sonda['altura']}; o preset pede {amin}p ou mais)"
    return ""


QUADROS = "quadros"                  # imagens do vídeo curto que vão pro Claude junto com a fala


def tirar_quadros(video, dur, pasta, n=4):
    """n quadros espalhados pelo vídeo (q1.jpg…), 640 px de largura, pro Claude ver o que acontece num clipe sem
    fala. Devolve os segundos de cada um (vazio se o ffmpeg não conseguiu)."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    tempos = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        arq = pasta / f"q{i + 1}.jpg"
        try:
            rodar(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                   "-vf", "scale=640:-2", "-q:v", "4", str(arq)])
        except subprocess.CalledProcessError:
            continue
        if arq.exists():
            tempos.append(t)
    return tempos


def curto(a):
    """Tratamento curto (memes, clipes): o vídeo vai inteiro. Baixa (ou usa o arquivo do PC), confere duração,
    resolução e imagem, transcreve tudo e deixa o candidatos.txt pro título e o post. Não acha momento nenhum."""
    garantir_ffmpeg()
    info = info_video(a.link)
    dono = info.get("channel") or info.get("uploader") or ("arquivo" if eh_local(a.link) else "video")
    nome = slug(f"curto-{dono}-{info.get('id')}")
    pasta = TRABALHO / nome
    pasta.mkdir(parents=True, exist_ok=True)
    usar_preset(pasta, getattr(a, "preset", None))
    c = cfg()
    dur = info.get("duration") or 0
    print(f"Vídeo curto: {info.get('title')}  ({dur:.0f}s)\nNOME: {nome}", flush=True)
    if dur and not (c.get("duracao_min") or 3) <= dur <= (c.get("duracao_max") or 90):
        nao_serve(f"tem {dur:.0f}s; o preset aceita de {c.get('duracao_min') or 3} a {c.get('duracao_max') or 90}s")
    if eh_local(a.link):
        video = Path(a.link).resolve()
    else:
        video = next(iter(pasta.glob("video.*")), None)
        if not video or duracao(video) < 0.5:
            print("1/2 baixando o vídeo inteiro…", flush=True)
            rodar(ytdlp() + ["-f", "bv*[height<=1920]+ba/b", "--merge-output-format", "mp4", "--no-playlist",
                             "--no-warnings", "-q", "-o", pasta / "video.%(ext)s", a.link])
            video = next(iter(pasta.glob("video.*")))
    dur = duracao(video)
    sonda = sondar(video)
    motivo = checar_curto(dur, sonda, c)
    if motivo:
        nao_serve(motivo)
    (pasta / "info.json").write_text(json.dumps({
        "url": info.get("webpage_url") or a.link, "arquivo": str(video), "titulo": info.get("title"),
        "canal": info.get("channel") or info.get("uploader"), "id": info.get("id"), "duracao": dur, "curto": True,
        **sonda}, ensure_ascii=False, indent=2), encoding="utf-8")
    trans = pasta / "transcricao.json"
    if sonda["tem_audio"] and not trans.exists():
        print("2/2 transcrevendo…", flush=True)
        trans.write_text(json.dumps(whisper(video, a.idioma or c["idioma"]), ensure_ascii=False), encoding="utf-8")
    palavras = [tuple(x) for x in json.loads(trans.read_text(encoding="utf-8"))] if trans.exists() else []
    fala = "\n".join(f"[{hms(s)}] {txt}" for s, _, txt in frases(palavras)) or "(sem fala: só imagem e som)"
    tempos = tirar_quadros(video, dur, pasta / QUADROS)
    quadros = (f"QUADROS: {len(tempos)} imagens do vídeo vão junto, nesta ordem: "
               f"{', '.join(hms(x) for x in tempos)}. Use pra saber o que aparece (quem, onde, o que acontece).\n\n"
               if tempos else "")
    (pasta / "candidatos.txt").write_text(
        f"VÍDEO CURTO: vai INTEIRO, sem cortar nada (00:00:00 até {hms(dur)}, {dur:.1f}s).\n"
        f"Título original: {info.get('title') or '-'}\nCanal: {dono}\n"
        f"Imagem: {sonda['largura']}x{sonda['altura']}{'' if sonda['tem_audio'] else ', sem áudio'}\n\n"
        f"{quadros}FALA:\n{fala}\n", encoding="utf-8")
    print(f"\nPRONTO PRA ESCOLHER\nLeia: {pasta / 'candidatos.txt'}\nEscreva: {pasta / 'momentos.json'}", flush=True)


def preparar(a):
    garantir_ffmpeg()
    info = info_video(a.link)
    dono = info.get("channel") or info.get("uploader") or ("arquivo" if eh_local(a.link) else "live")
    nome = slug(f"{dono}-{info.get('id')}")
    pasta = TRABALHO / nome
    pasta.mkdir(parents=True, exist_ok=True)
    usar_preset(pasta, getattr(a, "preset", None))
    (pasta / "info.json").write_text(json.dumps({
        "url": info.get("webpage_url") or a.link, "titulo": info.get("title"), "canal": info.get("channel")
        or info.get("uploader"), "id": info.get("id"), "duracao": info.get("duration")}, ensure_ascii=False,
        indent=2), encoding="utf-8")
    print(f"Live: {info.get('title')}  ({hms(info.get('duration') or 0)})\nNOME: {nome}")
    procs = iniciar_sinais(info, pasta, a.link)
    if procs:
        print("   baixando o chat do replay e os comentários em paralelo…", flush=True)
    audio = next(iter(pasta.glob("audio.*")), None)
    if not audio and eh_local(a.link):
        print("1/3 tirando o áudio do arquivo…", flush=True)
        rodar(["ffmpeg", "-y", "-v", "error", "-i", a.link, "-vn", "-c:a", "aac", "-b:a", "128k", pasta / "audio.m4a"])
        audio = pasta / "audio.m4a"
    elif not audio:
        print("1/3 baixando só o áudio…", flush=True)
        rodar(ytdlp() + ["-f", "ba[ext=m4a]/ba/b", "--no-playlist", "--no-warnings", "-q",
                         "-o", pasta / "audio.%(ext)s", a.link])
        audio = next(iter(pasta.glob("audio.*")))
    trans = pasta / "transcricao.json"
    # --picos: acha os picos só pelos sinais (volume, chat, comentários, heatmap) e transcreve só eles. Fica em
    # outro arquivo pra um preparar normal depois não achar que a live inteira já foi transcrita.
    so_picos = vale_picos(info.get("duration") or 0, getattr(a, "picos", None)) and not trans.exists()
    palavras = []
    if not so_picos:
        if not trans.exists():
            print("2/3 transcrevendo (live longa demora; deixe rodando)…", flush=True)
            p = whisper(audio, a.idioma or cfg()["idioma"])
            trans.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
        palavras = [tuple(x) for x in json.loads(trans.read_text(encoding="utf-8"))]
    print("2/3 achando os picos pelos sinais…" if so_picos else "3/3 achando os picos de reação…", flush=True)
    sinais = juntar_sinais(info, pasta, procs)
    for x in sinais.get("avisos", []):
        print("aviso:", x, flush=True)
    db = volume_por_segundo(audio)
    import numpy as np
    base = float(np.median(db)) if db else -30
    fr = frases(palavras)
    chat, citados, repet = sinais.get("chat") or [], sinais.get("citados") or [], sinais.get("calor") or []

    def chat_em(ini, fim):
        return sum(chat[max(0, int(ini) + LAG_CHAT):max(0, int(fim) + LAG_CHAT)])

    janelas = [chat_em(i, i + 60) for i in range(0, max(1, len(db) - 30), 15)] if chat else []
    taxa = float(np.median([x for x in janelas if x > 0] or [0])) / 60

    def ritmo_chat(ini, fim):
        """quantas vezes o chat está mais rápido que o normal logo depois desse trecho"""
        fim = max(fim, ini + 15)
        return chat_em(ini, fim) / (fim - ini) / taxa if taxa else 0.0

    def citado(ini, fim):
        return [p for t, p in citados if ini - 10 <= t <= fim + 5]

    def mais_repetido(ini, fim):
        return max([h.get("value") or 0 for h in repet if h["end_time"] > ini and h["start_time"] < fim] or [0])

    def etiquetas(ini, fim):
        t, r, c = "", ritmo_chat(ini, fim), citado(ini, fim)
        if r >= 2:
            t += f" [CHAT x{r:.0f}]"
        if c:
            t += f" [CITADO {len(c)}x]"
        return t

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
        plateia = (min(10, max(0, (ritmo_chat(ini, fim) - 1) * 4)) + min(12, 1.5 * sum(citado(ini, fim)))
                   + 6 * mais_repetido(ini, fim))
        calor.append((alto * 1.0 + n_pal / 25 + grit * 2.5 + plateia, ini))
    escolhidas = espalhar_picos(calor, a.picos if so_picos else a.trechos)
    if so_picos:
        arq = pasta / "transcricao_picos.json"
        if not arq.exists():
            print(f"3/3 transcrevendo só os {len(escolhidas)} picos…", flush=True)
            p = transcrever_picos(audio, [janela_do_pico(i, dur) for i in escolhidas], pasta,
                                  a.idioma or cfg()["idioma"])
            arq.write_text(json.dumps({"inicios": escolhidas, "palavras": p}, ensure_ascii=False), encoding="utf-8")
        salvo = json.loads(arq.read_text(encoding="utf-8"))
        escolhidas, fr = salvo["inicios"], frases([tuple(x) for x in salvo["palavras"]])
    linhas = [f"# {info.get('title')} | {info.get('channel') or info.get('uploader')} | {a.link}",
              "# [ALTO +XdB] = bem mais alto que o normal da live (grito, susto, surto)",
              "# [CHAT xN] = o chat ficou N vezes mais rápido logo depois dessa fala (a plateia reagiu)",
              "# [CITADO Nx] = esse minuto foi citado N vezes nos comentários do vídeo",
              *[f"# aviso: {x}" for x in sinais.get("avisos", [])], ""]
    for k, ini in enumerate(sorted(escolhidas), 1):
        s, e = janela_do_pico(ini, dur)
        extra = f" chat x{ritmo_chat(ini, ini + 60):.1f}" if chat else ""
        extra += f" | citado {len(citado(s, e))}x" if citados else ""
        extra += f" | mais repetido {mais_repetido(s, e):.0%}" if repet else ""
        linhas.append(f"===== TRECHO {k}  ({hms(s)} – {hms(e)}){extra} =====")
        for f in fr:
            if s <= f[0] < e:
                alto = marca(f[0], f[1])
                tag = f" [ALTO +{alto:.0f}dB]" if alto >= 8 else ""
                linhas.append(f"[{hms(f[0])}]{tag}{etiquetas(f[0], f[1])} {f[2]}")
        linhas.append("")
    (pasta / "candidatos.txt").write_text("\n".join(linhas), encoding="utf-8")
    # transcrição completa em blocos de 10 min, para quem quiser ler a live inteira
    (pasta / "blocos").mkdir(exist_ok=True)
    for b in range(0, 0 if so_picos else max(1, dur), 600):
        txt = [f"[{hms(f[0])}]{' [ALTO +%ddB]' % marca(f[0], f[1]) if marca(f[0], f[1]) >= 8 else ''}"
               f"{etiquetas(f[0], f[1])} {f[2]}"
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
        if d < 8 or d > 180 or int(m.get("nota") or 0) < a.nota_min or not m.get("titulo"):
            continue
        bons.append(m)
    bons.sort(key=lambda m: -int(m.get("nota") or 0))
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
    if len(final) < a.manter:
        print(f"\nSó {len(final)} momento(s) com nota {a.nota_min} ou mais: vou entregar menos que {a.manter} "
              f"(qualidade antes de volume).")
    if not final:
        print("NADA PRA FAZER: nenhum momento bom o bastante nessa live. Tente outra (buscar).")
        sys.exit(3)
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
    for sg in segmentos:
        if len(sg) == 3:          # congela: ninguém fala, só o tempo anda
            o += sg[2] + 1 / 30
            continue
        a, b = sg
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


def juntar_termos(t):
    """Não quebra linha no meio de um nome: "GTA 6", "FIFA 23" e os nomes com espaço do vocabulário ficam juntos."""
    t = re.sub(r"\b([A-ZÀ-Ú]{2,})\s+(\d+|[IVX]+)\b", "\\1\u00a0\\2", t)
    for termo in termos_vocabulario():
        if " " in termo:
            t = re.sub(re.escape(termo), lambda m: m.group(0).replace(" ", "\u00a0"), t, flags=re.I)
    return t


def quebrar_titulo(titulo, max_ch=20):
    """Quebra o título em linhas equilibradas (sem palavra órfã), sem separar os nomes (juntar_termos)."""
    t = juntar_termos(_limpo(titulo).upper())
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


def quebrar_comentario(txt, max_ch=24):
    """Comentário do canal em até 2 linhas equilibradas."""
    t = _limpo(txt)
    if len(t) <= max_ch:
        return t
    pal, meio = t.split(), len(t) / 2
    linha, resto = "", list(pal)
    while resto and len(linha) + len(resto[0]) / 2 < meio:
        linha = f"{linha} {resto.pop(0)}".strip()
    return f"{linha}\\N{' '.join(resto)}" if linha and resto else t


def escrever_ass(caminho, titulo, palavras, dur, y_leg, destaques=(), marca="", y_titulo=Y_TITULO, tweet=None,
                 comentarios=(), congela=None, marca_dagua=""):
    """Título-gancho fixo no topo (zona segura) + legenda de 1–3 palavras com a palavra falada em amarelo e
    um 'pop' de escala. Palavras de destaque (números, nomes) ficam verdes e maiores.
    tweet = {geo, topo_jogo, fonte, nome}: cabeçalho de tweet, título em frase normal, @ no topo do jogo e
    barra amarela de progresso na base do cartão.
    comentarios = [(ini, fim, texto, y)]: opinião do canal numa caixa branca estilo meme (camada original).
    congela = (ini, fim, texto, y): texto grande amarelo no quadro congelado, com um flash branco na entrada."""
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
        # caixa branca (BorderStyle 3 = caixa opaca na cor do contorno) com texto preto: cara de meme
        "Style: Coment,Montserrat ExtraBold,50,&H00141414,&H00141414,&H00FFFFFF,&H78000000,0,0,0,0,100,100,0,0,3,"
        "14,5,5,0,0,0,1",
        "Style: Cong,Montserrat ExtraBold,100,&H0000E1FF,&H0000E1FF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,"
        "10,6,5,0,0,0,1",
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
        nome = _limpo(tweet.get("nome") or "")
        arroba = _limpo(marca or "")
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
    if marca_dagua:             # canto de cima à direita, fora da zona dos botões do TikTok
        linhas.append(f"Dialogue: 4,{_t(0)},{_t(dur)},Marca,,0,0,0,,{{\\an9\\pos({L - 40},{60})}}{_limpo(marca_dagua)}")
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
    for k, (ini, fim, txt, y) in enumerate(comentarios):
        rot = 3 if k % 2 == 0 else -3     # levemente torto, alternando: cara de "colado" por cima
        linhas.append(f"Dialogue: 4,{_t(ini)},{_t(fim)},Coment,,0,0,0,,"
                      f"{{\\an5\\pos(525,{int(y)})\\frz{rot}\\fscx130\\fscy130\\t(0,140,\\fscx100\\fscy100)"
                      f"\\fad(0,160)}}{quebrar_comentario(txt)}")
    if congela:
        ini, fim, txt, y = congela
        linhas.append(f"Dialogue: 6,{_t(ini)},{_t(min(fim, ini + 0.25))},Leg,,0,0,0,,"
                      f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c&HFFFFFF&\\alpha&H30&\\t(0,230,\\alpha&HFF&)\\p1}}"
                      f"m 0 0 l {L} 0 {L} {A} 0 {A}{{\\p0}}")
        if txt:
            linhas.append(f"Dialogue: 5,{_t(ini)},{_t(fim)},Cong,,0,0,0,,"
                          f"{{\\an5\\pos(525,{int(y)})\\fscx150\\fscy150\\t(0,160,\\fscx100\\fscy100)}}"
                          f"{quebrar_comentario(txt.upper(), 16)}")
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


def _pos(v):
    """Posição (pode ser 0), par."""
    return max(0, int(v) // 2 * 2)


def filtro_layout(W, H, rosto, entrada="[0:v]", saida="[base]"):
    if rosto is None:
        # sem câmera: jogo grande no meio (cortando as bordas) sobre o próprio jogo desfocado
        gh = 1020
        if W and H and W / H < L / gh:
            # vídeo em pé ou quase quadrado (meme, Shorts): inteiro, sem cortar as bordas, o mais alto que couber
            fh = _par(min(1500, H * L / W))
            fg = f"[b]scale=-2:{fh}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2-60"
        else:
            fg = f"[b]scale=-2:{gh},crop={L}:{gh}[fg];[bg][fg]overlay=0:(H-h)/2-60"
        return (f"{entrada}split=2[a][b];[a]scale={L}:{A}:force_original_aspect_ratio=increase,crop={L}:{A},"
                f"boxblur=28:2,eq=brightness=-0.12[bg];{fg},setsar=1{saida}"), 1430, Y_TITULO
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


def filtro_tela_cheia(W, H, rosto, entrada="[0:v]", saida="[base]"):
    """O vídeo ocupa a tela toda: corta as bordas pra caber em 9:16, centrado no rosto se tiver."""
    if W / H > L / A:
        cw, ch, cy = H * L / A, H, 0
        meio = rosto[0] + rosto[2] / 2 if rosto is not None else W / 2
        cx = min(max(meio - cw / 2, 0), W - cw)
    else:
        cw, ch, cx = W, W * A / L, 0
        cy = (H - ch) / 2
    return (f"{entrada}crop={_par(cw)}:{_par(ch)}:{_pos(cx)}:{_pos(cy)},scale={L}:{A},setsar=1{saida}"), 1400, Y_TITULO


def caixa_inteira(W, H, larg, alt_max):
    """Largura, altura e topo do vídeo inteiro (sem cortar nada) numa caixa de larg x alt_max, no meio da tela."""
    vh = min(alt_max, larg * H / W)
    vw = vh * W / H
    return _par(vw), _par(vh), _pos((A - vh) / 2)


def posicoes(y0, vh):
    """Título logo acima do vídeo e legenda logo abaixo, quando sobra espaço; senão, os lugares de sempre."""
    y_tit = y0 - 150 if y0 >= 330 else Y_TITULO
    y_leg = y0 + vh + 130 if A - (y0 + vh) >= 330 else 1430
    return y_leg, y_tit


def filtro_desfocado(W, H, rosto, entrada="[0:v]", saida="[base]"):
    """O vídeo inteiro (nada cortado) sobre ele mesmo ampliado e desfocado."""
    vw, vh, y0 = caixa_inteira(W, H, L, A)
    return (f"{entrada}split=2[a][b];[a]scale={L}:{A}:force_original_aspect_ratio=increase,crop={L}:{A},"
            f"boxblur=28:2,eq=brightness=-0.12[bg];[b]scale={vw}:{vh}[fg];"
            f"[bg][fg]overlay=(W-w)/2:{y0},setsar=1{saida}"), *posicoes(y0, vh)


FUNDO = "fundo_template"            # cópia da imagem do template na pasta de trabalho (o ffmpeg lê pelo nome curto)


def filtro_template(W, H, rosto, entrada="[0:v]", saida="[base]"):
    """O vídeo inteiro numa caixa sobre a imagem do template (o vídeo é a entrada principal e a imagem se repete,
    assim a duração é a do vídeo)."""
    vw, vh, y0 = caixa_inteira(W, H, L - 120, 1300)
    return (f"{entrada}split=2[a][b];[a]scale={L}:{A},setsar=1[tela];movie={FUNDO},scale={L}:{A},setsar=1[img];"
            f"[tela][img]overlay=0:0[bg];[b]scale={vw}:{vh}[fg];[bg][fg]overlay=(W-w)/2:{y0},setsar=1{saida}"), \
        *posicoes(y0, vh)


def caixa_preto(W, H):
    """Largura, altura e topo do vídeo no layout preto: de ponta a ponta, cortando as laterais até no máximo 4:3."""
    cw = min(W, H * 4 / 3)
    return _par(cw), _par(L * H / cw), _pos((A - L * H / cw) / 2)


def filtro_preto(W, H, rosto, entrada="[0:v]", saida="[base]"):
    """O vídeo de ponta a ponta (laterais cortadas até 4:3, que enche mais a tela) no meio de um fundo preto."""
    cw, vh, y0 = caixa_preto(W, H)
    return (f"{entrada}crop={cw}:{_par(H)}:(iw-{cw})/2:0,scale={L}:{vh},setsar=1,"
            f"pad={L}:{A}:0:{y0}:black{saida}"), *posicoes(y0, vh)


def retangulo_video(estilo, W, H):
    """(x, y, largura, altura) do vídeo na tela final, nos layouts em que ele fica numa caixa; None nos outros."""
    if estilo == "preto":
        _, vh, y0 = caixa_preto(W, H)
        return 0, y0, L, vh
    if estilo in ("desfocado", "template"):
        vw, vh, y0 = caixa_inteira(W, H, *((L, A) if estilo == "desfocado" else (L - 120, 1300)))
        return _pos((L - vw) / 2), y0, vw, vh
    return None


def lugar_marca(canto, estilo, W, H):
    """Onde a imagem da marca d'água entra (expressão do overlay do ffmpeg)."""
    caixa = retangulo_video(estilo, W, H) if canto == "video_baixo_esquerda" else None
    if not caixa:
        return "W-w-40:40"
    x, y, _, vh = caixa
    return f"{x + 24}:{y + vh}-h-24"


LAYOUTS = {"tela_cheia": filtro_tela_cheia, "desfocado": filtro_desfocado, "template": filtro_template,
           "preto": filtro_preto}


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


def logo_tweet():
    """O logo redondo do cabeçalho: o do preset (vazio = sem logo). Sem preset, o da pasta marca\\ da skill."""
    if _PRESET:
        return Path(_PRESET["logo"]).expanduser() if _PRESET.get("logo") else None
    return LOGO


def moldura_tweet(geo, destino, logo=None):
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
    if logo and Path(logo).exists():
        d, cx, cy = 104, 108, 96
        logo = cv2.imdecode(np.fromfile(str(logo), np.uint8), cv2.IMREAD_COLOR)
        logo = cv2.resize(logo, (d, d), interpolation=cv2.INTER_AREA)
        circ = np.zeros((d, d), np.uint8)
        cv2.circle(circ, (d // 2, d // 2), d // 2 - 1, 255, -1, cv2.LINE_AA)
        a = circ[..., None] / 255.0
        area = m[cy - d // 2:cy + d // 2, cx - d // 2:cx + d // 2]
        area[..., :3] = (logo * a + area[..., :3] * (1 - a)).astype(np.uint8)
    ok, buf = cv2.imencode(".png", m)
    buf.tofile(str(destino))


def analisar_tela(video, rosto):
    """Acha (1) a caixa da câmera do streamer, (2) as faixas pretas de cima/baixo do vídeo e (3) os overlays
    fixos de terceiros fora da câmera (logo da Twitch/Kick, patrocinador, QR code) pra desfocar.

    A borda da caixa da câmera é uma linha que fica PARADA o vídeo todo, enquanto jogo e streamer mudam. Então:
    pega 16 quadros, calcula as bordas de cada um e fica só com as que aparecem em todos (mínimo). Do rosto pra
    fora, a primeira linha fixa forte em cada direção é a borda da caixa.
    Devolve {"cam": (x, y, w, h) ou None, "y0": topo do conteúdo, "y1": base do conteúdo,
    "logos": [(x, y, w, h)]} em pixels do vídeo."""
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
    out = {"cam": None, "y0": 0, "y1": H, "logos": []}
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
    if rosto is not None:
        out["cam"] = caixa_camera(qs, rosto, esc, y0, y1)
    out["logos"] = achar_logos(pilha, qs, rosto, out["cam"], esc, y0, y1)
    return out


def caixa_camera(qs, rosto, esc, y0, y1):
    """Do rosto pra fora, a primeira linha fixa forte em cada direção é a borda da caixa da câmera.
    Devolve (x, y, w, h) em pixels do vídeo, ou None."""
    import cv2
    import numpy as np
    h, w = qs[0].shape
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
        return None
    m = 3  # tira a própria linha da borda
    return (int((esq + m) / esc), int((topo + m) / esc), int((bw - 2 * m) / esc), int((bh - 2 * m) / esc))


def achar_logos(pilha, qs, rosto, cam, esc, y0, y1):
    """Overlay de terceiros (logo da Twitch/Kick, patrocinador, QR code) é o que fica IGUAL nos 16 quadros e tem
    desenho (borda forte), enquanto jogo e pessoa mudam. Fica só com manchas pequenas, perto da borda da tela e
    fora da câmera. Se a cena inteira é parada (câmera fixa, podcast), não dá pra separar: não desfoca nada.
    Limite: HUD fixo do jogo (minimapa) também é parado e pode entrar. Devolve [(x, y, w, h)] em pixels do vídeo."""
    import cv2
    import numpy as np
    h, w = pilha.shape[1:]
    desvio = pilha.std(axis=0)
    borda = np.min([cv2.magnitude(cv2.Sobel(q, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(q, cv2.CV_32F, 0, 1, ksize=3))
                    for q in qs], axis=0)
    fixo = ((desvio < 6) & (borda > 60)).astype(np.uint8) * 255
    fixo[:y0], fixo[y1:] = 0, 0
    if cam:   # a caixa achada às vezes é menor que a câmera de verdade: a parede atrás dele também é "parada"
        x, y, cw, ch = [int(v * esc) for v in cam]
        fx_, fy_ = int(cw * 0.3) + 8, int(ch * 0.2) + 8
        fixo[max(0, y - fy_):y + ch + fy_, max(0, x - fx_):x + cw + fx_] = 0
    elif rosto is not None:
        fx, fy, fw, fh = [int(v * esc) for v in rosto]
        fixo[max(0, fy - fh):fy + 2 * fh, max(0, fx - fw):fx + 2 * fw] = 0
    altura = max(1, y1 - y0)
    if (fixo > 0).sum() / (w * altura) > 0.06:
        return []
    junto = cv2.morphologyEx(fixo, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(junto)
    achados = []
    for k in range(1, n):
        x, y, bw, bh, area = [int(v) for v in stats[k]]
        if not 0.0003 * w * altura < bw * bh < 0.04 * w * altura or min(bw, bh) < 8:
            continue                                  # pontinho, linha (borda de caixa) ou bloco grande demais
        if area / (bw * bh) < 0.25:
            continue                                  # caixa quase vazia = linhas soltas, não um logo
        if not (x < 0.18 * w or x + bw > 0.82 * w or y < y0 + 0.18 * altura or y + bh > y1 - 0.18 * altura):
            continue                                  # logo de overlay fica no canto/borda, não no meio
        achados.append((bw * bh, x, y, bw, bh))
    achados.sort(reverse=True)
    m = 6
    return [(int(max(0, x - m) / esc), int(max(0, y - m) / esc), int((bw + 2 * m) / esc), int((bh + 2 * m) / esc))
            for _, x, y, bw, bh in achados[:4]]


def filtro_desfoque(caixas, W, H, entrada="[0:v]"):
    """Pixeliza + desfoca as áreas de logo de terceiros antes do layout. Devolve (filtro, saída)."""
    caixas = [(min(_par(x), W - 2), min(_par(y), H - 2)) + (w, h) for x, y, w, h in caixas]
    caixas = [(x, y, _par(min(w, W - x)), _par(min(h, H - y))) for x, y, w, h in caixas]
    if not caixas:
        return "", entrada
    n = len(caixas)
    partes = [f"{entrada}split={n + 1}[dz0]" + "".join(f"[dl{k}]" for k in range(n))]
    atual = "[dz0]"
    for k, (x, y, w, h) in enumerate(caixas):
        partes.append(f"[dl{k}]crop={w}:{h}:{x}:{y},scale={_par(w / 16)}:{_par(h / 16)},"
                      f"scale={w}:{h}:flags=bicubic,gblur=sigma=6[db{k}]")
        prox = "[src]" if k == n - 1 else f"[dz{k + 1}]"
        partes.append(f"{atual}[db{k}]overlay={x}:{y}{prox}")
        atual = prox
    return ";".join(partes), "[src]"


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


MARCA_IMG = "marca_dagua_img"        # cópia da imagem da marca d'água na pasta de trabalho


def montar(video, segmentos, ass_nome, saida, layout, cwd, flash=0, tweet=None, foco=None, normalizar=True,
           marca_img=0, marca_xy="W-w-40:40"):
    """Corta os pedaços, alterna zoom (punch-in) a cada corte, junta, põe legenda e normaliza o áudio.
    tweet = (geo, moldura.png): o zoom mexe só no cartão, que depois vai pra tela branca com a moldura por cima.
    marca_img = largura máxima (px) da imagem da marca d'água; 0 = sem imagem. marca_xy = onde ela fica (overlay).
    Segmento (p, p, dur) = congela: 1 quadro parado em p, zoom forte na reação (foco = y da câmera), sem som."""
    filtro_base = layout[0]
    bw, bh = (tweet[0]["w"], tweet[0]["h"]) if tweet else (L, A)
    n = len(segmentos)
    partes = [filtro_base, f"[base]split={n}" + "".join(f"[v{i}]" for i in range(n)),
              f"[0:a]aresample=48000,asplit={n}" + "".join(f"[a{i}]" for i in range(n))]
    cat = ""
    for i, sg in enumerate(segmentos):
        if len(sg) == 3:
            p, _, dc = sg
            cw, ch = _par(bw / ZOOM_CONGELA), _par(bh / ZOOM_CONGELA)
            cy = bh / 2 if foco is None else foco
            y = _par(min(max(cy - ch / 2, 0), bh - ch)) if bh > ch else 0
            partes.append(f"[v{i}]trim=start={p:.3f}:duration=0.2,setpts=PTS-STARTPTS,fps=30,trim=end_frame=1,"
                          f"crop={cw}:{ch}:{_par((bw - cw) / 2)}:{y},scale={bw}:{bh},"
                          f"eq=saturation=1.3:contrast=1.1,setsar=1,tpad=stop_mode=clone:stop_duration={dc:.3f}[vv{i}]")
            partes.append(f"[a{i}]atrim=start={p:.3f}:duration=0.05,asetpts=PTS-STARTPTS,volume=0,"
                          f"apad=whole_dur={dc + 1 / 30:.3f}[aa{i}]")
            cat += f"[vv{i}][aa{i}]"
            continue
        a, b = sg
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
    fim_v = "[vl]" if marca_img else "[v]"
    if tweet:
        geo, moldura = tweet
        entradas += ["-i", moldura]
        partes.append(f"[vc]pad={L}:{A}:{geo['x']}:{geo['y']}:white[pd];[pd][1:v]overlay=0:0[vm]")
        partes.append(f"[vm]format=yuv420p,ass={ass_nome}:fontsdir=fontes{fim_v}")
    else:
        partes.append(f"[vc]format=yuv420p,ass={ass_nome}:fontsdir=fontes{fim_v}")
    if marca_img:               # imagem 70% opaca, até marca_img px de largura (padrão: canto de cima à direita)
        partes.append(f"movie={MARCA_IMG},scale='min({int(marca_img)},iw)':-1,format=rgba,colorchannelmixer=aa=0.7[mk];"
                      f"[vl][mk]overlay={marca_xy},format=yuv420p[v]")
    partes.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=11[aout]" if normalizar else "[ac]anull[aout]")
    rodar(["ffmpeg", "-y", "-v", "error", "-stats", *entradas, "-filter_complex", ";".join(partes),
           "-map", "[v]", "-map", "[aout]", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
           "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-movflags", "+faststart", saida], cwd=cwd)


def escolher_capa(video, dur, capa="auto"):
    """Milissegundo do quadro da capa. auto = o mais nítido e colorido entre 0,5 s e o primeiro terço (no máx.
    15 s): quadro tremido, preto ou de transição não vira capa."""
    if capa == "inicio":
        return 0
    if isinstance(capa, (int, float)) and not isinstance(capa, bool):
        return int(min(max(capa, 0), max(dur - 0.1, 0)) * 1000)
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(str(video))
    melhor, nota_melhor = 1000, -1.0
    t = 0.5
    while t <= max(0.6, min(15.0, dur / 3)):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, q = cap.read()
        if not ok:
            break
        cinza = cv2.cvtColor(cv2.resize(q, (270, 480)), cv2.COLOR_BGR2GRAY)
        nitidez = cv2.Laplacian(cinza, cv2.CV_64F).var()
        cor = float(np.mean(cv2.cvtColor(cv2.resize(q, (270, 480)), cv2.COLOR_BGR2HSV)[..., 1]))
        nota = nitidez * (0.5 + cor / 255) * (0.2 if cinza.mean() < 25 else 1)
        if nota > nota_melhor:
            melhor, nota_melhor = int(t * 1000), nota
        t += 0.5
    cap.release()
    return melhor


def baixar_trecho(url, s, e, destino):
    if eh_local(url):
        print(f"   recortando {hms(s)}–{hms(e)} do arquivo…", flush=True)
        rodar(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.2f}", "-t", f"{e - s:.2f}", "-i", url, "-c:v", "libx264",
               "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "192k", destino])
        return
    print(f"   baixando só {hms(s)}–{hms(e)}…", flush=True)
    # O YouTube às vezes recusa (403) e minutos depois libera o mesmo trecho: espera e tenta de novo.
    for tentativa in range(3):
        if tentativa:
            print(f"   o YouTube recusou; tento de novo em {20 * tentativa}s…", flush=True)
            time.sleep(20 * tentativa)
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


def nome_trecho(ini, fim):
    """Pelo tempo na live, não pela posição na lista: outro momento da mesma live não pode reaproveitar este vídeo."""
    return f"trecho_{ini:.1f}-{fim:.1f}.mp4"


def frase(t):
    """Título em frase normal, com os nomes do vocabulário escritos certo (GTA, LOUD...)."""
    t = t.strip()
    if t.isupper():
        t = t.capitalize()
    for termo in termos_vocabulario():
        t = re.sub(rf"\b{re.escape(termo)}\b", termo, t, flags=re.I)
    return t


def juntar_hashtags(*textos):
    """As do preset primeiro, depois as do corte; sem repetir (maiúscula/minúscula conta como a mesma)."""
    vistas = {}
    for texto in textos:
        for tag in re.findall(r"#[\w]+", texto or ""):
            vistas.setdefault(tag.lower(), tag)
    return " ".join(vistas.values())


def texto_post(m, credito, arquivos=None):
    """Texto do .txt. arquivos = {"tiktok_shorts": nome, "instagram": nome}: diz qual arquivo vai em qual rede."""
    c = cfg()
    tags = juntar_hashtags(c.get("hashtags_padrao"), m.get("hashtags"))
    rodape = preencher(c.get("rodape") or "", marca=c.get("marca"))
    topo = ""
    if arquivos:
        topo = (f"ARQUIVOS:\n• TikTok e YouTube Shorts → {arquivos['tiktok_shorts']}\n"
                + (f"• Instagram Reels → {arquivos['instagram']} (tela cheia, sem borda)\n" if arquivos.get("instagram")
                   else "") + "\n")
    return (f"{topo}TÍTULO (YouTube Shorts, até 100 letras):\n{m.get('titulo_youtube') or frase(m['titulo'])} #shorts\n\n"
            f"LEGENDA (TikTok / Reels):\n{m.get('post') or frase(m['titulo'])}\n\n"
            f"PERGUNTA PRA FIXAR NOS COMENTÁRIOS:\n{m.get('pergunta') or 'O que você achou? Comenta aí 👇'}\n\n"
            f"HASHTAGS:\n{tags}\n\n{credito}\n" + (f"{rodape}\n" if rodape else ""))


def escrever_textos(pasta, base, m, info, dur, arquivos, capa_ms=None):
    """Ficha (.json) e texto dos posts (.txt) do corte. O .txt fica por último: é ele que diz pro postador que o corte
    está pronto, e nessa hora a ficha já precisa estar lá dizendo se falta aprovar."""
    url = info.get("url") or ""
    local = not re.match(r"https?://", url)
    fonte = url if local or info.get("curto") else f"{url}{'&' if '?' in url else '?'}t={int(seg(m['inicio']))}s"
    auto = m.get("auto") or {}              # só o modo automático (clipper/) preenche
    ficha = {"id": auto.get("id"), "origem": auto.get("origem", "manual"), "aprovacao": auto.get("aprovacao", "aprovado"),
             "fonte": fonte, "video": info.get("titulo"), "canal": info.get("canal"), "inicio": m["inicio"],
             "fim": m["fim"], "duracao_s": round(dur), "nota": m.get("nota"), "tipo": m.get("tipo", ""),
             "porque": m.get("porque", ""), "titulo": m["titulo"], "legenda": m.get("post") or frase(m["titulo"]),
             "hashtags": m.get("hashtags", ""), "criado_em": dt.datetime.now().isoformat(timespec="seconds"),
             # de qual preset é: o postador usa a conta e a cadência dele
             "preset": auto.get("preset") or _PRESET.get("preset") or None}
    if capa_ms is not None:
        ficha["capa_ms"] = capa_ms
    (pasta / f"{base}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=2), encoding="utf-8")
    # arquivo do PC: sem link pra creditar (e o caminho da sua pasta não vai pro post). Crédito sem {link} (ex.: os
    # @ do criador) vai igual: é o que marca o dono do vídeo no post.
    modelo = cfg().get("credito") or ""
    credito = "" if local and "{link}" in modelo else preencher(modelo, canal="" if local else info.get("canal"),
                                                                link=fonte, minuto=m["inicio"])
    (pasta / f"{base}.txt").write_text(texto_post(m, credito, arquivos), encoding="utf-8")


# ---- camada original: comentários do canal e congela, na linha do tempo do vídeo editado
def tempo_no_bruto(v, s, off):
    """'em' do momentos.json → segundos dentro do trecho baixado. Aceita o tempo da live ("01:12:10", o mesmo do
    candidatos.txt) ou, se for menor que o início do corte, o tempo dentro do corte ("00:05")."""
    t = seg(v)
    if t < s - 1:
        t += s
    return t - off


def no_editado(t, segmentos, flash):
    """Tempo do trecho bruto → tempo no vídeo editado (depois dos cortes secos, do gancho e do congela)."""
    o = 0.0
    for k, sg in enumerate(segmentos):
        if len(sg) == 3:
            o += sg[2] + 1 / 30
            continue
        a, b = sg
        if k >= flash and t < b:
            return o + max(0.0, t - a)
        o += b - a
    return None


def inserir_congela(segmentos, flash, p, dur):
    """Parte o segmento que contém p e põe um congela (p, p, dur) no meio. Não mexe no gancho."""
    out, feito = [], False
    for k, sg in enumerate(segmentos):
        a, b = sg
        if not feito and k >= flash and p < b - 0.25:
            pp = max(p, a)
            if pp - a > 0.05:
                out.append((a, pp))
            out.append((pp, pp, dur))
            out.append((pp, b))
            feito = True
        else:
            out.append(sg)
    return out, feito


def janela_congela(segmentos):
    o = 0.0
    for sg in segmentos:
        if len(sg) == 3:
            return o, o + sg[2] + 1 / 30
        o += sg[1] - sg[0]
    return None


def tempos_comentarios(m, segmentos, flash, s, e, off, dur):
    """[(ini, fim, texto)] dos comentários: ~2 s cada, sem cobrir o gancho, o congela nem um ao outro. Máx. 3."""
    jc = janela_congela(segmentos)
    livre = segmentos[0][1] - segmentos[0][0] if flash else 0.0
    out = []
    for cm in sorted((x for x in m.get("comentarios") or [] if x.get("texto") and x.get("em") is not None),
                     key=lambda x: seg(x["em"])):
        tb = tempo_no_bruto(cm["em"], s, off)
        t = no_editado(tb, segmentos, flash)
        if t is None and tb <= e - off + 1:     # depois da última fala, mas dentro do corte: fecha o vídeo
            t = dur - DUR_COMENT - 0.1
        if t is None or tb < s - off - 1:
            print(f"   (comentário fora do corte, pulei: {cm['texto']})", flush=True)
            continue
        ini = max(t, livre)
        if jc and ini < jc[1] and ini + DUR_COMENT > jc[0]:
            ini = jc[1] + 0.1
        fim = min(ini + DUR_COMENT, dur - 0.05)
        if fim - ini < 0.8:
            continue
        out.append((ini, fim, cm["texto"]))
        livre = fim + 0.3
    return out[:3]


def tipo_gancho(titulo, flash):
    """Fórmula do título (pro relatório): nome / número / negação / pergunta / afirmação (+flash)."""
    t = frase(titulo).lower()
    p4 = t.split()[:4]
    if "?" in t:
        f = "pergunta"
    elif re.search(r"\d", " ".join(p4)):
        f = "número"
    elif any(x in ("não", "nao", "ninguém", "ninguem", "nunca", "nem") for x in p4):
        f = "negação"
    elif p4 and p4[0] in {x.split()[0].lower() for x in termos_vocabulario() + [cfg().get("nome_canal") or ""] if x}:
        f = "nome"
    else:
        f = "afirmação"
    return f + ("+flash" if flash else "")


def fazer(a):
    garantir_ffmpeg()
    pasta = TRABALHO / a.nome
    usar_preset(pasta, getattr(a, "preset", None))
    info = json.loads((pasta / "info.json").read_text(encoding="utf-8"))
    escolhidos = json.loads((pasta / "escolhidos.json").read_text(encoding="utf-8"))
    (pasta / "fontes").mkdir(exist_ok=True)
    for f in FONTES.glob("*.ttf"):
        shutil.copy2(f, pasta / "fontes" / f.name)
    saida_dia = pasta_do_dia()
    c = cfg()
    estilo = getattr(a, "estilo", None) or c.get("estilo", "tweet")
    versao_ig = estilo == "tweet" and c.get("versao_ig", False)   # o Vini quer o mesmo vídeo em todas as redes
    if estilo == "template":
        fundo = Path(c.get("template") or "").expanduser()
        if fundo.is_file():
            shutil.copy2(fundo, pasta / FUNDO)
        else:
            print(f"aviso: não achei a imagem do template ({c.get('template') or 'vazio'}); usei o desfocado", flush=True)
            estilo = "desfocado"
    marca_dagua, marca_img = c.get("marca_dagua") or "", 0
    if marca_dagua.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        if Path(marca_dagua).expanduser().is_file():
            shutil.copy2(Path(marca_dagua).expanduser(), pasta / MARCA_IMG)
            marca_img = int(c.get("marca_dagua_largura") or 220)
        else:
            print(f"aviso: não achei a imagem da marca d'água ({marca_dagua}); segui sem", flush=True)
        marca_dagua = ""
    logo = logo_tweet()
    fonte_tw = fontes_tweet(pasta / "fontes") if estilo == "tweet" else None
    so = {int(x) for x in re.findall(r"\d+", getattr(a, "so", None) or "")}   # --so 3  ou  --so 1,3
    inteiro = bool(info.get("curto"))           # tratamento curto: vai inteiro, sem gancho, congela nem corte seco
    falhas = []
    for i, m in enumerate(escolhidos, 1):
        if so and i not in so:
            continue
        s, e = seg(m["inicio"]), seg(m["fim"])
        if inteiro:
            s, e = 0.0, float(info.get("duracao") or e)
            m = {**m, "gancho": None, "congela": None}
        g = m.get("gancho") or {}
        gs, ge = (seg(g["inicio"]), seg(g["fim"])) if g.get("inicio") and g.get("fim") else (None, None)
        if gs is not None and (ge - gs > 3.5 or ge <= gs):
            ge = gs + 3.0
        ini_dl = min(s, gs if gs is not None else s) - 1.5
        fim_dl = max(e, ge if ge is not None else e) + 2.0
        ini_dl = max(0, ini_dl)
        if inteiro:
            ini_dl, fim_dl = 0.0, e
        print(f"\n[{i}/{len(escolhidos)}] {m['titulo']}")
        bruto = pasta / nome_trecho(ini_dl, fim_dl)
        if not bruto.exists() or duracao(bruto) < 1:
            try:
                baixar_trecho(info.get("arquivo") or info["url"], ini_dl, fim_dl, str(bruto))
            except (subprocess.CalledProcessError, SystemExit):
                bruto.unlink(missing_ok=True)          # pedaço quebrado: na próxima vez baixa do zero
                print("   ✗ não consegui baixar esse trecho. Pulei e sigo com os outros.", flush=True)
                falhas.append(i)
                continue
        off = ini_dl
        print("   ouvindo o trecho pra legenda exata…", flush=True)
        palavras = ouvir_legenda(bruto, m.get("destaques") or [])
        db, passo = db_janelas(bruto)
        if inteiro:
            segmentos = [(0.0, duracao(bruto))]
        elif not c.get("cortar_silencio", True):
            segmentos = [(s - off, e - off)]
        else:
            segmentos = cortes_secos(palavras, s - off, e - off, db, passo)
        flash = 0
        if gs is not None:
            segmentos = [(gs - off, ge - off)] + segmentos
            flash = 1
        cong = (m.get("congela") or {}) if c.get("congela") else {}
        if cong.get("em") is not None:
            dc = min(2.5, max(0.5, float(cong.get("dur") or 1.0)))
            segmentos, ok = inserir_congela(segmentos, flash, tempo_no_bruto(cong["em"], s, off), dc)
            if not ok:
                print("   (congela fora do corte, pulei)", flush=True)
        pal_edit, dur = remapear(palavras, segmentos)
        jc = janela_congela(segmentos)
        coments = tempos_comentarios(m, segmentos, flash, s, e, off, dur) if c.get("comentarios_tela") else []
        W, H, rosto = achar_camera(bruto)
        tela = analisar_tela(bruto, rosto)
        logos = tela["logos"] if c.get("desfocar_overlay", True) else []
        pre, ent = filtro_desfoque(logos, W, H)
        print(f"   câmera: {'caixa ' + str(tela['cam']) if tela['cam'] else 'pelo rosto' if rosto is not None else 'não tem'};"
              f" conteúdo y {tela['y0']}–{tela['y1']}; logos desfocados: {logos or 'nenhum'}", flush=True)
        n = proximo_numero(saida_dia)
        base = f"{n:02d} - {nome_arquivo(m['titulo'])}"
        versoes = [(estilo, f"{base}.mp4")] + ([("classico", f"{base}_ig.mp4")] if versao_ig else [])
        for est, nome_mp4 in versoes:
            suf = "_ig" if nome_mp4.endswith("_ig.mp4") else ""
            ass = pasta / f"legenda_{i:02d}{suf}.ass"
            if est == "tweet":
                geo = geo_tweet(m["titulo"])
                moldura = f"moldura_{i:02d}.png"
                moldura_tweet(geo, pasta / moldura, logo)
                layout = filtro_tweet(W, H, rosto, geo, tela, entrada=ent)
                foco = geo["cam_h"] / 2 if rosto is not None else None
                y_com = layout[2] - 70 if rosto is not None else geo["y"] + 170
                extra = {"tweet": {"geo": geo, "topo_jogo": layout[2], "fonte": fonte_tw, "nome": c.get("nome_canal")}}
                tweet = (geo, moldura)
            elif est in LAYOUTS:
                layout = LAYOUTS[est](W, H, rosto, entrada=ent)
                foco = None
                y_com = 600
                extra = {"y_titulo": layout[2]}
                tweet = None
            else:
                layout = filtro_layout(W, H, rosto, entrada=ent)
                foco = CAM_H / 2 if rosto is not None else None
                y_com = CAM_H + 300 if rosto is not None else 600   # entre o título (y=700) e a legenda
                extra = {"y_titulo": layout[2]}
                tweet = None
            layout = ((pre + ";" if pre else "") + layout[0], layout[1], layout[2])
            escrever_ass(ass, m["titulo"] if c.get("titulo_na_tela", True) else "",
                         pal_edit if c.get("legenda", True) else [], dur, layout[1], m.get("destaques", []),
                         c.get("marca", ""), comentarios=[(x, y, t, y_com) for x, y, t in coments],
                         congela=(jc[0], jc[1], cong.get("texto") or "", layout[1]) if jc else None,
                         marca_dagua=marca_dagua, **extra)
            print(f"   montando {nome_mp4} ({dur:.0f}s, {len(segmentos)} pedaços, estilo {est}, "
                  f"{len(coments)} comentário(s){', congela' if jc else ''})…", flush=True)
            montar(bruto.name, segmentos, ass.name, saida_dia / nome_mp4, layout, pasta, flash, tweet, foco,
                   normalizar=c.get("normalizar_audio", True), marca_img=marca_img,
                   marca_xy=lugar_marca(c.get("marca_dagua_canto"), est, W, H))
            print(f"   ✓ {saida_dia / nome_mp4}")
        arquivos = {"tiktok_shorts": versoes[0][1], "instagram": versoes[1][1] if versao_ig else versoes[0][1]}
        capa_ms = escolher_capa(saida_dia / versoes[0][1], dur, c.get("capa", "auto"))
        print(f"   capa: quadro de {capa_ms / 1000:.1f}s", flush=True)
        escrever_textos(saida_dia, base, m, info, dur, arquivos, capa_ms)
        registrar({"data": dt.date.today().isoformat(), "arquivo": versoes[0][1], "modo": "reacao",
                   "titulo": m["titulo"], "fonte": info.get("url"), "inicio": m["inicio"], "fim": m["fim"],
                   "duracao_s": round(dur), "tipo": m.get("tipo", ""), "nota": m.get("nota", ""),
                   "gancho": tipo_gancho(m["titulo"], flash), "comentarios": " | ".join(t for _, _, t in coments),
                   "congela": cong.get("texto", "") if jc else ""})
    if falhas:
        lista = ",".join(map(str, falhas))
        print(f"\nFALTOU {len(falhas)} corte(s): o download não deu. Os outros estão em {saida_dia}.\n"
              f"Pra fazer só o que faltou, sem repetir os prontos:  vnz fazer {a.nome} --so {lista}")
        sys.exit(4)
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
        palavras = ouvir_legenda(voz, r.get("destaques") or [])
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
    (saida_dia / f"{base}.txt").write_text(texto_post(r, r.get("credito") or ""), encoding="utf-8")
    registrar({"data": dt.date.today().isoformat(), "arquivo": mp4.name, "modo": "curiosidade",
               "titulo": r["titulo"], "fonte": "narrado", "duracao_s": round(dur)})
    print(f"✓ {mp4}\nCORTES PRONTOS em {saida_dia}")


# =============================================================== status
def status(_a):
    c = cfg()
    hoje = Path(c["pasta_saida"]) / dt.date.today().isoformat()
    feitos = sorted(f for f in hoje.glob("*.mp4") if not f.stem.endswith("_ig")) if hoje.exists() else []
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


# =============================================================== relatorio
def numero(v):
    """'12,5%' / '1.234' / '3,4 mil' / '2k' → float (ou None)."""
    t = str(v or "").strip().lower().replace("%", "").replace(" ", "")
    mult = 1
    for suf, x in (("mil", 1e3), ("mi", 1e6), ("k", 1e3), ("m", 1e6)):
        if t.endswith(suf):
            mult, t = x, t[:-len(suf)]
            break
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:
        t = t.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t) * mult
    except ValueError:
        return None


def relatorio(_a):
    """Dá uma nota de desempenho (0–100) pra cada vídeo com métricas e mostra o que funcionou melhor."""
    _, _, linhas = ler_historico()
    linhas = [l for l in linhas if (l.get("modo") or "reacao") == "reacao"]
    notas, usadas = {}, []
    for met, sentido in METRICAS.items():
        vals = [(i, numero(l.get(met))) for i, l in enumerate(linhas)]
        vals = sorted((x, i) for i, x in vals if x is not None)
        if len(vals) < 2:
            continue
        usadas.append(met)
        for pos, (_, i) in enumerate(vals):
            r = pos / (len(vals) - 1)       # posição no ranking dessa métrica (0 = pior, 1 = melhor)
            notas.setdefault(i, []).append(r if sentido > 0 else 1 - r)
    com = [(sum(v) / len(v) * 100, linhas[i]) for i, v in notas.items()]
    print(f"Histórico: {len(linhas)} corte(s); {len(com)} com métricas.")
    if len(com) < 3:
        print("Preciso de pelo menos 3 vídeos com métricas preenchidas (no app, aba Histórico, ou direto no "
              "historico.csv). Colunas: " + ", ".join(METRICAS))
        return
    print("Métricas usadas: " + ", ".join(usadas) + "\n(nota 0–100 = posição média do vídeo em cada métrica;"
          " taxa de pulo conta ao contrário)\n")

    def n_coment(l):
        k = len([x for x in (l.get("comentarios") or "").split(" | ") if x.strip()])
        return f"{k} comentário(s) na tela"

    def faixa(l):
        d = numero(l.get("duracao_s")) or 0
        return "até 30 s" if d <= 30 else "31–45 s" if d <= 45 else "46–61 s" if d <= 61 else "mais de 61 s"

    grupos = [("Tipo de momento", lambda l: l.get("tipo") or "(sem dado)"),
              ("Gancho (fórmula do título)", lambda l: (l.get("gancho") or "(sem dado)").split("+")[0]),
              ("Gancho flash-forward", lambda l: "(sem dado)" if not l.get("gancho") else
               "com flash-forward" if "flash" in l["gancho"] else "sem flash-forward"),
              ("Comentários na tela", n_coment),
              ("Congela", lambda l: "com congela" if l.get("congela") else "sem congela"),
              ("Duração", faixa)]
    melhores = {}
    for nome, chave in grupos:
        soma = {}
        for nota, l in com:
            soma.setdefault(chave(l), []).append(nota)
        ordem = sorted(soma.items(), key=lambda kv: -sum(kv[1]) / len(kv[1]))
        print(nome)
        for k, v in ordem:
            print(f"  {sum(v) / len(v):5.0f}  {k}  (n={len(v)})")
        validos = [(k, v) for k, v in ordem if len(v) >= 2 and k != "(sem dado)"]
        if validos:
            melhores[nome] = validos[0][0]
        print()
    print("Top 3 vídeos:")
    for nota, l in sorted(com, key=lambda x: -x[0])[:3]:
        print(f"  {nota:5.0f}  {l.get('titulo')}  [{l.get('tipo') or '?'} | {l.get('gancho') or '?'}]")
        if l.get("comentarios"):
            print(f"         comentários: {l['comentarios']}")
    if melhores:
        print("\nFaça mais disso (grupos com 2+ vídeos):")
        for k, v in melhores.items():
            print(f"  • {k}: {v}")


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
    p.add_argument("--preset", help="preset.json do nicho (canais e nome pra buscar)")
    p.set_defaults(f=buscar)
    p = sub.add_parser("preparar")
    p.add_argument("link")
    p.add_argument("--idioma")
    p.add_argument("--trechos", type=int, default=12)
    p.add_argument("--preset", help="preset.json do nicho (vale mais que o config.json; fica na pasta de trabalho)")
    p.add_argument("--picos", type=int, help="em live longa, transcreve só os N picos (volume, chat, comentários, "
                                             "mais repetidos) em vez da live inteira")
    p.set_defaults(f=preparar)
    p = sub.add_parser("curto", help="vídeo curto (meme, clipe) que vai inteiro: confere, transcreve e prepara")
    p.add_argument("link")
    p.add_argument("--idioma")
    p.add_argument("--preset", help="preset.json do nicho (duração e resolução aceitas vêm dele)")
    p.set_defaults(f=curto)
    p = sub.add_parser("escolher")
    p.add_argument("nome")
    p.add_argument("--manter", type=int, default=3)
    p.add_argument("--nota-min", type=int, default=85, help="nota mínima (padrão 85: qualidade antes de volume)")
    p.set_defaults(f=escolher)
    p = sub.add_parser("fazer")
    p.add_argument("nome")
    p.add_argument("--estilo", choices=["tweet", "classico", "tela_cheia", "desfocado", "template", "preto"],
                   help="vale mais que o layout do preset: tweet (cartão branco), classico (câmera em cima), "
                        "tela_cheia, desfocado (inteiro sobre ele mesmo desfocado), template (sobre uma imagem) ou "
                        "preto (de ponta a ponta, até 4:3, no fundo preto)")
    p.add_argument("--so", help="só esses momentos do escolhidos.json (ex.: 3 ou 1,3), pra refazer o que faltou")
    p.add_argument("--preset", help="troca o preset.json da pasta de trabalho por este")
    p.set_defaults(f=fazer)
    p = sub.add_parser("narrar")
    p.add_argument("roteiro")
    p.add_argument("--audio")
    p.set_defaults(f=narrar)
    p = sub.add_parser("material")
    p.add_argument("fonte")
    p.set_defaults(f=material)
    sub.add_parser("status").set_defaults(f=status)
    sub.add_parser("relatorio").set_defaults(f=relatorio)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
