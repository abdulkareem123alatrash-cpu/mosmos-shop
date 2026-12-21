"""
SQL queries for the sales dashboard.

Revenue only counts orders that are paid and not cancelled
(status not 'obetald' or 'avbruten').
"""

from datetime import date, timedelta

PAID = "o.status NOT IN ('obetald', 'avbruten')"


def _period_filter(include_demo: bool) -> str:
    return "" if include_demo else "AND o.is_demo = 0"


def kpis(db, start: str, end: str, include_demo: bool) -> dict:
    row = db.execute(f"""
        SELECT COUNT(*)                         AS orders,
               COALESCE(SUM(o.total_ore), 0)    AS revenue,
               COALESCE(AVG(o.total_ore), 0)    AS avg_order,
               COALESCE((SELECT SUM(oi.quantity) FROM order_items oi
                         JOIN orders o2 ON o2.id = oi.order_id
                         WHERE o2.status NOT IN ('obetald', 'avbruten')
                           AND DATE(o2.created_at) BETWEEN ? AND ?
                           {"" if include_demo else "AND o2.is_demo = 0"}), 0) AS units
        FROM orders o
        WHERE {PAID} AND DATE(o.created_at) BETWEEN ? AND ? {_period_filter(include_demo)}
    """, (start, end, start, end)).fetchone()
    result = dict(row)
    result["avg_order"] = round(result["avg_order"] / 100) * 100    # whole kronor
    return result


def daily_revenue(db, start: date, end: date, include_demo: bool) -> list[dict]:
    rows = db.execute(f"""
        SELECT DATE(o.created_at) AS day, SUM(o.total_ore) AS revenue, COUNT(*) AS orders
        FROM orders o
        WHERE {PAID} AND DATE(o.created_at) BETWEEN ? AND ? {_period_filter(include_demo)}
        GROUP BY day
    """, (start.isoformat(), end.isoformat())).fetchall()
    by_day = {r["day"]: r for r in rows}
    # Fill in days without sales with 0, so the chart has no gaps
    result, day = [], start
    while day <= end:
        r = by_day.get(day.isoformat())
        result.append({"day": day.isoformat(),
                       "revenue": r["revenue"] if r else 0,
                       "orders": r["orders"] if r else 0})
        day += timedelta(days=1)
    return result


def top_products(db, start: str, end: str, include_demo: bool, limit: int = 8) -> list[dict]:
    return [dict(r) for r in db.execute(f"""
        SELECT oi.product_id, oi.product_name AS name,
               SUM(oi.quantity) AS units,
               SUM(oi.quantity * oi.unit_price_ore) AS revenue
        FROM order_items oi
        JOIN orders o ON o.id = oi.order_id
        WHERE {PAID} AND DATE(o.created_at) BETWEEN ? AND ? {_period_filter(include_demo)}
        GROUP BY oi.product_id
        ORDER BY revenue DESC
        LIMIT ?
    """, (start, end, limit))]


def revenue_by_category(db, start: str, end: str, include_demo: bool) -> list[dict]:
    return [dict(r) for r in db.execute(f"""
        SELECT p.category, SUM(oi.quantity * oi.unit_price_ore) AS revenue, SUM(oi.quantity) AS units
        FROM order_items oi
        JOIN orders o   ON o.id = oi.order_id
        JOIN products p ON p.id = oi.product_id
        WHERE {PAID} AND DATE(o.created_at) BETWEEN ? AND ? {_period_filter(include_demo)}
        GROUP BY p.category
        ORDER BY revenue DESC
    """, (start, end))]


def low_stock(db, threshold: int = 5) -> list[dict]:
    return [dict(r) for r in db.execute(
        "SELECT id, name, stock FROM products WHERE active = 1 AND stock <= ? ORDER BY stock, name",
        (threshold,))]


def orders_to_handle(db, include_demo: bool) -> int:
    return db.execute(
        f"SELECT COUNT(*) FROM orders o WHERE o.status IN ('ny', 'packas') {_period_filter(include_demo)}"
    ).fetchone()[0]


def dashboard(db, days: int, include_demo: bool) -> dict:
    end = date.today()
    start = end - timedelta(days=days - 1)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    s, e = start.isoformat(), end.isoformat()

    current = kpis(db, s, e, include_demo)
    previous = kpis(db, prev_start.isoformat(), prev_end.isoformat(), include_demo)

    def change(key):
        """Percent change against the previous period of the same length."""
        before = previous[key]
        return None if not before else round(100 * (current[key] - before) / before)

    return {
        "days": days,
        "start": s,
        "end": e,
        "kpis": current,
        "changes": {key: change(key) for key in ("revenue", "orders", "avg_order", "units")},
        "daily": daily_revenue(db, start, end, include_demo),
        "top_products": top_products(db, s, e, include_demo),
        "categories": revenue_by_category(db, s, e, include_demo),
        "low_stock": low_stock(db),
        "to_handle": orders_to_handle(db, include_demo),
    }
