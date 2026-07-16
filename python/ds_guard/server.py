"""Compatibility entrypoint — delegates to extracted/python/ds_guard/server.py."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

_EXTRACTED_SERVER = (
    Path(__file__).resolve().parents[2]
    / "extracted"
    / "python"
    / "ds_guard"
    / "server.py"
)


def main() -> None:
    runpy.run_path(str(_EXTRACTED_SERVER), run_name="__main__")


if __name__ == "__main__":
    sys.argv[0] = str(_EXTRACTED_SERVER)
    main()
