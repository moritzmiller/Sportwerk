#!/usr/bin/env python3
"""Load Trello credentials from the project env file and run the existing mirror."""

from __future__ import annotations

import os
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def load_env_file(path: Path) -> None:
    """Load simple KEY=value entries without overriding process environment."""
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, value = line.partition("=")
        if not separator:
            continue
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def main() -> int:
    for env_path in (REPO_ROOT / ".env", REPO_ROOT / ".env.local"):
        load_env_file(env_path)

    missing = [name for name in ("TRELLO_API_KEY", "TRELLO_TOKEN") if not os.getenv(name)]
    if missing:
        print(f"Fehlende Trello-Konfiguration: {', '.join(missing)}", file=sys.stderr)
        return 2

    sys.path.insert(0, str(REPO_ROOT))
    from Trello.main import QUELL_BOARD_IDS, ZIEL_BOARD_ID, main as mirror_boards

    if ZIEL_BOARD_ID in QUELL_BOARD_IDS:
        print("Abbruch: Das Zielboard ist zugleich als Quellboard konfiguriert.", file=sys.stderr)
        return 2

    mirror_boards()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
