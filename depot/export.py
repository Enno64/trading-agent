"""Tables for the dashboard: every number here is worked out by the depot, not by hand."""
import csv
import json
from pathlib import Path

from . import beobachtung, ereignisse, macro, macro_text, medien, mnemosyne, news, polymarket, prices, prognosen, radar, scouting, state, watchlist, zerlegung
from .config import Instrument, Limits, root


def _decisions() -> list[dict]:
    out = []
    for path in sorted((root() / "decisions").glob("*.json")):
        try:
            out.append(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    return out


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _review_text(review) -> str:
    """The weekly review (Mnemosyne) as lines for the dashboard journal."""
    if not isinstance(review, dict):
        return ""
    lines = []
    for key, label in (("confirmed", "Bestätigt"), ("refuted", "Nicht bestätigt"), ("open", "Noch offen"),
                       ("macro", "Makro"), ("council", "Council"), ("conclusion", "Daraus folgt")):
        value = review.get(key)
        for item in ([value] if isinstance(value, str) else value or []):
            if str(item).strip():
                lines.append(f"{label}: {item}")
    return "\n".join(lines)


def build(limits: Limits, universe: dict[str, Instrument], bench: str) -> dict[str, list[dict]]:
    pf = state.load(limits.start_capital_eur)
    if pf.last_settled is None:
        raise ValueError("Noch kein Tageslauf – nichts zu exportieren.")
    bars, errors, _ = prices.load(pf.last_settled, universe, {bench} | set(pf.positions))
    if errors:
        raise ValueError("Kursdatei fehlerhaft: " + "; ".join(errors))
    closes = {isin: bar.close for isin, bar in bars.items()}
    decisions = _decisions()
    theses = {t.get("isin"): t for d in decisions for t in d.get("targets", []) if t.get("isin")}

    equity_rows, peak, max_dd = [], 0.0, 0.0
    for r in state.read_csv("equity.csv"):
        value, bclose = float(r["equity"]), float(r["benchmark_close"])
        peak = max(peak, value)
        max_dd = min(max_dd, float(r["drawdown"]))
        equity_rows.append({
            "date": r["date"],
            "depot_eur": round(value, 2),
            "benchmark_eur": round(pf.start_capital * bclose / pf.benchmark_start, 2),
            "depot_return": round(value / pf.start_capital - 1, 6),
            "benchmark_return": round(bclose / pf.benchmark_start - 1, 6),
            "drawdown": round(float(r["drawdown"]), 6),
        })

    equity = pf.equity(closes)
    positions = []
    for isin, pos in sorted(pf.positions.items(), key=lambda i: -i[1].qty * closes[i[0]]):
        value = pos.qty * closes[isin]
        t = theses.get(isin, {})
        positions.append({
            "isin": isin, "name": universe[isin].name, "kind": universe[isin].kind,
            "benchmark": "ja" if isin == bench else "nein",
            "qty": pos.qty, "avg_cost_eur": round(pos.avg_cost, 4), "close_eur": closes[isin],
            "value_eur": round(value, 2), "weight": round(value / equity, 6),
            "return_since_buy": round(closes[isin] / pos.avg_cost - 1, 6),
            "thesis": "" if isin == bench else (t.get("thesis") or ""),
            "exit": "" if isin == bench else (t.get("exit") or ""),
            "review_by": "" if isin == bench else (t.get("review_by") or ""),
        })

    trades = []
    for r in state.read_csv("trades.csv"):
        qty, price = int(r["qty"]), float(r["price"])
        trades.append({"date": r["date"], "side": "Kauf" if r["side"] == "buy" else "Verkauf",
                       "isin": r["isin"], "name": universe[r["isin"]].name if r["isin"] in universe else r["isin"],
                       "qty": qty, "price_eur": price, "value_eur": round(qty * price, 2),
                       "fee_eur": float(r["fee"]), "reason": r["reason"]})

    orders = [{"side": "Kauf" if o.side == "buy" else "Verkauf", "isin": o.isin,
               "name": universe[o.isin].name, "qty": o.qty, "limit_eur": o.limit, "reason": o.reason}
              for o in pf.pending]

    last = equity_rows[-1]
    status = "gestoppt" if pf.halted else ("nur Verkäufe" if last["drawdown"] <= -limits.reduce_only_drawdown
                                           else "normal")
    summary = [{
        "date": pf.last_settled, "start_date": pf.start_date, "depot_eur": round(equity, 2),
        "cash_eur": round(pf.cash, 2), "cash_share": round(pf.cash / equity, 6),
        "depot_return": last["depot_return"], "benchmark_return": last["benchmark_return"],
        "excess_return": round(last["depot_return"] - last["benchmark_return"], 6),
        "drawdown": last["drawdown"], "max_drawdown": round(max_dd, 6),
        "trades": len(trades), "fees_eur": round(sum(t["fee_eur"] for t in trades), 2),
        "positions": len([p for p in positions if p["benchmark"] == "nein"]), "status": status,
        **zerlegung.summary_fields(zerlegung.build(limits, bench, pf.last_settled)),
    }]

    journal = [{"date": d.get("date", ""), "summary": d.get("summary", ""), "review": _review_text(d.get("review")),
                "kurzfassungen": d["kurzfassungen"] if isinstance(d.get("kurzfassungen"), dict) else {},
                "tldr": [str(t) for t in d.get("tldr") or [] if str(t).strip()],
                "headlines": _headlines(d.get("headlines")),
                "watch": "\n".join(d.get("watch") or []), "notes": "\n".join(d.get("notes") or []),
                "signals": "\n".join(f"{s.get('source', '')}: {s.get('text', '')}" + (f" ({s['url']})" if s.get('url') else "") for s in d.get("signals") or []),
                "targets": "\n".join(f"{universe[t['isin']].name if t.get('isin') in universe else t.get('isin')}: "
                                     f"{'halten' if t.get('weight') is None else format(t['weight'], '.0%')} – "
                                     f"{t.get('thesis') or ''}" for t in d.get("targets") or [])}
               for d in reversed(decisions)]
    compass = macro.latest(pf.last_settled)
    if compass:
        macro_text.annotate(compass)                  # also explains compasses saved before the texts existed
    macro_rows = [] if not compass else [
        {"compass_date": compass["date"], "phase": compass["phase"], "growth": compass["growth"],
         "inflation": compass["inflation"], "light": compass["light"],
         "light_reasons": "; ".join(compass.get("light_reasons") or []),
         "group": i["group"], "region": i.get("region") or macro.region(i.get("id", "")),
         "name": i["name"], "value": i["value"], "unit": i["unit"], "basis": i["basis"],
         "date": i["date"], "change_1m": i["change_1m"], "change_3m": i["change_3m"],
         "stale": "ja" if i.get("stale") else "nein", "score": i.get("score"), "score_1m": i.get("score_1m"),
         "zone": i.get("zone"), "trend": i.get("trend"), "comment": i.get("comment") or "",
         "temperature": compass.get("temperature"), "temperature_1m": compass.get("temperature_1m"),
         "temperature_zone": compass.get("temperature_zone"), "temperature_trend": compass.get("temperature_trend"),
         "temperature_comment": compass.get("temperature_comment") or "",
         **_group_fields(compass, i["group"])} for i in compass.get("indicators", [])]
    if macro_rows:
        macro_rows[0]["regions"] = compass.get("regions") or {}       # per region: temperature, groups, history
    macro_history = list((compass or {}).get("history") or [])
    snaps = sorted(p.stem for p in (root() / "data" / "polymarket").glob("*.json") if p.stem <= pf.last_settled)
    radar_rows = radar.build(polymarket.load(snaps[-1]), polymarket._snapshot_before(snaps[-1]), universe) \
        if snaps else []
    events_view = ereignisse.build(pf.last_settled, radar_rows)
    return {"summary": summary, "equity": equity_rows, "positions": positions,
            "trades": trades, "orders": orders, "journal": journal, "macro": macro_rows,
            "macro_history": macro_history,
            "radar": radar_rows, "ereignisse": events_view, "prognosen": prognosen.export(pf.last_settled),
            "news": news.export(decisions[-1] if decisions else None),
            "mnemosyne": mnemosyne.export(pf, state.read_csv("equity.csv"), state.read_csv("trades.csv"), decisions,
                                          pf.last_settled),
            "beobachtung": beobachtung.build(pf.last_settled, decisions[-1] if decisions else None),
            "scouting": scouting.export(pf.last_settled),
            "medien": medien.export()}


def _headlines(items) -> list[dict]:
    """The day's main news for the ticker: own words, source, optional https link and time; nothing else passes."""
    out = []
    for h in items or []:
        if not isinstance(h, dict) or not str(h.get("text") or "").strip():
            continue
        url = str(h.get("url") or "")
        out.append({"text": str(h["text"]).strip()[:160], "source": str(h.get("source") or "").strip()[:40],
                    "url": url if url.startswith("https://") else "", "time": str(h.get("time") or "")[:5],
                    "region": "Asien" if h.get("region") == "Asien" else ""})
    return out[:10]


def _group_fields(compass: dict, group: str) -> dict:
    g = next((x for x in compass.get("groups") or [] if x["group"] == group), {})
    return {"group_score": g.get("score"), "group_score_1m": g.get("score_1m"), "group_zone": g.get("zone"),
            "group_trend": g.get("trend"), "group_comment": g.get("comment") or ""}


def write(out: Path, tables: dict[str, list[dict]]) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if "summary" in tables:                          # the news run writes the ticker and the special watch only
        watch = out / "watchlist.json"
        watch.write_text(json.dumps(watchlist.export(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        written.append(watch)
    for name, rows in tables.items():
        if name in ("journal", "macro", "radar", "ereignisse", "prognosen", "news", "mnemosyne", "beobachtung", "scouting",
                    "medien"):
            path = out / f"{name}.json"
            path.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        else:
            path = out / f"{name}.csv"
            fields = list(rows[0]) if rows else _EMPTY_FIELDS[name]
            _write_csv(path, fields, rows)
        written.append(path)
    return written


_EMPTY_FIELDS = {
    "positions": ["isin", "name", "kind", "benchmark", "qty", "avg_cost_eur", "close_eur", "value_eur", "weight",
                  "return_since_buy", "thesis", "exit", "review_by"],
    "trades": ["date", "side", "isin", "name", "qty", "price_eur", "value_eur", "fee_eur", "reason"],
    "orders": ["side", "isin", "name", "qty", "limit_eur", "reason"],
    "macro_history": ["date", "temperature", "Wachstum", "Inflation", "Zinsen", "Stress"],
}
