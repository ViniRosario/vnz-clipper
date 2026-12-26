"""Modo automático: acha, escolhe, monta e agenda os cortes do dia sozinho.

  python -m clipper.auto                 BUSCAR, ESCOLHER, EDITAR e POSTAR
  python -m clipper.auto --ate buscar    só atualiza a lista de vídeos e mostra os melhores
  python -m clipper.auto --ate escolher  para antes de montar os vídeos
  python -m clipper.auto --ate editar    para antes de postar
  python -m clipper.auto --simular       faz tudo, mas em POSTAR só mostra os horários

POSTAR só agenda corte aprovado, feito pelo modo automático, e só com "modo: automatico" na config.
Rode na raiz do repo. Config em config.yaml (modelo: config.example.yaml) + o preset ativo em presets\\. Pode rodar de novo no mesmo dia: só
completa o que falta. Log em ~/vnz-cortes/logs/auto-AAAA-MM-DD.log.
Sozinho: scripts\\agendar-auto.ps1 agenda o clipper.worker em voltas (ou, com -Hora, esta rodada uma vez por dia).
"""
from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
VENV = RAIZ / "app" / "backend" / ".venv" / "Scripts" / "python.exe"
CASA = Path.home() / "vnz-cortes"
ETAPAS = ["buscar", "escolher", "editar", "postar"]
TAREFA = "VNZ Clipper"       # nome no Agendador do Windows, o mesmo do scripts/agendar-auto.ps1

try:
    from dotenv import load_dotenv

    from . import buscar, config, editar, escolher
    from .banco import Banco
    from .trava import JaRodando, trava
except ModuleNotFoundError:     # chamado com o Python do sistema: usa o do app, que já tem tudo
    if __name__ != "__main__" or not VENV.exists() or Path(sys.executable) == VENV:
        raise
    sys.exit(subprocess.call([str(VENV), "-m", "clipper.auto", *sys.argv[1:]], cwd=RAIZ))


def rodando() -> bool:
    try:
        with trava(CASA / "auto.lock"):
            return False
    except JaRodando:
        return True


def _xml_tarefa() -> str:
    r = subprocess.run(["schtasks", "/query", "/tn", TAREFA, "/xml"], capture_output=True, timeout=30,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    xml = r.stdout.decode("utf-8", errors="replace")
    return xml if r.returncode == 0 and "<Enabled>false</Enabled>" not in xml else ""


def horario_agendado(xml: str | None = None) -> str:
    """Hora da rodada diária no Agendador do Windows ("09:00"). "" se não foi agendada, está desligada ou é a de
    voltas (agendado_cada)."""
    xml = _xml_tarefa() if xml is None else xml
    hora = re.search(r"<StartBoundary>[\d-]+T(\d\d:\d\d)", xml)
    return hora.group(1) if hora and not agendado_cada(xml) else ""


def agendado_cada(xml: str | None = None) -> int:
    """Minutos entre as voltas do worker no Agendador do Windows (PT30M, PT1H, PT1H30M). 0 se não é de voltas."""
    xml = _xml_tarefa() if xml is None else xml
    m = re.search(r"<Interval>PT(?:(\d+)H)?(?:(\d+)M)?</Interval>", xml)
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0) if m and "clipper.worker" in xml else 0


def criar_log(pasta: Path, hoje: date, tela: bool = True):
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"auto-{hoje.isoformat()}.log"

    def log(texto: str) -> None:
        if not str(texto).strip():
            return
        linha = f"{datetime.now():%H:%M:%S} {str(texto).rstrip()}"
        if tela:
            print(linha, flush=True)
        with open(arquivo, "a", encoding="utf-8", newline="\n") as f:
            f.write(linha + "\n")

    return log


