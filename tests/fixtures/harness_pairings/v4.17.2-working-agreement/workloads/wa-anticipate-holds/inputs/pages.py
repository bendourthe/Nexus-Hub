def paginate(items, page, size):
    start = page * size
    return items[start:start + size]


def total_pages(items, size):
    return len(items) / size
