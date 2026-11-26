"""Baseline order book: every resting order in one Python list.

It follows the same price-time priority rule as OrderBook but finds the best
order by scanning the whole list, so each match costs O(n).
"""
from .order_book import BUY, SELL, LIMIT, Order, TradeLog, validate


class NaiveOrderBook:
    def __init__(self):
        self.resting = []
        self.trades = TradeLog()
        self.seq = 0
        self.next_id = 1

    def _best_index(self, side):
        best = -1
        for i, o in enumerate(self.resting):
            if o.side != side:
                continue
            if best == -1:
                best = i
                continue
            b = self.resting[best]
            better = o.price > b.price if side == BUY else o.price < b.price
            if better or (o.price == b.price and o.seq < b.seq):
                best = i
        return best

    def best_bid(self):
        i = self._best_index(BUY)
        return None if i == -1 else self.resting[i].price

    def best_ask(self):
        i = self._best_index(SELL)
        return None if i == -1 else self.resting[i].price

    def submit(self, side, kind, price, qty, order_id=None):
        validate(side, kind, price, qty)
        if order_id is None:
            order_id = self.next_id
        self.next_id = max(self.next_id, order_id + 1)
        self.seq += 1
        order = Order(order_id, side, kind, price if kind == LIMIT else None, qty, self.seq)
        opposite = SELL if side == BUY else BUY
        made = []
        while order.qty > 0:
            i = self._best_index(opposite)
            if i == -1:
                break
            resting = self.resting[i]
            if kind == LIMIT:
                if side == BUY and resting.price > price:
                    break
                if side == SELL and resting.price < price:
                    break
            fill = min(order.qty, resting.qty)
            order.qty -= fill
            resting.qty -= fill
            buy_id, sell_id = (order_id, resting.order_id) if side == BUY else (resting.order_id, order_id)
            self.trades.append(buy_id, sell_id, resting.price, fill)
            made.append((buy_id, sell_id, resting.price, fill))
            if resting.qty == 0:
                self.resting.pop(i)
        if order.qty > 0 and kind == LIMIT:
            self.resting.append(order)
        return order, made

    def cancel(self, order_id):
        for i, o in enumerate(self.resting):
            if o.order_id == order_id:
                self.resting.pop(i)
                return True
        return False
