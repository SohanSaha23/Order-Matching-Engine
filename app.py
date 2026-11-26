"""Web dashboard for the heap-based order matching engine.

Run:  streamlit run app.py
"""
import math
import random
import time

import altair as alt
import pandas as pd
import streamlit as st

from engine import (OrderBook, NaiveOrderBook, BUY, SELL, LIMIT, MARKET,
                    make_stream, run_stream, time_operations)

st.set_page_config(page_title="Order Matching Engine", page_icon="📈", layout="wide")

BID, ASK, NAVY, MUTED = "#2F6FDE", "#E07A2E", "#13202E", "#5B6676"
IOC, FOK = "IOC", "FOK"

# ===================================================================== styling
st.markdown(f"""
<style>
.block-container {{ padding-top: 3.6rem; }}
.hero {{ background: linear-gradient(120deg, {NAVY} 0%, #1F3A5F 100%); color: #fff;
        padding: 22px 28px; border-radius: 16px; margin-bottom: 14px; }}
.hero h1 {{ color: #fff; font-size: 30px; margin: 0 0 4px 0; padding: 0; }}
.hero p {{ color: #BFD0E6; margin: 0 0 10px 0; font-size: 15px; }}
.badge {{ display: inline-block; background: rgba(255,255,255,.10); border: 1px solid rgba(255,255,255,.22);
         border-radius: 999px; padding: 3px 11px; font-size: 12.5px; margin: 0 6px 4px 0; color: #E8EEF6; }}
[data-testid="stMetric"] {{ background: #fff; border: 1px solid #E3E7EE; border-radius: 14px;
                            padding: 12px 16px; box-shadow: 0 1px 2px rgba(16,24,40,.04); }}
[data-testid="stMetricValue"] {{ font-size: 26px; }}
.card {{ background: #fff; border: 1px solid #E3E7EE; border-radius: 14px; padding: 14px 18px; margin-bottom: 10px; }}
.ladder {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: 15px; }}
.ladder th {{ text-align: right; color: {MUTED}; font-weight: 600; font-size: 12.5px; padding: 6px 12px;
             border-bottom: 1px solid #E3E7EE; text-transform: uppercase; letter-spacing: .04em; }}
.ladder td {{ text-align: right; padding: 6px 12px; border-bottom: 1px solid #F0F2F6; }}
.ladder td.side {{ text-align: left; font-size: 12.5px; color: {MUTED}; }}
.ladder td.ask {{ color: #B4561A; font-weight: 600; }}
.ladder td.bid {{ color: #1F4FA8; font-weight: 600; }}
.ladder tr.mid td {{ text-align: center; background: #F2F5FA; color: {NAVY}; font-weight: 600; font-size: 14px; }}
.ladder tr.best td {{ font-weight: 700; }}
.step {{ border-left: 4px solid {BID}; background: #fff; padding: 8px 12px; margin: 6px 0;
         border-radius: 0 10px 10px 0; font-size: 14.5px; }}
.step.done {{ border-left-color: #2E9E6A; }}
.step.stop {{ border-left-color: #9AA6B2; }}
.chips {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 6px 0 4px; }}
.chip {{ background: #fff; border: 2px solid {BID}; border-radius: 10px; padding: 5px 10px; font-size: 13.5px; }}
.chip.front {{ background: {BID}; color: #fff; }}
.chip.ask {{ border-color: {ASK}; }} .chip.ask.front {{ background: {ASK}; }}
.arrow {{ color: {MUTED}; font-size: 15px; }}
.cells {{ display: flex; flex-wrap: wrap; gap: 3px; margin: 4px 0 2px; }}
.cell {{ text-align: center; min-width: 54px; }}
.cell .v {{ border: 2px solid {BID}; border-radius: 6px; padding: 5px 4px; background: #fff; font-weight: 600; font-size: 13.5px; }}
.cell.root .v {{ background: {BID}; color: #fff; }}
.cell.a .v {{ border-color: {ASK}; }} .cell.a.root .v {{ background: {ASK}; }}
.cell .i {{ font-size: 11.5px; color: {MUTED}; margin-top: 2px; }}
</style>
""", unsafe_allow_html=True)


# ===================================================================== state
def reset():
    st.session_state.book = OrderBook()
    st.session_state.log = []
    st.session_state.hist = []        # best bid / ask / last trade after every event
    st.session_state.explain = None   # step-by-step story of the last action
    st.session_state.event_no = 0


if "book" not in st.session_state:
    reset()


def book() -> OrderBook:
    return st.session_state.book


def rupees(x):
    return "—" if x is None else f"₹{x:,.2f}"


