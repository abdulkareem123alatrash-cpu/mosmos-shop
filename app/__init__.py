"""
MOSMOS SHOP – a full-stack web shop built with Flask and SQLite.

The "application factory" below builds the app. Tests use it to create
an app with its own temporary database.
"""

import os
import re
import secrets
from pathlib import Path

from flask import Flask, abort, request, session

from . import db


def format_kr(ore: int) -> str:
    """24900 -> '249 kr', 24950 -> '249,50 kr' (Swedish format)."""
    kronor, rest = divmod(int(ore), 100)
    whole = f"{kronor:,}".replace(",", "\u00a0")      # non-breaking space as thousands separator
    return f"{whole} kr" if rest == 0 else f"{whole},{rest:02d} kr"


_SIZE_RE = re.compile(r"^\s*(?:(\d+)\s*[x×]\s*)?(\d+(?:[.,]\d+)?)\s*(ml|cl|dl|l|g|kg)\s*$", re.IGNORECASE)
_TO_BASE = {"ml": (0.001, "l"), "cl": (0.01, "l"), "dl": (0.1, "l"), "l": (1, "l"),
            "g": (0.001, "kg"), "kg": (1, "kg")}


def unit_price(price_ore: int, size: str) -> str:
    """Comparison price (jämförpris) from the size text:
    249 kr for '50 ml' -> '4 980 kr/l', 349 kr for '9 x 1 g' -> '38 778 kr/kg'.
    Returns '' when the size cannot be read."""
    match = _SIZE_RE.match(size or "")
    if not match:
        return ""
    count = int(match.group(1) or 1)
    amount = float(match.group(2).replace(",", ".")) * count
    factor, unit = _TO_BASE[match.group(3).lower()]
    base_amount = amount * factor
    if base_amount <= 0:
        return ""
    per_unit_kr = round(price_ore / 100 / base_amount)
    return f"{per_unit_kr:,}".replace(",", "\u00a0") + f" kr/{unit}"


def format_kr_input(ore: int) -> str:
    """For form fields: 24900 -> '249', 24950 -> '249,50'."""
    kronor, rest = divmod(int(ore), 100)
    return str(kronor) if rest == 0 else f"{kronor},{rest:02d}"


def load_secret_key(instance_path: Path) -> str:
    """Use SECRET_KEY from the environment, or create one and keep it in instance/."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    key_file = instance_path / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    return key_file.read_text().strip()


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    instance = Path(app.instance_path)
    instance.mkdir(parents=True, exist_ok=True)

    app.config.update(
        SHOP_NAME="MOSMOS SHOP",
        DATABASE=str(instance / "mosmos.db"),
        UPLOAD_FOLDER=str(instance / "uploads"),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,      # uploads up to 5 MB
        FREE_SHIPPING_FROM_ORE=49900,            # free shipping from 499 kr
        SHIPPING_ORE=4900,                       # otherwise 49 kr
        # "test" = no real payment is taken. "stripe" = real payments through Stripe Checkout.
        PAYMENT_PROVIDER=os.environ.get("PAYMENT_PROVIDER", "test"),
        STRIPE_SECRET_KEY=os.environ.get("STRIPE_SECRET_KEY", ""),
        STRIPE_WEBHOOK_SECRET=os.environ.get("STRIPE_WEBHOOK_SECRET", ""),
        # E-mail. Without MAIL_SERVER the mails are saved in instance/outbox/ instead.
        MAIL_SERVER=os.environ.get("MAIL_SERVER", ""),
        MAIL_PORT=int(os.environ.get("MAIL_PORT", "587")),
        MAIL_USERNAME=os.environ.get("MAIL_USERNAME", ""),
        MAIL_PASSWORD=os.environ.get("MAIL_PASSWORD", ""),
        MAIL_FROM=os.environ.get("MAIL_FROM", "MOSMOS <order@example.com>"),
        MAIL_REPLY_TO=os.environ.get("MAIL_REPLY_TO", ""),
        SHOP_OWNER_EMAIL=os.environ.get("SHOP_OWNER_EMAIL", ""),
        COMPANY={
            "name": os.environ.get("COMPANY_NAME", "[FYLL I: Företagsnamn]"),
            "org_nr": os.environ.get("COMPANY_ORG_NR", "[FYLL I]"),
            "address": os.environ.get("COMPANY_ADDRESS", "[FYLL I: adress]"),
        },
        # Cookies are only sent over HTTPS when the shop runs in production
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("FLASK_ENV_PRODUCTION") == "1",
    )
    # Is the shop open for orders? "0" = catalogue mode: customers can browse,
    # but the cart and checkout are closed.
    app.config["SHOP_OPEN"] = os.environ.get("SHOP_OPEN", "1") == "1"
    app.config["PRODUCTION"] = os.environ.get("FLASK_ENV_PRODUCTION") == "1"
    if test_config:
        app.config.update(test_config)
    # Safety: on the real internet, the shop can only take orders when real
    # payments are fully set up (Stripe key and webhook secret)
    payments_ready = (app.config["PAYMENT_PROVIDER"] == "stripe"
                      and app.config["STRIPE_SECRET_KEY"] and app.config["STRIPE_WEBHOOK_SECRET"])
    if app.config["PRODUCTION"] and not payments_ready:
        app.config["SHOP_OPEN"] = False
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = load_secret_key(instance)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    app.add_template_filter(format_kr, "kr")
    app.add_template_filter(format_kr_input, "kr_input")
    app.add_template_global(unit_price, "unit_price")

    # ---------- CSRF protection ----------
    # Every form carries a secret token; a POST without the right token is refused.
    # This stops other websites from submitting forms in a visitor's name.
    def csrf_token() -> str:
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        return session["csrf_token"]

    @app.before_request
    def check_csrf():
        # Stripe's webhook is protected by Stripe's own signature instead
        if request.method == "POST" and request.endpoint != "payments.stripe_webhook":
            sent = request.form.get("csrf_token", "")
            if not sent or not secrets.compare_digest(sent, session.get("csrf_token", "")):
                abort(400, "Formuläret har gått ut. Ladda om sidan och försök igen.")

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.context_processor
    def template_helpers():
        cart = session.get("cart", {})
        try:
            nav_categories = [r[0] for r in db.get_db().execute(
                "SELECT DISTINCT category FROM products WHERE active = 1 ORDER BY category")]
        except Exception:      # e.g. before the database has been created
            nav_categories = []
        return {
            "nav_categories": nav_categories,
            "csrf_token": csrf_token,
            "cart_count": sum(cart.values()),
            "shop_name": app.config["SHOP_NAME"],
            "test_payments": app.config["PAYMENT_PROVIDER"] == "test",
            "shop_open": app.config["SHOP_OPEN"],
        }

    from . import admin, pages, payments, shop
    app.register_blueprint(shop.bp)
    app.register_blueprint(payments.bp)
    app.register_blueprint(pages.bp)
    app.register_blueprint(admin.bp)

    return app
