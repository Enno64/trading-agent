"""Daily update as Markdown and as HTML e-mail: numbers from the depot, words from Claude's decision."""
import re
from datetime import date, timedelta
from html import escape

from . import medien, prognosen, projekt, signale, zerlegung
from .config import Instrument, Limits, label
from .fmt import WEEKDAYS, eur, pct
from .state import Portfolio

SIDE = {"buy": "KAUF", "sell": "VERKAUF"}
NAME = "Metis"                  # the agent, after the Greek titaness of wise counsel
LOGO_CID = "metis-logo"        # attached to the e-mail by .github/scripts/send_report.py


def _facts(day: str, pf: Portfolio, universe: dict[str, Instrument], bench: str, closes: dict[str, float],
           equity_rows: list[dict], decision: dict | None, limits: Limits,
           missing_reports: list[str] | None, radar: dict | None = None) -> dict:
    """Everything both formats show, worked out once."""
    decision = decision or {}
    rows = [r for r in equity_rows if r["date"] <= day]
    equity = float(rows[-1]["equity"])
    previous = float(rows[-2]["equity"]) if len(rows) > 1 else pf.start_capital
    drawdown = float(rows[-1]["drawdown"])
    if pf.halted:
        status, level = "GESTOPPT – nur du kannst den Stopp aufheben", "bad"
    elif drawdown <= -limits.reduce_only_drawdown:
        status, level = "nur Verkäufe (Drawdown-Regel)", "warn"
    else:
        status, level = "normal", "ok"
    tldr = decision.get("tldr") or []
    if isinstance(tldr, str):
        tldr = [tldr]
    theses = {t.get("isin"): t for t in decision.get("targets", [])}
    held = sorted(pf.positions.items(), key=lambda item: item[1].qty * closes[item[0]], reverse=True)
    d = date.fromisoformat(day)
    return {
        "title": f"{NAME} · Tagesupdate {WEEKDAYS[d.weekday()]} {d:%d.%m.%Y} – virtuelles Depot",
        "tldr": tldr,
        "equity": equity,
        "today": equity / previous - 1,
        "since_start": equity / pf.start_capital - 1,
        "benchmark": closes[bench] / pf.benchmark_start - 1,
        "gap": zerlegung.lines(zerlegung.build(limits, bench, day, equity_rows)),
        "drawdown": drawdown,
        "cash_share": pf.cash / equity,
        "status": status, "level": level,
        "done": [e for e in pf.events if e["status"] == "ausgeführt"],
        "expired": [e for e in pf.events if e["status"] != "ausgeführt"],
        "pending": list(pf.pending),
        "plan_notes": list(pf.plan_notes),
        "positions": [{"name": label(universe, isin), "qty": pos.qty,
                       "weight": pos.qty * closes[isin] / equity,
                       "since_buy": closes[isin] / pos.avg_cost - 1,
                       "thesis": theses.get(isin, {}).get("thesis") or "",
                       "exit": theses.get(isin, {}).get("exit") or ""} for isin, pos in held],
        "summary": decision.get("summary") or "Keine Entscheidung für heute.",
        "watch": list(decision.get("watch") or []),
        "missing": None if missing_reports is None else
        [f"Kein Tagesupdate für {WEEKDAYS[date.fromisoformat(m).weekday()]} {date.fromisoformat(m):%d.%m.} "
         "– Feiertag oder Ausfall, bitte prüfen" for m in missing_reports],
        "hints": pf.warnings + list(decision.get("notes") or []),
        "macro": _macro_lines((radar or {}).get("macro")),
        "macro_raw": (radar or {}).get("macro"),
        "prognosen": prognosen.lines((radar or {}).get("prognosen")) if (radar or {}).get("prognosen") else [],
        "radar": _radar_lines(radar or {}),
        "medien": _media(day, decision),
        "review": _review(decision, (radar or {}).get("review")),
        "universe": universe,
    }


