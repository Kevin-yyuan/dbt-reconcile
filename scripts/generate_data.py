"""Generate the synthetic orders data used by the demo.

Deterministic (fixed seed), so everyone who runs it gets the same numbers.

The data has the two things real source data tends to have:
- many single-line orders and a long tail of multi-line ones, so a grain bug
  hits the big orders hardest;
- re-synced duplicates (the same order or line loaded again with a later
  updated_at), which is why the models need a dedup at all;
- partial refunds: some orders have one, some have several, which is what
  makes a join from orders to refunds fan out.

A second, separate dataset (its own random stream) backs the "two truths" demo
from Episode 5: sales in two currencies around Black Friday, a 4-5-4 fiscal
calendar, monthly FX rates and the general ledger's closed-month revenue.
"""

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

SEED = 42
N_ORDERS = 2_000
RESYNC_RATE = 0.08  # share of orders / lines that arrive twice
REFUND_SEED = 43     # separate stream, so adding refunds left the other seeds unchanged
REFUND_RATE = 0.18   # share of orders with at least one partial refund
REFUNDS_PER_ORDER_WEIGHTS = {1: 45, 2: 30, 3: 25}
EXAMPLE_ORDER = 205  # the order from the episode: three partial refunds of 50, 30 and 20

SEEDS_DIR = Path(__file__).resolve().parent.parent / "seeds"

PRODUCTS = [
    ("SKU-100", "Desk lamp", 39.00),
    ("SKU-101", "Monitor arm", 89.00),
    ("SKU-102", "Keyboard", 129.00),
    ("SKU-103", "Mouse", 59.00),
    ("SKU-104", "USB-C dock", 219.00),
    ("SKU-105", "Webcam", 99.00),
    ("SKU-106", "Headset", 149.00),
    ("SKU-107", "Desk mat", 29.00),
    ("SKU-108", "Laptop stand", 69.00),
    ("SKU-109", "Cable kit", 19.00),
]

# Lines per order: mostly 1, a long tail up to 8.
LINE_COUNT_WEIGHTS = {1: 40, 2: 18, 3: 14, 4: 10, 5: 8, 6: 5, 7: 3, 8: 2}


def main() -> None:
    rng = random.Random(SEED)
    start = datetime(2026, 1, 1)

    orders, lines = [], []
    line_id = 0
    for order_id in range(1, N_ORDERS + 1):
        ordered_at = start + timedelta(minutes=rng.randint(0, 300 * 24 * 60))
        customer_id = rng.randint(1, 600)
        updated_at = ordered_at + timedelta(minutes=rng.randint(1, 120))
        orders.append([order_id, customer_id, ordered_at, "completed", updated_at])
        if rng.random() < RESYNC_RATE:
            orders.append([order_id, customer_id, ordered_at, "completed", updated_at + timedelta(hours=6)])

        n_lines = rng.choices(list(LINE_COUNT_WEIGHTS), weights=LINE_COUNT_WEIGHTS.values())[0]
        for line_number in range(1, n_lines + 1):
            line_id += 1
            sku, _, price = rng.choice(PRODUCTS)
            quantity = rng.choices([1, 2, 3, 4], weights=[70, 18, 8, 4])[0]
            amount = round(price * quantity, 2)
            line_updated = updated_at + timedelta(minutes=line_number)
            lines.append([line_id, order_id, line_number, sku, quantity, amount, line_updated])
            if rng.random() < RESYNC_RATE:
                lines.append([line_id, order_id, line_number, sku, quantity, amount, line_updated + timedelta(hours=6)])

    rng.shuffle(orders)
    rng.shuffle(lines)

    SEEDS_DIR.mkdir(exist_ok=True)
    write(SEEDS_DIR / "raw_orders.csv", ["order_id", "customer_id", "ordered_at", "status", "updated_at"], orders)
    write(
        SEEDS_DIR / "raw_order_lines.csv",
        ["order_line_id", "order_id", "line_number", "sku", "quantity", "amount", "updated_at"],
        lines,
    )
    refunds = make_refunds(orders, lines)
    write(SEEDS_DIR / "raw_refunds.csv", ["refund_id", "order_id", "amount", "refunded_at"], refunds)
    print(f"raw_orders: {len(orders):,} rows · raw_order_lines: {len(lines):,} rows ({line_id:,} distinct lines)")
    print(f"raw_refunds: {len(refunds):,} rows on {len({r[1] for r in refunds}):,} orders")
    make_two_truths()


