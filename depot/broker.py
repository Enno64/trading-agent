"""Paper broker: executes yesterday's day orders against today's prices."""
from math import floor

from .config import Limits
from .prices import Bar
from .state import Order, Portfolio, Position


def cost_rate(limits: Limits) -> float:
    """Half the bid-ask spread plus slippage, as a fraction of the price."""
    return (limits.spread_bps / 2 + limits.slippage_bps) / 10_000


def fill_price(order: Order, bar: Bar, limits: Limits) -> float | None:
    """Price at which a limit day order executes, or None if the limit was never reached.

    Buys pay the bar price plus costs, sells receive it minus costs. The order trades at
    the open if its limit allows; otherwise at the limit if the day's low (buy) or high
    (sell) reached it. Without open/high/low it trades at the close or not at all.
    """
    c = cost_rate(limits)
    if order.side == "buy":
        first = (bar.open or bar.close) * (1 + c)
        if first <= order.limit:
            return round(first, 4)
        if bar.low is not None and bar.low * (1 + c) <= order.limit:
            return order.limit
        return None
    first = (bar.open or bar.close) * (1 - c)
    if first >= order.limit:
        return round(first, 4)
    if bar.high is not None and bar.high * (1 - c) >= order.limit:
        return order.limit
    return None


def settle_orders(pf: Portfolio, bars: dict[str, Bar], limits: Limits) -> list[dict]:
    """Execute and clear all pending orders. Sells go first so their cash can fund the buys."""
    events = []
    fee = limits.fee_per_order_eur
    for order in sorted(pf.pending, key=lambda o: o.side != "sell"):
        event = {"status": "verfallen", "side": order.side, "isin": order.isin, "qty": order.qty,
                 "limit": order.limit, "price": None, "fee": 0.0, "reason": order.reason, "note": ""}
        events.append(event)
        bar = bars.get(order.isin)
        price = fill_price(order, bar, limits) if bar else None
        if price is None:
            event["note"] = "Limit nicht erreicht" if bar else "kein Kurs"
            continue
        position = pf.positions.get(order.isin)
        if order.side == "sell":
            qty = min(order.qty, position.qty if position else 0)
            if qty == 0:
                event["note"] = "keine Stücke im Depot"
                continue
            position.qty -= qty
            if position.qty == 0:
                del pf.positions[order.isin]
            pf.cash = round(pf.cash + qty * price - fee, 2)
        else:
            qty = min(order.qty, floor((pf.cash - fee) / price))
            if qty <= 0:
                event["note"] = "zu wenig Cash"
                continue
            position = pf.positions.setdefault(order.isin, Position(qty=0, avg_cost=0.0))
            position.avg_cost = round((position.qty * position.avg_cost + qty * price + fee) / (position.qty + qty), 4)
            position.qty += qty
            pf.cash = round(pf.cash - qty * price - fee, 2)
        event.update(status="ausgeführt", qty=qty, price=price, fee=fee,
                     note="" if qty == order.qty else f"nur {qty} von {order.qty} Stück")
    pf.pending = []
    return events
