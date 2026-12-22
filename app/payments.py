"""
The payment step.

  "test"   – no money is taken. The order is marked as paid at once.
             Only for development and testing.
  "stripe" – Stripe Checkout. The customer pays on Stripe's own secure page
             (card, Swish, Klarna – whatever is switched on in the Stripe
             Dashboard). Card details never pass through this server.

How a Stripe payment works:
  1. checkout() saves the order as 'obetald' and reserves the stock.
  2. start_payment() asks Stripe for a payment page and sends the customer there.
  3. Stripe calls our webhook when the payment is done -> the order becomes
     'ny' and the confirmation e-mail is sent. Only the webhook can mark an
     order as paid, because only Stripe's signed message proves it.
  4. If the customer cancels, or the page expires after 30 minutes, the order
     is cancelled and the stock is released again.
"""

import time

import stripe
from flask import Blueprint, abort, current_app, flash, redirect, request, session, url_for

from .db import get_db
from .orders import cancel_unpaid, mark_paid

bp = Blueprint("payments", __name__, url_prefix="/betalning")

PAYMENT_PAGE_MINUTES = 31   # Stripe allows 30 minutes to 24 hours


class PaymentError(Exception):
    pass


def start_payment(db, order_id: int, total_ore: int) -> str:
    """Start the payment for an order. Returns the URL to send the customer to."""
    provider = current_app.config["PAYMENT_PROVIDER"]

    if provider == "test":
        mark_paid(db, order_id, "test", f"TEST-{order_id}")
        return url_for("shop.order_done", order_id=order_id)

    if provider == "stripe":
        return _stripe_checkout(db, order_id)

    raise PaymentError(f"Payment provider '{provider}' is not set up.")


def _stripe_checkout(db, order_id: int) -> str:
    key = current_app.config.get("STRIPE_SECRET_KEY")
    if not key:
        raise PaymentError("STRIPE_SECRET_KEY is missing.")
    stripe.api_key = key

    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()

    # Prices are sent in öre, which is exactly what Stripe expects for SEK
    line_items = [{
        "quantity": item["quantity"],
        "price_data": {
            "currency": "sek",
            "unit_amount": item["unit_price_ore"],
            "product_data": {"name": item["product_name"]},
        },
    } for item in items]
    if order["shipping_ore"]:
        line_items.append({
            "quantity": 1,
            "price_data": {"currency": "sek", "unit_amount": order["shipping_ore"],
                           "product_data": {"name": "Frakt"}},
        })

    try:
        checkout = stripe.checkout.Session.create(
            mode="payment",
            line_items=line_items,
            customer_email=order["email"],
            client_reference_id=str(order_id),
            metadata={"order_id": str(order_id)},
            locale="sv",
            expires_at=int(time.time()) + PAYMENT_PAGE_MINUTES * 60,
            success_url=url_for("shop.order_done", order_id=order_id, _external=True) + "?betalning=klar",
            cancel_url=url_for("payments.cancelled", order_id=order_id, _external=True),
        )
    except stripe.StripeError as error:
        current_app.logger.exception("Stripe could not create a payment page")
        raise PaymentError(str(error)) from error

    db.execute("UPDATE orders SET payment_method = 'stripe', payment_ref = ? WHERE id = ?",
               (checkout.id, order_id))
    db.commit()
    return checkout.url


# ---------- The customer comes back without paying ----------

@bp.route("/avbruten/<int:order_id>")
def cancelled(order_id):
    if order_id not in session.get("my_orders", []):
        abort(404)
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()

    # Close the Stripe page so it can't be paid later by mistake
    if order and order["payment_method"] == "stripe" and order["status"] == "obetald" and order["payment_ref"]:
        try:
            stripe.api_key = current_app.config.get("STRIPE_SECRET_KEY")
            stripe.checkout.Session.expire(order["payment_ref"])
        except stripe.StripeError:
            current_app.logger.warning("Could not expire Stripe session for order %s", order_id)

    # Put the products back in stock, and back in the customer's cart
    items = cancel_unpaid(db, order_id)
    cart = session.get("cart", {})
    for item in items:
        key = str(item["product_id"])
        cart[key] = cart.get(key, 0) + item["quantity"]
    session["cart"] = cart

    flash("Betalningen avbröts. Dina varor ligger kvar i varukorgen.", "error")
    return redirect(url_for("shop.cart"))


# ---------- Stripe tells us what happened ----------

@bp.post("/stripe-webhook")
def stripe_webhook():
    secret = current_app.config.get("STRIPE_WEBHOOK_SECRET")
    if not secret:
        abort(404)
    try:
        # Checks Stripe's signature: a fake "payment succeeded" message is rejected here
        event = stripe.Webhook.construct_event(
            request.get_data(), request.headers.get("Stripe-Signature", ""), secret)
    except (ValueError, stripe.SignatureVerificationError):
        abort(400)

    kind = event["type"]
    data = event["data"]["object"]
    order_id = int((data.get("metadata") or {}).get("order_id") or data.get("client_reference_id") or 0)
    if not order_id:
        return "", 200

    db = get_db()
    if kind == "checkout.session.completed" and data.get("payment_status") == "paid":
        mark_paid(db, order_id, "stripe", data.get("payment_intent") or data.get("id"))
    elif kind == "checkout.session.async_payment_succeeded":
        mark_paid(db, order_id, "stripe", data.get("payment_intent") or data.get("id"))
    elif kind in ("checkout.session.expired", "checkout.session.async_payment_failed"):
        cancel_unpaid(db, order_id)
    return "", 200
