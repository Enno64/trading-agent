"""Polymarket-Radar: daily snapshot of relevant prediction markets and the big moves of the last week."""
import json
import urllib.request
from datetime import date, timedelta

from .config import root

API = "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=100&order=volumeNum&ascending=false"
MIN_VOLUME = 100_000
MOVE = 0.10                     # report a change of at least 10 percentage points
# Only markets that can matter for the economy or our values; everything else (sports, celebrities …) is ignored.
KEYWORDS = ("fed ", "fed?", "fomc", "rate cut", "rate hike", "interest rate", "ecb", "inflation", "cpi", "recession",
            "gdp", "unemployment", "jobs", "tariff", "trade deal", "trade war", "sanction", "shutdown", "debt ceiling",
            "treasury", "s&p", "nasdaq", "dow ", "stock", "ipo", "earnings", "market cap", "largest company",
            "nvidia", "apple", "microsoft", "amazon", "alphabet", "google", "tesla", "meta", "openai", "sap",
            "asml", "airbus", "boeing", "lvmh", "oil", "opec", "brent", "gas price", "china", "taiwan", "russia",
            "ukraine", "iran", "israel", "ceasefire", "election", "president", "chancellor", "germany", "france",
            "eu ", "european union", "euro", "dollar", "ai ", "chip", "semiconductor")
# Questions about who wins a nomination or a far-off election say nothing about the next months.
EXCLUDE = ("nomination", "2028", "2029", "2030", "win the", "next prime minister", "jesus", "alien")
# Pure crypto markets (coin prices, token launches, crypto market caps) say nothing about our values or rates.
CRYPTO = ("bitcoin", "btc", "ethereum", " eth ", "solana", "xrp", "ripple", "dogecoin", "crypto", "altcoin",
          "memecoin", "meme coin", "stablecoin", "token", "metamask", "airdrop", "binance", "cardano", "litecoin",
          "polkadot", "chainlink", "pepe", "shiba", "usdt", "usdc", "tether", "nft")
HORIZON_DAYS = 400              # only markets that resolve within about a year
MAX_MARKETS = 300               # the most-traded ones are kept in the daily snapshot


def _relevant(question: str) -> bool:
    q = f" {question.lower()} "
    return any(k in q for k in KEYWORDS) and not any(x in q for x in EXCLUDE + CRYPTO)


def _soon(end: str | None, today: date) -> bool:
    """Ends within the horizon and not before today: a market past its end date only waits for settlement."""
    if not end:
        return False
    try:
        return today <= date.fromisoformat(end[:10]) <= today + timedelta(days=HORIZON_DAYS)
    except ValueError:
        return False


def parse(markets: list[dict], today: date | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    for m in markets:
        try:
            volume = float(m.get("volumeNum") or m.get("volume") or 0)
            outcomes = json.loads(m.get("outcomes") or "[]")
            prices = [float(p) for p in json.loads(m.get("outcomePrices") or "[]")]
        except (TypeError, ValueError):
            continue
        question = m.get("question") or ""
        if (volume < MIN_VOLUME or not outcomes or len(outcomes) != len(prices) or not _relevant(question)
                or not _soon(m.get("endDate"), today)):
            continue
        events = m.get("events") or [{}]
        slug = events[0].get("slug") or m.get("slug") or ""
        out.append({"id": str(m.get("id")), "question": question, "outcomes": outcomes, "prices": prices,
                    "volume": round(volume), "updated": m.get("updatedAt"), "end": m.get("endDate"),
                    "url": f"https://polymarket.com/event/{slug}" if slug else ""})
    return out


def fetch(max_pages: int = 25) -> list[dict]:
    """The most-traded open markets, page by page (the API returns 100 at a time) down to the volume floor."""
    raw = []
    for page in range(max_pages):
        with urllib.request.urlopen(f"{API}&offset={page * 100}", timeout=30) as r:
            batch = json.loads(r.read().decode("utf-8"))
        raw += batch
        if len(batch) < 100 or float(batch[-1].get("volumeNum") or 0) < MIN_VOLUME:
            break
    seen, out = set(), []
    for m in parse(raw):
        if m["id"] not in seen:
            seen.add(m["id"])
            out.append(m)
    return out[:MAX_MARKETS]


def _folder():
    return root() / "data" / "polymarket"


def _snapshot_before(day: str, days: int = 7):
    """The snapshot from about a week earlier: the newest at least `days` old, else the oldest one there is."""
    files = sorted(p for p in _folder().glob("*.json") if p.stem < day)
    if not files:
        return None
    limit = (date.fromisoformat(day) - timedelta(days=days)).isoformat()
    older = [p for p in files if p.stem <= limit]
    chosen = older[-1] if older else files[0]
    return json.loads(chosen.read_text(encoding="utf-8"))


def movers(today: list[dict], before: dict | None) -> list[dict]:
    if not before:
        return []
    then = {m["id"]: m for m in before.get("markets", [])}
    out = []
    for m in today:
        old = then.get(m["id"])
        if not old or old.get("outcomes") != m["outcomes"]:
            continue
        for name, p_now, p_then in zip(m["outcomes"], m["prices"], old["prices"]):
            if abs(p_now - p_then) >= MOVE - 1e-9:
                out.append({"question": m["question"], "outcome": name, "now": p_now, "then": p_then,
                            "since": before["date"], "volume": m["volume"], "url": m["url"]})
                break                                    # one line per market is enough
    return sorted(out, key=lambda x: -abs(x["now"] - x["then"]))


def save(day: str, markets: list[dict]) -> dict:
    markets = [m for m in markets if _soon(m.get("end"), date.fromisoformat(day))]   # expired ones say nothing new
    snap = {"date": day, "markets": markets, "movers": movers(markets, _snapshot_before(day))}
    p = _folder() / f"{day}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ",\n".join(json.dumps(m, ensure_ascii=False) for m in markets)       # one market per line
    p.write_text(f'{{"date": {json.dumps(day)}, "movers": {json.dumps(snap["movers"], ensure_ascii=False)},\n'
                 f'"markets": [\n{lines}\n]}}\n', encoding="utf-8")
    return snap


def load(day: str) -> dict | None:
    p = _folder() / f"{day}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
