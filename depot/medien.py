"""Videos and podcasts Metis follows (research/medien.json): new episodes from the official RSS feeds.

Only watched, like the other signals. From a feed the code keeps title, date, link and the start of the description
(data/medien.json, at most KEEP items per feed). A transcript is read only when a podcast offers it in its own feed
(`podcast:transcript`); it is printed for the run and never stored, because transcripts are the publisher's full text.
Metis never fetches YouTube transcripts itself. Since 10.12.2026 the user's own transcript agent drops them into
research/transkripte/eingang/ for the new videos the daily run lists (depot/transkripte.py); the user may also forward one by mail.
"""
import html
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from .config import root

KEEP = 40
SUMMARY = 400
UA = {"User-Agent": "metis-trading-agent/1 (privat; RSS)"}
NS = {"atom": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/",
      "yt": "http://www.youtube.com/xml/schemas/2015", "podcast": "https://podcastindex.org/namespace/1.0",
      "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd"}
KINDS = ("youtube", "podcast")
ROLES = ("Asien", "Council", "Stimmung")


def catalog_path():
    return root() / "research" / "medien.json"


def data_path():
    return root() / "data" / "medien.json"


def load_feeds() -> list[dict]:
    p = catalog_path()
    return json.loads(p.read_text(encoding="utf-8")).get("feeds", []) if p.exists() else []


def problems(feeds: list[dict]) -> list[str]:
    out, ids = [], set()
    for n, f in enumerate(feeds, 1):
        name = f.get("id") or f"Feed {n}"
        if not f.get("id") or f["id"] in ids:
            out.append(f"{name}: id fehlt oder doppelt")
        ids.add(f.get("id"))
        if f.get("kind") not in KINDS:
            out.append(f"{name}: kind – erlaubt: {', '.join(KINDS)}")
        if f.get("role") not in ROLES:
            out.append(f"{name}: role – erlaubt: {', '.join(ROLES)}")
        if not str(f.get("url") or "").startswith("https://"):
            out.append(f"{name}: url muss mit https:// beginnen")
    return out


def long_form_url(feed: dict) -> str | None:
    """YouTube's feed of a channel's regular videos (no Shorts, the latest 15): playlist UULF plus the channel id."""
    m = re.search(r"channel_id=UC([A-Za-z0-9_-]{22})", str(feed.get("url") or ""))
    return f"https://www.youtube.com/feeds/videos.xml?playlist_id=UULF{m.group(1)}" if feed.get("kind") == "youtube" and m else None


def channel_url(feed: dict) -> str:
    m = re.search(r"channel_id=(UC[A-Za-z0-9_-]{22})", str(feed.get("url") or ""))
    return f"https://www.youtube.com/channel/{m.group(1)}" if feed.get("kind") == "youtube" and m else ""


def _get(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def _clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


AD = re.compile(r"https?://|www\.|►|➤|\*|subscribe|abonnier|newsletter|rabatt|bonus|code\b|werbepartner|sponsor", re.I)


def _lines(text: str) -> str:
    """Description without link, advertising and sign-up lines (YouTube descriptions start with them)."""
    keep = [ln for ln in html.unescape(text or "").splitlines() if ln.strip() and not AD.search(ln)
            and not re.match(r"\s*(\d{1,2}:)?\d{1,2}:\d{2}\b", ln)                  # chapter marks "0:00 Intro"
            and not re.fullmatch(r"[#@\s\w-]*#\w+[#@\s\w-]*", ln.strip())]
    return " ".join(keep)


def _short(text: str) -> str:
    text = _clean(_lines(text))
    if len(text) <= SUMMARY:
        return text
    cut = text[:SUMMARY].rsplit(" ", 1)[0]
    return cut + " …"


def parse(feed: dict, data: bytes) -> list[dict]:
    """Items of a YouTube (Atom) or podcast (RSS) feed, newest first."""
    rootel = ET.fromstring(data)
    out = []
    if feed["kind"] == "youtube":
        for e in rootel.findall("atom:entry", NS):
            vid = e.findtext("yt:videoId", "", NS)
            title = e.findtext("atom:title", "", NS)
            link = e.find("atom:link", NS)
            out.append({"id": f"{feed['id']}:{vid}", "title": _clean(title), "date": e.findtext("atom:published", "", NS)[:10],
                        "link": link.get("href") if link is not None else f"https://www.youtube.com/watch?v={vid}",
                        "summary": _short(e.findtext("media:group/media:description", "", NS)),
                        "short": "#shorts" in title.lower() or "/shorts/" in (link.get("href") if link is not None else "")})
    else:
        from email.utils import parsedate_to_datetime
        for it in rootel.iter("item"):
            guid = it.findtext("guid") or it.findtext("link") or it.findtext("title") or ""
            try:
                day = parsedate_to_datetime(it.findtext("pubDate") or "").date().isoformat()
            except (TypeError, ValueError):
                day = ""
            enc = it.find("enclosure")
            tr = [t for t in it.findall("podcast:transcript", NS) if str(t.get("url", "")).startswith("https://")]
            pick = next((t for t in tr if "text/plain" in (t.get("type") or "")), None) or \
                next((t for t in tr if "vtt" in (t.get("type") or "") or "srt" in (t.get("type") or "")), None) or \
                (tr[0] if tr else None)
            out.append({"id": f"{feed['id']}:{guid}", "title": _clean(it.findtext("title") or ""), "date": day,
                        "link": (it.findtext("link") or (enc.get("url") if enc is not None else "") or "").strip(),
                        "summary": _short(it.findtext("description") or it.findtext("itunes:summary", "", NS)),
                        "short": False, **({"transcript": pick.get("url")} if pick is not None else {})})
    return sorted(out, key=lambda x: x["date"], reverse=True)


def load() -> dict:
    p = data_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"items": []}


