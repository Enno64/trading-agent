"""YouTube transcripts through the user's own transcript agent (since 10.12.2026).

Hand-over in the repo, described for the other agent in research/transkripte/README.md:
- research/transkripte/liste.json is written only by the daily run (`python -m depot medien`): one entry per new
  YouTube video of the channels in research/medien.json (no shorts), with channel, title, date, link and the start of
  the description. Status "offen" means: transcript wanted.
- research/transkripte/eingang/<id>.txt is written only by the user's agent: the transcript as plain text.
  <id>.fehlt says there is none (reason in the first line).
The daily run reads a transcript once, writes what matters in its own words (signals, rumour register), then
`python -m depot transkripte TAG --gelesen ID` sets the status to "verarbeitet" and moves the file to
research/transkripte/archiv/<video date>_<id>.txt for the three-month review (user's wish, 10.12.2026).
Archived transcripts older than ARCHIVE_DAYS (by video date) are deleted by update().
Metis never fetches YouTube transcripts itself.
"""
import json
import re
from datetime import date

from . import medien
from .config import root

STATUSES = ("offen", "verarbeitet", "kein Transkript", "abgelaufen")
WINDOW = 7          # a video enters the list if it was published at most this many days ago
EXPIRE = 14         # days an open entry waits for its transcript
KEEP_DAYS = 120     # closed entries leave the list after this many days (archived ones only with their file)
ARCHIVE_DAYS = 365  # archived transcripts are deleted when the video is older than this
PART = 25_000       # characters per part when a transcript is shown
MAX_BYTES = 2_000_000
VID = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
INFO = ("Transkript-Liste für den Transkript-Agenten des Nutzers. Schreibt nur der Tageslauf (python -m depot medien). "
        "Gesucht sind Einträge mit status \"offen\", zu denen es in eingang/ noch keine Datei <id>.txt oder <id>.fehlt gibt. "
        "Ablauf und Regeln: research/transkripte/README.md.")


def folder():
    return root() / "research" / "transkripte"


def list_path():
    return folder() / "liste.json"


def inbox():
    return folder() / "eingang"


def archive_dir():
    return folder() / "archiv"


def archived() -> dict[str, object]:
    """Archived transcripts by video id. Names are <YYYY-MM-DD>_<id>.txt; anything else is left alone."""
    out = {}
    d = archive_dir()
    if d.exists():
        for p in sorted(d.iterdir()):
            m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})_([A-Za-z0-9_-]{6,20})\.txt", p.name)
            if p.is_file() and m:
                out[m.group(2)] = p
    return out


def load() -> dict:
    p = list_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"videos": []}


def _save(store: dict, day: str) -> None:
    p = list_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    out = {"_info": INFO, "updated": day, "videos": store["videos"]}
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def files() -> dict[str, dict]:
    """Files in eingang/ by video id: {"txt": path, "fehlt": path, ...}. Hidden files (.gitkeep) do not count."""
    out: dict[str, dict] = {}
    d = inbox()
    if d.exists():
        for p in sorted(d.iterdir()):
            if p.is_file() and not p.name.startswith("."):
                stem, _, ext = p.name.partition(".")
                out.setdefault(stem, {})[ext] = p
    return out


def _url(x: dict, vid: str) -> str:
    link = str(x.get("link") or "")
    return link if link.startswith("https://www.youtube.com/") else f"https://www.youtube.com/watch?v={vid}"


