"""The template: the skeleton of this project without the user's depot, decisions, research or links.

`python -m depot vorlage ORDNER` writes it into ORDNER (normally a clone of the template repository). Only what the
lists below name is copied; everything personal stays here:

- code, tests, logos and the example configuration are copied as they are;
- the overlay in vorlage/ (README, EINRICHTUNG.md, empty research files, projekt.toml with empty links) is laid over;
- the research JSON files keep their explanation (`_info`) and only public reference data, all other lists are emptied;
- research/transkripte/ comes with its guide for the transcript agent, an empty list and empty inbox and archive;
- CLAUDE.md gets a note on top, and its links become placeholders;
- the workflows go to .github/workflows-inaktiv/, so a fresh copy neither sends mails nor opens issues.

At the end every written file is scanned for traces of the user (links, account ids, mail addresses). One hit and
the command stops with an error; the folder must then not be pushed.
"""
import json
import re
import shutil
from pathlib import Path

from .config import root
from . import projekt

COPY = ("depot", "tests", "assets", "config", ".github/scripts", ".gitignore")
SKIP_NAMES = {"__pycache__", ".DS_Store"}
SKIP_FILES = {"tests/test_vorlage.py"}                 # needs vorlage/, which the template does not carry
WORKFLOWS = (".github/workflows", ".github/workflows-inaktiv")
TRANSKRIPTE = "research/transkripte"
KEEP_JSON = {"ereignisse.json": ("_info", "recurring"), "erwartungen.json": ("_info", "sources")}
ALLOWED_MAIL = re.compile(r"(@example\.(com|org)|@anthropic\.com|\.example)$")   # reserved example names (RFC 2606)
MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _skip(rel: str) -> bool:
    parts = rel.split("/")
    return any(p in SKIP_NAMES for p in parts) or rel.endswith(".pyc") or rel in SKIP_FILES


def _copy(src: Path, dst: Path, rel: str, written: list[str]) -> None:
    if _skip(rel):
        return
    if src.is_dir():
        for child in sorted(src.iterdir()):
            _copy(child, dst / child.name, f"{rel}/{child.name}", written)
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    written.append(rel)


def _skeleton(name: str, data):
    keep = KEEP_JSON.get(name, ("_info",))
    if not isinstance(data, dict):
        return type(data)()
    return {k: (v if k in keep else type(v)()) for k, v in data.items()}


def _placeholders(text: str) -> str:
    """This project's links become placeholders; the repository also where it is named as owner/name."""
    ln = projekt.links()
    for key, label in (("dashboard", "<DASHBOARD-URL>"), ("manifest", "<MANIFEST-URL>"), ("repo", "<REPO-URL>")):
        if ln[key]:
            text = text.replace(ln[key], label)
    m = re.match(r"https://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", ln["repo"] or "")
    return text.replace(m.group(1), "<OWNER>/<REPO>") if m else text


def _transkripte(src: Path, out: Path, written: list[str]) -> None:
    """The hand-over to the transcript agent: its guide, an empty list, empty inbox and archive, no transcripts."""
    tr, dst = src / TRANSKRIPTE, out / TRANSKRIPTE
    if not tr.is_dir():
        return
    dst.mkdir(parents=True, exist_ok=True)
    if (tr / "README.md").exists():
        (dst / "README.md").write_text(_placeholders((tr / "README.md").read_text(encoding="utf-8")), encoding="utf-8")
        written.append(f"{TRANSKRIPTE}/README.md")
    if (tr / "liste.json").exists():
        data = json.loads((tr / "liste.json").read_text(encoding="utf-8"))
        (dst / "liste.json").write_text(json.dumps(_skeleton("liste.json", data), ensure_ascii=False, indent=1) + "\n",
                                        encoding="utf-8")
        written.append(f"{TRANSKRIPTE}/liste.json")
    for sub in ("eingang", "archiv"):
        (dst / sub).mkdir(exist_ok=True)
        (dst / sub / ".gitkeep").write_text("", encoding="utf-8")
        written.append(f"{TRANSKRIPTE}/{sub}/.gitkeep")


def forbidden_markers() -> list[str]:
    """Strings that must never appear in the template: this project's links and ids."""
    out = []
    for url in projekt.links().values():
        if url:
            out.append(url.split("://", 1)[1])
            m = re.match(r"https://github\.com/([^/]+)/", url + "/")
            if m:
                out.append(m.group(1))                  # the GitHub account itself
    # split so that this file does not hit its own scan: Claude session links, session ids, broker account ids
    return out + ["claude.ai/code/" + "session", "session" + "_01", "portfolio" + "Id"]


def scan(folder: Path) -> list[str]:
    """Files in folder that carry a trace of the user: a marker or a mail address that is not an example."""
    markers = forbidden_markers()
    hits = []
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or ".git" in p.relative_to(folder).parts:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue                                    # images
        rel = p.relative_to(folder).as_posix()
        hits += [f"{rel}: enthält {m}" for m in markers if m in text]
        hits += [f"{rel}: Mail-Adresse {a}" for a in sorted(set(MAIL.findall(text))) if not ALLOWED_MAIL.search(a)]
    return hits


def build(out: Path) -> list[str]:
    """Write the template into out (its old content goes, except .git) and return the written paths."""
    src = root()
    out = out.resolve()
    if out == src.resolve() or src.resolve() in out.parents or out in src.resolve().parents:
        raise ValueError("Zielordner darf weder das Projekt selbst noch ein Ordner darüber oder darin sein")
    overlay = src / "vorlage"
    if not overlay.is_dir():
        raise ValueError("Kein Ordner vorlage/: die Vorlage lässt sich nur aus dem Originalprojekt bauen")
    out.mkdir(parents=True, exist_ok=True)
    for child in out.iterdir():
        if child.name == ".git":
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    written: list[str] = []
    for rel in COPY:
        if (src / rel).exists():
            _copy(src / rel, out / rel, rel, written)
    wf_src, wf_dst = WORKFLOWS
    for f in sorted((src / wf_src).glob("*.yml")):
        _copy(f, out / wf_dst / f.name, f"{wf_dst}/{f.name}", written)
    for f in sorted((src / "research").glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        target = out / "research" / f.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(_skeleton(f.name, data), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        written.append(f"research/{f.name}")
    _transkripte(src, out, written)
    for f in sorted(overlay.rglob("*")):
        rel = f.relative_to(overlay).as_posix()
        if f.is_file() and rel != "CLAUDE-kopf.md":
            _copy(f, out / rel, rel, written)
    text = _placeholders((src / "CLAUDE.md").read_text(encoding="utf-8"))
    (out / "CLAUDE.md").write_text((overlay / "CLAUDE-kopf.md").read_text(encoding="utf-8") + text, encoding="utf-8")
    written.append("CLAUDE.md")
    hits = scan(out)
    if hits:
        raise ValueError("Spuren des Nutzers in der Vorlage – nicht pushen:\n- " + "\n- ".join(hits))
    return sorted(set(written))
