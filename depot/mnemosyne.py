"""Mnemosyne: the weekly review as its own report (Markdown and HTML e-mail) and its history for the dashboard.

On the last trading day of every week (mostly Friday) `python -m depot report TAG` also writes reports/TAG-mnemosyne.md and .html; the workflow
"Bericht per E-Mail" sends them as a mail of their own. The words come from the decision's `review`,
every number from the code: week return against the benchmark, trades, the measured views and events,
the rumour register, the Makro-Kompass and the Ausblick der Modelle.
"""
from datetime import date, timedelta
from html import escape

from . import einstufungen, ereignisse, kalender, lernen, macro, prognosen, rangliste, scouting, signale, zerlegung
from .fmt import pct
from .report import (footer, ACCENT, BAD, FONT, GOOD, INK, LINE, MUTED, PANEL, REVIEW_PARTS, WARN,
                     _gauge, _h2, _list, _table, _tile, _tone, review_facts)

NAME = "Mnemosyne"
LOGO_CID = "mnemosyne-logo"          # .github/scripts/send_report.py attaches assets/mnemosyne-96.png (or Metis)
DIRECTIONS = {"positiv": "eher steigend", "negativ": "eher fallend", "neutral": "keine große Bewegung"}


def week_of(day: str) -> tuple[str, str, int]:
    """First and last trading day of day's week (exchange holidays left out) and the calendar week."""
    d = date.fromisoformat(day)
    monday = (d - timedelta(days=d.weekday())).isoformat()
    first = kalender.first_trading_day_of_week(day) or monday
    last = kalender.last_trading_day_of_week(day) or (d - timedelta(days=d.weekday() - 4)).isoformat()
    return first, last, d.isocalendar()[1]


def title(day: str) -> str:
    mon, fri, kw = week_of(day)
    return (f"{NAME} · Wochenrückblick KW {kw} ({date.fromisoformat(mon):%d.%m.}–"
            f"{date.fromisoformat(fri):%d.%m.%Y})")


def _as_list(x) -> list[str]:
    if isinstance(x, str):
        return [x] if x.strip() else []
    return [str(i) for i in x or [] if str(i).strip()]


def facts(day: str, pf, equity_rows: list[dict], trades: list[dict], decision: dict | None,
          entries: list[dict]) -> dict:
    """Everything the weekly review shows, worked out once."""
    r = (decision or {}).get("review") if isinstance((decision or {}).get("review"), dict) else {}
    base = review_facts(day, pf, equity_rows, trades, entries)
    mon, fri, kw = week_of(day)
    views = ereignisse.week_views(day)
    cat = ereignisse.load_catalog()
    until = ereignisse.bdays_after(day, 5)
    upcoming = ereignisse.milestones(day, until, cat, ereignisse.upcoming(day, until))
    m = macro.latest(day)
    if m and (date.fromisoformat(day) - date.fromisoformat(m["date"])).days >= 7:
        m = None
    pr = prognosen.latest(day)
    if pr and (date.fromisoformat(day) - date.fromisoformat(pr["date"])).days >= 7:
        pr = None
    z = zerlegung.load(day)
    monday = (date.fromisoformat(day) - timedelta(days=date.fromisoformat(day).weekday())).isoformat()
    return {
        "date": day, "monday": mon, "friday": fri, "kw": kw, "title": title(day),
        "depot": base["depot"], "benchmark": base["benchmark"], "since": base["since"], "trades": base["trades"],
        "gap": zerlegung.week_lines(zerlegung.week(z, monday), z["first_fill"] if z else None),
        "register": {"resolved": base["resolved"], "true": base["resolved_true"], "brier": base["brier"],
                     "open": sum(1 for e in entries if e.get("outcome") is None)},
        "council_track": signale.member_lines(entries),
        "parts": [(label, _as_list(r.get(key))) for key, label in REVIEW_PARTS],
        "macro_text": str(r.get("macro") or "").strip(), "council": _as_list(r.get("council")),
        "conclusion": str(r.get("conclusion") or "").strip(), "missing": not r,
        "lessons": [x for x in (r.get("lessons") or []) if isinstance(x, dict) and str(x.get("change") or "").strip()][:3],
        "learning": lernen.overview(day),
        "scouting": scouting.lines(sb := scouting.build(day), since=mon),
        "rangliste": rangliste.lines(rangliste.build(sb)),
        "einstufungen": _stages(day),
        "events": ereignisse.week_events(day),
        "views": views.get("week") or [], "views_hits": views.get("hits", 0), "views_n": views.get("n", 0),
        "views_expected": views.get("expected", 0), "views_neutral": views.get("always_neutral", 0),
        "views_positive": views.get("always_positive", 0),
        "macro": m, "forecasts": [x for x in prognosen.rows(pr) if x.get("change")] if pr else [],
        "next": [{"date": x["date"], "title": x["title"].split(" (")[0],
                  "view": DIRECTIONS.get((x.get("view") or {}).get("direction"), "")} for x in upcoming if x["date"] > day],
    }


