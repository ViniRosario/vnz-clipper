"""Representa um corte pronto da skill (.mp4 + .txt com o mesmo nome)."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# seções do .txt que a skill escreve (texto_post em vnz.py)
_SECOES = {
    "titulo": r"T[IÍ]TULO \(YouTube",
    "legenda": r"LEGENDA \(TikTok",
    "pergunta": r"PERGUNTA",
    "hashtags": r"HASHTAGS",
}
MAX_HASHTAGS = 5


@dataclass
class Corte:
    video: Path
    titulo: str = ""          # título do YouTube Shorts (já vem com #shorts)
    legenda: str = ""         # legenda do TikTok / Reels
    pergunta: str = ""        # pergunta pra fixar nos comentários
    hashtags: list[str] = field(default_factory=list)
    rodape: str = ""          # crédito da fonte + o rodapé do preset ("Segue o @seucanal")

    @property
    def video_ig(self) -> Path | None:
        """Versão do Instagram (tela cheia, sem borda): 'NN - TITULO_ig.mp4' ao lado do vídeo, se existir."""
        p = self.video.with_name(self.video.stem + "_ig.mp4")
        return p if p.exists() else None

    @property
    def pendente(self) -> bool:
        """Feito pelo modo automático e ainda sem aprovação (ficha .json ao lado do vídeo). Ficha ilegível conta como
        pendente: na dúvida, não posta sozinho. Corte sem ficha é de antes do modo automático: liberado."""
        return self.video.with_suffix(".json").exists() and self.ficha().get("aprovacao") != "aprovado"

    def ficha(self) -> dict:
        """O .json que a skill deixa ao lado do vídeo (fonte, trecho, nota, aprovação). {} se não tem ou não dá pra ler."""
        try:
            f = json.loads(self.video.with_suffix(".json").read_text(encoding="utf-8"))
            return f if isinstance(f, dict) else {}
        except (OSError, ValueError):
            return {}

    def preset(self) -> dict | None:
        """O preset que fez o corte (ficha), ligado ou não. None: corte antigo, manual sem preset, ou preset apagado."""
        nome = self.ficha().get("preset")
        if not nome:
            return None
        from clipper import config, presets
        return presets.achar(nome, presets.pasta(config.ARQUIVO))

    def conta(self, rede: str) -> str:
        """O canal do Buffer dessa rede no preset do corte. "" = o padrão (do .env, ou o primeiro daquela rede)."""
        p = self.preset()
        return p["publicacao"]["contas"].get(rede, "") if p else ""

    def capa_ms(self) -> int:
        """O quadro da capa que a skill escolheu (ficha); corte antigo ou sem ficha: 1 s, como sempre foi."""
        try:
            return max(0, int(self.ficha().get("capa_ms", 1000)))
        except (TypeError, ValueError):
            return 1000

    def mudar_ficha(self, **campos) -> None:
        """Troca campos da ficha. Corte antigo, sem ficha, continua sem."""
        arq = self.video.with_suffix(".json")
        if arq.exists():
            arq.write_text(json.dumps({**self.ficha(), **campos}, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def do_arquivo(cls, video: Path) -> "Corte":
        video = Path(video)
        if not video.exists():
            raise FileNotFoundError(f"Vídeo não encontrado: {video}")
        txt = video.with_suffix(".txt")
        if not txt.exists():
            return cls(video=video, titulo=video.stem.split(" - ", 1)[-1], legenda=video.stem.split(" - ", 1)[-1])
        partes = cls._separar(txt.read_text(encoding="utf-8-sig"))
        tags = partes.get("hashtags", "").split("\n\n", 1)
        return cls(
            video=video,
            titulo=partes.get("titulo", "").strip()[:100],
            legenda=partes.get("legenda", "").strip(),
            pergunta=partes.get("pergunta", "").strip(),
            hashtags=re.findall(r"#\w+", tags[0]),
            rodape=tags[1].strip() if len(tags) > 1 else "",
        )

    @staticmethod
    def _separar(texto: str) -> dict:
        """Quebra o .txt nas seções 'NOME (...):' -> conteúdo até a próxima seção."""
        achados = []
        for chave, padrao in _SECOES.items():
            m = re.search(rf"^{padrao}[^\n]*:\s*$", texto, re.M)
            if m:
                achados.append((m.start(), m.end(), chave))
        achados.sort()
        out = {}
        for i, (_, fim, chave) in enumerate(achados):
            prox = achados[i + 1][0] if i + 1 < len(achados) else len(texto)
            out[chave] = texto[fim:prox].strip()
        return out

    def tags(self) -> str:
        """No máximo 5 hashtags, sem repetir: é o limite do Instagram, e mais que isso tem cara de spam em todas."""
        unicas = {}
        for t in self.hashtags:
            unicas.setdefault(t.lower(), t)
        return " ".join(list(unicas.values())[:MAX_HASHTAGS])

    def texto_curto(self) -> str:
        """Legenda pro TikTok e Reels: legenda + hashtags + crédito."""
        return "\n\n".join(x for x in (self.legenda, self.tags(), self.rodape) if x)

    def descricao_youtube(self) -> str:
        return "\n\n".join(x for x in (self.legenda, self.rodape, self.tags()) if x)
