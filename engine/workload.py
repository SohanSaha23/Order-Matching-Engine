"""Random order streams for testing and benchmarking (repeatable with a seed)."""
import random
import time

from .order_book import BUY, SELL, LIMIT, MARKET


def make_stream(n, seed=42, mid=1000):
    """n events: ~85% limit orders, ~5% market orders, ~10% cancels.

    Each event is ("NEW", order_id, side, kind, price, qty) or ("CANCEL", order_id).
    """
    rng = random.Random(seed)
    events, live = [], []
    for oid in range(1, n + 1):
        r = rng.random()
        if r < 0.10 and live:
            events.append(("CANCEL", live.pop(rng.randrange(len(live)))))
            continue
        side = BUY if rng.random() < 0.5 else SELL
        qty = rng.randint(1, 100)
        if r < 0.15:
            events.append(("NEW", oid, side, MARKET, None, qty))
            continue
        offset = abs(int(rng.gauss(0, 15)))
        price = mid - offset - 1 if side == BUY else mid + offset + 1
        if rng.random() < 0.2:          # some orders cross the spread
            price = mid + offset if side == BUY else mid - offset
        events.append(("NEW", oid, side, LIMIT, price, qty))
        live.append(oid)
    return events


def run_stream(book, events):
    """Feed events to a book. Returns the time taken in seconds."""
    start = time.perf_counter()
    for ev in events:
        if ev[0] == "CANCEL":
            book.cancel(ev[1])
        else:
            _, oid, side, kind, price, qty = ev
            book.submit(side, kind, price, qty, order_id=oid)
    return time.perf_counter() - start


def build_resting_book(book, n, seed=7, mid=1000):
    """Fill a book with n non-crossing resting orders (bids below mid, asks above)."""
    rng = random.Random(seed)
    for oid in range(1, n + 1):
        side = BUY if oid % 2 else SELL
        offset = rng.randint(1, 200)
        price = mid - offset if side == BUY else mid + offset
        book.submit(side, LIMIT, price, rng.randint(1, 100), order_id=oid)
    return book


def time_operations(book_cls, n, reads=500, cancels=200, seed=7):
    """Average time (microseconds) of one best-price read and one cancel on a book of n orders."""
    book = build_resting_book(book_cls(), n, seed=seed)
    start = time.perf_counter()
    for _ in range(reads):
        book.best_bid()
        book.best_ask()
    read_us = (time.perf_counter() - start) / (2 * reads) * 1e6
    rng = random.Random(seed + 1)
    ids = rng.sample(range(1, n + 1), min(cancels, n))
    start = time.perf_counter()
    for oid in ids:
        book.cancel(oid)
    cancel_us = (time.perf_counter() - start) / len(ids) * 1e6
    return read_us, cancel_us