def make_refunds(orders: list[list], lines: list[list]) -> list[list]:
    """Partial refunds, at most half an order's value in total. One row per refund."""
    rng = random.Random(REFUND_SEED)
    gross: dict[int, float] = {}
    for line_id, order_id, *_, amount, _updated in {row[0]: row for row in lines}.values():
        gross[order_id] = gross.get(order_id, 0) + amount
    ordered_at = {row[0]: row[2] for row in orders}

    refunds, refund_id = [], 0
    for order_id in range(1, N_ORDERS + 1):
        if order_id == EXAMPLE_ORDER:
            amounts = [50.0, 30.0, 20.0]
        elif rng.random() < REFUND_RATE:
            n = rng.choices(list(REFUNDS_PER_ORDER_WEIGHTS), weights=REFUNDS_PER_ORDER_WEIGHTS.values())[0]
            amounts = [round(gross[order_id] * rng.uniform(0.04, 0.16), 2) for _ in range(n)]
        else:
            continue
        for i, amount in enumerate(amounts, start=1):
            refund_id += 1
            refunded_at = ordered_at[order_id] + timedelta(days=rng.randint(2, 20), minutes=i)
            refunds.append([refund_id, order_id, amount, refunded_at])
    return refunds


def write(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow([v.isoformat(sep=" ") if isinstance(v, datetime) else v for v in row])


# --- Episode 5, "two truths" ------------------------------------------------
# Larkspur sells in USD and CAD. Two November revenue numbers come out of the
# same orders: the dashboard (calendar November, amounts summed as they come,
# whatever the currency) and finance (fiscal November on a 4-5-4 calendar,
# converted to USD at the month's average rate). The amounts are scaled so the
# totals match the episode exactly.
SALES_SEED = 44
CAD_TO_USD = {"2026-10": 0.7250, "2026-11": 0.7200, "2026-12": 0.7150}  # fiscal-month average rates
CAD_SHARE = 0.09
# Targets, in dollars (the dashboard mixes currencies, so its unit is "whatever was typed in").
FISCAL_OCT_USD = 3_640_000.00
DASHBOARD_NOV = 4_820_000.00     # calendar Nov 1-30, mixed currencies
FINANCE_NOV_USD = 4_100_000.00   # fiscal Nov 1-28, in USD
CALENDAR_GAP = 610_000.00        # Nov 29-30 (Cyber weekend): calendar November, fiscal December
FX_GAP = 110_000.00              # CAD counted as if it were USD
FISCAL_YEAR_START = date(2026, 2, 1)  # 4-5-4 retail calendar: Feb 1 2026 is a Sunday
WEEKS_PER_MONTH = [4, 5, 4, 4, 5, 4, 4, 5, 4, 4, 5, 4]  # Feb .. Jan


def fiscal_months() -> list[tuple[str, date, date]]:
    """(label, first day, last day) for FY2026, labelled by the calendar month they mostly cover."""
    months, start = [], FISCAL_YEAR_START
    for i, weeks in enumerate(WEEKS_PER_MONTH):
        end = start + timedelta(weeks=weeks) - timedelta(days=1)
        year, month = (2026, 2 + i) if i < 11 else (2027, 1)
        months.append((f"{year}-{month:02d}", start, end))
        start = end + timedelta(days=1)
    return months


def make_two_truths() -> None:
    rng = random.Random(SALES_SEED)
    months = fiscal_months()
    fiscal_of = {}
    for label, first, last in months:
        d = first
        while d <= last:
            fiscal_of[d] = label
            d += timedelta(days=1)

    # Sales from fiscal October through the first week of fiscal December.
    first_day, last_day = date(2026, 10, 4), date(2026, 12, 5)
    day_weight = {}
    d = first_day
    while d <= last_day:
        w = 1.0 + (0.35 if d.weekday() >= 5 else 0)
        if d == date(2026, 11, 27):            # Black Friday
            w = 4.2
        elif d in (date(2026, 11, 28), date(2026, 11, 29)):
            w = 2.6
        elif d == date(2026, 11, 30):          # Cyber Monday
            w = 3.1
        elif date(2026, 11, 20) <= d < date(2026, 11, 27):
            w *= 1.4
        day_weight[d] = w
        d += timedelta(days=1)

    orders = []
    order_id = 100_000
    for d, w in day_weight.items():
        for _ in range(int(round(120 * w))):
            order_id += 1
            currency = "CAD" if rng.random() < CAD_SHARE else "USD"
            amount = rng.lognormvariate(5.9, 0.55)
            ts = datetime(d.year, d.month, d.day) + timedelta(minutes=rng.randint(0, 24 * 60 - 1))
            orders.append([order_id, ts, amount, currency])

    # Scale each group so the episode's totals hold to the cent.
    def group(o):
        d = o[1].date()
        if fiscal_of[d] == "2026-10":
            return "oct"
        if date(2026, 11, 1) <= d <= date(2026, 11, 28):
            return "nov_" + o[3].lower()
        if d in (date(2026, 11, 29), date(2026, 11, 30)):
            return "cyber"
        return "dec"

    cad_nov = FX_GAP / (1 - CAD_TO_USD["2026-11"])
    usd_nov = FINANCE_NOV_USD - cad_nov * CAD_TO_USD["2026-11"]
    targets = {"nov_usd": usd_nov, "nov_cad": cad_nov, "cyber": CALENDAR_GAP}
    # Fiscal October in USD terms: scale its raw amounts so USD + CAD*rate hits the target.
    oct_rows = [o for o in orders if group(o) == "oct"]
    oct_usd_terms = sum(o[2] * (CAD_TO_USD["2026-10"] if o[3] == "CAD" else 1) for o in oct_rows)
    for o in oct_rows:
        o[2] *= FISCAL_OCT_USD / oct_usd_terms
    for key, target in targets.items():
        rows = [o for o in orders if group(o) == key]
        factor = target / sum(o[2] for o in rows)
        for o in rows:
            o[2] *= factor
    for o in orders:
        o[2] = round(o[2], 2)
    # Put any rounding residue on the largest order of each group.
    for key, target in targets.items():
        rows = [o for o in orders if group(o) == key]
        residue = round(target - sum(o[2] for o in rows), 2)
        max(rows, key=lambda o: o[2])[2] = round(max(rows, key=lambda o: o[2])[2] + residue, 2)
    oct_residue = round(FISCAL_OCT_USD - sum(o[2] * (CAD_TO_USD["2026-10"] if o[3] == "CAD" else 1) for o in oct_rows), 2)
    biggest_usd = max((o for o in oct_rows if o[3] == "USD"), key=lambda o: o[2])
    biggest_usd[2] = round(biggest_usd[2] + oct_residue, 2)

    write(
        SEEDS_DIR / "raw_sales_orders.csv",
        ["order_id", "ordered_at", "amount", "currency"],
        [[o[0], o[1], f"{o[2]:.2f}", o[3]] for o in orders],
    )

    calendar_rows = []
    d = date(2026, 10, 1)
    while d <= date(2026, 12, 31):
        calendar_rows.append([d.isoformat(), fiscal_of[d], d.strftime("%Y-%m")])
        d += timedelta(days=1)
    write(SEEDS_DIR / "fiscal_calendar.csv", ["calendar_date", "fiscal_month", "calendar_month"], calendar_rows)

    write(
        SEEDS_DIR / "fx_rates.csv",
        ["fiscal_month", "currency", "rate_to_usd"],
        [[m, c, r] for m, cad in CAD_TO_USD.items() for c, r in (("USD", 1.0), ("CAD", cad))],
    )

    # The books: closed fiscal months only. Fiscal December is still open.
    ledger = {}
    for o in orders:
        m = fiscal_of[o[1].date()]
        ledger[m] = ledger.get(m, 0) + o[2] * (CAD_TO_USD[m] if o[3] == "CAD" else 1)
    write(
        SEEDS_DIR / "gl_revenue.csv",
        ["fiscal_month", "revenue_usd"],
        [[m, f"{ledger[m]:.2f}"] for m in ("2026-10", "2026-11")],
    )
    print(f"raw_sales_orders: {len(orders):,} rows · ledger: " + ", ".join(f"{m} {ledger[m]:,.2f}" for m in ("2026-10", "2026-11")))


if __name__ == "__main__":
    main()
