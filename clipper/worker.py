"""Operação contínua: uma volta do modo automático. O Agendador do Windows chama a cada volta_min minutos
(scripts\\agendar-auto.ps1).

  python -m clipper.worker              uma volta agora
  python -m clipper.worker --simular    em POSTAR só mostra os horários
  python -m clipper.worker --agendado   o que o Agendador chama: só roda com "modo: automatico"

Cada volta, pra cada preset ativo: links e pastas novos, ESCOLHER e EDITAR o que falta do dia (rodar de novo só
completa), e os canais (YouTube, Twitch) só a cada buscar_cada_h horas. Depois POSTAR uma vez, a limpeza de disco uma
vez por dia e a conferência do espaço livre. Cada etapa vira um evento (logs\\eventos-AAAA-MM.jsonl) e, se falhar, um
alerta (app, notificação do Windows e ALERTA_WEBHOOK do .env). Volta que encontra outra rodando sai sem fazer nada.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
VENV = RAIZ / "app" / "backend" / ".venv" / "Scripts" / "python.exe"
CASA = Path.home() / "vnz-cortes"
ESTADO = CASA / "worker.json"       # quando cada coisa rodou pela última vez (canais de cada preset, limpeza)
NOMES = {"buscar": "BUSCAR", "escolher": "ESCOLHER", "editar": "EDITAR", "postar": "POSTAR", "preset": "A rodada"}

try:
    from dotenv import load_dotenv

    from . import alertas, auto, buscar, config, eventos, limpeza
    from .banco import Banco
    from .trava import JaRodando, trava
except ModuleNotFoundError:     # chamado com o Python do sistema: usa o do app, que já tem tudo
    if __name__ != "__main__" or not VENV.exists() or Path(sys.executable) == VENV:
        raise
    sys.exit(subprocess.call([str(VENV), "-m", "clipper.worker", *sys.argv[1:]], cwd=RAIZ))


def ler_estado(arquivo: Path | None = None) -> dict:
    try:
        return json.loads((arquivo or ESTADO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def salvar_estado(estado: dict, arquivo: Path | None = None) -> None:
    arq = arquivo or ESTADO
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")


def vencido(estado: dict, chave: str, horas: float, agora: datetime) -> bool:
    ultimo = estado.get(chave)
    return not ultimo or agora - datetime.fromisoformat(ultimo) >= timedelta(hours=horas) - timedelta(minutes=5)


def pendentes_de_hoje(pasta_cortes: Path, hoje) -> int:
    n = 0
    for ficha in (pasta_cortes / hoje.isoformat()).glob("*.json"):
        try:
            n += json.loads(ficha.read_text(encoding="utf-8")).get("aprovacao") == "pendente"
        except (OSError, ValueError):
            continue
    return n


def volta(cfgs: list[dict], banco: Banco, pasta_cortes: Path, agora: datetime, log, estado: dict,
          ytdlp=None, processar=None, montar=None, simular: bool = False, avisar=None, resolver=None,
          pasta_eventos: Path | None = None, casa: Path | None = None, medir=None) -> bool:
    """Uma volta completa. Devolve False se alguma etapa falhou (o alerta já foi dado)."""
    ytdlp = ytdlp or buscar.ytdlp
    avisar = avisar or alertas.alertar
    resolver = resolver or alertas.resolver
    casa = casa or CASA
    hoje = agora.date()
    if len(cfgs) == 1 and cfgs[0].get("preset"):
        banco.adotar(cfgs[0]["preset"])
    deu_certo = True

    def ev_de(nome: str):
        resultado = {}

        def ev(etapa: str, ok: bool, msg: str = "", segundos: float = 0.0) -> None:
            resultado[etapa] = ok
            eventos.registrar(etapa, nome, ok, msg, segundos, pasta_eventos)
            chave = f"{etapa}:{nome}"
            if ok:
                resolver(chave)
            else:
                avisar(chave, f"{NOMES.get(etapa, etapa)} parou" + (f" no preset {nome}" if nome else ""),
                       msg or "detalhes no log do dia")
        return ev, resultado

    for cfg in cfgs:
        nome = cfg.get("preset") or ""
        com_canais = bool(cfg.get("canais")) and vencido(estado, f"buscar:{nome}", cfg["buscar_cada_h"], agora)
        log(f"#### preset {nome} ####" + ("" if com_canais or not cfg.get("canais") else " (canais fora da hora)"))

        def log_do(texto, nome=nome):
            log(f"[{nome}] {texto}" if str(texto).strip() else texto)

        ev, resultado = ev_de(nome)
        try:
            deu_certo &= auto.preparar(cfg, banco, pasta_cortes, hoje, "editar", log_do, ytdlp, processar, montar,
                                       ev=ev, com_canais=com_canais)
        except Exception as e:
            log_do(f"parou: {e}")
            ev("preset", False, str(e))
            deu_certo = False
        if com_canais and resultado.get("buscar"):
            estado[f"buscar:{nome}"] = agora.isoformat(timespec="seconds")

    if cfgs:
        log("== POSTAR ==")
        ev, _ = ev_de("")
        erros, t0 = [], time.monotonic()
        try:
            ok = auto.postar(cfgs[0], log, simular, erros)
            ev("postar", ok, "; ".join(erros), time.monotonic() - t0)
            deu_certo &= ok
        except Exception as e:
            log(f"POSTAR parou: {e}")
            ev("postar", False, str(e), time.monotonic() - t0)
            deu_certo = False
        n = pendentes_de_hoje(pasta_cortes, hoje)
        chave = f"aprovar:{hoje.isoformat()}"
        if n and not any(a["chave"] == chave for a in alertas.ler()):       # uma vez por dia
            avisar(chave, "Cortes esperando aprovação", f"{n} corte(s) de hoje esperando você no Início "
                                                      "do app.", nivel="info")

    g = cfgs[0] if cfgs else config.ler_global()
    if medir and not simular:       # views dos posts e ritmo por rede (postador/vnz_postador/metricas.py), 1x por dia
        try:
            ritmo = medir(g, log=log)
            if ritmo:
                msg = " ".join(m for m in ritmo["motivo"].values() if m)
                log(f"== MÉTRICAS == {msg}")
                eventos.registrar("metricas", "", True, msg, 0, pasta_eventos)
            resolver("metricas")
        except JaRodando:
            pass
        except Exception as e:
            log(f"MÉTRICAS parou: {e}")
            eventos.registrar("metricas", "", False, str(e), 0, pasta_eventos)
            avisar("metricas", "Não consegui puxar as views", f"{e}. O ritmo de posts fica como estava.")
    if vencido(estado, "limpeza", 24, agora):
        em_uso = {Path(c["video"]["pasta"]).name for s in ("reserva", "escolhido") for c in banco.cortes(s)
                  if c.get("video") and c["video"].get("pasta")}
        feito = limpeza.limpar(g, em_uso, casa / "trabalho", casa / "logs")
        msg = (f"{len(feito['pastas'])} pasta(s) de trabalho apagada(s), {len(feito['aliviadas'])} aliviada(s), "
               f"{len(feito['logs'])} log(s) antigo(s); {feito['bytes'] / 1024 ** 2:.0f} MB liberados")
        log(f"== LIMPEZA == {msg}")
        eventos.registrar("limpeza", "", True, msg, 0, pasta_eventos)
        estado["limpeza"] = agora.isoformat(timespec="seconds")
    if g["espaco_minimo_gb"]:
        for lugar, livre in limpeza.espaco_livre_gb(pasta_cortes, casa):
            chave = f"disco:{lugar}"
            if livre < g["espaco_minimo_gb"]:
                avisar(chave, "Pouco espaço no disco", f"Só {livre:.1f} GB livres em {lugar} (mínimo: "
                                                       f"{g['espaco_minimo_gb']} GB). Libere espaço antes que um "
                                                       "corte falhe no meio.")
            else:
                resolver(chave)
    return deu_certo


def main() -> int:
    for saida in filter(None, (sys.stdout, sys.stderr)):        # no pythonw (sem janela) elas não existem
        saida.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="clipper.worker", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simular", action="store_true", help="em POSTAR, só mostra os horários")
    p.add_argument("--agendado", action="store_true", help="só roda se a config estiver em modo: automatico")
    a = p.parse_args()
    load_dotenv(RAIZ / ".env")
    sys.path.insert(0, str(RAIZ / "postador"))
    from vnz_postador.acoes import pasta_cortes

    agora = datetime.now()
    log = None
    try:
        cfg = config.ler()
        alertas.resolver("config")
        if a.agendado and cfg["modo"] != "automatico":
            return 0                    # manual: nem escreve no log, senão seriam 48 linhas por dia dizendo isso
        log = auto.criar_log(CASA / "logs", agora.date())
        cfgs = config.ler_todos()
        if not cfgs:
            alertas.alertar("config", "Nenhum preset ativo", "Copie um de presets\\exemplos pra presets\\ (ou crie a "
                                                             "partir do modelo.yaml).")
            log("volta não rodou: nenhum preset ativo")
            return 2
        with trava(CASA / "auto.lock"):
            log(f"== VOLTA == preset(s): {', '.join(c['preset'] for c in cfgs)}")
            estado = ler_estado()
            banco = Banco()
            try:
                from vnz_postador import metricas
                return 0 if volta(cfgs, banco, pasta_cortes(), agora, log, estado, simular=a.simular,
                                  medir=metricas.rodar) else 1
            finally:
                banco.fechar()
                salvar_estado(estado)
    except JaRodando:
        log = log or auto.criar_log(CASA / "logs", agora.date())
        log("volta pulada: a anterior (ou uma rodada pedida no app) ainda está rodando")
        return 0
    except config.ErroConfig as e:
        alertas.alertar("config", "Config com erro", str(e))
        log = log or auto.criar_log(CASA / "logs", agora.date())
        log(f"volta não rodou: {e}")
    except Exception:
        erro = traceback.format_exc()
        alertas.alertar("inesperado", "Erro inesperado na volta", erro.strip().splitlines()[-1])
        log = log or auto.criar_log(CASA / "logs", agora.date())
        log(f"volta não rodou, erro inesperado:\n{erro}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
