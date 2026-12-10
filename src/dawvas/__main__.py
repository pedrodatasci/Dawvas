"""Entrypoint: ``python -m dawvas [--debug] [projeto.dawvas]``."""

from __future__ import annotations

import argparse
import logging
import sys
import time


def main(argv: list[str] | None = None) -> int:
    started_at = time.perf_counter()
    parser = argparse.ArgumentParser(prog="dawvas", description="Dawvas, uma DAW tosca e leve.")
    parser.add_argument("--debug", action="store_true", help="liga o log em nível DEBUG")
    parser.add_argument("projeto", nargs="?", help="projeto .dawvas para abrir")
    args, qt_args = parser.parse_known_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    from dawvas.app import run  # imported late so --help stays instant

    return run(
        [sys.argv[0], *qt_args], debug=args.debug, started_at=started_at, project=args.projeto
    )


if __name__ == "__main__":
    sys.exit(main())
