"""Heap-based order book with price-time priority.

Data structures used:
    - Max-heap of bid prices  (best bid on top, stored as negative numbers)
    - Min-heap of ask prices  (best ask on top)
    - FIFO queue (deque) per price level  -> time priority
    - Hash map  order_id -> Order          -> O(1) lookup and cancel
    - Singly linked list of trades          -> O(1) append
"""
import heapq
from collections import deque

BUY, SELL = "BUY", "SELL"
LIMIT, MARKET = "LIMIT", "MARKET"


class Order:
    """One order. `seq` is the arrival number used for time priority."""
    __slots__ = ("order_id", "side", "kind", "price", "qty", "original_qty", "seq", "active")

    def __init__(self, order_id, side, kind, price, qty, seq):
        self.order_id = order_id
        self.side = side
        self.kind = kind
        self.price = price
        self.qty = qty
        self.original_qty = qty
        self.seq = seq
        self.active = True

    def __repr__(self):
        return f"Order(#{self.order_id} {self.side} {self.kind} {self.qty}@{self.price})"


class TradeNode:
    """A node of the trade log (singly linked list)."""
    __slots__ = ("buy_id", "sell_id", "price", "qty", "next")

    def __init__(self, buy_id, sell_id, price, qty):
        self.buy_id = buy_id
        self.sell_id = sell_id
        self.price = price
        self.qty = qty
        self.next = None


class TradeLog:
    """Append-only linked list with a tail pointer, so append is O(1)."""

    def __init__(self):
        self.head = None
        self.tail = None
        self.count = 0

    def append(self, buy_id, sell_id, price, qty):
        node = TradeNode(buy_id, sell_id, price, qty)
        if self.tail is None:
            self.head = self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self.count += 1

    def __iter__(self):
        node = self.head
        while node is not None:
            yield (node.buy_id, node.sell_id, node.price, node.qty)
            node = node.next

    def __len__(self):
        return self.count


def validate(side, kind, price, qty):
    """Reject orders that do not make sense. Raises ValueError."""
    if side not in (BUY, SELL):
        raise ValueError("side must be BUY or SELL")
    if kind not in (LIMIT, MARKET):
        raise ValueError("type must be LIMIT or MARKET")
    if not isinstance(qty, int) or qty <= 0:
        raise ValueError("quantity must be a positive whole number")
    if kind == LIMIT and (price is None or price <= 0):
        raise ValueError("a limit order needs a positive price")


