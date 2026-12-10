"""Links of this project (dashboard, manifest, repository) from projekt.toml in the repository root.

The template (python -m depot vorlage) ships the file with empty values; an empty link is left out everywhere."""
import tomllib

from .config import root

KEYS = ("dashboard", "manifest", "repo")


def links() -> dict[str, str]:
    p = root() / "projekt.toml"
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    out = {}
    for k in KEYS:
        v = str(data.get(k) or "").strip().rstrip("/")
        out[k] = v if v.startswith("https://") else ""
    return out
