"""Representa um corte pronto da skill (.mp4 + .txt com o mesmo nome)."""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Corte:
    video: Path
    titulo: str = ""
    legenda: str = ""
    hashtags: list[str] = field(default_factory=list)

    @classmethod
    def do_arquivo(cls, video: Path) -> "Corte":
        txt = video.with_suffix(".txt")
        # TODO: parsear o .txt da skill (título do Shorts, legenda TikTok/Reels, hashtags, crédito)
        return cls(video=video, titulo=video.stem)
