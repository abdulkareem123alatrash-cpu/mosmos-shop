"""Admin: login, products (with photo upload), orders and the sales dashboard."""

import functools
import time

from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash

from . import analytics
from .db import get_db
from .images import delete_upload, save_upload

bp = Blueprint("admin", __name__, url_prefix="/admin")

STATUSES = ["obetald", "ny", "packas", "skickad", "levererad", "avbruten"]
SHAPES = ["bottle", "jar", "dropper", "tube", "lipstick", "palette", "perfume"]

# Simple protection against password guessing: 5 failed tries -> 10 minutes wait
MAX_FAILED, LOCK_SECONDS = 5, 600
_failed_logins: dict[str, list[float]] = {}


# ---------- Login ----------

def login_required(view):
    @functools.wraps(view)
    def wrapped(**kwargs):
        if session.get("admin_id") is None:
            return redirect(url_for("admin.login", next=request.path))
        g.admin = get_db().execute("SELECT id, username FROM admins WHERE id = ?",
                                   (session["admin_id"],)).fetchone()
        if g.admin is None:
            session.clear()
            return redirect(url_for("admin.login"))
        return view(**kwargs)
    return wrapped


def _is_locked(ip: str) -> bool:
    now = time.time()
    recent = [t for t in _failed_logins.get(ip, []) if now - t < LOCK_SECONDS]
    _failed_logins[ip] = recent
    return len(recent) >= MAX_FAILED


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ip = request.remote_addr or "unknown"
        if _is_locked(ip):
            flash("För många misslyckade försök. Vänta 10 minuter och försök igen.", "error")
            return render_template("admin/login.html"), 429

        user = get_db().execute("SELECT * FROM admins WHERE username = ?",
                                (request.form.get("username", ""),)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            _failed_logins.pop(ip, None)
            next_url = request.args.get("next", "")
            session.clear()                      # new session on login (prevents session fixation)
            session["admin_id"] = user["id"]
            if next_url.startswith("/admin") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("admin.dashboard"))

        _failed_logins.setdefault(ip, []).append(time.time())
        flash("Fel användarnamn eller lösenord.", "error")
    return render_template("admin/login.html")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("shop.index"))


# ---------- Dashboard ----------

@bp.route("/")
@login_required
def home():
    return redirect(url_for("admin.dashboard"))


@bp.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    days = request.args.get("dagar", 30, type=int)
    if days not in (7, 30, 90, 365):
        days = 30
    has_demo = db.execute("SELECT EXISTS (SELECT 1 FROM orders WHERE is_demo = 1)").fetchone()[0]
    has_real = db.execute("SELECT EXISTS (SELECT 1 FROM orders WHERE is_demo = 0)").fetchone()[0]
    # Demo data is only shown when asked for, or when there are no real orders yet
    include_demo = bool(has_demo) and request.args.get("demo", "0" if has_real else "1") == "1"

    data = analytics.dashboard(db, days, include_demo)
    return render_template("admin/dashboard.html", d=data, has_demo=has_demo,
                           include_demo=include_demo)


# ---------- Products ----------

@bp.route("/produkter")
@login_required
def products():
    rows = get_db().execute("SELECT * FROM products ORDER BY active DESC, category, name").fetchall()
    return render_template("admin/products.html", products=rows)


def read_product_form(form) -> tuple[dict, list[str]]:
    data = {key: form.get(key, "").strip() for key in
            ("name", "category", "description", "ingredients", "size", "shape", "color")}
    errors = []
    if not data["name"]:
        errors.append("Namn saknas.")
    if not data["category"]:
        errors.append("Kategori saknas.")
    try:
        data["price_ore"] = round(float(form.get("price_kr", "").replace(",", ".")) * 100)
        if data["price_ore"] < 0:
            raise ValueError
    except ValueError:
        errors.append("Priset måste vara ett tal, t.ex. 249 eller 249,50.")
    try:
        data["stock"] = int(form.get("stock", ""))
        if data["stock"] < 0:
            raise ValueError
    except ValueError:
        errors.append("Lagersaldo måste vara ett heltal, 0 eller mer.")
    if data["shape"] not in SHAPES:
        data["shape"] = "bottle"
    if not (len(data["color"]) == 7 and data["color"].startswith("#")):
        data["color"] = "#d8a7b1"
    data["active"] = 1 if form.get("active") == "1" else 0
    return data, errors