def _media(day: str, decision: dict) -> list[dict]:
    """Videos and podcasts for the daily update: new episodes (title linked), transcripts read today and what
    Metis took from them (its own words under signals, by channel name)."""
    from . import transkripte
    out = [{"lead": f"{x['source']}: ", "title": x["title"], "url": x.get("link") or "",
            "tail": f" ({x['date'][8:10]}.{x['date'][5:7]}.)" if x.get("date") else ""} for x in medien.since(day)]
    for v in transkripte.load()["videos"]:
        if v.get("status") == "verarbeitet" and v.get("erledigt") == day:
            out.append({"lead": f"Transkript gelesen – {v.get('kanal', '')}: ", "title": v.get("titel", ""),
                        "url": v.get("url") or "", "tail": ""})
    names = {f["name"] for f in medien.load_feeds()}
    for s in decision.get("signals") or []:
        if s.get("source") in names and str(s.get("text") or "").strip():
            out.append({"lead": f"Was Metis mitnimmt – {s['source']}: ", "title": "", "url": "",
                        "tail": str(s["text"]).strip() + (f" {s['url']}" if str(s.get("url") or "").startswith("https://") else "")})
    return out


def _media_md(x: dict) -> str:
    link = x["url"] if str(x.get("url") or "").startswith("https://") else ""
    title = f"[{x['title']}]({link})" if x["title"] and link else x["title"]
    tail = (" " if x["tail"].startswith(" ") else "") + md_links(x["tail"])
    return x["lead"] + title + tail


def _media_html(items: list[dict]) -> str:
    lis = []
    for x in items:
        link = x["url"] if str(x.get("url") or "").startswith("https://") else ""
        title = (f'<a href="{escape(link)}" style="color:{ACCENT};">{escape(x["title"])}</a>' if link
                 else escape(x["title"]))
        tail = (" " if x["tail"].startswith(" ") else "") + html_links(x["tail"])
        lis.append(f'<li style="margin:0 0 6px;">{escape(x["lead"])}{title}{tail}</li>')
    return f'<ul style="{FONT}font-size:14px;line-height:1.5;color:{INK};margin:0;padding-left:20px;">{"".join(lis)}</ul>'


REVIEW_NAME = "Mnemosyne"        # the weekly and three-month reviews
REVIEW_PARTS = (("confirmed", "Bestätigt"), ("refuted", "Nicht bestätigt"), ("open", "Noch offen"))


def review_facts(day: str, pf: Portfolio, equity_rows: list[dict], trades: list[dict], entries: list[dict]) -> dict:
    """The numbers of the weekly review, worked out here: week return against the benchmark, trades, register."""
    d = date.fromisoformat(day)
    monday = (d - timedelta(days=d.weekday())).isoformat()
    rows = [r for r in equity_rows if r["date"] <= day]
    before = [r for r in rows if r["date"] < monday]
    now = rows[-1]
    if before:
        base_eq, base_b, since = float(before[-1]["equity"]), float(before[-1]["benchmark_close"]), before[-1]["date"]
    else:
        base_eq, base_b, since = pf.start_capital, pf.benchmark_start, None
    resolved = [e for e in entries if e.get("outcome") is not None and monday <= str(e.get("resolved_on") or "") <= day]
    return {"day": day, "depot": float(now["equity"]) / base_eq - 1,
            "benchmark": float(now["benchmark_close"]) / base_b - 1, "since": since, "trades": sum(1 for t in trades if monday <= t["date"] <= day),
            "resolved": len(resolved), "resolved_true": sum(1 for e in resolved if e["outcome"]),
            "brier": signale.scores(entries)["brier_own"] if entries else None}


def _review(decision: dict, facts: dict | None) -> dict | None:
    """At the week close the daily update only points to the review: it comes as a mail of its own (depot/mnemosyne.py)."""
    if facts is None:
        return None
    r = decision.get("review") if isinstance(decision.get("review"), dict) else {}
    since = (f"seit {WEEKDAYS[date.fromisoformat(facts['since']).weekday()]} "
             f"{date.fromisoformat(facts['since']):%d.%m.}" if facts["since"] else "seit Start")
    head = (f"Woche: Depot {pct(facts['depot'])} | Benchmark {pct(facts['benchmark'])} ({since}) | "
            f"{facts['trades']} Trade{'' if facts['trades'] == 1 else 's'}")
    kw = date.fromisoformat(facts["day"]).isocalendar()[1] if facts.get("day") else None
    pointer = (f"Der ganze Rückblick kommt als eigene Mail „{REVIEW_NAME} · Wochenrückblick"
               + (f" KW {kw}" if kw else "") + f"“ und steht im Dashboard unter „{REVIEW_NAME}“.")
    return {"head": head, "pointer": pointer, "missing": not r}


