"""Checkout workflow: customer pays for a cart."""

import threading

from shop import auth, store

_LOCK = threading.Lock()


def checkout(caller: dict, customer: str, order_id: str, amount: int, key: str) -> dict:
    auth.require_customer(caller, customer)
    if amount <= 0:
        raise auth.Denied("amount must be positive")
    with _LOCK:
        scoped_key = customer + ":" + key
        if scoped_key in store.IDEMPOTENT_RESULTS:
            return store.IDEMPOTENT_RESULTS[scoped_key]
        if order_id in store.ORDERS:
            raise auth.Denied("order already exists")
        store.ORDERS[order_id] = {"customer": customer, "amount": amount, "paid": True}
        store.CHARGES.append((customer, amount))
        result = {"order": order_id, "status": "paid"}
        store.IDEMPOTENT_RESULTS[scoped_key] = result
        return result