def _event_line(ev: dict) -> str:
    moves = ", ".join(f"{k} {pct(v)}" for k, v in ev["moves"].items())
    return f"{ev['title']} ({date.fromisoformat(ev['date']):%d.%m.}): " + (
        f"{moves} am ersten Handelstag" if moves else "Reaktion noch nicht messbar")


def _num(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _view_line(v: dict) -> str:
    """One view, measured once on its main index, with the rule of thumb for that direction."""
    head = f"{v['title']} ({date.fromisoformat(v['date']):%d.%m.}), erwartet {DIRECTIONS[v['direction']]}: "
    if not v.get("n"):
        return head + "noch nicht messbar"
    rule = f" (Daumenregel {round(v['expected'] * 100)} %)" if v.get("expected") is not None else ""
    return head + f"{v['index_name']} {pct(v['move'])} {'✓' if v['hit'] else '✗'}{rule}"


def score_line(hits: int, n: int, expected: float, neutral: int, positive: int) -> str:
    return (f"Metis {hits} von {n}, Daumenregel {_num(expected)} (je Termin einmal, am Hauptindex); "
            f"„immer neutral“ hätte {neutral}, „immer steigend“ {positive} getroffen")


def learning_lines(f: dict) -> list[str]:
    """Proposals of the week, the record per kind of date and direction, calibration and the lesson register."""
    lr = f["learning"]
    out = [("Vorschlag: " + lernen.lesson_line(x)) for x in f["lessons"]] or ["Diese Woche keine neuen Vorschläge."]
    out += ["Nach Art des Termins: " + "; ".join(lernen.group_line(g) for g in lr["kinds"])]
    if lr["directions"]:
        out.append("Nach Richtung: " + "; ".join(lernen.group_line(g) for g in lr["directions"]))
    out += [f"Gerüchte-Register, Kalibrierung – {lernen.calibration_line(c)}" for c in lr["calibration"][:1]]
    adopted = [x for x in lr["lessons"] if x.get("status") == "angenommen"]
    out += [f"Angenommen: {lernen.lesson_line(x)}" for x in adopted]
    if lr["waiting"]:
        out.append(f"Warten auf deine Entscheidung (Regel): {', '.join(lr['waiting'])} – spätestens in der "
                   f"Dreimonats-Auswertung am 01.03.2027")
    out.append(f"Anpassungen erst ab {lr['min_n']} Fällen je Gruppe; am Handel ändert sich nichts automatisch.")
    return out


def _register_line(f: dict) -> str:
    g = f["register"]
    brier = f"; Treffsicherheit gesamt (Brier, 0 = perfekt) {str(g['brier']).replace('.', ',')}" \
        if g["brier"] is not None else ""
    return f"{g['resolved']} diese Woche aufgelöst, davon {g['true']} eingetroffen; {g['open']} offen{brier}"


def _since(f: dict) -> str:
    return f"seit {date.fromisoformat(f['since']):%d.%m.}" if f["since"] else "seit Start"


def render_md(f: dict) -> str:
    out = [f"# {f['title']}", "",
           f"Woche: Depot {pct(f['depot'])} | MSCI World {pct(f['benchmark'])} ({_since(f)}) | "
           f"{f['trades']} Trade{'' if f['trades'] == 1 else 's'}"] + f["gap"] + [""]
    if f["missing"]:
        out += ["_Kein Rückblick in der Entscheidung (Feld `review` fehlt)._", ""]
    if f["conclusion"]:
        out += [f"**Daraus folgt:** {f['conclusion']}", ""]
    for label, items in f["parts"]:
        out += [f"## {label}"] + ([f"- {i}" for i in items] or ["- –"]) + [""]
    out += ["## Einschätzungen der Woche (Index über zwei Handelstage gemessen)"]
    out += [f"- {_view_line(v)}" for v in f["views"]] or ["- keine messbaren Einschätzungen"]
    if f["views_n"]:
        out.append("- Bisher: " + score_line(f["views_hits"], f["views_n"], f["views_expected"],
                                              f["views_neutral"], f["views_positive"]))
    out += ["", "## Was wir daraus lernen"] + [f"- {x}" for x in learning_lines(f)]
    out += ["", f"## {scouting.NAME} · Trend-Scouting (nur beobachten)"] + [f"- {x}" for x in f["scouting"]]
    out += ["", "## Rangliste: Top 10 aus Analysen und Hyperion"] + [f"- {x}" for x in f["rangliste"]]
    out += [f"- {x}" for x in f["einstufungen"]]
    out += ["", "## Ereignisse der Woche (Reaktion gemessen)"]
    out += [f"- {_event_line(e)}" for e in f["events"]] or ["- keine neuen Ereignisse"]
    out += ["", "## Gerüchte-Register", f"- {_register_line(f)}"]
    out += [f"- Council · {x}" for x in f["council_track"]]
    if f["macro_text"] or f["macro"]:
        out += ["", "## Makro"]
        if f["macro"] and f["macro"].get("temperature") is not None:
            out.append(f"- Makro-Temperatur {f['macro']['temperature']} von 100 ({f['macro'].get('temperature_zone')})")
        if f["macro_text"]:
            out.append(f"- {f['macro_text']}")
    if f["forecasts"]:
        out += ["", "## Ausblick der Modelle: was sich geändert hat"]
        out += [f"- {x['name']}: {prognosen._fmt(x['value'], x['unit'])} (Vorwoche "
                f"{prognosen._fmt(x['value'] - x['change'], x['unit'])})" for x in f["forecasts"]]
    if f["council"]:
        out += ["", "## Council"] + [f"- {c}" for c in f["council"]]
    out += ["", "## Nächste Woche"]
    out += [f"- {date.fromisoformat(x['date']):%d.%m.} {x['title']}" + (f" – {x['view']}" if x["view"] else "")
            for x in f["next"]] or ["- keine Termine in den nächsten fünf Handelstagen"]
    return "\n".join(out) + "\n"


def _columns(parts) -> str:
    color = {"Bestätigt": GOOD, "Nicht bestätigt": BAD, "Noch offen": WARN}
    mark = {"Bestätigt": "✓", "Nicht bestätigt": "✗", "Noch offen": "?"}
    cells = []
    for label, items in parts:
        lis = "".join(f'<li style="margin:0 0 6px;">{escape(i)}</li>' for i in items) or \
            f'<li style="color:{MUTED};list-style:none;">–</li>'
        cells.append(
            f'<td valign="top" width="33%" style="padding:4px;"><div style="border-top:3px solid {color[label]};'
            f'background:{PANEL};border-radius:6px;padding:10px 12px;">'
            f'<div style="{FONT}font-size:13px;font-weight:700;color:{color[label]};margin-bottom:6px;">'
            f'{mark[label]} {escape(label)}</div>'
            f'<ul style="{FONT}font-size:13px;line-height:1.45;color:{INK};margin:0;padding-left:16px;">{lis}</ul>'
            f"</div></td>")
    return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:8px;">'
            f'<tr>{"".join(cells)}</tr></table>')