def update(day: str) -> list[dict]:
    """New YouTube videos from data/medien.json into the list; .fehlt markers settled; long-open entries expired.
    Returns the entries added today."""
    store = load()
    by_id = {v["id"]: v for v in store["videos"]}
    youtube = {f["id"] for f in medien.load_feeds() if f.get("kind") == "youtube"}
    added = []
    for x in sorted(medien.load()["items"], key=lambda x: (x.get("date") or "", x["id"])):
        if x.get("feed") not in youtube or x.get("short") or not x.get("date"):
            continue
        vid = x["id"].split(":", 1)[-1]
        if not VID.match(vid) or vid in by_id or not 0 <= _days(x["date"], day) <= WINDOW:
            continue
        v = {"id": vid, "kanal": x.get("source", ""), "rolle": x.get("role", ""), "titel": x.get("title", ""),
             "datum": x["date"], "url": _url(x, vid), "beschreibung": x.get("summary", ""), "aufgenommen": day,
             "status": "offen"}
        store["videos"].append(v)
        by_id[vid] = v
        added.append(v)
    found = files()
    for vid, kinds in found.items():
        v = by_id.get(vid)
        if "fehlt" in kinds and v and "txt" not in kinds:
            if v["status"] in ("offen", "abgelaufen"):
                reason = kinds["fehlt"].read_text(encoding="utf-8", errors="replace").strip().splitlines()
                v.update({"status": "kein Transkript", "erledigt": day})
                if reason and reason[0].strip():
                    v["grund"] = reason[0].strip()[:200]
            kinds["fehlt"].unlink()
    for v in store["videos"]:
        if v["status"] == "offen" and "txt" not in found.get(v["id"], {}) and _days(v["aufgenommen"], day) > EXPIRE:
            v.update({"status": "abgelaufen", "erledigt": day})
    kept = archived()
    for vid, p in list(kept.items()):
        if _days(p.name[:10], day) > ARCHIVE_DAYS:
            p.unlink()
            del kept[vid]
            if vid in by_id:
                by_id[vid].pop("archiv", None)
    store["videos"] = [v for v in store["videos"]
                       if v["status"] == "offen" or "txt" in found.get(v["id"], {}) or v["id"] in kept
                       or _days(v.get("erledigt") or v["aufgenommen"], day) <= KEEP_DAYS]
    _save(store, day)
    return added


def video_id(text: str) -> str:
    """A YouTube video id from an id or a link (watch?v=…, youtu.be/…, shorts/…); empty if none."""
    t = str(text or "").strip()
    m = re.search(r"(?:[?&]v=|youtu\.be/|/shorts/|/live/)([A-Za-z0-9_-]{6,20})", t)
    vid = m.group(1) if m else t
    return vid if VID.match(vid) else ""


def request(day: str, items: list[str]) -> tuple[list[str], list[str]]:
    """The user's wish to read older videos: they enter the list as "offen" whatever their age.
    Only videos of the channels in research/medien.json that data/medien.json knows. All or nothing.
    Returns (added or reopened ids, problems)."""
    store = load()
    by_id = {v["id"]: v for v in store["videos"]}
    youtube = {f["id"] for f in medien.load_feeds() if f.get("kind") == "youtube"}
    known = {x["id"].split(":", 1)[-1]: x for x in medien.load()["items"] if x.get("feed") in youtube}
    bad, todo = [], []
    for raw in items:
        vid = video_id(raw)
        if not vid:
            bad.append(f"{raw}: keine YouTube-Video-ID erkannt")
        elif vid in by_id and by_id[vid]["status"] == "verarbeitet":
            bad.append(f"{vid}: Transkript schon gelesen (im Archiv)")
        elif vid not in by_id and vid not in known:
            bad.append(f"{vid}: nicht in data/medien.json; nur Videos der Kanäle aus research/medien.json")
        else:
            todo.append(vid)
    if bad:
        return [], bad
    for vid in dict.fromkeys(todo):
        if vid in by_id:
            v = by_id[vid]
            v.update({"status": "offen", "aufgenommen": day, "angefordert": day})
            v.pop("erledigt", None)
            v.pop("grund", None)
        else:
            x = known[vid]
            v = {"id": vid, "kanal": x.get("source", ""), "rolle": x.get("role", ""), "titel": x.get("title", ""),
                 "datum": x.get("date", ""), "url": _url(x, vid), "beschreibung": x.get("summary", ""),
                 "aufgenommen": day, "status": "offen", "angefordert": day}
            store["videos"].append(v)
            by_id[vid] = v
    _save(store, day)
    return list(dict.fromkeys(todo)), []


def mark_mail(day: str, items: list[str]) -> tuple[list[str], list[str]]:
    """A transcript the user forwarded by mail was read: the video counts as "verarbeitet" (per_mail = day).
    The transcript itself never enters the repo, so nothing is archived. All or nothing."""
    store = load()
    by_id = {v["id"]: v for v in store["videos"]}
    youtube = {f["id"] for f in medien.load_feeds() if f.get("kind") == "youtube"}
    known = {x["id"].split(":", 1)[-1]: x for x in medien.load()["items"] if x.get("feed") in youtube}
    ids, bad = [], []
    for raw in items:
        vid = video_id(raw)
        if not vid or (vid not in by_id and vid not in known):
            bad.append(f"{raw}: nicht in data/medien.json; nur Videos der Kanäle aus research/medien.json")
        else:
            ids.append(vid)
    if bad:
        return [], bad
    for vid in dict.fromkeys(ids):
        v = by_id.get(vid)
        if v is None:
            x = known[vid]
            v = {"id": vid, "kanal": x.get("source", ""), "rolle": x.get("role", ""), "titel": x.get("title", ""),
                 "datum": x.get("date", ""), "url": _url(x, vid), "beschreibung": x.get("summary", ""), "aufgenommen": day}
            store["videos"].append(v)
            by_id[vid] = v
        v.update({"status": "verarbeitet", "erledigt": day, "per_mail": day})
        v.pop("grund", None)
    _save(store, day)
    return list(dict.fromkeys(ids)), []