def snapshot():
    b = book()
    st.session_state.event_no += 1
    tail = b.trades.tail
    st.session_state.hist.append({"Event": st.session_state.event_no, "Best bid": b.best_bid(),
                                  "Best ask": b.best_ask(), "Last trade": tail.price if tail else None})


def log(text):
    st.session_state.log.insert(0, f"{time.strftime('%H:%M:%S')}  {text}")


# ===================================================================== order placement
def place(side, kind, price, qty, explain=True):
    """Submit any order type, log it and build a step-by-step explanation."""
    b = book()
    opp = SELL if side == BUY else BUY
    limit_word = "≤" if side == BUY else "≥"
    steps = []

    if kind == FOK:
        avail = b.liquidity_within(side, price)
        order, made = b.submit_fok(side, price, qty)
        if order is None:
            steps.append(("stop", f"Fill-or-kill check: only <b>{avail}</b> units available at {rupees(price)} or better, "
                                  f"but the order needs <b>{qty}</b>. The whole order is <b>killed</b>; the book is unchanged."))
            log(f"FOK {side} {qty} @ {rupees(price)} killed (only {avail} available)")
            snapshot()
            st.session_state.explain = (f"FOK {side} {qty} @ {rupees(price)}", side, steps)
            return None, []
        steps.append(("", f"Fill-or-kill check: {avail} units available at {rupees(price)} or better ≥ {qty} needed, "
                          f"so it can fill completely."))
    elif kind == IOC:
        order, made = b.submit_ioc(side, price, qty)
    else:
        order, made = b.submit(side, kind, price, qty)

    for k, (buy_id, sell_id, p, q) in enumerate(made, 1):
        resting = sell_id if side == BUY else buy_id
        cond = "market order, takes any price" if kind == MARKET else f"{rupees(p)} {limit_word} your limit {rupees(price)}"
        steps.append(("", f"<b>Fill {k}.</b> Peek the top of the {opp.lower()} heap → best price {rupees(p)} ({cond}). "
                          f"Front of that price's FIFO queue is <b>#{resting}</b> → trade <b>{q}</b> units at {rupees(p)}."))
    left = order.qty
    if left == 0:
        steps.append(("done", f"Order fully filled in {len(made)} trade(s)."))
    else:
        nxt = b.best_ask() if side == BUY else b.best_bid()
        if nxt is None:
            why = f"no more {opp.lower()} orders in the book"
        elif kind == MARKET:
            why = "no more liquidity"
        else:
            why = f"next best {opp.lower()} price {rupees(nxt)} no longer crosses your limit {rupees(price)}"
        if kind == LIMIT:
            steps.append(("stop", f"Stop: {why}. The remaining <b>{left}</b> units join the <b>back</b> of the FIFO queue at "
                                  f"{rupees(price)} (price pushed onto the {side.lower()} heap if it is a new level)."))
        elif kind == IOC:
            steps.append(("stop", f"Stop: {why}. Immediate-or-cancel, so the remaining <b>{left}</b> units are <b>cancelled</b>."))
        else:
            steps.append(("stop", f"Stop: {why}. Market orders never rest, so the remaining <b>{left}</b> units are dropped."))

    desc = f"#{order.order_id} {side} {kind} {qty}" + ("" if kind == MARKET else f" @ {rupees(price)}")
    log(f"{desc} → {len(made)} trade(s), {order.original_qty - left} filled" + (f", {left} left" if left else ""))
    snapshot()
    if explain:
        st.session_state.explain = (desc, side, steps)
    return order, made


def load_worked_example():
    reset()
    for args in [(SELL, LIMIT, 101.0, 50), (SELL, LIMIT, 102.0, 30), (SELL, LIMIT, 101.0, 20),
                 (BUY, LIMIT, 99.0, 40), (BUY, LIMIT, 100.0, 25), (BUY, LIMIT, 100.0, 10)]:
        place(*args, explain=False)
    log("Worked example loaded: six resting orders, no trades yet")


def random_orders(n, mid=None, spread_ticks=4, cross_prob=0.15, rng=None):
    rng = rng or random.Random()
    b = book()
    if mid is None:
        bid, ask = b.best_bid(), b.best_ask()
        mid = (bid + ask) / 2 if bid and ask else (bid or ask or 100.0)
    for _ in range(n):
        side = rng.choice([BUY, SELL])
        qty = rng.randint(1, 50)
        if rng.random() < 0.08:
            place(side, MARKET, None, qty, explain=False)
            continue
        offset = (abs(round(rng.gauss(0, spread_ticks))) + 1) * 0.5
        price = mid - offset if side == BUY else mid + offset
        if rng.random() < cross_prob:
            price = mid + offset if side == BUY else mid - offset
        place(side, LIMIT, max(round(price * 2) / 2, 0.5), qty, explain=False)
    if rng.random() < 0.5 and b.orders:          # the odd cancellation
        oid = rng.choice(list(b.orders))
        b.cancel(oid)
        log(f"#{oid} cancelled by simulator")