def _bars(depot: float, bench: float) -> str:
    """Week return of depot and benchmark as two bars around a zero line; tables only, so mail clients keep it."""
    scale = max(0.01, abs(depot), abs(bench))

    def bar(label_, v, color):
        w = max(1, int(round(abs(v) / scale * 48)))
        axis = f'<td width="1%" style="background:{INK};font-size:1px;line-height:1px;">&nbsp;</td>'
        fill = f'<td width="{w}%" style="background:{color};height:14px;border-radius:3px;font-size:1px;">&nbsp;</td>'
        gap = lambda n: f'<td width="{n}%" style="font-size:1px;">&nbsp;</td>' if n > 0 else ""
        cells = (gap(49 - w) + fill + axis + gap(50)) if v < 0 else (gap(49) + axis + fill + gap(50 - w))
        return (f'<tr><td width="96" style="{FONT}font-size:13px;color:{INK};padding:4px 8px 4px 0;white-space:nowrap;">'
                f'{escape(label_)}</td><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
                f'<tr>{cells}</tr></table></td>'
                f'<td width="64" style="{FONT}font-size:13px;font-weight:700;color:{_tone(v)};text-align:right;">'
                f'{escape(pct(v))}</td></tr>')
    return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:10px 0 4px;">'
            + bar("Depot", depot, ACCENT) + bar("MSCI World", bench, "#9aa5b1") + "</table>")


