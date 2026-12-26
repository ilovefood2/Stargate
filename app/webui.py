"""Serve bundled Mac assets and a user-owned local inspiration library."""
from functools import lru_cache
from pathlib import Path
from pipeline import RUNTIME

UI = Path(__file__).with_name("ui")
SCRIPTS = ("workbench.js", "model_settings.js", "image_studio.js", "duration.js", "start.js")
PUBLIC = {"index.html", "style.css", "logo.svg", "prompt-library.json"}


@lru_cache(maxsize=1)
def script():
    return b"\n;\n".join((UI / name).read_bytes() for name in SCRIPTS)


def page(path):
    if path == "app.js":
        return script()
    if path not in PUBLIC:
        raise FileNotFoundError(path)
    if path == "prompt-library.json":
        custom = RUNTIME / "ui" / path
        if custom.is_file() and not custom.is_symlink() and custom.stat().st_size < 8 * 1024**2:
            return custom.read_bytes()
    return (UI / path).read_bytes()
