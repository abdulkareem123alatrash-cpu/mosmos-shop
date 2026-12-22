"""The customer-facing shop: product list, product page, cart and checkout."""

import re
from datetime import datetime
from pathlib import Path

from flask import (Blueprint, Response, abort, current_app, flash, redirect,
                   render_template, request, send_from_directory, session, url_for)

from .db import get_db
from .images import placeholder_svg
from .orders import cancel_unpaid
from .payments import PaymentError, start_payment

bp = Blueprint("shop", __name__)

CLOSED_MESSAGE = "Webbshopen öppnar snart! Just nu kan du titta på sortimentet."
SHOP_PAGES = {"shop.cart", "shop.add_to_cart", "shop.update_cart", "shop.undo_cart", "shop.checkout"}


@bp.before_request
def catalogue_mode():
    """In catalogue mode the cart and checkout are closed."""
    if not current_app.config["SHOP_OPEN"] and request.endpoint in SHOP_PAGES:
        flash(CLOSED_MESSAGE, "error")
        return redirect(url_for("shop.index"))

SORT_OPTIONS = {
    "popular":    ("Populärast", "sold DESC, p.name"),
    "newest":     ("Nyast", "p.created_at DESC, p.id DESC"),
    "price_asc":  ("Pris: lägst först", "p.price_ore ASC"),
    "price_desc": ("Pris: högst först", "p.price_ore DESC"),
    "name":       ("Namn A–Ö", "p.name"),
}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
POSTAL_RE = re.compile(r"^\d{3}\s?\d{2}$")


# ---------- Product list with search, filter and sort ----------

def parse_kr(value: str | None) -> int | None:
    """'199' -> 19900 öre. Empty or invalid -> None."""
    try:
        return int(float(value.replace(",", "."))) * 100 if value else None
    except ValueError:
        return None


@bp.route("/")
def index():
    db = get_db()
    q = request.args.get("q", "").strip()
    category = request.args.get("kategori", "")
    sort = request.args.get("sortera", "popular")
    min_ore = parse_kr(request.args.get("min"))
    max_ore = parse_kr(request.args.get("max"))
    if sort not in SORT_OPTIONS:
        sort = "popular"

    # Build the WHERE clause from the filters. Values are passed as
    # parameters (?), never pasted into the SQL – that prevents SQL injection.
    where, params = ["p.active = 1"], []
    if q:
        where.append("(p.name LIKE ? OR p.description LIKE ? OR p.category LIKE ?)")
        params += [f"%{q}%"] * 3
    if category:
        where.append("p.category = ?")
        params.append(category)
    if min_ore is not None:
        where.append("p.price_ore >= ?")
        params.append(min_ore)
    if max_ore is not None:
        where.append("p.price_ore <= ?")
        params.append(max_ore)

    products = db.execute(f"""
        SELECT p.*, COALESCE(SUM(CASE WHEN o.status != 'avbruten' THEN oi.quantity END), 0) AS sold
        FROM products p
        LEFT JOIN order_items oi ON oi.product_id = p.id
        LEFT JOIN orders o       ON o.id = oi.order_id
        WHERE {" AND ".join(where)}
        GROUP BY p.id
        ORDER BY {SORT_OPTIONS[sort][1]}
    """, params).fetchall()

    categories = [r["category"] for r in db.execute(
        "SELECT DISTINCT category FROM products WHERE active = 1 ORDER BY category")]

    # For the start page: one product picture per category, and three for the hero
    category_tiles = db.execute("""
        SELECT category, MIN(id) AS product_id, COUNT(*) AS n
        FROM products WHERE active = 1
        GROUP BY category ORDER BY category
    """).fetchall()
    hero_products = db.execute("""
        SELECT * FROM products WHERE active = 1
        ORDER BY (image_filename IS NULL), (shape = 'perfume') DESC, (shape = 'jar') DESC, id
        LIMIT 3
    """).fetchall()

    return render_template("shop/index.html", products=products, categories=categories,
                           category_tiles=category_tiles, hero_products=hero_products,
                           q=q, category=category, sort=sort, sort_options=SORT_OPTIONS,
                           min_kr=request.args.get("min", ""), max_kr=request.args.get("max", ""))


@bp.route("/produkt/<int:product_id>")
def product(product_id):
    p = get_db().execute("SELECT * FROM products WHERE id = ? AND active = 1", (product_id,)).fetchone()
    if p is None:
        abort(404)
    related = get_db().execute(
        "SELECT * FROM products WHERE category = ? AND id != ? AND active = 1 ORDER BY RANDOM() LIMIT 4",
        (p["category"], p["id"])).fetchall()
    return render_template("shop/product.html", p=p, related=related)