def update(day: str, fetch=_get) -> tuple[list[dict], list[str]]:
    """Fetch every feed, keep new items (first_seen = day). Returns the items first seen today and the errors."""
    store = load()
    known = {x["id"] for x in store["items"]}
    errors, new = [], []
    first = not store["items"]
    prev = store.get("updated") or ""
    for f in load_feeds():
        items = None
        long_url = long_form_url(f)
        if long_url:                                  # regular videos only; the channel feed is the fallback
            try:
                items = parse(f, fetch(long_url))
            except (urllib.error.URLError, OSError, ET.ParseError, ValueError):
                items = None
        try:
            items = items if items is not None else parse(f, fetch(f["url"]))
        except (urllib.error.URLError, OSError, ET.ParseError, ValueError) as e:
            errors.append(f"{f.get('name')}: Feed nicht lesbar ({e.__class__.__name__})")
            continue
        for x in items[:KEEP]:
            if x["id"] in known:
                continue
            x = {**x, "feed": f["id"], "source": f["name"], "role": f["role"], "first_seen": day}
            if prev and x["date"] and x["date"] < prev:  # published before the last run: back catalogue, not news
                x["backfill"] = True
            store["items"].append(x)
            known.add(x["id"])
            if not x.get("backfill") and (not first or x["date"] >= day):   # the first run reports today's items only
                new.append(x)
    feeds = {f["id"]: f for f in load_feeds()}
    store["items"] = [x for x in store["items"] if x.get("feed") in feeds and (feeds[x["feed"]].get("kind") != "youtube"
                      or re.fullmatch(r"[A-Za-z0-9_-]{11}", x["id"].split(":", 1)[-1]))]   # e.g. a podcast moved to YouTube
    by_feed: dict[str, list[dict]] = {}
    for x in sorted(store["items"], key=lambda x: (x["date"], x["first_seen"]), reverse=True):
        by_feed.setdefault(x["feed"], []).append(x)
    store["items"] = [x for xs in by_feed.values() for x in xs[:KEEP]]
    store["updated"] = day
    p = data_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(store, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [x for x in new if not x.get("short")], errors


def since(day: str) -> list[dict]:
    """Items first seen on day (no shorts), for the daily update."""
    return [x for x in load()["items"] if x.get("first_seen") == day and not x.get("short") and not x.get("backfill")
            and (x.get("date") or "") >= _back(day)]


def _back(day: str, days: int = 14) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(day) - timedelta(days=days)).isoformat()


def by_role(role: str, n: int = 5) -> list[dict]:
    items = [x for x in load()["items"] if x.get("role") == role and not x.get("short")]
    return sorted(items, key=lambda x: x["date"], reverse=True)[:n]


def latest(feed: str, n: int = 5) -> list[dict]:
    items = [x for x in load()["items"] if x["feed"] == feed and not x.get("short")]
    return sorted(items, key=lambda x: x["date"], reverse=True)[:n]


def transcript(item_id: str, fetch=_get) -> str:
    """Plain text of a transcript the podcast itself offers in its feed; printed, never stored."""
    x = next((x for x in load()["items"] if x["id"] == item_id), None)
    if not x:
        raise ValueError(f"Unbekannte Folge {item_id}")
    if not x.get("transcript"):
        raise ValueError("Für diese Folge bietet der Feed kein Transkript an")
    text = fetch(x["transcript"]).decode("utf-8", errors="replace")
    if text.lstrip().startswith("{"):                       # JSON transcript (podcast namespace)
        try:
            return " ".join(s.get("body", "") for s in json.loads(text).get("segments", []))
        except (json.JSONDecodeError, AttributeError):
            pass
    lines = [ln for ln in text.splitlines()
             if ln.strip() and not ln.strip().isdigit() and "-->" not in ln and ln.strip() != "WEBVTT"]
    return _clean(" ".join(lines))


def export(n: int = 10) -> dict:
    """The latest regular videos and episodes per feed for the dashboard, with the transcript status from
    research/transkripte/liste.json. Links only if they start with https://."""
    from . import transkripte
    status = {v["id"]: v for v in transkripte.load()["videos"]}
    waiting = {vid for vid, kinds in transkripte.files().items() if "txt" in kinds}
    out = []
    for f in load_feeds():
        rows = []
        for x in latest(f["id"], n):
            vid = x["id"].split(":", 1)[-1]
            t = status.get(vid) if f.get("kind") == "youtube" else None
            link = str(x.get("link") or "")
            rows.append({"id": vid if f.get("kind") == "youtube" else "", "title": x.get("title", ""), "date": x.get("date", ""),
                         "link": link if link.startswith("https://") else "", "summary": (x.get("summary") or "")[:240],
                         "transcript": "bereit" if t and t["status"] != "verarbeitet" and vid in waiting
                         else "mail" if t and t["status"] == "verarbeitet" and t.get("per_mail")
                         else (t or {}).get("status", ""), "requested": bool((t or {}).get("angefordert"))})
        out.append({"id": f["id"], "name": f["name"], "kind": f["kind"], "role": f["role"],
                    "channel": channel_url(f), "items": rows})
    return {"updated": load().get("updated", ""), "feeds": out}


def lines(items: list[dict]) -> list[str]:
    return [f"{x['source']}: {x['title']} ({x['date'][8:10]}.{x['date'][5:7]}.)" for x in items]