# ===================================================================== sidebar
with st.sidebar:
    st.markdown("### Place an order")
    with st.form("order"):
        side = st.segmented_control("Side", [BUY, SELL], default=BUY)
        kind = st.segmented_control("Type", [LIMIT, MARKET, IOC, FOK], default=LIMIT,
                                    help="LIMIT rests if not filled · MARKET takes any price · "
                                         "IOC fills what it can now and cancels the rest · FOK fills completely or not at all")
        price = st.number_input("Limit price (₹)", min_value=0.5, value=100.0, step=0.5, help="Ignored for MARKET orders")
        qty = st.number_input("Quantity", min_value=1, value=10, step=1)
        if st.form_submit_button("Submit order", type="primary", width="stretch"):
            try:
                kind = kind or LIMIT
                place(side or BUY, kind, None if kind == MARKET else float(price), int(qty))
                st.rerun()
            except ValueError as e:
                st.error(str(e))

    st.markdown("### Cancel an order")
    b = book()
    if b.orders:
        cid = st.selectbox("Live order", sorted(b.orders), label_visibility="collapsed",
                           format_func=lambda i: f"#{i}  {b.orders[i].side} {b.orders[i].qty} @ {rupees(b.orders[i].price)}")
        if st.button("Cancel selected order", width="stretch"):
            b.cancel(cid)
            log(f"#{cid} cancelled (O(1) hash-map lookup, removed lazily from its queue)")
            snapshot()
            st.session_state.explain = (f"Cancel #{cid}", BUY, [
                ("", f"Look up <b>#{cid}</b> in the hash map → found in O(1)."),
                ("", "Remove it from the map and mark it <b>inactive</b>. Nothing in the heap or queue is touched yet."),
                ("done", "Lazy deletion: it is skipped and thrown away when it reaches the front of its queue.")])
            st.rerun()
    else:
        st.caption("No live orders.")

    st.markdown("### Quick actions")
    if st.button("Load worked example", width="stretch"):
        load_worked_example()
        st.rerun()
    c1, c2 = st.columns(2)
    if c1.button("+20 random", width="stretch"):
        random_orders(20)
        st.rerun()
    if c2.button("+100 random", width="stretch"):
        random_orders(100)
        st.rerun()
    if st.button("Reset book", width="stretch"):
        reset()
        st.rerun()
    st.divider()
    levels_shown = st.slider("Price levels to show", 3, 15, 8)


# ===================================================================== header
b = book()
st.markdown("""
<div class="hero">
  <h1>Real-Time Order Matching Engine</h1>
  <p>Heap-based order book with price-time priority</p>
  <span class="badge">Max-heap · Min-heap</span><span class="badge">FIFO queues</span>
  <span class="badge">Hash map + lazy deletion</span><span class="badge">Linked-list trade log</span>
  <span class="badge">Sohan Saha</span><span class="badge">Tanni Saha Puja</span>
</div>""", unsafe_allow_html=True)

bb, ba, sp = b.best_bid(), b.best_ask(), b.spread()
trades = list(b.trades)
last = trades[-1][2] if trades else None
prev = trades[-2][2] if len(trades) > 1 else None
m = st.columns(6)
m[0].metric("Best bid", rupees(bb))
m[1].metric("Best ask", rupees(ba))
m[2].metric("Spread", rupees(sp))
m[3].metric("Last price", rupees(last), delta=None if last is None or prev is None or last == prev else round(last - prev, 2))
m[4].metric("Live orders", len(b.orders))
m[5].metric("Trades · volume", f"{len(trades)} · {sum(t[3] for t in trades)}")

tabs = st.tabs(["Order book", "Data structures", "Market simulator", "Trades", "Benchmark", "Big-O explorer"])


