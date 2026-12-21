"""Tests for admin: login, products, image upload, orders and the dashboard."""

import io
import struct
import zlib

from app import admin as admin_module
from app import analytics
from app.db import get_db

from .conftest import GOOD_CHECKOUT, execute, query


def tiny_png() -> bytes:
    raw = b"\x00\xff\x00\x00"
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# ---------- Login ----------

def test_admin_requires_login(client):
    for url in ["/admin/dashboard", "/admin/produkter", "/admin/ordrar"]:
        response = client.get(url)
        assert response.status_code == 302
        assert "/admin/login" in response.location


def test_wrong_password(client, post):
    html = post("/admin/login", {"username": "admin", "password": "fel"}).get_data(as_text=True)
    assert "Fel användarnamn eller lösenord" in html


def test_login_works(admin):
    assert admin.get("/admin/dashboard").status_code == 200


def test_lockout_after_too_many_attempts(client, post):
    admin_module._failed_logins.clear()
    for _ in range(5):
        post("/admin/login", {"username": "admin", "password": "fel"})
    # Even the right password is refused while locked
    response = post("/admin/login", {"username": "admin", "password": "korrekt-losen"})
    assert response.status_code == 429
    admin_module._failed_logins.clear()


def test_passwords_are_hashed(app):
    stored = query(app, "SELECT password_hash FROM admins")[0][0]
    assert "korrekt-losen" not in stored


# ---------- Products ----------

def new_product(**overrides):
    data = {"name": "Ny ansiktsolja", "category": "Hudvård", "price_kr": "249,50", "stock": "12",
            "size": "30 ml", "description": "Test", "ingredients": "Aqua", "shape": "dropper",
            "color": "#aabbcc", "active": "1"}
    data.update(overrides)
    return data


def test_create_product(app, admin, post):
    response = post("/admin/produkter/ny", new_product())
    assert response.status_code == 302
    product = query(app, "SELECT * FROM products WHERE name = 'Ny ansiktsolja'")[0]
    assert product["price_ore"] == 24950
    assert product["stock"] == 12
    assert "Ny ansiktsolja" in admin.get("/").get_data(as_text=True)


def test_invalid_price_is_rejected(app, admin, post):
    response = post("/admin/produkter/ny", new_product(price_kr="gratis"))
    assert response.status_code == 400
    assert not query(app, "SELECT * FROM products WHERE name = 'Ny ansiktsolja'")


def test_upload_image(app, admin, post):
    data = new_product()
    data["image"] = (io.BytesIO(tiny_png()), "foto.png")
    post("/admin/produkter/1", data, content_type="multipart/form-data")
    filename = query(app, "SELECT image_filename FROM products WHERE id = 1")[0][0]
    assert filename.endswith(".png")
    response = admin.get("/bild/1")
    assert response.data.startswith(b"\x89PNG")


def test_upload_rejects_files_that_are_not_images(app, admin, post):
    data = new_product()
    data["image"] = (io.BytesIO(b"<script>alert(1)</script>"), "virus.png")
    response = post("/admin/produkter/1", data, content_type="multipart/form-data")
    assert response.status_code == 400
    assert query(app, "SELECT image_filename FROM products WHERE id = 1")[0][0] is None


# ---------- Orders ----------

def place_order(client, post, product_id=1, quantity=2):
    post(f"/varukorg/lagg-till/{product_id}", {"antal": str(quantity)})
    post("/kassa", GOOD_CHECKOUT)


def test_cancelling_an_order_restores_stock(app, admin, post):
    stock_before = query(app, "SELECT stock FROM products WHERE id = 1")[0][0]
    place_order(admin, post)
    assert query(app, "SELECT stock FROM products WHERE id = 1")[0][0] == stock_before - 2

    post("/admin/ordrar/1", {"status": "avbruten"})
    assert query(app, "SELECT stock FROM products WHERE id = 1")[0][0] == stock_before

    post("/admin/ordrar/1", {"status": "ny"})            # un-cancel takes the items again
    assert query(app, "SELECT stock FROM products WHERE id = 1")[0][0] == stock_before - 2


def test_invalid_status_is_refused(admin, post):
    place_order(admin, post)
    assert post("/admin/ordrar/1", {"status": "hackad"}).status_code == 400


# ---------- Dashboard ----------

def test_revenue_counts_only_paid_real_orders(app, admin, post):
    place_order(admin, post, quantity=2)                 # 498 + 49 kr shipping = 547 kr, paid
    execute(app, """INSERT INTO orders (customer_name, email, address, postal_code, city,
                    subtotal_ore, shipping_ore, total_ore, status, accepted_terms_at, is_demo)
                    VALUES ('A', 'a@example.com', 'x', '12345', 'y', 100000, 0, 100000,
                            'obetald', '2026-01-01', 0)""")   # unpaid -> not counted
    execute(app, """INSERT INTO orders (customer_name, email, address, postal_code, city,
                    subtotal_ore, shipping_ore, total_ore, status, accepted_terms_at, is_demo)
                    VALUES ('B', 'b@example.com', 'x', '12345', 'y', 50000, 0, 50000,
                            'ny', '2026-01-01', 1)""")        # demo -> not counted
    with app.app_context():
        data = analytics.dashboard(get_db(), days=30, include_demo=False)
    assert data["kpis"]["revenue"] == 54700
    assert data["kpis"]["orders"] == 1
    assert data["kpis"]["units"] == 2
    assert len(data["daily"]) == 30


def test_dashboard_page_renders_with_demo_data(app, admin):
    with app.app_context():
        from app.seed import generate_demo_orders
        import random
        generate_demo_orders(get_db(), 50, random.Random(1))
        get_db().commit()
    html = admin.get("/admin/dashboard?dagar=90").get_data(as_text=True)
    assert "demodata" in html
    assert "Bästsäljare" in html