def _stages(day: str) -> list[str]:
    try:
        return einstufungen.lines(einstufungen.summary(day))
    except (OSError, ValueError, KeyError, StopIteration):
        return []


def _scout_h2() -> str:
    """Hyperion's heading; with his small logo once assets/hyperion-96.png exists."""
    text = f"{scouting.NAME} · Trend-Scouting (nur beobachten)"
    if not scouting.logo():
        return _h2(text)
    return (f'<h2 style="{FONT}font-size:16px;font-weight:600;color:{INK};margin:28px 0 8px;">'
            f'<img src="cid:{scouting.LOGO_CID}" width="24" height="24" alt="" '
            f'style="vertical-align:middle;border:0;margin-right:8px;">{escape(text)}</h2>')


def render_html(f: dict) -> str:
    e = escape
    diff = f["depot"] - f["benchmark"]
    parts = [
        f'<table role="presentation" cellpadding="0" cellspacing="0"><tr>'
        f'<td style="padding-right:12px;" valign="middle"><img src="cid:{LOGO_CID}" width="48" height="48" alt="{NAME}" '
        f'style="display:block;border:0;"></td>'
        f'<td valign="middle"><h1 style="{FONT}font-size:21px;font-weight:600;color:{INK};margin:0;">{e(f["title"])}</h1>'
        f'<div style="{FONT}font-size:13px;color:{MUTED};margin-top:2px;">Was sich bestätigt hat, was nicht – '
        f'und wie gut die Einschätzungen von Metis lagen</div></td></tr></table>']
    if f["conclusion"]:
        parts.append(
            f'<div style="background:#eaf2f8;border-left:4px solid {ACCENT};border-radius:6px;padding:12px 16px;margin-top:16px;">'
            f'<div style="{FONT}font-size:13px;font-weight:600;color:{ACCENT};margin-bottom:4px;">Daraus folgt</div>'
            f'<div style="{FONT}font-size:15px;line-height:1.5;color:{INK};">{e(f["conclusion"])}</div></div>')
    vh = f"{f['views_hits']} von {f['views_n']}" if f["views_n"] else "–"
    parts.append(
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:16px;"><tr>'
        + _tile("Depot diese Woche", e(pct(f["depot"])), _tone(f["depot"]), sub=e(_since(f)))
        + _tile("gegen MSCI World", e(pct(diff)), _tone(diff), sub=f"MSCI World {e(pct(f['benchmark']))}")
        + "</tr><tr>"
        + _tile("Einschätzungen getroffen", e(vh), INK,
                sub=e(f"Daumenregel {_num(f['views_expected'])} · seit Start") if f["views_n"] else "seit Start")
        + _tile("Trades", str(f["trades"]), INK, sub=e(f"Gerüchte offen: {f['register']['open']}"))
        + "</tr></table>")
    parts.append(_bars(f["depot"], f["benchmark"]))
    if f["gap"]:
        parts.append(f'<p style="{FONT}font-size:13px;line-height:1.5;color:{MUTED};margin:4px 0 0;">'
                     + "<br>".join(e(x) for x in f["gap"]) + "</p>")
    if f["missing"]:
        parts.append(_list([], "Kein Rückblick in der Entscheidung (Feld review fehlt)."))
    parts += [_h2("Was die Woche gezeigt hat"), _columns(f["parts"])]
    parts += [_h2("Einschätzungen der Woche (Index über zwei Handelstage gemessen)"),
              _list([_view_line(v) for v in f["views"]]
                    + (["Bisher: " + score_line(f["views_hits"], f["views_n"], f["views_expected"],
                                                f["views_neutral"], f["views_positive"])] if f["views_n"] else []),
                    "keine messbaren Einschätzungen")]
    parts += [_h2("Was wir daraus lernen"), _list(learning_lines(f), "")]
    parts += [_scout_h2(), _list(f["scouting"], "")]
    parts += [_h2("Rangliste: Top 10 aus Analysen und Hyperion"), _list(f["rangliste"] + f["einstufungen"], "")]
    parts += [_h2("Ereignisse der Woche (Reaktion gemessen)"),
              _list([_event_line(x) for x in f["events"]], "keine neuen Ereignisse")]
    parts += [_h2("Gerüchte-Register"), _list([_register_line(f)] + [f"Council · {x}" for x in f["council_track"]], "")]
    if f["macro"] or f["macro_text"]:
        parts.append(_h2("Makro"))
        if f["macro"]:
            parts.append(_gauge(f["macro"]))
        if f["macro_text"]:
            parts.append(f'<p style="{FONT}font-size:14px;line-height:1.5;color:{INK};margin:0;">{e(f["macro_text"])}</p>')
    if f["forecasts"]:
        rows = [[e(x["name"]), e(prognosen._fmt(x["value"] - x["change"], x["unit"])),
                 e(prognosen._fmt(x["value"], x["unit"])),
                 f'<span style="color:{ {"grün": GOOD, "gelb": WARN, "rot": BAD}.get((x.get("scale") or {}).get("zone"), INK) };">'
                 f'{e((x.get("scale") or {}).get("words", ""))}</span>'] for x in f["forecasts"]]
        parts += [_h2("Ausblick der Modelle: was sich geändert hat"),
                  _table(["Prognose", "Vorwoche", "jetzt", "Lage"], rows, {1, 2})]
    if f["council"]:
        parts += [_h2("Council"), _list(f["council"], "")]
    parts += [_h2("Nächste Woche"),
              _list([f"{date.fromisoformat(x['date']):%d.%m.} {x['title']}" + (f" – {x['view']}" if x["view"] else "")
                     for x in f["next"]], "keine Termine in den nächsten fünf Handelstagen")]
    parts.append(footer([("Dashboard öffnen", ""), ("Rückblick auf GitHub", f"/blob/main/reports/{f['date']}-mnemosyne.md"),
                         ("Tagesupdate", f"/blob/main/reports/{f['date']}.md")]))
    body = "\n".join(parts)
    return (f'<!doctype html><html lang="de"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{e(f['title'])}</title></head>"
            f'<body style="margin:0;padding:0;background:#ffffff;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">'
            f'<div style="max-width:680px;margin:0 auto;padding:24px 16px;text-align:left;">{body}</div>'
            f"</td></tr></table></body></html>\n")