# ===================================================================== helpers for visuals
def ladder_html(bids, asks):
    max_q = max([q for _, q, _ in bids + asks] or [1])
    rows = []
    ask_rows, cum = [], 0
    for p, q, n in asks:                       # best ask first, so cumulative grows outward
        cum += q
        ask_rows.append((p, q, n, cum))
    for i, (p, q, n, c) in enumerate(reversed(ask_rows)):
        pct = q / max_q * 100
        best = " class='best'" if i == len(ask_rows) - 1 else ""
        rows.append(f"<tr{best}><td class='side'>ASK</td><td class='ask'>{p:,.2f}</td>"
                    f"<td style='background:linear-gradient(to left, rgba(224,122,46,.24) {pct:.0f}%, transparent {pct:.0f}%)'>{q}</td>"
                    f"<td>{c}</td><td>{n}</td></tr>")
    mid_txt = f"Spread {rupees(sp)} · Mid {rupees((bb + ba) / 2)}" if sp is not None else "No spread (one side is empty)"
    rows.append(f"<tr class='mid'><td colspan='5'>{mid_txt}</td></tr>")
    cum = 0
    for i, (p, q, n) in enumerate(bids):
        cum += q
        pct = q / max_q * 100
        best = " class='best'" if i == 0 else ""
        rows.append(f"<tr{best}><td class='side'>BID</td><td class='bid'>{p:,.2f}</td>"
                    f"<td style='background:linear-gradient(to left, rgba(47,111,222,.22) {pct:.0f}%, transparent {pct:.0f}%)'>{q}</td>"
                    f"<td>{cum}</td><td>{n}</td></tr>")
    head = "<tr><th></th><th>Price (₹)</th><th>Quantity</th><th>Cumulative</th><th>Orders</th></tr>"
    return f"<div class='card'><table class='ladder'>{head}{''.join(rows)}</table></div>"


def depth_curve(bids, asks):
    """Cumulative depth: bids grow leftwards from the mid, asks grow rightwards."""
    best_b = bids[0][0] if bids else None
    best_a = asks[0][0] if asks else None
    mid = (best_b + best_a) / 2 if bids and asks else (best_b or best_a)
    pad = 0.5
    rows, cum = [], 0
    bid_pts = []
    for p, q, _ in bids:                      # bids: highest first
        cum += q
        bid_pts.append((p, cum))
    for p, c in sorted(bid_pts):
        rows.append({"Price": p, "Cumulative quantity": c, "Side": "Bids"})
    if bid_pts:
        rows.append({"Price": max(mid, best_b + pad / 2), "Cumulative quantity": bid_pts[0][1], "Side": "Bids"})
    cum = 0
    if asks:
        rows.append({"Price": min(mid, best_a - pad / 2), "Cumulative quantity": 0, "Side": "Asks"})
    for p, q, _ in asks:                      # asks: lowest first
        cum += q
        rows.append({"Price": p, "Cumulative quantity": cum, "Side": "Asks"})
    if asks:
        rows.append({"Price": asks[-1][0] + pad, "Cumulative quantity": cum, "Side": "Asks"})
    df = pd.DataFrame(rows)
    return alt.Chart(df).mark_area(interpolate="step-after", opacity=0.35, line=True).encode(
        x=alt.X("Price:Q", scale=alt.Scale(zero=False), title="Price (₹)"),
        y=alt.Y("Cumulative quantity:Q", stack=None),
        color=alt.Color("Side:N", scale=alt.Scale(domain=["Bids", "Asks"], range=[BID, ASK]), legend=alt.Legend(orient="top")),
        tooltip=["Side", "Price", "Cumulative quantity"],
    ).properties(height=300, title="Depth curve: quantity available up to each price")


def bid_ask_chart(hist):
    if not hist:
        return None
    df = pd.DataFrame(hist)
    long = df.melt(id_vars="Event", value_vars=["Best bid", "Best ask", "Last trade"],
                   var_name="Series", value_name="Price").dropna()
    if long.empty:
        return None
    return alt.Chart(long).mark_line(strokeWidth=2.5, interpolate="step-after").encode(
        x=alt.X("Event:Q", title="Event number"),
        y=alt.Y("Price:Q", scale=alt.Scale(zero=False), title="Price (₹)"),
        color=alt.Color("Series:N", scale=alt.Scale(domain=["Best bid", "Best ask", "Last trade"], range=[BID, ASK, "#2E9E6A"]),
                        legend=alt.Legend(orient="top")),
        strokeDash=alt.StrokeDash("Series:N", scale=alt.Scale(domain=["Best bid", "Best ask", "Last trade"],
                                                              range=[[1, 0], [1, 0], [5, 3]]), legend=None),
        tooltip=["Event", "Series", "Price"],
    ).properties(height=300, title="Best bid, best ask and last trade over time")


def heap_dot(values, colour):
    lines = ['digraph { bgcolor="transparent"; size="6,3.4"; ranksep=0.32; nodesep=0.22;',
             'node [shape=circle, style=filled, fontname="Helvetica", fontsize=11, width=0.74, fixedsize=true];']
    for i, v in enumerate(values[:31]):
        fill, font = (colour, "white") if i == 0 else ("#F4F7FB", NAVY)
        lines.append(f'n{i} [label="{v:g}\\n[{i}]", fillcolor="{fill}", fontcolor="{font}", color="{colour}", penwidth=1.6];')
        if i:
            lines.append(f'n{(i - 1) // 2} -> n{i} [arrowhead=none, color="#9AA6B2"];')
    return "\n".join(lines + ["}"])


