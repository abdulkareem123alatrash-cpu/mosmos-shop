"""
Order status changes that are shared by the shop, the payment step and admin.
"""

from flask import current_app

from .mail import send_order_emails


def mark_paid(db, order_id: int, payment_method: str, payment_ref: str | None) -> bool:
    """Mark an unpaid order as paid and send the confirmation e-mails.

    Safe to call more than once for the same order (payment providers can
    send the same message twice): only the first call changes anything.
    Returns True if the order was marked as paid now."""
    updated = db.execute(
        """UPDATE orders SET status = 'ny', payment_method = ?, payment_ref = COALESCE(?, payment_ref)
           WHERE id = ? AND status = 'obetald'""",
        (payment_method, payment_ref, order_id),
    ).rowcount
    db.commit()
    if not updated:
        return False

    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
    send_order_emails(order, items)
    current_app.logger.info("Order %s paid (%s)", order_id, payment_method)
    return True


def cancel_unpaid(db, order_id: int) -> list:
    """Cancel an order that was never paid and put the items back in stock.
    Returns the order lines, so the cart can be filled again. Does nothing
    (returns []) if the order is already paid or cancelled."""
    updated = db.execute(
        "UPDATE orders SET status = 'avbruten' WHERE id = ? AND status = 'obetald'", (order_id,)
    ).rowcount
    if not updated:
        db.commit()
        return []
    items = db.execute("SELECT product_id, quantity FROM order_items WHERE order_id = ?",
                       (order_id,)).fetchall()
    for item in items:
        db.execute("UPDATE products SET stock = stock + ? WHERE id = ?",
                   (item["quantity"], item["product_id"]))
    db.commit()
    return items