URL = re.compile(r"\s*\((https?://[^\s)]+)\)|(https?://[^\s)]+)")


def _url(m) -> tuple[str, str]:
    """The link of a match and what trailed it (closing punctuation is not part of a link)."""
    u = m.group(1) or m.group(2)
    tail = ""
    while u and u[-1] in ".,;:!?":
        tail, u = u[-1] + tail, u[:-1]
    return u, tail


def md_links(text: str) -> str:
    """Links in a text become a short „Quelle“ link instead of the whole address."""
    def sub(m):
        u, tail = _url(m)
        return f"{' ' if m.group(1) else ''}[Quelle]({u}){tail}"
    return URL.sub(sub, str(text)).strip()


def html_links(text: str) -> str:
    """Escaped text with each link shown as a short „Quelle“ link."""
    out, last = [], 0
    for m in URL.finditer(str(text)):
        u, tail = _url(m)
        out.append(escape(str(text)[last:m.start()]))
        out.append(f'{" " if m.group(1) else ""}<a href="{escape(u)}" style="color:{ACCENT};">Quelle</a>{escape(tail)}')
        last = m.end()
    out.append(escape(str(text)[last:]))
    return "".join(out).strip()


def _num(x: float, signed: bool = False) -> str:
    return (f"{x:+.2f}" if signed else f"{x:.2f}").replace(".", ",")


def _macro_lines(m: dict | None) -> list[str] | None:
    """The weekly Makro-Kompass: phase, traffic light and the indicators, as worked out by depot/macro.py."""
    if not m:
        return None
    out = [f"Phase: {m['phase']} (Wachstum {m['growth']}, Inflation {m['inflation']})",
           f"Ampel: {m['light']}" + (f" – {'; '.join(m['light_reasons'])}" if m.get("light_reasons") else "")]
    if m.get("temperature") is not None:
        before = (f"; vor 1 Monat {m['temperature_1m']}, {m['temperature_trend']}"
                  if m.get("temperature_1m") is not None else "")
        groups = ", ".join(f"{g['group']} {g['score']}" for g in m.get("groups", []) if g.get("score") is not None)
        out.append(f"Makro-Temperatur: {m['temperature']} von 100 ({m['temperature_zone']}{before})"
                   + (f" – {groups}" if groups else ""))
        regs = [(name, (m.get("regions") or {}).get(key)) for key, name in (("US", "USA"), ("EU", "Europa"), ("Asien", "Asien"))]
        regs = [f"{name} {r['temperature']}" for name, r in regs if r and r.get("temperature") is not None]
        if regs:
            out.append("Nach Regionen (eigene Kennzahlen plus Dollar und Öl): " + ", ".join(regs))
    for i in m.get("indicators", []):
        if i.get("value") is None:
            continue
        unit = "" if i["unit"] in ("Punkte", "$") else f" {i['unit']}"
        prefix = "$ " if i["unit"] == "$" else ""
        ch = f", 3 Monate {_num(i['change_3m'], True)}" if i.get("change_3m") is not None else ""
        basis = " zum Vorjahr" if i["basis"] == "Vorjahr" else ""
        old = " – veraltet, nicht bewertet" if i.get("stale") else ""
        if not old and i.get("zone"):
            old = f" – {i['zone']}" + (f", Tendenz {i['trend']}" if i.get("trend") not in (None, "gleich") else "")
        out.append(f"{i['name']}: {prefix}{_num(i['value'])}{unit}{basis} (Stand {i['date']}{ch}){old}")
    if m.get("missing"):
        out.append("Nicht abrufbar: " + ", ".join(m["missing"]))
    out.append(f"Quelle: FRED (Federal Reserve Bank of St. Louis), Abruf {m['date']}")
    return out


