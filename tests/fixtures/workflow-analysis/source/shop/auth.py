"""Caller identity and role checks."""


class Denied(Exception):
    pass


def require_customer(caller: dict, customer: str) -> None:
    if caller.get("role") != "customer" or caller.get("id") != customer:
        raise Denied("caller is not the cart owner")


def require_support(caller: dict) -> None:
    if caller.get("role") != "support":
        raise Denied("support role required")
