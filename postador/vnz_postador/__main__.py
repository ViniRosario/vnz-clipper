import argparse
from pathlib import Path

from dotenv import load_dotenv

from .corte import Corte
from .redes import instagram_meta, tiktok_buffer, youtube

REDES = {"tiktok": tiktok_buffer, "instagram": instagram_meta, "youtube": youtube}


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(prog="vnz_postador")
    p.add_argument("video", type=Path)
    p.add_argument("--redes", default="tiktok,instagram,youtube")
    args = p.parse_args()

    corte = Corte.do_arquivo(args.video)
    for nome in args.redes.split(","):
        print(nome, "->", REDES[nome].postar(corte))


if __name__ == "__main__":
    main()
