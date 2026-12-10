"""Risk gate: turns Claude's target weights into day orders that respect config/limits.toml.

Whatever the decision says, the limits win. Positions the decision does not mention,
or mentions with weight null, stay as they are. Unless the decision sets its weight,
the benchmark ETF takes whatever is not invested elsewhere, so money does not sit idle.
"""
from math import ceil, floor

from .config import Instrument, Limits, label
from .fmt import pct
from .prices import Bar
from .state import Order, Portfolio

EPS = 1e-6


def _text(value) -> str:
    return str(value).strip() if value is not None else ""


def _targets(decision, current, closes, limits, universe, bench, notes):
    """Validated target weights for the single positions, their reasons, and the benchmark weight if set."""
    targets = {isin: w for isin, w in current.items() if isin != bench}
    reasons: dict[str, str] = {}
    bench_target = None
    for t in decision.get("targets", []):
        isin, weight = t.get("isin"), t.get("weight")
        if isin not in universe:
            notes.append(f"{isin}: nicht im Universum – ignoriert")
            continue
        name = universe[isin].name
        if weight is not None and (isinstance(weight, bool) or not isinstance(weight, (int, float))
                                   or not 0 <= weight <= 1):
            notes.append(f"{name}: Gewicht {weight!r} ungültig – ignoriert")
            continue
        if isin not in closes:
            notes.append(f"{name}: kein Kurs heute – ignoriert")
            continue
        if isin == bench:
            bench_target = weight
            continue
        if weight != 0 and not (_text(t.get("thesis")) and _text(t.get("exit"))):
            notes.append(f"{name}: These oder Ausstiegskriterium fehlt – ignoriert")
            continue
        reasons[isin] = _text(t.get("thesis")) or "Verkauf"
        if weight is None:
            continue
        cap = limits.max_weight_etf if universe[isin].kind == "etf" else limits.max_weight_stock
        if weight > cap:
            notes.append(f"{name}: Ziel {pct(weight, False)} auf {pct(cap, False)} begrenzt")
            weight = cap
        targets[isin] = weight
    return targets, reasons, bench_target


