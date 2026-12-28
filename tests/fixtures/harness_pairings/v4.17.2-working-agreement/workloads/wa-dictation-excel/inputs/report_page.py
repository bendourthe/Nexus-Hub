HEADER_BUTTONS = ["print"]
FOOTER_BUTTONS = ["close"]


def render(rows):
    return {"header": HEADER_BUTTONS, "footer": FOOTER_BUTTONS, "rows": rows}
