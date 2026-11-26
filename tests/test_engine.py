"""Tests for the order matching engine.  Run with:  python -m unittest -v"""
import unittest

from engine import OrderBook, NaiveOrderBook, BUY, SELL, LIMIT, MARKET, make_stream, run_stream


def trades(book):
    return list(book.trades)


class PlannedTestCases(unittest.TestCase):
    """The 10 test cases planned in the report (Table 5)."""

    def setUp(self):
        self.book = OrderBook()

    def test_01_market_order_on_empty_book(self):
        self.book.submit(BUY, MARKET, None, 10, order_id=1)
        self.assertEqual(trades(self.book), [])
        self.assertEqual(len(self.book.orders), 0)

    def test_02_orders_that_do_not_cross(self):
        self.book.submit(BUY, LIMIT, 100, 10, order_id=1)
        self.book.submit(SELL, LIMIT, 101, 10, order_id=2)
        self.assertEqual(trades(self.book), [])
        self.assertEqual((self.book.best_bid(), self.book.best_ask()), (100, 101))

    def test_03_time_priority_at_same_price(self):
        self.book.submit(SELL, LIMIT, 100, 10, order_id=1)
        self.book.submit(SELL, LIMIT, 100, 10, order_id=2)
        self.book.submit(BUY, LIMIT, 100, 15, order_id=3)
        self.assertEqual(trades(self.book), [(3, 1, 100, 10), (3, 2, 100, 5)])

    def test_04_better_price_first_across_levels(self):
        self.book.submit(SELL, LIMIT, 101, 10, order_id=1)
        self.book.submit(SELL, LIMIT, 102, 10, order_id=2)
        self.book.submit(BUY, LIMIT, 105, 15, order_id=3)
        self.assertEqual(trades(self.book), [(3, 1, 101, 10), (3, 2, 102, 5)])

    def test_05_partial_fill_remainder_rests(self):
        self.book.submit(SELL, LIMIT, 100, 10, order_id=1)
        self.book.submit(BUY, LIMIT, 101, 25, order_id=2)
        self.assertEqual(trades(self.book), [(2, 1, 100, 10)])
        self.assertEqual(self.book.best_bid(), 101)
        self.assertEqual(self.book.orders[2].qty, 15)

    def test_06_cancelled_order_is_skipped(self):
        self.book.submit(SELL, LIMIT, 100, 10, order_id=1)
        self.book.submit(SELL, LIMIT, 100, 10, order_id=2)
        self.assertTrue(self.book.cancel(1))
        self.book.submit(BUY, LIMIT, 100, 10, order_id=3)
        self.assertEqual(trades(self.book), [(3, 2, 100, 10)])

    def test_07_cancel_unknown_id(self):
        self.assertFalse(self.book.cancel(99))

    def test_08_cancel_already_filled_order(self):
        self.book.submit(SELL, LIMIT, 100, 10, order_id=1)
        self.book.submit(BUY, LIMIT, 100, 10, order_id=2)
        self.assertFalse(self.book.cancel(1))

    def test_09_book_empty_after_cancel(self):
        self.book.submit(SELL, LIMIT, 100, 10, order_id=1)
        self.book.cancel(1)
        self.book.submit(BUY, MARKET, None, 5, order_id=2)
        self.assertEqual(trades(self.book), [])
        self.assertIsNone(self.book.best_ask())

    def test_10_market_sell_sweeps_bids_best_first(self):
        self.book.submit(BUY, LIMIT, 99, 5, order_id=1)
        self.book.submit(BUY, LIMIT, 100, 5, order_id=2)
        self.book.submit(SELL, MARKET, None, 8, order_id=3)
        self.assertEqual(trades(self.book), [(2, 3, 100, 5), (1, 3, 99, 3)])


class WorkedExample(unittest.TestCase):
    """The worked example from Section 4.5 of the report."""

    def test_worked_example(self):
        b = OrderBook()
        b.submit(SELL, LIMIT, 101, 50, order_id=1)
        b.submit(SELL, LIMIT, 102, 30, order_id=2)
        b.submit(SELL, LIMIT, 101, 20, order_id=3)
        b.submit(BUY, LIMIT, 99, 40, order_id=4)
        b.submit(BUY, LIMIT, 100, 25, order_id=5)
        b.submit(BUY, LIMIT, 100, 10, order_id=6)
        self.assertEqual(trades(b), [])
        b.submit(BUY, LIMIT, 101, 60, order_id=7)
        b.submit(SELL, MARKET, None, 30, order_id=8)
        b.cancel(4)
        self.assertEqual(trades(b), [(7, 1, 101, 50), (7, 3, 101, 10), (5, 8, 100, 25), (6, 8, 100, 5)])
        bids, asks = b.depth()
        self.assertEqual(bids, [(100, 5, 1)])
        self.assertEqual(asks, [(101, 10, 1), (102, 30, 1)])


class Validation(unittest.TestCase):
    def test_rejects_bad_orders(self):
        b = OrderBook()
        with self.assertRaises(ValueError):
            b.submit(BUY, LIMIT, 100, 0)
        with self.assertRaises(ValueError):
            b.submit(BUY, LIMIT, -5, 10)
        with self.assertRaises(ValueError):
            b.submit("HOLD", LIMIT, 100, 10)
        with self.assertRaises(ValueError):
            b.submit(BUY, LIMIT, None, 10)


class MatchesBaseline(unittest.TestCase):
    """Heap engine and naive list must give exactly the same trades."""

    def test_random_streams_agree(self):
        for seed in (1, 2, 3):
            events = make_stream(3000, seed=seed)
            heap_book, naive_book = OrderBook(), NaiveOrderBook()
            run_stream(heap_book, events)
            run_stream(naive_book, events)
            self.assertEqual(trades(heap_book), trades(naive_book))
            self.assertEqual(heap_book.best_bid(), naive_book.best_bid())
            self.assertEqual(heap_book.best_ask(), naive_book.best_ask())



class ExtraOrderTypes(unittest.TestCase):
    """Immediate-or-cancel and fill-or-kill orders."""

    def test_ioc_fills_what_it_can_and_cancels_rest(self):
        b = OrderBook()
        b.submit(SELL, LIMIT, 100, 10, order_id=1)
        order, made = b.submit_ioc(BUY, 100, 25, order_id=2)
        self.assertEqual(made, [(2, 1, 100, 10)])
        self.assertNotIn(2, b.orders)          # remainder did not rest
        self.assertIsNone(b.best_bid())

    def test_fok_killed_when_not_enough(self):
        b = OrderBook()
        b.submit(SELL, LIMIT, 100, 10, order_id=1)
        order, made = b.submit_fok(BUY, 100, 25, order_id=2)
        self.assertIsNone(order)
        self.assertEqual(trades(b), [])
        self.assertEqual(b.best_ask(), 100)    # book untouched

    def test_fok_fills_completely_when_possible(self):
        b = OrderBook()
        b.submit(SELL, LIMIT, 100, 10, order_id=1)
        b.submit(SELL, LIMIT, 101, 20, order_id=2)
        order, made = b.submit_fok(BUY, 101, 25, order_id=3)
        self.assertEqual(made, [(3, 1, 100, 10), (3, 2, 101, 15)])
        self.assertEqual(order.qty, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