def cells_html(values, ask=False):
    out = []
    for i, v in enumerate(values[:24]):
        cls = "cell" + (" a" if ask else "") + (" root" if i == 0 else "")
        out.append(f"<div class='{cls}'><div class='v'>{v:g}</div><div class='i'>[{i}]</div></div>")
    more = f"<div class='cell'><div class='i'>+{len(values) - 24} more</div></div>" if len(values) > 24 else ""
    return f"<div class='cells'>{''.join(out)}{more}</div>"


def queue_html(queue, ask=False):
    parts = ["<span class='arrow'>front →</span>"]
    for i, o in enumerate(queue[:14]):
        cls = "chip" + (" ask" if ask else "") + (" front" if i == 0 else "")
        parts.append(f"<span class='{cls}'>#{o.order_id} · {o.qty}</span>")
        parts.append("<span class='arrow'>→</span>")
    if len(queue) > 14:
        parts.append(f"<span class='arrow'>+{len(queue) - 14} more →</span>")
    parts.append("<span class='arrow'>back</span>")
    return f"<div class='chips'>{''.join(parts)}</div>"


# ===================================================================== tab 1: order book
with tabs[0]:
    bids, asks = b.depth(levels_shown)
    if not bids and not asks:
        st.info("The book is empty. Use **Load worked example** or **+20 random** in the sidebar, or place an order.")
    left, right = st.columns([1.05, 1])
    with left:
        st.markdown("#### Order ladder")
        if bids or asks:
            st.markdown(ladder_html(bids, asks), unsafe_allow_html=True)
            st.caption("Asks on top, bids below; the best prices sit next to the spread line. "
                       "Bars show the quantity at each price level.")
    with right:
        st.markdown("#### What the engine just did")
        ex = st.session_state.explain
        if ex:
            desc, _, steps = ex
            st.markdown(f"<div class='card'><b>{desc}</b></div>", unsafe_allow_html=True)
            for cls, text in steps:
                st.markdown(f"<div class='step {cls}'>{text}</div>", unsafe_allow_html=True)
        else:
            st.caption("Place or cancel an order to see each matching step explained here.")
    if bids or asks:
        g1, g2 = st.columns(2)
        g1.altair_chart(depth_curve(bids, asks), width="stretch")
        chart = bid_ask_chart(st.session_state.hist)
        if chart is not None:
            g2.altair_chart(chart, width="stretch")
    with st.expander("Activity log"):
        if st.session_state.log:
            st.dataframe(pd.DataFrame({"Event (newest first)": st.session_state.log[:200]}),
                         hide_index=True, width="stretch", height=260)
        else:
            st.caption("Nothing yet.")