def _radar_lines(radar: dict) -> list[str]:
    out = []
    for mv in radar.get("movers") or []:
        volume = f"{mv['volume']:,}".replace(",", ".")
        out.append(f"Polymarket: {mv['question']} – {mv['outcome']} {pct(mv['then'], False)} → "
                   f"{pct(mv['now'], False)} seit {mv['since']} (Volumen {volume} $)"
                   + (f" {mv['url']}" if mv.get("url") else ""))
    for e in radar.get("due") or []:
        out.append(f"Gerücht fällig: {e.get('claim')} (prüfen bis {e.get('check_by')}, id {e.get('id')})")
    return out


def render(day: str, pf: Portfolio, universe: dict[str, Instrument], bench: str, closes: dict[str, float],
           equity_rows: list[dict], decision: dict | None, limits: Limits,
           missing_reports: list[str] | None = None, radar: dict | None = None) -> str:
    f = _facts(day, pf, universe, bench, closes, equity_rows, decision, limits, missing_reports, radar)
    out = [f"# {f['title']}", ""]
    if f["tldr"]:
        out += ["**Kurz gesagt**"] + [f"- {md_links(line)}" for line in f["tldr"]] + [""]
    out += [
        f"Depot {eur(f['equity'])} | heute {pct(f['today'])} | seit Start {pct(f['since_start'])}"
        f" (Benchmark {pct(f['benchmark'])})",
        f"Drawdown {pct(f['drawdown'])} | Cash {pct(f['cash_share'], signed=False)} | Status: {f['status']}",
    ]
    out += f["gap"]
    out += ["", "## Heute ausgeführt"]
    out += [f"- {SIDE[e['side']]} {e['qty']} × {label(universe, e['isin'])} zu {eur(e['price'])} – {e['reason']}"
            + (f" ({e['note']})" if e["note"] else "") for e in f["done"]] or ["- nichts"]
    out += [f"- nicht ausgeführt: {SIDE[e['side']]} {e['qty']} × {label(universe, e['isin'])}, "
            f"Limit {eur(e['limit'])} ({e['note']})" for e in f["expired"]]

    out += ["", "## Orders für den nächsten Handelstag"]
    out += [f"- {SIDE[o.side]} {o.qty} × {label(universe, o.isin)}, Limit {eur(o.limit)} – {o.reason}"
            for o in f["pending"]] or ["- keine"]
    out += [f"- Risk-Gate: {n}" for n in f["plan_notes"]]

    out += ["", "## Positionen"]
    for p in f["positions"]:
        line = (f"- {p['name']}: {p['qty']} Stück, {pct(p['weight'], signed=False)} "
                f"des Depots, {pct(p['since_buy'])} seit Kauf")
        if p["thesis"]:
            line += f"\n  These: {p['thesis']} | Ausstieg: {p['exit'] or '–'}"
        out.append(line)
    if not f["positions"]:
        out.append("- keine (alles in Cash)")

    out += ["", "## Einschätzung", md_links(f["summary"])]
    if f["review"]:
        rv = f["review"]
        out += ["", f"## {REVIEW_NAME} · Wochenrückblick", rv["head"], "", rv["pointer"]]
        if rv["missing"]:
            out += ["", "_Kein Rückblick in der Entscheidung (Feld `review` fehlt)._"]
    if f["watch"]:
        out += ["", "## Im Blick"] + [f"- {md_links(w)}" for w in f["watch"]]
    if f["radar"]:
        out += ["", "## Signal-Radar (nur beobachten)"] + [f"- {md_links(r)}" for r in f["radar"]]
    if f["macro"]:
        out += ["", "## Makro-Kompass der Woche (nur beobachten)"] + [f"- {r}" for r in f["macro"]]
    if f["prognosen"]:
        out += ["", "## Ausblick der Modelle (nur beobachten)"] + [f"- {r}" for r in f["prognosen"]]
    if f["medien"]:
        out += ["", "## Neu in Videos und Podcasts (nur beobachten)"] + [f"- {_media_md(r)}" for r in f["medien"]]
    if f["missing"] is not None:
        out += ["", "## Betrieb diese Woche"] + ([f"- {m}" for m in f["missing"]]
                                                 or ["- Alle Tagesläufe der Woche vorhanden"])
    out += ["", "## Hinweise"] + ([f"- {md_links(h)}" for h in f["hints"]] or ["- keine"])
    return "\n".join(out) + "\n"


