"""Time the heap engine against the naive list and save a graph.

Usage:
    python benchmark.py                      # 1k, 2k, 5k, 10k orders (about a minute)
    python benchmark.py 10000 25000 50000    # your own sizes (the naive list gets slow!)
"""
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from engine import OrderBook, NaiveOrderBook, make_stream, run_stream


def benchmark(sizes, seed=42):
    rows = []
    for n in sizes:
        events = make_stream(n, seed=seed)
        heap_book, naive_book = OrderBook(), NaiveOrderBook()
        t_heap = run_stream(heap_book, events)
        t_naive = run_stream(naive_book, events)
        rows.append({
            "orders": n,
            "heap_s": round(t_heap, 4),
            "naive_s": round(t_naive, 4),
            "speedup": round(t_naive / t_heap, 1) if t_heap else None,
            "trades": len(heap_book.trades),
            "same_trades": list(heap_book.trades) == list(naive_book.trades),
        })
        r = rows[-1]
        print(f"{n:>8,} orders | heap {r['heap_s']:>8.3f} s | naive {r['naive_s']:>9.3f} s | "
              f"{r['speedup']:>7}x faster | same trades: {r['same_trades']}", flush=True)
    return rows


def plot(rows, path="benchmark.png"):
    x = [r["orders"] for r in rows]
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    ax.plot(x, [r["naive_s"] for r in rows], "o-", color="#E07A2E", lw=2, label="Naive list")
    ax.plot(x, [r["heap_s"] for r in rows], "s-", color="#2F6FDE", lw=2, label="Heap engine")
    ax.set_yscale("log")
    ax.set_xlabel("Number of orders")
    ax.set_ylabel("Running time (seconds, log scale)")
    ax.set_title("Heap engine vs naive list")
    ax.grid(True, color="#E3E6E4")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path)
    print(f"Graph saved to {path}")


if __name__ == "__main__":
    sizes = [int(a) for a in sys.argv[1:]] or [1000, 2000, 5000, 10000]
    results = benchmark(sizes)
    with open("benchmark_results.json", "w") as f:
        json.dump(results, f, indent=2)
    plot(results)