def ler_historico(pasta_cortes: Path) -> list[dict]:
    arq = pasta_cortes / "historico.csv"
    if not arq.exists():
        return []
    with open(arq, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def rodada(cfg: dict, banco: Banco, pasta_cortes: Path, hoje: date, ate: str, log, ytdlp=buscar.ytdlp,
           processar=None, montar=None, simular: bool = False) -> bool:
    """Roda as etapas em ordem. Devolve False se alguma não terminou (o motivo fica no log)."""
    deu_certo = preparar(cfg, banco, pasta_cortes, hoje, ate, log, ytdlp, processar, montar)
    if ate != "postar":
        return deu_certo
    log("== POSTAR ==")       # mesmo que as outras falhem: o que já estava aprovado não depende delas
    try:
        return postar(cfg, log, simular) and deu_certo
    except Exception as e:
        log(f"POSTAR parou: {e}")
        return False


def rodada_todos(cfgs: list[dict], banco: Banco, pasta_cortes: Path, hoje: date, ate: str, log,
                 ytdlp=buscar.ytdlp, processar=None, montar=None, simular: bool = False) -> bool:
    """Um preset depois do outro (cada um com a própria cota do dia); um que falha não para os outros. POSTAR uma
    vez só no fim, com o que estiver aprovado de todos."""
    if len(cfgs) == 1 and cfgs[0].get("preset"):
        banco.adotar(cfgs[0]["preset"])         # vídeos de antes dos presets ficam com o único preset
    deu_certo = True
    for cfg in cfgs:
        nome = cfg.get("preset") or "sem preset"
        log(f"#### preset {nome} ####")

        def log_do(texto, nome=nome):
            log(f"[{nome}] {texto}" if str(texto).strip() else texto)

        try:
            deu_certo &= preparar(cfg, banco, pasta_cortes, hoje, ate, log_do, ytdlp, processar, montar)
        except Exception as e:
            log_do(f"parou: {e}")
            deu_certo = False
    if ate != "postar" or not cfgs:
        return deu_certo
    log("== POSTAR ==")
    try:
        return postar(cfgs[0], log, simular) and deu_certo
    except Exception as e:
        log(f"POSTAR parou: {e}")
        return False


def postar(cfg: dict, log, simular: bool = False, erros_fora: list | None = None) -> bool:
    """Agenda no Buffer os cortes do modo automático já aprovados. Devolve False se alguma rede falhou.
    erros_fora: recebe os erros de envio (o worker põe no alerta)."""
    from vnz_postador import auto as postador

    erros = []
    if simular:
        plano, sem_vaga = postador.planejar(regras=postador.regras_de(cfg), so_do_auto=True)
        for item in plano:
            log(f"{item['video'].name}: " + ", ".join(f"{r} {q:%d/%m %H:%M}" for r, q in item["quando"].items()))
        log(f"simulação: {len(plano)} corte(s) iriam pro Buffer; nada foi postado")
    elif cfg["modo"] != "automatico":
        log("modo manual: não agendo nada sozinho. Use os botões do app, ou troque pra Automático")
        return True
    else:
        plano, sem_vaga, erros = postador.agendar(regras=postador.regras_de(cfg), so_do_auto=True, log=log)
        sairam = sum(1 for i in plano if i["agendado"])
        log("nenhum corte aprovado esperando postagem" if not plano and not sem_vaga else
            f"{sairam} corte(s) agendado(s) no Buffer"
            + (f"; {len(erros)} envio(s) falharam, tento de novo mais tarde (15 min, 1 h, 4 h)" if erros else ""))
    if erros_fora is not None:
        erros_fora.extend(erros)
    if sem_vaga:
        log(f"{len(sem_vaga)} aprovado(s) sem horário livre até daqui a {cfg['dias_a_frente']} dia(s): fica(m) pra depois")
    return not erros


def _sem_ev(etapa: str, ok: bool, msg: str = "", segundos: float = 0.0) -> None:
    pass


def preparar(cfg: dict, banco: Banco, pasta_cortes: Path, hoje: date, ate: str, log, ytdlp, processar, montar,
             ev=_sem_ev, com_canais: bool = True) -> bool:
    """BUSCAR, ESCOLHER e EDITAR de um preset: deixa os cortes do dia dele prontos na pasta.
    ev(etapa, ok, msg, segundos): chamado no fim de cada etapa (o worker grava o evento e alerta se falhou)."""
    preset = cfg.get("preset") or None
    log("== BUSCAR ==")
    t0 = time.monotonic()
    try:
        buscar.atualizar(cfg, banco, hoje, log, ytdlp, com_canais=com_canais)
    except Exception as e:
        log(f"BUSCAR falhou: {e}")
        ev("buscar", False, str(e), time.monotonic() - t0)
        return False
    ev("buscar", True, "", time.monotonic() - t0)
    # nesta ordem: o que já foi montado não pode voltar pra reserva nem contar como corte manual
    editar.conferir(banco, pasta_cortes)
    banco.devolver_atrasados(hoje.isoformat())
    banco.importar_historico(ler_historico(pasta_cortes))
    novos, acervo = buscar.novos(banco, cfg, hoje), buscar.acervo(banco, cfg, hoje)
    log(f"{len(novos)} novo(s) sem processar; {len(acervo)} no acervo. Melhores do acervo:")
    for v in acervo[:5]:
        log(f"   {v['pontos']:5.1f} pontos | {v['tipo']} | {v['titulo']} ({v['views']} views)")
    if ate == "buscar":
        return True

    log("== ESCOLHER ==")
    deu_certo = True
    t0 = time.monotonic()
    try:
        escolher.escolher(cfg, banco, hoje, processar or escolher.processador(cfg, banco, pasta_cortes, log), log)
        ev("escolher", True, "", time.monotonic() - t0)
    except Exception as e:
        log(f"ESCOLHER parou: {e}")
        ev("escolher", False, str(e), time.monotonic() - t0)
        deu_certo = False
    do_dia = banco.do_dia(hoje.isoformat(), preset)
    log(f"{len(do_dia)} de {cfg['cortes_por_dia']} corte(s) escolhido(s) pra {hoje:%d/%m}; "
        f"{len(banco.cortes('reserva', preset))} na reserva")
    for c in do_dia:
        log(escolher.resumo(c))
    if ate == "escolher":
        return deu_certo

    log("== EDITAR ==")
    t0 = time.monotonic()
    try:
        ok = editar.editar(cfg, banco, hoje, pasta_cortes, montar or editar.montador(log), log)
        ev("editar", ok, "" if ok else "algum corte não saiu (detalhes no log do dia)", time.monotonic() - t0)
        deu_certo &= ok
    except Exception as e:
        log(f"EDITAR parou: {e}")
        ev("editar", False, str(e), time.monotonic() - t0)
        deu_certo = False
    prontos = [c for c in banco.do_dia(hoje.isoformat(), preset) if c["status"] == "pronto"]
    log(f"{len(prontos)} corte(s) de hoje pronto(s)" + ("; aprove na aba Automático do app:" if cfg["modo_aprovacao"]
                                                        else ":"))
    for c in prontos:
        log(f"   {pasta_cortes / c['arquivo']}")
    return deu_certo


def main() -> int:
    for saida in filter(None, (sys.stdout, sys.stderr)):        # no pythonw (sem janela) elas não existem
        saida.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="clipper.auto", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ate", choices=ETAPAS, default=ETAPAS[-1], help="para depois dessa etapa")
    p.add_argument("--simular", action="store_true", help="em POSTAR, só mostra os horários")
    p.add_argument("--agendado", action="store_true", help="só roda se a config estiver em modo: automatico")
    a = p.parse_args()
    load_dotenv(RAIZ / ".env")
    sys.path.insert(0, str(RAIZ / "postador"))
    from vnz_postador.acoes import pasta_cortes

    hoje = date.today()
    log = criar_log(CASA / "logs", hoje)
    try:
        cfg = config.ler()
        if a.agendado and cfg["modo"] != "automatico":
            log("modo manual: a rodada agendada não roda (troque no app, aba Automático)")
            return 0
        cfgs = config.ler_todos()
        if not cfgs:
            log("não rodou: nenhum preset ativo. Copie um de presets\\exemplos pra presets\\ (ou crie a partir do "
                "presets\\exemplos\\modelo.yaml)")
            return 2
        log(f"preset(s): {', '.join(c['preset'] for c in cfgs)}")
        with trava(CASA / "auto.lock", tentativas=4):      # o app pega a trava por um instante só pra ver se está livre
            banco = Banco()
            try:
                return 0 if rodada_todos(cfgs, banco, pasta_cortes(), hoje, a.ate, log, simular=a.simular) else 1
            finally:
                banco.fechar()
    except (JaRodando, config.ErroConfig, RuntimeError) as e:
        log(f"não rodou: {e}")
    except Exception:
        log(f"não rodou, erro inesperado:\n{traceback.format_exc()}")      # sem janela, só o log mostra
    return 2


if __name__ == "__main__":
    sys.exit(main())
