"""
Module boundaries, checked by reading imports.  See docs/architecture.md.

  1. engine/ is pure: no Django, no apps, no config.
  2. Leaf apps (demo, pages, mock_strava) are imported by nobody else.
  3. No app imports another app's views.
  4. models.py only reaches other apps through their models.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEAF_APPS = {"demo", "pages", "mock_strava"}


def _imports(path: Path) -> set[str]:
    """Absolute dotted names imported anywhere in *path* (including inside functions)."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
    return found


def _py_files(top: str):
    return [
        p
        for p in (ROOT / top).rglob("*.py")
        if "migrations" not in p.parts and "__pycache__" not in p.parts
    ]


def _app_of(path: Path) -> str:
    return path.relative_to(ROOT / "apps").parts[0]


def test_engine_is_pure():
    offenders = []
    for path in _py_files("engine"):
        for name in _imports(path):
            if name.split(".")[0] in {"django", "apps", "config"}:
                offenders.append(f"{path.relative_to(ROOT)} imports {name}")
    assert not offenders, "\n".join(offenders)


def test_leaf_apps_are_not_imported_by_other_apps():
    offenders = []
    for path in _py_files("apps"):
        for name in _imports(path):
            parts = name.split(".")
            if parts[0] == "apps" and len(parts) > 1 and parts[1] in LEAF_APPS:
                if parts[1] != _app_of(path):
                    offenders.append(f"{path.relative_to(ROOT)} imports {name}")
    assert not offenders, "\n".join(offenders)


def test_no_app_imports_another_apps_views():
    offenders = []
    for path in _py_files("apps"):
        for name in _imports(path):
            parts = name.split(".")
            if parts[0] == "apps" and len(parts) > 2 and parts[1] != _app_of(path):
                if any(part.endswith("views") for part in parts[2:]):
                    offenders.append(f"{path.relative_to(ROOT)} imports {name}")
    assert not offenders, "\n".join(offenders)


def test_models_only_depend_on_other_models():
    offenders = []
    for path in (ROOT / "apps").glob("*/models.py"):
        for name in _imports(path):
            parts = name.split(".")
            if parts[0] == "apps" and parts[-1] != "models":
                offenders.append(f"{path.relative_to(ROOT)} imports {name}")
    assert not offenders, "\n".join(offenders)