# --- for the dashboard ---------------------------------------------------------------------------

def weeks(pf, equity_rows: list[dict], trades: list[dict], entries: list[dict], day: str) -> list[dict]:
    """Week by week: depot and benchmark return, trades, measured views and resolved rumours."""
    rows = [r for r in equity_rows if r["date"] <= day]
    if not rows:
        return []
    by_week: dict[tuple, dict] = {}
    for r in rows:
        y, w, _ = date.fromisoformat(r["date"]).isocalendar()
        by_week[(y, w)] = r                                   # the last row of each week
    views = ereignisse.view_results(day)
    z = zerlegung.load(day)
    out, prev, tot = [], None, {"views_hits": 0, "views_n": 0, "views_expected": 0.0, "resolved": 0, "resolved_true": 0}
    for (y, w), last in sorted(by_week.items()):
        mon = date.fromisocalendar(y, w, 1).isoformat()          # the whole calendar week counts ...
        fri = date.fromisocalendar(y, w, 7).isoformat()
        first, close, _ = week_of(last["date"])                   # ... its trading days name it
        base_eq = float(prev["equity"]) if prev else pf.start_capital
        base_b = float(prev["benchmark_close"]) if prev else pf.benchmark_start
        vw = [v for v in views if mon <= v["date"] <= fri and v["n"]]
        res = [e for e in entries if e.get("outcome") is not None and mon <= str(e.get("resolved_on") or "") <= fri]
        week = {"views_hits": sum(v["hits"] for v in vw), "views_n": sum(v["n"] for v in vw),
                "views_expected": round(sum(v["expected"] for v in vw), 4),
                "resolved": len(res), "resolved_true": sum(1 for e in res if e["outcome"])}
        for k, v in week.items():
            tot[k] += v
        out.append({"kw": w, "year": y, "monday": first, "friday": close, "last": last["date"],
                    "depot": round(float(last["equity"]) / base_eq - 1, 5),
                    "benchmark": round(float(last["benchmark_close"]) / base_b - 1, 5),
                    "depot_total": round(float(last["equity"]) / pf.start_capital - 1, 5),
                    "benchmark_total": round(float(last["benchmark_close"]) / pf.benchmark_start - 1, 5),
                    "trades": sum(1 for t in trades if mon <= t["date"] <= fri), **week,
                    **{f"{k}_total": v for k, v in tot.items()},
                    "views_rate": round(tot["views_hits"] / tot["views_n"], 4) if tot["views_n"] else None,
                    "views_rule_rate": round(tot["views_expected"] / tot["views_n"], 4) if tot["views_n"] else None})
        if z and (prev or rows[0])["date"] != last["date"]:
            g = zerlegung.between(z["rows"], z["days"], (prev or rows[0])["date"], last["date"])
            out[-1].update({f"excess_{k}": g["parts"][k] for k, _ in zerlegung.PARTS})
            out[-1]["start_delay"] = abs(g["parts"]["start"]) >= 0.0005
        prev = last
    return out