# ===================================================================== tab 2: data structures
with tabs[1]:
    st.markdown("The engine's data structures, as they are stored in memory.")
    bid_arr, ask_arr = b.heap_arrays()
    h1, h2 = st.columns(2)
    for col, arr, colour, name, rule, is_ask in (
            (h1, bid_arr, BID, "Max-heap of bid prices", "parent ≥ children · highest bid at the root", False),
            (h2, ask_arr, ASK, "Min-heap of ask prices", "parent ≤ children · lowest ask at the root", True)):
        with col:
            st.markdown(f"#### {name}")
            st.caption(f"{rule} · read best price in O(1) · insert / remove O(log L)")
            if arr:
                st.graphviz_chart(heap_dot(arr, colour), width="content")
                st.markdown("**Stored as an array** (children of index i are at 2i+1 and 2i+2):")
                st.markdown(cells_html(arr, ask=is_ask), unsafe_allow_html=True)
                st.caption(f"{len(arr)} entries · tree height {math.floor(math.log2(len(arr))) + 1} levels "
                           f"(about log₂ of the number of entries)")
            else:
                st.caption("Empty")
    st.caption("A heap can briefly hold a price whose queue is empty or holds only cancelled orders. "
               "Lazy deletion removes such entries the next time that side's best price is read.")

    st.divider()
    st.markdown("#### FIFO queue at a price level")
    all_levels = ([(BUY, p) for p in sorted(b.bid_levels, reverse=True) if b.queue_at(BUY, p)] +
                  [(SELL, p) for p in sorted(b.ask_levels) if b.queue_at(SELL, p)])
    if all_levels:
        choice = st.selectbox("Price level", all_levels,
                              format_func=lambda sp_: f"{sp_[0]}  {rupees(sp_[1])}  ({len(b.queue_at(*sp_))} orders)")
        st.markdown(queue_html(b.queue_at(*choice), ask=choice[0] == SELL), unsafe_allow_html=True)
        st.caption("New orders join at the back and fills always take the front, so the queue order alone "
                   "enforces time priority.")
    else:
        st.caption("No price levels yet.")

    st.divider()
    st.markdown("#### Hash map: find any order by ID in O(1)")
    k1, k2 = st.columns([1, 2.4])
    with k1:
        look = st.number_input("Order ID", min_value=1, value=max(b.orders) if b.orders else 1, step=1)
    t0 = time.perf_counter_ns()
    found = b.orders.get(int(look))
    t_ns = time.perf_counter_ns() - t0
    with k2:
        st.write("")
        if found:
            st.success(f"#{found.order_id}: {found.side} {found.qty} of {found.original_qty} left @ {rupees(found.price)} "
                       f"(arrival #{found.seq}) · lookup took {t_ns:,} ns")
        else:
            st.warning(f"#{int(look)} is not live (never existed, filled or cancelled) · lookup took {t_ns:,} ns")
    s = st.columns(4)
    s[0].metric("Orders in hash map", len(b.orders))
    s[1].metric("Bid price levels", sum(1 for p in b.bid_levels if b.queue_at(BUY, p)))
    s[2].metric("Ask price levels", sum(1 for p in b.ask_levels if b.queue_at(SELL, p)))
    s[3].metric("Awaiting lazy removal", b.stale_entries(), help="Cancelled orders still sitting in a queue")

    st.divider()
    st.markdown("#### Linked-list trade log")
    tail = trades[-6:]
    if tail:
        start = len(trades) - len(tail)
        chain = " <span class='arrow'>→</span> ".join(
            f"<span class='chip'>T{start + i + 1}: buy #{bu} · sell #{se} · {q} @ {p:g}</span>"
            for i, (bu, se, p, q) in enumerate(tail))
        st.markdown(f"<div class='chips'><span class='arrow'>head … →</span> {chain} "
                    f"<span class='arrow'>← tail (new trades appended here in O(1))</span></div>", unsafe_allow_html=True)
    else:
        st.caption("No trades yet.")


# ===================================================================== tab 3: simulator
with tabs[2]:
    st.markdown("Run a simulated market: the mid price follows a random walk, and random traders send limit orders, "
                "market orders and the odd cancellation. The numbers and the price chart update while it runs.")
    c = st.columns(4)
    steps_n = c[0].slider("Steps", 10, 200, 60, step=10)
    per_step = c[1].slider("Orders per step", 1, 20, 5)
    vol = c[2].slider("Volatility (₹ per step)", 0.0, 2.0, 0.5, step=0.1)
    trend = c[3].select_slider("Trend", ["Falling", "Flat", "Rising"], value="Flat")
    speed = st.select_slider("Speed", ["Slow", "Normal", "Fast", "Instant"], value="Fast")
    if st.button("Run simulation", type="primary"):
        drift = {"Falling": -0.15, "Flat": 0.0, "Rising": 0.15}[trend]
        pause = {"Slow": 0.25, "Normal": 0.1, "Fast": 0.03, "Instant": 0.0}[speed]
        rng = random.Random()
        bid0, ask0 = b.best_bid(), b.best_ask()
        mid = (bid0 + ask0) / 2 if bid0 and ask0 else 100.0
        prog = st.progress(0.0)
        boxes = [x.empty() for x in st.columns(4)]
        chart_box = st.empty()
        t_start = time.perf_counter()
        for i in range(steps_n):
            mid = max(5.0, mid + drift + rng.gauss(0, vol))
            random_orders(per_step, mid=round(mid * 2) / 2, rng=rng)
            if pause or i == steps_n - 1 or i % 10 == 0:
                boxes[0].metric("Step", f"{i + 1}/{steps_n}")
                boxes[1].metric("Best bid", rupees(b.best_bid()))
                boxes[2].metric("Best ask", rupees(b.best_ask()))
                boxes[3].metric("Trades", len(b.trades))
                ch = bid_ask_chart(st.session_state.hist[-800:])
                if ch is not None:
                    chart_box.altair_chart(ch, width="stretch")
                prog.progress((i + 1) / steps_n)
                if pause:
                    time.sleep(pause)
        log(f"Simulation finished: {steps_n} steps × {per_step} orders")
        st.session_state.explain = None
        st.session_state.sim_done = f"{steps_n * per_step:,} orders simulated in {time.perf_counter() - t_start:.1f} s."
        st.rerun()
    if st.session_state.get("sim_done"):
        st.success(st.session_state.sim_done + " The order book, data structure and trade tabs now show the new state.")
        ch = bid_ask_chart(st.session_state.hist[-800:])
        if ch is not None:
            st.altair_chart(ch, width="stretch")