# --- HTML e-mail -------------------------------------------------------------------------------
# Mail clients ignore <style> blocks and external CSS, so every style is inline and the layout
# is built from tables. All text from the decision is escaped.

INK, MUTED, LINE, PANEL, ACCENT = "#1d2430", "#5f6b7a", "#e3e7ec", "#f5f7f9", "#1f5f8b"
GOOD, BAD, WARN = "#1e7a46", "#b3261e", "#9a6700"
FONT = "font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;"


def _tone(x: float) -> str:
    return GOOD if x > 0.0005 else BAD if x < -0.0005 else INK


def footer(items: list[tuple[str, str]]) -> str:
    """Links under an e-mail: ("…", "") is the dashboard, ("…", "/path") a page of the repository; empty links drop out."""
    ln = projekt.links()
    out = []
    for text, path in items:
        url = ln["dashboard"] if not path else (ln["repo"] + path if ln["repo"] else "")
        if url:
            out.append(f'<a href="{escape(url)}" style="color:{ACCENT};">{escape(text)}</a>')
    if not out:
        return ""
    return (f'<p style="{FONT}font-size:13px;color:{MUTED};margin:28px 0 0;border-top:1px solid {LINE};padding-top:12px;">'
            + " · ".join(out) + "</p>")


def _h2(text: str) -> str:
    return (f'<h2 style="{FONT}font-size:16px;font-weight:600;color:{INK};margin:28px 0 8px;">'
            f"{escape(text)}</h2>")


def _list(items: list[str], empty: str) -> str:
    if not items:
        return f'<p style="{FONT}font-size:14px;color:{MUTED};margin:0;">{escape(empty)}</p>'
    lis = "".join(f'<li style="margin:0 0 6px;">{html_links(i)}</li>' for i in items)
    return f'<ul style="{FONT}font-size:14px;line-height:1.5;color:{INK};margin:0;padding-left:20px;">{lis}</ul>'


def _table(head: list[str], rows: list[list[str]], right: set[int] = frozenset()) -> str:
    th = "".join(f'<th style="{FONT}font-size:12px;font-weight:600;color:{MUTED};text-align:'
                 f'{"right" if i in right else "left"};padding:6px 8px;border-bottom:1px solid {LINE};">'
                 f"{escape(h)}</th>" for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(
        f'<td style="{FONT}font-size:14px;color:{INK};padding:8px;border-bottom:1px solid {LINE};'
        f'vertical-align:top;text-align:{"right" if i in right else "left"};'
        f'{"white-space:nowrap;" if i in right else ""}">{cell}</td>' for i, cell in enumerate(r)) + "</tr>"
        for r in rows)
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" ' \
           f'style="border-collapse:collapse;"><tr>{th}</tr>{body}</table>'


def _tile(label_: str, value: str, color: str = INK, sub: str = "") -> str:
    sub_html = f'<div style="{FONT}font-size:12px;color:{MUTED};margin-top:2px;">{sub}</div>' if sub else ""
    return (f'<td style="padding:4px;" valign="top"><div style="background:{PANEL};border:1px solid {LINE};'
            f'border-radius:8px;padding:12px;">'
            f'<div style="{FONT}font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:{MUTED};">'
            f"{escape(label_)}</div>"
            f'<div style="{FONT}font-size:20px;font-weight:600;color:{color};margin-top:4px;white-space:nowrap;">'
            f"{value}</div>{sub_html}</div></td>")


def _gauge(m: dict) -> str:
    """The Makro-Temperatur as a bar from green to red with a marker; tables only, so mail clients keep it."""
    t = m.get("temperature")
    if t is None:
        return ""
    t = max(0, min(100, int(t)))
    color = {"grün": GOOD, "gelb": WARN, "rot": BAD}.get(m.get("temperature_zone"), INK)
    before = (f' · vor 1 Monat {m["temperature_1m"]}, {escape(str(m.get("temperature_trend") or ""))}'
              if m.get("temperature_1m") is not None else "")
    band = ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="height:10px;"><tr>'
            '<td width="33%" style="background:#cfe8d6;height:10px;border-radius:5px 0 0 5px;"></td>'
            '<td width="33%" style="background:#f3e2b3;height:10px;"></td>'
            '<td width="34%" style="background:#f2c4c0;height:10px;border-radius:0 5px 5px 0;"></td></tr></table>')
    left = f'<td width="{t}%" style="font-size:1px;line-height:1px;">&nbsp;</td>' if t else ""
    marker = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{left}'
              f'<td style="{FONT}font-size:12px;color:{color};white-space:nowrap;">▲ {t}</td></tr></table>')
    return (f'<div style="margin:4px 0 12px;"><div style="{FONT}font-size:13px;color:{MUTED};margin-bottom:4px;">'
            f'Makro-Temperatur (0 = entspannt, 100 = alle Warnzeichen an): '
            f'<b style="color:{color};">{t} von 100</b>{before}</div>{band}{marker}</div>')


