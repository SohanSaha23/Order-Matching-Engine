# Real-Time Order Matching Engine (Heap-Based Order Book)

DSA project by **Sohan Saha** and **Tanni Saha Puja**, Bennett University.
Submitted to Dr. Vijay Katkar.

A matching engine that pairs buy and sell orders using **price-time priority**, built from:

| Data structure | Job | Cost |
|---|---|---|
| Max-heap of bid prices | Highest buy price always on top | read O(1), insert/remove O(log L) |
| Min-heap of ask prices | Lowest sell price always on top | read O(1), insert/remove O(log L) |
| FIFO queue per price level | Earliest order at a price fills first | O(1) |
| Hash map (order ID → order) | Cancel any order directly (lazy deletion) | O(1) |
| Linked list | Trade log in execution order | O(1) append |

A naive list-based order book is included as the baseline for comparison.

---

## Setup on Windows

1. Install **Python 3.10 or newer** from python.org. During setup, tick **"Add python.exe to PATH"**.
2. Unzip this folder, open it, click the address bar, type `cmd` and press Enter.
3. Run these once:

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Next time you only need `venv\Scripts\activate` before the commands below.

## Run it

| What | Command |
|---|---|
| Web dashboard | `streamlit run app.py` (opens in your browser at http://localhost:8501) |
| All tests | `python -m unittest -v` |
| Benchmark + graph | `python benchmark.py` (saves `benchmark.png`) |
| Bigger benchmark | `python benchmark.py 10000 25000 50000` (the naive list gets slow) |

Stop the dashboard with **Ctrl + C** in the terminal.

---

## Project structure

```
order_matching_engine/
├── app.py                 Streamlit web dashboard
├── benchmark.py           Times heap engine vs naive list, draws a graph
├── requirements.txt
├── .streamlit/config.toml   Dashboard theme
├── engine/
│   ├── order_book.py      Heap-based order book (the proposed design)
│   ├── naive_book.py      Naive list baseline
│   └── workload.py        Random order streams (fixed seed, repeatable)
└── tests/
    └── test_engine.py     10 planned test cases, worked example, validation, IOC/FOK,
                           and a heap-vs-naive cross-check
```

## Order types

| Type | What it does |
|---|---|
| LIMIT | Trades at your price or better; any remainder rests in the book |
| MARKET | Trades immediately at the best prices; any remainder is dropped |
| IOC (immediate-or-cancel) | Trades what it can right now at your price or better, cancels the rest |
| FOK (fill-or-kill) | Fills the whole quantity at your price or better, or does nothing at all |

## Dashboard tabs

- **Order book**: trading-style order ladder with quantity bars and cumulative depth, a step-by-step
  explanation of what the engine just did (which heap it peeked, which queue front it filled, why it stopped),
  a depth curve, and a best bid / best ask / last trade chart over time.
- **Data structures**: the bid max-heap and ask min-heap drawn as trees with index labels and their array form,
  the FIFO queue at any price level, an O(1) hash-map lookup by order ID (with the time it took),
  the number of cancelled orders waiting for lazy removal, and the tail of the linked-list trade log.
- **Market simulator**: random-walk market with adjustable steps, orders per step, volatility, trend and speed;
  the chart and numbers update live.
- **Trades**: trade count, volume, VWAP, high and low, a price + volume chart, the full trade table,
  and CSV downloads of trades and live orders.
- **Benchmark**: (1) whole order streams on both engines with running time, speed-up and a "same trades" check;
  (2) single operations, timing one best-price read and one cancel as the book grows, which shows
  O(1) staying flat against O(n) rising.
- **Big-O explorer**: pick n and compare O(1), O(log n), O(n), O(n log n) and O(n²), with where each one
  appears in this project.

## Suggested demo (about 5 minutes)

1. Click **Load worked example**. Six orders rest; best bid ₹100, best ask ₹101, no trades.
2. Place **BUY LIMIT 60 @ ₹101**. The explanation panel shows two fills: 50 from #1, then 10 from #3
   (#1 arrived first, so time priority).
3. Place **SELL MARKET 30**. Two trades at ₹100: 25 from #5, then 5 from #6.
4. Try **FOK BUY 100 @ ₹101**: it is killed because not enough quantity is available.
5. Cancel an order and point at "Awaiting lazy removal" in **Data structures**, along with the heap trees,
   the arrays and the FIFO queues.
6. Run the **Market simulator** for 60 steps and watch the prices move.
7. In **Benchmark**, run both benchmarks. The speed-up column grows with the number of orders, the trades
   match exactly, and the heap engine's single-operation times stay flat as the book grows.
8. Finish on **Big-O explorer** to explain why.

## Where the data structures are in the code

All in `engine/order_book.py`:

| What | Line |
|---|---|
| Linked-list trade log (`class TradeLog`) | 47 |
| Max-heap and min-heap created | 90–91 |
| FIFO queues per price (`bid_levels`, `ask_levels`) | 92–93 |
| Hash map of live orders | 94 |
| Best price + lazy deletion (`_best`) | 105 |
| Matching algorithm (`submit`) | 137 |
| Resting an order: heap push + queue append (`_rest`) | 177 |
| O(1) cancel | 186 |
| IOC / FOK order types | end of file |

The naive baseline's O(n) scan is in `engine/naive_book.py`, line 18.