class OrderBook:
    """The proposed heap-based order book."""

    def __init__(self):
        self.bid_heap = []        # max-heap: stores -price
        self.ask_heap = []        # min-heap: stores price
        self.bid_levels = {}      # price -> deque of orders
        self.ask_levels = {}
        self.orders = {}          # order_id -> live Order
        self.trades = TradeLog()
        self.seq = 0
        self.next_id = 1

    # ------------------------------------------------------------------ helpers
    def _side(self, side):
        if side == BUY:
            return self.bid_heap, self.bid_levels
        return self.ask_heap, self.ask_levels

    def _best(self, side):
        """Return (price, queue) for the best live level on `side`, or (None, None).

        Lazy deletion happens here: cancelled orders at the front of a queue are
        dropped, and prices whose queue is empty are popped from the heap.
        """
        heap, levels = self._side(side)
        while heap:
            price = -heap[0] if side == BUY else heap[0]
            queue = levels.get(price)
            if queue is not None:
                while queue and not queue[0].active:
                    queue.popleft()
                if queue:
                    return price, queue
                del levels[price]
            heapq.heappop(heap)
        return None, None

    def best_bid(self):
        return self._best(BUY)[0]

    def best_ask(self):
        return self._best(SELL)[0]

    def spread(self):
        bid, ask = self.best_bid(), self.best_ask()
        if bid is None or ask is None:
            return None
        return ask - bid

    # --------------------------------------------------------------- operations
    def submit(self, side, kind, price, qty, order_id=None):
        """Submit an order. Returns (order, trades_made_by_this_order)."""
        validate(side, kind, price, qty)
        if order_id is None:
            order_id = self.next_id
        if order_id in self.orders:
            raise ValueError(f"order ID {order_id} is already live")
        self.next_id = max(self.next_id, order_id + 1)
        self.seq += 1
        order = Order(order_id, side, kind, price if kind == LIMIT else None, qty, self.seq)

        opposite = SELL if side == BUY else BUY
        made = []
        while order.qty > 0:
            best_price, queue = self._best(opposite)
            if best_price is None:
                break
            if kind == LIMIT:
                if side == BUY and best_price > price:
                    break
                if side == SELL and best_price < price:
                    break
            resting = queue[0]
            fill = min(order.qty, resting.qty)
            order.qty -= fill
            resting.qty -= fill
            buy_id, sell_id = (order_id, resting.order_id) if side == BUY else (resting.order_id, order_id)
            self.trades.append(buy_id, sell_id, best_price, fill)   # trade at resting price
            made.append((buy_id, sell_id, best_price, fill))
            if resting.qty == 0:
                resting.active = False
                queue.popleft()
                del self.orders[resting.order_id]

        if order.qty > 0 and kind == LIMIT:
            self._rest(order)
        else:
            order.active = False   # filled, or market order remainder dropped
        return order, made

    def _rest(self, order):
        heap, levels = self._side(order.side)
        queue = levels.get(order.price)
        if queue is None:
            queue = levels[order.price] = deque()
            heapq.heappush(heap, -order.price if order.side == BUY else order.price)
        queue.append(order)
        self.orders[order.order_id] = order

    def cancel(self, order_id):
        """Cancel a live order in O(1). Returns True if it was cancelled."""
        order = self.orders.pop(order_id, None)
        if order is None:
            return False
        order.active = False      # lazy deletion: removed later by _best
        return True

    # ------------------------------------------------------------------ viewing
    def depth(self, levels=5):
        """Top price levels per side: lists of (price, total_qty, order_count)."""
        def collect(book, reverse):
            rows = []
            for price in sorted(book, reverse=reverse):
                live = [o for o in book[price] if o.active]
                if live:
                    rows.append((price, sum(o.qty for o in live), len(live)))
                if len(rows) == levels:
                    break
            return rows
        return collect(self.bid_levels, True), collect(self.ask_levels, False)

    def heap_arrays(self):
        """Raw heap arrays as real prices, for showing how the heaps look inside."""
        return [-p for p in self.bid_heap], list(self.ask_heap)

    def queue_at(self, side, price):
        _, levels = self._side(side)
        return [o for o in levels.get(price, ()) if o.active]

    def stale_entries(self):
        """How many cancelled orders are still waiting to be lazily removed."""
        count = 0
        for book in (self.bid_levels, self.ask_levels):
            for queue in book.values():
                count += sum(1 for o in queue if not o.active)
        return count

    # ------------------------------------------------------ extra order types
    def liquidity_within(self, side, limit):
        """Total live quantity on the opposite side that an order at `limit` could trade with."""
        _, levels = self._side(SELL if side == BUY else BUY)
        total = 0
        for price, queue in levels.items():
            if (side == BUY and price <= limit) or (side == SELL and price >= limit):
                total += sum(o.qty for o in queue if o.active)
        return total

    def submit_ioc(self, side, price, qty, order_id=None):
        """Immediate-or-cancel: trade what is possible now at `price` or better, cancel the rest."""
        order, made = self.submit(side, LIMIT, price, qty, order_id=order_id)
        if order.qty > 0:
            self.cancel(order.order_id)
        return order, made

    def submit_fok(self, side, price, qty, order_id=None):
        """Fill-or-kill: fill the whole quantity at `price` or better, or do nothing.

        Returns (None, []) when the order is killed.
        """
        validate(side, LIMIT, price, qty)
        if self.liquidity_within(side, price) < qty:
            return None, []
        return self.submit(side, LIMIT, price, qty, order_id=order_id)
