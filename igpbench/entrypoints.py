"""Small, shared loader for task and adapter entry points.

Importing a task or custom adapter is benchmark orchestration, not evaluated
system behavior.  Keeping this loader in core means every adapter can use the
same ``module:attribute`` and ``path.py:attribute`` convention without
duplicating import machinery.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from typing import Any


class EntrypointError(RuntimeError):
    """An importable or file-backed entry point could not be loaded."""


def load_symbol(spec: str) -> Any:
    """Load ``module:attribute`` or ``/path/to/file.py:attribute``."""

    if not isinstance(spec, str) or ":" not in spec:
        raise EntrypointError("entry spec must have form module:attribute or path.py:attribute")
    source, attr = spec.rsplit(":", 1)
    if not source or not attr:
        raise EntrypointError("entry spec must have form module:attribute or path.py:attribute")

    path = Path(source)
    if path.suffix == ".py" or path.exists():
        path = path.expanduser().resolve()
        if not path.is_file():
            raise EntrypointError(f"Python entry-point file does not exist: {path}")
        module_name = f"_igpbench_dynamic_{abs(hash(str(path)))}"
        module_spec = importlib.util.spec_from_file_location(module_name, path)
        if module_spec is None or module_spec.loader is None:
            raise EntrypointError(f"cannot import Python file: {path}")
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_name] = module
        try:
            module_spec.loader.exec_module(module)
        except Exception as exc:
            raise EntrypointError(f"could not import Python entry-point file {path}: {exc}") from exc
    else:
        try:
            module = importlib.import_module(source)
        except Exception as exc:
            raise EntrypointError(f"could not import entry-point module {source!r}: {exc}") from exc
    try:
        return getattr(module, attr)
    except AttributeError as exc:
        raise EntrypointError(f"{source!r} has no attribute {attr!r}") from exc
