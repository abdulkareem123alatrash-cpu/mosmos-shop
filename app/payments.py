"""
The payment step, kept in one place so it can be swapped out.

  "test"  – no money is taken. The order is marked as paid at once.
            Only for development and testing.

To take real payments, add a provider here (for example Stripe Checkout
or Klarna Checkout). The customer then pays on the provider's own page,
so card details never pass through this server. The provider tells us
the payment succeeded through a "webhook", and only then is the order
marked as paid (status 'ny').
"""

from flask import current_app, url_for


class PaymentError(Exception):
    pass


def start_payment(db, order_id: int, total_ore: int) -> str:
    """Start the payment for an order. Returns the URL to send the customer to."""
    provider = current_app.config["PAYMENT_PROVIDER"]

    if provider == "test":
        db.execute(
            "UPDATE orders SET status = 'ny', payment_method = 'test', payment_ref = ? WHERE id = ?",
            (f"TEST-{order_id}", order_id),
        )
        db.commit()
        return url_for("shop.order_done", order_id=order_id)

    # A real provider is plugged in here, e.g.:
    # if provider == "stripe":
    #     return stripe_checkout(order_id, total_ore)
    raise PaymentError(f"Payment provider '{provider}' is not set up yet.")
