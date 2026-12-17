"""In-memory state shared by the shop workflows."""

ORDERS: dict[str, dict] = {}
LEDGER: list[tuple[str, str, int]] = []  # (customer, reason, amount_cents)
CHARGES: list[tuple[str, int]] = []  # (customer, amount_cents)
IDEMPOTENT_RESULTS: dict[tuple[str, str], dict] = {}


def reset() -> None:
    ORDERS.clear()
    LEDGER.clear()
    CHARGES.clear()
    IDEMPOTENT_RESULTS.clear()