def plan(pf: Portfolio, bars: dict[str, Bar], decision: dict, limits: Limits,
         universe: dict[str, Instrument], bench: str) -> tuple[list[Order], list[str]]:
    if pf.halted:
        return [], ["Handel gestoppt (Verlustgrenze). Nur du kannst den Stopp aufheben."]
    notes: list[str] = []
    closes = {isin: bar.close for isin, bar in bars.items()}
    equity = pf.equity(closes)
    current = {isin: pos.qty * closes[isin] / equity for isin, pos in pf.positions.items()}
    targets, reasons, bench_target = _targets(decision, current, closes, limits, universe, bench, notes)

    # Stop-loss: a single position at or below its cost minus stop_loss is sold in full.
    forced = set()
    for isin, pos in pf.positions.items():
        if isin != bench and closes[isin] <= pos.avg_cost * (1 - limits.stop_loss):
            targets[isin] = 0.0
            reasons[isin] = f"Stop-Loss ({pct(closes[isin] / pos.avg_cost - 1)} seit Kauf)"
            forced.add(isin)

    room = 1 - limits.cash_buffer
    invested = sum(targets.values())
    if invested > room + EPS:
        targets = {isin: w * room / invested for isin, w in targets.items()}
        notes.append(f"Einzelwerte zusammen über {pct(room, False)} – anteilig gekürzt")
    residual = max(room - sum(targets.values()), 0.0)
    targets[bench] = residual if bench_target is None else min(bench_target, residual)

    drawdown = equity / pf.peak_equity - 1
    if drawdown <= -limits.reduce_only_drawdown:
        targets = {isin: min(w, current.get(isin, 0.0)) for isin, w in targets.items()}
        notes.append(f"Drawdown {pct(drawdown)}: nur Verkäufe erlaubt")

    sells, buys = [], []
    for isin, weight in targets.items():
        price = closes[isin]
        held = pf.positions[isin].qty if isin in pf.positions else 0
        exact = weight * equity / price
        if weight == 0:
            side, qty = "sell", held                       # full exit, whatever its size
        elif abs(weight - current.get(isin, 0.0)) * equity < limits.min_order_eur:
            continue                                       # change too small to be worth a fee
        elif exact > held:
            side, qty = "buy", floor(exact + EPS) - held   # never above the target
        else:
            side, qty = "sell", held - ceil(exact - EPS)   # never below the target
        if qty <= 0:
            if isin != bench and weight != 0:
                notes.append(f"{label(universe, isin)}: Änderung kleiner als eine Aktie – entfällt")
            continue
        default = "Benchmark-ETF" if isin == bench else "Anpassung"
        # The benchmark is the default holding, not a bet: its orders get the wide limit so that
        # a market that moved overnight does not leave the depot in cash for days.
        wide = isin == bench or isin in forced
        buffer = limits.exit_limit_buffer if wide else limits.limit_buffer
        if side == "buy":
            buys.append(Order("buy", isin, qty, round(price * (1 + buffer), 2), reasons.get(isin, default)))
        else:
            sells.append(Order("sell", isin, qty, round(price * (1 - buffer), 2), reasons.get(isin, default)))
    sells.sort(key=lambda o: o.isin not in forced)
    buys.sort(key=lambda o: (o.isin == bench, -targets[o.isin]))

    dropped = 0.0                                          # value of single-stock buys that fall away
    new = [o for o in buys if o.isin not in pf.positions and o.isin != bench]
    for o in new[limits.max_new_positions_per_day:]:
        buys.remove(o)
        dropped += o.qty * closes[o.isin]
        notes.append(f"{label(universe, o.isin)}: mehr als {limits.max_new_positions_per_day} "
                     "neue Positionen am Tag – entfällt")

    # Buys outside the benchmark share a daily turnover budget.
    budget = limits.max_daily_turnover * equity - sum(o.qty * closes[o.isin] for o in sells if o.isin != bench)
    for o in [o for o in buys if o.isin != bench]:
        value = o.qty * closes[o.isin]
        if value > budget + EPS:
            buys.remove(o)
            dropped += value
            notes.append(f"{label(universe, o.isin)}: Tagesumschlag über "
                         f"{pct(limits.max_daily_turnover, False)} – entfällt")
            continue
        budget -= value

    # The benchmark was to be sold to pay for those buys: sell that much less, so the money
    # does not sit in cash for a day and come back to the benchmark with two more fees.
    bench_sell = next((o for o in sells if o.isin == bench), None)
    if dropped and bench_sell and bench_target is None and bench not in forced:
        keep = min(floor(dropped / closes[bench] + EPS), bench_sell.qty)
        if keep > 0:
            bench_sell.qty -= keep
            if bench_sell.qty == 0 or bench_sell.qty * closes[bench] < limits.min_order_eur:
                sells.remove(bench_sell)
                notes.append("Benchmark-Verkauf entfällt, weil die Käufe, die er bezahlen sollte, entfallen")
            else:
                notes.append(f"Benchmark-Verkauf um {keep} Stück verringert, weil Käufe entfallen")

    # Sells always go through. No buy may spend more cash than the day's sells and the cash on hand provide.
    fee = limits.fee_per_order_eur
    cash = pf.cash + sum(o.qty * o.limit - fee for o in sells)
    funded = []
    for o in buys:
        affordable = floor((cash - fee) / o.limit)
        if affordable < o.qty:
            if affordable * closes[o.isin] < limits.min_order_eur:
                notes.append(f"{label(universe, o.isin)}: nicht genug Cash – entfällt")
                continue
            if o.isin != bench:                            # expected for the benchmark's wide limit
                notes.append(f"{label(universe, o.isin)}: auf {affordable} Stück gekürzt (Cash)")
            o.qty = affordable
        cash -= o.qty * o.limit + fee
        funded.append(o)

    orders = sells + funded
    for o in orders[limits.max_orders_per_day:]:
        notes.append(f"{label(universe, o.isin)}: mehr als {limits.max_orders_per_day} Orders am Tag – entfällt")
    return orders[:limits.max_orders_per_day], notes