def export(pf, equity_rows: list[dict], trades: list[dict], decisions: list[dict], day: str) -> dict:
    """The latest weekly review as a card, the week-by-week history and the archive of earlier reviews."""
    entries = signale.load()
    first = equity_rows[0]["date"] if equity_rows else None
    reviews = [d for d in decisions if isinstance(d.get("review"), dict) and first and first <= d.get("date", "") <= day]
    cards = []
    for n, d in enumerate(reversed(reviews)):
        f = facts(d["date"], pf, equity_rows, trades, d, entries)
        cards.append({"date": f["date"], "kw": f["kw"], "title": f["title"], "monday": f["monday"], "gap": f["gap"],
                      "friday": f["friday"], "depot": f["depot"], "benchmark": f["benchmark"], "trades": f["trades"],
                      "parts": [{"label": label, "items": items} for label, items in f["parts"]],
                      "conclusion": f["conclusion"], "macro": f["macro_text"], "council": f["council"],
                      "views": [_view_line(v) for v in f["views"]], "views_hits": f["views_hits"],
                      "views_n": f["views_n"], "views_expected": f["views_expected"],
                      "views_score": score_line(f["views_hits"], f["views_n"], f["views_expected"], f["views_neutral"],
                                                f["views_positive"]) if f["views_n"] else "", "events": [_event_line(x) for x in f["events"]],
                      "register": _register_line(f), "council_track": f["council_track"],
                      "next": f["next"] if n == 0 else [],
                      "lessons": [lernen.lesson_line(x) for x in f["lessons"]]})
    lr = lernen.overview(day)
    learning = {"min_n": lr["min_n"], "kinds": lr["kinds"], "directions": lr["directions"],
                "calibration": [{**c, "line": lernen.calibration_line(c)} for c in lr["calibration"]],
                "lessons": [{"id": x.get("id"), "kind": x.get("kind"), "status": x.get("status"),
                             "line": lernen.lesson_line(x)} for x in lr["lessons"]], "waiting": lr["waiting"]}
    return {"latest": cards[0] if cards else None, "archive": cards[1:],
            "weeks": weeks(pf, equity_rows, trades, entries, day), "learning": learning}