# ===================================================================== tab 4: trades
with tabs[3]:
    if trades:
        df = pd.DataFrame([(i + 1, bu, se, p, q) for i, (bu, se, p, q) in enumerate(trades)],
                          columns=["Trade #", "Buy order", "Sell order", "Price (₹)", "Quantity"])
        vwap = (df["Price (₹)"] * df["Quantity"]).sum() / df["Quantity"].sum()
        k = st.columns(5)
        k[0].metric("Trades", len(df))
        k[1].metric("Volume", int(df["Quantity"].sum()))
        k[2].metric("VWAP", rupees(vwap), help="Volume-weighted average price")
        k[3].metric("High", rupees(df["Price (₹)"].max()))
        k[4].metric("Low", rupees(df["Price (₹)"].min()))
        base = alt.Chart(df).encode(x=alt.X("Trade #:Q"))
        price_line = base.mark_line(color=NAVY, strokeWidth=2.2, point=alt.OverlayMarkDef(size=18, color=NAVY)).encode(
            y=alt.Y("Price (₹):Q", scale=alt.Scale(zero=False)),
            tooltip=["Trade #", "Price (₹)", "Quantity"]).properties(height=240, title="Trade price and volume")
        vol_bars = base.mark_bar(color="#9DB7E8").encode(y=alt.Y("Quantity:Q", title="Volume")).properties(height=110)
        st.altair_chart(alt.vconcat(price_line, vol_bars).resolve_scale(x="shared"), width="stretch")
        t1, t2 = st.columns([3, 1])
        t1.dataframe(df.iloc[::-1], hide_index=True, width="stretch", height=320)
        with t2:
            st.download_button("Download trades (CSV)", df.to_csv(index=False), "trades.csv", "text/csv", width="stretch")
            live_df = pd.DataFrame([(o.order_id, o.side, o.price, o.qty, o.original_qty, o.seq) for o in b.orders.values()],
                                   columns=["Order", "Side", "Price (₹)", "Qty left", "Original qty", "Arrival #"])
            st.download_button("Download live orders (CSV)", live_df.to_csv(index=False), "live_orders.csv", "text/csv",
                               width="stretch")
    else:
        st.info("No trades yet. Trades happen when a new order crosses the spread.")


# ===================================================================== tab 5: benchmark
with tabs[4]:
    st.markdown("#### 1 · Whole order stream")
    st.caption("Both engines get the same random stream of limit orders, market orders and cancels. "
               "We time each one and check that they produce exactly the same trades.")
    sizes = st.multiselect("Number of orders", [1000, 2000, 5000, 10000, 20000], default=[1000, 2000, 5000, 10000],
                           help="The naive list takes about 2–3 s at 10,000 orders and about 10 s at 20,000.")
    if st.button("Run stream benchmark", type="primary", disabled=not sizes):
        res = []
        with st.status("Running both engines…") as status:
            for n in sorted(sizes):
                events = make_stream(n)
                hb, nb = OrderBook(), NaiveOrderBook()
                th, tn = run_stream(hb, events), run_stream(nb, events)
                res.append({"Orders": n, "Heap engine (s)": round(th, 4), "Naive list (s)": round(tn, 4),
                            "Speed-up": round(tn / th, 1), "Orders/sec (heap)": int(n / th),
                            "Same trades": "✅ Yes" if list(hb.trades) == list(nb.trades) else "❌ No"})
                status.update(label=f"Finished {n:,} orders")
            status.update(label="Done", state="complete")
        st.session_state.bench = res
    if st.session_state.get("bench"):
        res = pd.DataFrame(st.session_state.bench)
        st.dataframe(res, hide_index=True, width="stretch")
        b1, b2 = st.columns(2)
        long = res.melt(id_vars="Orders", value_vars=["Heap engine (s)", "Naive list (s)"], var_name="Engine", value_name="Seconds")
        b1.altair_chart(alt.Chart(long).mark_line(point=True, strokeWidth=3).encode(
            x=alt.X("Orders:Q"), y=alt.Y("Seconds:Q", scale=alt.Scale(type="log"), title="Seconds (log scale)"),
            color=alt.Color("Engine:N", scale=alt.Scale(domain=["Heap engine (s)", "Naive list (s)"], range=[BID, ASK]),
                            legend=alt.Legend(orient="top")), tooltip=["Engine", "Orders", "Seconds"],
        ).properties(height=300, title="Running time"), width="stretch")
        b2.altair_chart(alt.Chart(res).mark_bar(color=BID, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=alt.X("Orders:O"), y=alt.Y("Speed-up:Q", title="Times faster"), tooltip=["Orders", "Speed-up"],
        ).properties(height=300, title="Speed-up of the heap engine (grows with n)"), width="stretch")

    st.divider()
    st.markdown("#### 2 · Single operations: O(1) vs O(n)")
    st.caption("Fill a book with n resting orders, then time one best-price read and one cancel on each engine.")
    op_sizes = st.multiselect("Book size (resting orders)", [500, 1000, 2000, 5000, 10000], default=[500, 1000, 2000, 5000])
    if st.button("Run operation benchmark", disabled=not op_sizes):
        rows = []
        with st.spinner("Timing operations…"):
            for n in sorted(op_sizes):
                hr, hc = time_operations(OrderBook, n)
                nr, nc = time_operations(NaiveOrderBook, n)
                rows += [{"Book size": n, "Engine": "Heap engine", "Operation": "Read best price", "µs": hr},
                         {"Book size": n, "Engine": "Naive list", "Operation": "Read best price", "µs": nr},
                         {"Book size": n, "Engine": "Heap engine", "Operation": "Cancel order", "µs": hc},
                         {"Book size": n, "Engine": "Naive list", "Operation": "Cancel order", "µs": nc}]
        st.session_state.ops = rows
    if st.session_state.get("ops"):
        ops = pd.DataFrame(st.session_state.ops)
        o1, o2 = st.columns(2)
        for col, op in ((o1, "Read best price"), (o2, "Cancel order")):
            col.altair_chart(alt.Chart(ops[ops["Operation"] == op]).mark_line(point=True, strokeWidth=3).encode(
                x=alt.X("Book size:Q"),
                y=alt.Y("µs:Q", scale=alt.Scale(type="log"), title="Microseconds per operation (log)"),
                color=alt.Color("Engine:N", scale=alt.Scale(domain=["Heap engine", "Naive list"], range=[BID, ASK]),
                                legend=alt.Legend(orient="top")),
                tooltip=["Engine", "Book size", alt.Tooltip("µs:Q", format=".2f")],
            ).properties(height=280, title=op), width="stretch")
        st.caption("The heap engine stays flat (constant time) while the naive list rises with the book size (linear time).")


