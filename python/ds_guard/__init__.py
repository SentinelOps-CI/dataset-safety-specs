"""Compatibility shim — re-exports from generated extracted/python/ds_guard package."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

_EXTRACTED_ROOT = Path(__file__).resolve().parents[2] / "extracted" / "python"
_PKG_DIR = _EXTRACTED_ROOT / "ds_guard"


def _load_extracted_package() -> ModuleType:
    """Load the generated package from extracted/python, not this shim path."""
    init_path = _PKG_DIR / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        "ds_guard",
        init_path,
        submodule_search_locations=[str(_PKG_DIR)],
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load ds_guard from {init_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ds_guard"] = mod
    spec.loader.exec_module(mod)
    return mod


_real = _load_extracted_package()

for _name in _real.__all__:
    globals()[_name] = getattr(_real, _name)

__all__ = list(_real.__all__)
