"""
Tests for payments and e-mails. Stripe is simulated, so no real
money or network is involved.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest
import stripe

from .conftest import GOOD_CHECKOUT, query


def outbox(app) -> list[str]:
    folder = Path(app.instance_path) / "outbox"
    return sorted(p.read_text(encoding="utf-8", errors="replace") for p in folder.glob("*.eml")) if folder.exists() else []


@pytest.fixture
def stripe_app(app, monkeypatch, tmp_path):
    """The shop set up for Stripe, with Stripe itself replaced by a fake."""
    app.config.update(PAYMENT_PROVIDER="stripe", STRIPE_SECRET_KEY="sk_test_fake",
                      STRIPE_WEBHOOK_SECRET="whsec_fake", SHOP_OWNER_EMAIL="agare@example.com")
    app.instance_path = str(tmp_path / "instance")
    created = {}

    def fake_create(**kwargs):
        created.update(kwargs)
        return SimpleNamespace(id="cs_test_123", url="https://checkout.stripe.com/pay/cs_test_123")

    monkeypatch.setattr(stripe.checkout.Session, "create", fake_create)
    monkeypatch.setattr(stripe.checkout.Session, "expire", lambda session_id: None)
    app.stripe_created = created
    return app


def send_webhook(client, monkeypatch, event_type, order_id, payment_status="paid", valid=True):
    def fake_construct(payload, signature, secret):
        if not valid:
            raise stripe.SignatureVerificationError("bad signature", signature)
        return {"type": event_type, "data": {"object": {
            "id": "cs_test_123", "payment_intent": "pi_test_456",
            "payment_status": payment_status, "metadata": {"order_id": str(order_id)}}}}
    monkeypatch.setattr(stripe.Webhook, "construct_event", fake_construct)
    # No CSRF token: Stripe can't send one, the signature protects this endpoint instead
    return client.post("/betalning/stripe-webhook", data=b"{}",
                       headers={"Stripe-Signature": "t=1,v1=fake"})


# ---------- Test mode ----------

def test_test_mode_sends_confirmation_email(app, client, post, tmp_path):
    app.instance_path = str(tmp_path / "instance")
    app.config["SHOP_OWNER_EMAIL"] = "agare@example.com"
    post("/varukorg/lagg-till/1", {"antal": "2"})
    post("/kassa", GOOD_CHECKOUT)
    mails = outbox(app)
    assert len(mails) == 2                                   # customer + shop owner
    customer = next(m for m in mails if "To: test@example.com" in m)
    assert "Orderbekr" in customer and "ngerr" in customer   # confirmation with withdrawal info
    assert "moms" in customer


def test_vat_calculation():
    from app.mail import vat_included
    assert vat_included(12500) == 2500       # 125 kr incl. 25 % VAT -> 25 kr VAT


# ---------- Stripe ----------

def test_stripe_checkout_redirects_to_stripe(stripe_app, client, post):
    post("/varukorg/lagg-till/1", {"antal": "2"})          # 2 x 249 kr + 49 kr shipping
    response = post("/kassa", GOOD_CHECKOUT)
    assert response.location == "https://checkout.stripe.com/pay/cs_test_123"

    order = query(stripe_app, "SELECT * FROM orders")[0]
    assert order["status"] == "obetald"                     # not paid until Stripe confirms
    assert order["payment_ref"] == "cs_test_123"

    created = stripe_app.stripe_created
    assert created["line_items"][0]["price_data"]["unit_amount"] == 24900
    assert created["line_items"][0]["price_data"]["currency"] == "sek"
    assert created["line_items"][-1]["price_data"]["product_data"]["name"] == "Frakt"
    assert created["metadata"]["order_id"] == str(order["id"])
    assert outbox(stripe_app) == []                         # no confirmation before payment


def test_webhook_marks_order_paid_and_sends_email_once(stripe_app, client, post, monkeypatch):
    post("/varukorg/lagg-till/1")
    post("/kassa", GOOD_CHECKOUT)
    assert send_webhook(client, monkeypatch, "checkout.session.completed", 1).status_code == 200
    send_webhook(client, monkeypatch, "checkout.session.completed", 1)   # Stripe may resend

    order = query(stripe_app, "SELECT * FROM orders")[0]
    assert order["status"] == "ny"
    assert order["payment_ref"] == "pi_test_456"
    assert len(outbox(stripe_app)) == 2                     # sent once, not twice


def test_pending_async_payment_waits(stripe_app, client, post, monkeypatch):
    post("/varukorg/lagg-till/1")
    post("/kassa", GOOD_CHECKOUT)
    send_webhook(client, monkeypatch, "checkout.session.completed", 1, payment_status="unpaid")
    assert query(stripe_app, "SELECT status FROM orders")[0][0] == "obetald"
    send_webhook(client, monkeypatch, "checkout.session.async_payment_succeeded", 1)
    assert query(stripe_app, "SELECT status FROM orders")[0][0] == "ny"


def test_expired_payment_releases_stock(stripe_app, client, post, monkeypatch):
    stock = query(stripe_app, "SELECT stock FROM products WHERE id = 1")[0][0]
    post("/varukorg/lagg-till/1", {"antal": "3"})
    post("/kassa", GOOD_CHECKOUT)
    assert query(stripe_app, "SELECT stock FROM products WHERE id = 1")[0][0] == stock - 3
    send_webhook(client, monkeypatch, "checkout.session.expired", 1)
    assert query(stripe_app, "SELECT status FROM orders")[0][0] == "avbruten"
    assert query(stripe_app, "SELECT stock FROM products WHERE id = 1")[0][0] == stock


def test_paid_order_is_never_cancelled_by_a_late_expiry(stripe_app, client, post, monkeypatch):
    post("/varukorg/lagg-till/1")
    post("/kassa", GOOD_CHECKOUT)
    send_webhook(client, monkeypatch, "checkout.session.completed", 1)
    send_webhook(client, monkeypatch, "checkout.session.expired", 1)
    assert query(stripe_app, "SELECT status FROM orders")[0][0] == "ny"


def test_fake_webhook_is_rejected(stripe_app, client, post, monkeypatch):
    post("/varukorg/lagg-till/1")
    post("/kassa", GOOD_CHECKOUT)
    response = send_webhook(client, monkeypatch, "checkout.session.completed", 1, valid=False)
    assert response.status_code == 400
    assert query(stripe_app, "SELECT status FROM orders")[0][0] == "obetald"


def test_cancel_puts_items_back_in_cart(stripe_app, client, post):
    stock = query(stripe_app, "SELECT stock FROM products WHERE id = 1")[0][0]
    post("/varukorg/lagg-till/1", {"antal": "2"})
    post("/kassa", GOOD_CHECKOUT)
    response = client.get("/betalning/avbruten/1")
    assert response.location.endswith("/varukorg")
    with client.session_transaction() as session:
        assert session["cart"]["1"] == 2
    assert query(stripe_app, "SELECT status FROM orders")[0][0] == "avbruten"
    assert query(stripe_app, "SELECT stock FROM products WHERE id = 1")[0][0] == stock


def test_stripe_error_gives_cart_back(stripe_app, client, post, monkeypatch):
    def broken(**kwargs):
        raise stripe.APIConnectionError("Stripe is down")
    monkeypatch.setattr(stripe.checkout.Session, "create", broken)
    post("/varukorg/lagg-till/1")
    response = post("/kassa", GOOD_CHECKOUT)
    assert response.location.endswith("/varukorg")
    assert query(stripe_app, "SELECT status FROM orders")[0][0] == "avbruten"
    with client.session_transaction() as session:
        assert session["cart"]["1"] == 1


def test_production_opens_only_with_stripe_fully_set_up(tmp_path, monkeypatch):
    from app import create_app
    monkeypatch.setenv("FLASK_ENV_PRODUCTION", "1")
    monkeypatch.setenv("SHOP_OPEN", "1")
    base = {"SECRET_KEY": "x", "DATABASE": str(tmp_path / "db"), "UPLOAD_FOLDER": str(tmp_path / "up")}

    monkeypatch.setenv("PAYMENT_PROVIDER", "stripe")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_x")
    assert create_app(base).config["SHOP_OPEN"] is False     # webhook secret missing

    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_x")
    assert create_app(base).config["SHOP_OPEN"] is True