@bp.route("/bild/<int:product_id>")
def product_image(product_id):
    p = get_db().execute("SELECT image_filename, shape, color FROM products WHERE id = ?",
                         (product_id,)).fetchone()
    if p is None:
        abort(404)
    if p["image_filename"]:
        return send_from_directory(current_app.config["UPLOAD_FOLDER"], Path(p["image_filename"]).name,
                                   max_age=3600)
    transparent = request.args.get("transparent") == "1"
    return Response(placeholder_svg(p["shape"], p["color"], transparent), mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=3600"})


# ---------- Cart (kept in the visitor's session cookie) ----------

def safe_next(url: str | None) -> str | None:
    """Only allow redirects to pages on this site (stops "open redirect" tricks)."""
    if url and url.startswith("/") and not url.startswith("//") and "\\" not in url:
        return url
    return None


def cart_contents():
    """Return (lines, subtotal, shipping, total) for the current cart.
    Prices always come from the database, never from the browser."""
    cart = session.get("cart", {})
    if not cart:
        return [], 0, 0, 0
    ids = [int(i) for i in cart]
    rows = get_db().execute(
        f"SELECT * FROM products WHERE active = 1 AND id IN ({','.join('?' * len(ids))})", ids
    ).fetchall()
    lines = []
    for p in rows:
        qty = min(cart[str(p["id"])], p["stock"])
        if qty > 0:
            lines.append({"product": p, "quantity": qty, "line_total": qty * p["price_ore"]})
    subtotal = sum(line["line_total"] for line in lines)
    free_from = current_app.config["FREE_SHIPPING_FROM_ORE"]
    shipping = 0 if subtotal == 0 or subtotal >= free_from else current_app.config["SHIPPING_ORE"]
    return lines, subtotal, shipping, subtotal + shipping


@bp.route("/varukorg")
def cart():
    lines, subtotal, shipping, total = cart_contents()
    free_from = current_app.config["FREE_SHIPPING_FROM_ORE"]
    left_for_free = max(0, free_from - subtotal)
    progress = min(100, round(100 * subtotal / free_from))

    # Right after a product was removed: offer to undo it
    removed = None
    if session.pop("show_removed", False) and session.get("undo", {}).get("kind") == "remove":
        row = get_db().execute("SELECT name FROM products WHERE id = ?", (session["undo"]["id"],)).fetchone()
        removed = row["name"] if row else None

    return render_template("shop/cart.html", lines=lines, subtotal=subtotal, shipping=shipping,
                           total=total, left_for_free=left_for_free, progress=progress, removed=removed)


@bp.post("/varukorg/lagg-till/<int:product_id>")
def add_to_cart(product_id):
    p = get_db().execute("SELECT * FROM products WHERE id = ? AND active = 1", (product_id,)).fetchone()
    if p is None:
        abort(404)
    try:
        quantity = max(1, min(int(request.form.get("antal", 1)), 99))
    except ValueError:
        quantity = 1
    cart = session.get("cart", {})
    old_qty = cart.get(str(product_id), 0)
    new_qty = min(old_qty + quantity, p["stock"], 99)
    if old_qty + quantity > p["stock"]:
        flash(f"Tyvärr finns bara {p['stock']} st av {p['name']} i lager.", "error")
    if new_qty > 0:
        cart[str(product_id)] = new_qty
    session["cart"] = cart

    added = new_qty - old_qty
    if added > 0:
        # Remember what was just added: the page shows the "added to cart" panel,
        # and "Ångra" can take exactly this back.
        session["undo"] = {"kind": "add", "id": product_id, "qty": added}
        session["show_added"] = True
    return redirect(safe_next(request.form.get("next")) or url_for("shop.product", product_id=product_id))


@bp.post("/varukorg/uppdatera/<int:product_id>")
def update_cart(product_id):
    cart = session.get("cart", {})
    old_qty = cart.get(str(product_id), 0)
    try:
        quantity = int(request.form.get("antal", 0))
    except ValueError:
        quantity = old_qty
    if quantity <= 0:
        cart.pop(str(product_id), None)
        if old_qty:
            session["undo"] = {"kind": "remove", "id": product_id, "qty": old_qty}
            session["show_removed"] = True
    else:
        stock = get_db().execute("SELECT stock FROM products WHERE id = ?", (product_id,)).fetchone()
        limit = min(99, stock["stock"]) if stock else 0
        if quantity > limit:
            flash(f"Det finns bara {limit} st i lager.", "error")
        cart[str(product_id)] = min(quantity, limit)
    session["cart"] = cart
    return redirect(url_for("shop.cart"))


@bp.post("/varukorg/angra")
def undo_cart():
    """Undo the last add or remove in the cart."""
    undo = session.pop("undo", None)
    session.pop("show_added", None)
    if undo:
        cart = session.get("cart", {})
        key = str(undo["id"])
        name_row = get_db().execute("SELECT name, stock FROM products WHERE id = ?", (undo["id"],)).fetchone()
        name = name_row["name"] if name_row else "Varan"
        if undo["kind"] == "add":
            left = cart.get(key, 0) - undo["qty"]
            if left > 0:
                cart[key] = left
            else:
                cart.pop(key, None)
            flash(f"Ångrat: {name} togs bort ur varukorgen.", "success")
        else:
            cart[key] = min(cart.get(key, 0) + undo["qty"], name_row["stock"] if name_row else 0)
            if cart[key] <= 0:
                cart.pop(key)
            flash(f"{name} är tillbaka i varukorgen.", "success")
        session["cart"] = cart
    return redirect(safe_next(request.form.get("next")) or url_for("shop.cart"))


@bp.app_context_processor
def added_panel():
    """Data for the panel that opens after "Lägg i varukorgen"."""
    if not session.pop("show_added", False):
        return {"added": None}
    undo = session.get("undo") or {}
    lines, subtotal, _shipping, _total = cart_contents()
    line = next((l for l in lines if l["product"]["id"] == undo.get("id")), None)
    if line is None:
        return {"added": None}
    free_from = current_app.config["FREE_SHIPPING_FROM_ORE"]
    return {"added": {
        "product": line["product"],
        "qty": undo.get("qty", 1),
        "subtotal": subtotal,
        "count": sum(l["quantity"] for l in lines),
        "left_for_free": max(0, free_from - subtotal),
        "progress": min(100, round(100 * subtotal / free_from)),
    }}


# ---------- Checkout ----------

def validate_checkout(form) -> tuple[dict, list[str]]:
    data = {key: form.get(key, "").strip() for key in
            ("customer_name", "email", "phone", "address", "postal_code", "city")}
    errors = []
    if len(data["customer_name"]) < 2:
        errors.append("Fyll i ditt namn.")
    if not EMAIL_RE.match(data["email"]):
        errors.append("Fyll i en giltig e-postadress.")
    if len(data["address"]) < 3:
        errors.append("Fyll i din adress.")
    if not POSTAL_RE.match(data["postal_code"]):
        errors.append("Postnumret ska ha fem siffror, t.ex. 123 45.")
    else:
        digits = data["postal_code"].replace(" ", "")
        data["postal_code"] = f"{digits[:3]} {digits[3:]}"      # always "123 45"
    if len(data["city"]) < 2:
        errors.append("Fyll i ort.")
    if form.get("accept_terms") != "yes":
        errors.append("Du behöver godkänna köpvillkoren och integritetspolicyn.")
    return data, errors


@bp.route("/kassa", methods=["GET", "POST"])
def checkout():
    lines, subtotal, shipping, total = cart_contents()
    if not lines:
        flash("Din varukorg är tom.", "error")
        return redirect(url_for("shop.index"))

    if request.method == "GET":
        return render_template("shop/checkout.html", lines=lines, subtotal=subtotal,
                               shipping=shipping, total=total, form={}, errors=[])

    data, errors = validate_checkout(request.form)
    if errors:
        return render_template("shop/checkout.html", lines=lines, subtotal=subtotal,
                               shipping=shipping, total=total, form=data, errors=errors), 400

    db = get_db()
    try:
        # One transaction: either the whole order is saved and the stock is
        # reduced, or nothing happens at all.
        cur = db.execute(
            """INSERT INTO orders (customer_name, email, phone, address, postal_code, city,
                                   subtotal_ore, shipping_ore, total_ore, accepted_terms_at)
               VALUES (:customer_name, :email, :phone, :address, :postal_code, :city,
                       :subtotal, :shipping, :total, :accepted)""",
            {**data, "subtotal": subtotal, "shipping": shipping, "total": total,
             "accepted": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
        )
        order_id = cur.lastrowid
        for line in lines:
            p = line["product"]
            # Only reduces stock if enough is left – protects against two
            # customers buying the last item at the same time.
            updated = db.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                (line["quantity"], p["id"], line["quantity"])).rowcount
            if updated == 0:
                raise ValueError(f"{p['name']} tog slut medan du handlade.")
            db.execute(
                """INSERT INTO order_items (order_id, product_id, product_name, unit_price_ore, quantity)
                   VALUES (?, ?, ?, ?, ?)""",
                (order_id, p["id"], p["name"], p["price_ore"], line["quantity"]))
        db.commit()
    except ValueError as error:
        db.rollback()
        flash(str(error), "error")
        return redirect(url_for("shop.cart"))

    session["cart"] = {}
    session["my_orders"] = session.get("my_orders", [])[-9:] + [order_id]

    try:
        return redirect(start_payment(db, order_id, total))
    except PaymentError:
        # Release the stock and give the customer their cart back
        items = cancel_unpaid(db, order_id)
        session["cart"] = {str(i["product_id"]): i["quantity"] for i in items}
        flash("Betalningen kunde inte startas just nu. Inga pengar har dragits, "
              "och dina varor ligger kvar i varukorgen. Försök igen om en stund.", "error")
        return redirect(url_for("shop.cart"))


@bp.route("/order/<int:order_id>")
def order_done(order_id):
    # Only the visitor who placed the order may see it
    if order_id not in session.get("my_orders", []):
        abort(404)
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
    return render_template("shop/order_done.html", order=order, items=items)
