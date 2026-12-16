"""Refund workflow: support agent credits a customer for a paid order."""

from shop import auth, store


def refund_order(caller: dict, order_id: str) -> dict:
    auth.require_support(caller)
    order = store.ORDERS.get(order_id)
    if order is None or not order["paid"]:
        raise auth.Denied("order was not paid")
    store.LEDGER.append((order["customer"], "refund:" + order_id, order["amount"]))
    return {"order": order_id, "status": "refunded"}