# ===================================================================== tab 6: Big-O
with tabs[5]:
    st.markdown("Big-O tells us how the number of steps grows as the input grows. Move the slider to compare.")
    n = st.select_slider("n (number of orders)", [10, 100, 1_000, 10_000, 100_000, 1_000_000], value=100_000,
                         format_func=lambda v: f"{v:,}")
    lg = math.log2(n)
    table = pd.DataFrame([
        ["O(1)", "Read best price (heap top), cancel via hash map, append a trade", 1],
        ["O(log n)", "Insert or remove a price in the heap", lg],
        ["O(n)", "Naive list: scan for the best price or for an order to cancel", n],
        ["O(n log n)", "Heap engine: process all n orders", n * lg],
        ["O(n²)", "Naive list: process all n orders", n * n],
    ], columns=["Complexity", "Where it appears in this project", "Steps"])
    table["Steps"] = table["Steps"].map(lambda v: f"{v:,.0f}" if v >= 10 or v == int(v) else f"{v:,.1f}")
    st.dataframe(table, hide_index=True, width="stretch")
    xs = [2 ** k for k in range(1, int(math.log2(max(n, 4))) + 1)]
    curve = pd.DataFrame([{"n": x, "Class": cls, "Steps": f(x)} for x in xs for cls, f in [
        ("O(1)", lambda v: 1), ("O(log n)", math.log2), ("O(n)", lambda v: v),
        ("O(n log n)", lambda v: v * math.log2(v)), ("O(n²)", lambda v: v * v)]])
    st.altair_chart(alt.Chart(curve).mark_line(strokeWidth=3).encode(
        x=alt.X("n:Q", scale=alt.Scale(type="log"), title="n (log scale)"),
        y=alt.Y("Steps:Q", scale=alt.Scale(type="log"), title="Steps (log scale)"),
        color=alt.Color("Class:N", sort=["O(1)", "O(log n)", "O(n)", "O(n log n)", "O(n²)"],
                        scale=alt.Scale(domain=["O(1)", "O(log n)", "O(n)", "O(n log n)", "O(n²)"],
                                        range=["#2E9E6A", BID, "#8E6BD8", "#1F3A5F", ASK]),
                        legend=alt.Legend(orient="top")),
        tooltip=["Class", "n", alt.Tooltip("Steps:Q", format=",.0f")],
    ).properties(height=340), width="stretch")
    st.info(f"At n = {n:,}: the naive list needs about **{n * n:,.0f}** steps in total and the heap engine about "
            f"**{n * lg:,.0f}**, roughly **{n / lg:,.0f}× fewer**.")