@bp.route("/produkter/ny", methods=["GET", "POST"])
@bp.route("/produkter/<int:product_id>", methods=["GET", "POST"])
@login_required
def edit_product(product_id=None):
    db = get_db()
    product = None
    if product_id is not None:
        product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if product is None:
            abort(404)
    categories = [r[0] for r in db.execute("SELECT DISTINCT category FROM products ORDER BY 1")]

    if request.method == "POST":
        data, errors = read_product_form(request.form)
        image_name = product["image_filename"] if product else None

        upload = request.files.get("image")
        if upload and upload.filename:
            try:
                new_name = save_upload(upload)
                delete_upload(image_name)
                image_name = new_name
            except ValueError as error:
                errors.append(str(error))
        elif request.form.get("remove_image") == "1":
            delete_upload(image_name)
            image_name = None

        if errors:
            for error in errors:
                flash(error, "error")
            return render_template("admin/product_form.html", product=product, form=request.form,
                                   categories=categories, shapes=SHAPES), 400

        data["image_filename"] = image_name
        if product:
            db.execute("""UPDATE products SET name=:name, category=:category, description=:description,
                          ingredients=:ingredients, size=:size, price_ore=:price_ore, stock=:stock,
                          shape=:shape, color=:color, active=:active, image_filename=:image_filename
                          WHERE id=:id""", {**data, "id": product["id"]})
            flash(f"{data['name']} har sparats.", "success")
        else:
            db.execute("""INSERT INTO products (name, category, description, ingredients, size, price_ore,
                          stock, shape, color, active, image_filename)
                          VALUES (:name, :category, :description, :ingredients, :size, :price_ore,
                          :stock, :shape, :color, :active, :image_filename)""", data)
            flash(f"{data['name']} har lagts till.", "success")
        db.commit()
        return redirect(url_for("admin.products"))

    return render_template("admin/product_form.html", product=product, form=None,
                           categories=categories, shapes=SHAPES)


# ---------- Orders ----------

@bp.route("/ordrar")
@login_required
def orders():
    status = request.args.get("status", "")
    params, where = [], ""
    if status in STATUSES:
        where, params = "WHERE o.status = ?", [status]
    rows = get_db().execute(f"""
        SELECT o.*, (SELECT SUM(quantity) FROM order_items WHERE order_id = o.id) AS units
        FROM orders o {where}
        ORDER BY o.created_at DESC
        LIMIT 200
    """, params).fetchall()
    counts = {r["status"]: r["n"] for r in get_db().execute(
        "SELECT status, COUNT(*) AS n FROM orders GROUP BY status")}
    return render_template("admin/orders.html", orders=rows, status=status,
                           statuses=STATUSES, counts=counts)


@bp.route("/ordrar/<int:order_id>", methods=["GET", "POST"])
@login_required
def order_detail(order_id):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order is None:
        abort(404)

    if request.method == "POST":
        new_status = request.form.get("status")
        if new_status not in STATUSES:
            abort(400)
        old_status = order["status"]
        if new_status != old_status:
            # Cancelling puts the products back in stock; un-cancelling takes them again
            sign = 1 if new_status == "avbruten" else -1 if old_status == "avbruten" else 0
            if sign:
                for item in db.execute("SELECT product_id, quantity FROM order_items WHERE order_id = ?",
                                       (order_id,)):
                    db.execute("UPDATE products SET stock = MAX(0, stock + ?) WHERE id = ?",
                               (sign * item["quantity"], item["product_id"]))
            db.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
            db.commit()
            flash(f"Order #{order_id} har nu status: {new_status}.", "success")
        return redirect(url_for("admin.order_detail", order_id=order_id))

    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
    return render_template("admin/order_detail.html", order=order, items=items, statuses=STATUSES)