def ready() -> list[tuple[dict, object]]:
    """Listed videos whose transcript lies in eingang/ and has not been read yet."""
    by_id = {v["id"]: v for v in load()["videos"]}
    return [(by_id[vid], kinds["txt"]) for vid, kinds in files().items()
            if "txt" in kinds and vid in by_id and by_id[vid]["status"] != "verarbeitet"]


def strays() -> list[str]:
    """Files in eingang/ the daily run does not read: unknown id, other ending, or a transcript already read."""
    by_id = {v["id"]: v for v in load()["videos"]}
    out = []
    for vid, kinds in files().items():
        for ext, p in kinds.items():
            v = by_id.get(vid)
            if ext not in ("txt", "fehlt") or not v or (ext == "txt" and v["status"] == "verarbeitet"):
                out.append(p.name)
    return out


def open_entries() -> list[dict]:
    have = files()
    return [v for v in load()["videos"] if v["status"] == "offen" and not have.get(v["id"])]


def text(vid: str) -> str:
    """The transcript as running text in short lines; subtitle numbers, time marks and WEBVTT headers dropped."""
    p = files().get(vid, {}).get("txt") or archived().get(vid)
    if p is None:
        raise ValueError(f"{vid}: kein Transkript in research/transkripte/eingang/ oder archiv/")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError(f"{vid}: Datei größer als {MAX_BYTES // 1_000_000} MB, nicht gelesen")
    raw = p.read_text(encoding="utf-8", errors="replace")
    keep = [ln.strip() for ln in raw.splitlines()
            if ln.strip() and not ln.strip().isdigit() and "-->" not in ln and ln.strip() != "WEBVTT"]
    words = re.sub(r"\s+", " ", " ".join(keep)).strip().split(" ")
    lines, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > 110:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        lines.append(cur)
    return "\n".join(lines)


def parts(vid: str) -> list[str]:
    """text() cut at line ends into parts of about PART characters."""
    out, cur = [], []
    size = 0
    for ln in text(vid).splitlines():
        if cur and size + len(ln) + 1 > PART:
            out.append("\n".join(cur))
            cur, size = [], 0
        cur.append(ln)
        size += len(ln) + 1
    if cur:
        out.append("\n".join(cur))
    return out or [""]


def done(day: str, ids: list[str]) -> list[str]:
    """Mark transcripts as read and move them to the archive. All or nothing: returns the problems, changes nothing then."""
    store = load()
    by_id = {v["id"]: v for v in store["videos"]}
    have = files()
    bad = [f"{vid}: nicht in research/transkripte/liste.json" if vid not in by_id
           else f"{vid}: kein Transkript in research/transkripte/eingang/"
           for vid in ids if vid not in by_id or "txt" not in have.get(vid, {})]
    if bad:
        return bad
    for vid in ids:
        v = by_id[vid]
        target = archive_dir() / f"{v.get('datum') or day}_{vid}.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        have[vid]["txt"].replace(target)
        v.update({"status": "verarbeitet", "erledigt": day, "archiv": target.relative_to(root()).as_posix()})
        v.pop("grund", None)
    _save(store, day)
    return []


def lines_archive() -> list[str]:
    by_id = {v["id"]: v for v in load()["videos"]}
    out = []
    for vid, p in sorted(archived().items(), key=lambda kv: kv[1].name):
        v = by_id.get(vid, {})
        out.append(f"{vid}: {v.get('kanal', '?')} – {v.get('titel', '?')} ({p.name[:10]}) {v.get('url', '')}".rstrip())
    return out


def lines_ready() -> list[str]:
    return [f"{v['id']}: {v['kanal']} – {v['titel']} ({v['datum']}) {v['url']}" for v, _ in ready()]