def render_html(day: str, pf: Portfolio, universe: dict[str, Instrument], bench: str, closes: dict[str, float],
                equity_rows: list[dict], decision: dict | None, limits: Limits,
                missing_reports: list[str] | None = None, radar: dict | None = None) -> str:
    f = _facts(day, pf, universe, bench, closes, equity_rows, decision, limits, missing_reports, radar)
    e = escape
    level_color = {"ok": GOOD, "warn": WARN, "bad": BAD}[f["level"]]
    parts = [
        f'<table role="presentation" cellpadding="0" cellspacing="0"><tr>'
        f'<td style="padding-right:12px;" valign="middle"><img src="cid:{LOGO_CID}" width="48" height="48" alt="{NAME}" '
        f'style="display:block;border:0;"></td>'
        f'<td valign="middle"><h1 style="{FONT}font-size:22px;font-weight:600;color:{INK};margin:0;">{e(f["title"])}</h1></td>'
        f'</tr></table>',
        f'<p style="{FONT}font-size:13px;color:{MUTED};margin:0 0 20px;">Phase 1 · nur Papierhandel mit echten Kursen</p>',
    ]
    if f["tldr"]:
        lis = "".join(f'<li style="margin:0 0 6px;">{html_links(t)}</li>' for t in f["tldr"])
        parts.append(
            f'<div style="background:#eaf2f8;border-left:4px solid {ACCENT};border-radius:6px;padding:14px 16px;">'
            f'<div style="{FONT}font-size:13px;font-weight:600;color:{ACCENT};margin-bottom:6px;">Kurz gesagt</div>'
            f'<ul style="{FONT}font-size:15px;line-height:1.5;color:{INK};margin:0;padding-left:20px;">{lis}</ul></div>')
    parts.append(
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:16px;"><tr>'
        + _tile("Depot", e(eur(f["equity"])), sub=f'heute <span style="color:{_tone(f["today"])};">{e(pct(f["today"]))}</span>')
        + _tile("Seit Start", e(pct(f["since_start"])), _tone(f["since_start"]),
                sub=f'Benchmark {e(pct(f["benchmark"]))}')
        + "</tr><tr>"
        + _tile("Drawdown", e(pct(f["drawdown"])), _tone(f["drawdown"]), sub=f'Cash {e(pct(f["cash_share"], signed=False))}')
        + _tile("Status", e(f["status"]), level_color)
        + "</tr></table>")
    if f["gap"]:
        parts.append(f'<p style="{FONT}font-size:13px;line-height:1.5;color:{MUTED};margin:10px 0 0;">'
                     + "<br>".join(e(x) for x in f["gap"]) + "</p>")

    parts.append(_h2("Heute ausgeführt"))
    rows = [[e(SIDE[x["side"]]), e(label(universe, x["isin"])), str(x["qty"]), e(eur(x["price"])),
             e(x["reason"] + (f" ({x['note']})" if x["note"] else ""))] for x in f["done"]]
    rows += [[e("nicht ausgeführt"), e(label(universe, x["isin"])), str(x["qty"]), e(f"Limit {eur(x['limit'])}"),
              e(x["note"])] for x in f["expired"]]
    parts.append(_table(["Art", "Wert", "Stück", "Kurs", "Grund"], rows, {2, 3}) if rows
                 else _list([], "nichts"))

    parts.append(_h2("Orders für den nächsten Handelstag"))
    rows = [[e(SIDE[o.side]), e(label(universe, o.isin)), str(o.qty), e(eur(o.limit)), e(o.reason)] for o in f["pending"]]
    parts.append(_table(["Art", "Wert", "Stück", "Limit", "Grund"], rows, {2, 3}) if rows else _list([], "keine"))
    if f["plan_notes"]:
        parts.append(_list([f"Risk-Gate: {n}" for n in f["plan_notes"]], ""))

    parts.append(_h2("Positionen"))
    rows = [[e(p["name"]), str(p["qty"]), e(pct(p["weight"], signed=False)),
             f'<span style="color:{_tone(p["since_buy"])};">{e(pct(p["since_buy"]))}</span>',
             e(p["thesis"] or "–") + (f'<br><span style="color:{MUTED};">Ausstieg: {e(p["exit"])}</span>'
                                      if p["exit"] else "")] for p in f["positions"]]
    parts.append(_table(["Wert", "Stück", "Anteil", "seit Kauf", "These"], rows, {1, 2, 3}) if rows
                 else _list([], "keine (alles in Cash)"))

    parts.append(_h2("Einschätzung"))
    parts.append(f'<p style="{FONT}font-size:14px;line-height:1.6;color:{INK};margin:0;">{html_links(f["summary"])}</p>')
    if f["review"]:
        rv = f["review"]
        box = [f'<p style="{FONT}font-size:14px;font-weight:600;color:{INK};margin:0 0 4px;">{e(rv["head"])}</p>',
               f'<p style="{FONT}font-size:14px;line-height:1.5;color:{INK};margin:0;">{e(rv["pointer"])} '
               + (f'<a href="{repo}/blob/main/reports/{e(day)}-mnemosyne.md" style="color:{ACCENT};">Auf GitHub lesen</a>'
                  if (repo := projekt.links()["repo"]) else "") + '</p>']
        if rv["missing"]:
            box.append(f'<p style="{FONT}font-size:13px;color:{WARN};margin:10px 0 0;">Kein Rückblick in der Entscheidung.</p>')
        parts += [_h2(f"{REVIEW_NAME} · Wochenrückblick"),
                  f'<div style="background:{PANEL};border:1px solid {LINE};border-left:4px solid {ACCENT};'
                  f'border-radius:8px;padding:12px 16px;">' + "".join(box) + "</div>"]
    if f["watch"]:
        parts += [_h2("Im Blick"), _list(f["watch"], "")]
    if f["radar"]:
        parts += [_h2("Signal-Radar (nur beobachten)"), _list(f["radar"], "")]
    if f["macro"]:
        light = {"grün": GOOD, "gelb": WARN, "rot": BAD}.get(radar["macro"]["light"], INK)
        parts += [_h2("Makro-Kompass der Woche (nur beobachten)"),
                  f'<p style="{FONT}font-size:14px;color:{INK};margin:0 0 6px;">'
                  f'<span style="display:inline-block;width:12px;height:12px;border-radius:6px;background:{light};'
                  f'vertical-align:middle;margin-right:6px;"></span>{e(f["macro"][1])}</p>',
                  _gauge(f["macro_raw"]),
                  _list([f["macro"][0]] + f["macro"][2:], "")]
    if f["prognosen"]:
        parts += [_h2("Ausblick der Modelle (nur beobachten)"), _list(f["prognosen"], "")]
    if f["medien"]:
        parts += [_h2("Neu in Videos und Podcasts (nur beobachten)"), _media_html(f["medien"])]
    if f["missing"] is not None:
        parts += [_h2("Betrieb diese Woche"), _list(f["missing"], "Alle Tagesläufe der Woche vorhanden")]
    parts += [_h2("Hinweise"), _list(f["hints"], "keine")]
    parts.append(footer([("Dashboard öffnen", ""), ("Report auf GitHub", f"/blob/main/reports/{day}.md"),
                         ("Watchlist", "/blob/main/research/watchlist.md")]))

    body = "\n".join(parts)
    return (f'<!doctype html><html lang="de"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{e(f['title'])}</title></head>"
            f'<body style="margin:0;padding:0;background:#ffffff;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">'
            f'<div style="max-width:680px;margin:0 auto;padding:24px 16px;text-align:left;">{body}</div>'
            f"</td></tr></table></body></html>\n")
