"""Tests for the customer side: product list, cart and checkout."""

from app import format_kr
from app.images import placeholder_svg
from app.shop import safe_next

from .conftest import GOOD_CHECKOUT, execute, query


def test_format_kr():
    assert format_kr(24900) == "249 kr"
    assert format_kr(24950) == "249,50 kr"
    assert format_kr(124900) == "1\u00a0249 kr"


# ---------- Product list ----------

def test_start_page_lists_products(client):
    html = client.get("/").get_data(as_text=True)
    assert "Fuktgivande dagkräm" in html
    assert "Testläge" in html          # the test-mode banner is visible


def test_search(client):
    html = client.get("/?q=parfum").get_data(as_text=True)
    assert "Eau de Parfum Blomma" in html
    assert "Handkräm" not in html


def test_category_and_price_filter(client):
    html = client.get("/?kategori=Makeup&max=150").get_data(as_text=True)
    assert "Läppglans Nude" in html            # Makeup, 139 kr
    assert "Mascara Volym" not in html         # Makeup, but 189 kr
    assert "Fuktgivande dagkräm" not in html   # wrong category


def test_hidden_product_is_not_shown(app, client):
    execute(app, "UPDATE products SET active = 0 WHERE name = 'Handkräm'")
    assert "Handkräm" not in client.get("/").get_data(as_text=True)
    product_id = query(app, "SELECT id FROM products WHERE name = 'Handkräm'")[0][0]
    assert client.get(f"/produkt/{product_id}").status_code == 404


def test_sql_injection_in_search_is_harmless(client):
    response = client.get("/?q=' OR 1=1; DROP TABLE products; --")
    assert response.status_code == 200
    assert client.get("/").status_code == 200    # the table still exists


# ---------- Cart ----------

def test_add_to_cart_and_totals(client, post):
    post("/varukorg/lagg-till/1", {"antal": "2"})      # 2 x 249 kr
    html = client.get("/varukorg").get_data(as_text=True)
    assert "498 kr" in html
    assert "49 kr" in html                               # shipping under 499 kr


def test_free_shipping_from_499(client, post):
    post("/varukorg/lagg-till/1", {"antal": "3"})       # 747 kr
    assert "Gratis" in client.get("/varukorg").get_data(as_text=True)


def test_cannot_add_more_than_stock(app, client, post):
    stock = query(app, "SELECT stock FROM products WHERE id = 15")[0][0]
    post("/varukorg/lagg-till/15", {"antal": "99"})
    with client.session_transaction() as session:
        assert session["cart"]["15"] == stock


def test_bad_quantity_does_not_crash(client, post):
    assert post("/varukorg/lagg-till/1", {"antal": "abc"}).status_code == 302


def test_remove_from_cart(client, post):
    post("/varukorg/lagg-till/1")
    post("/varukorg/uppdatera/1", {"antal": "0"})
    assert "Din varukorg är tom" in client.get("/varukorg").get_data(as_text=True)


def test_form_without_csrf_token_is_refused(client):
    assert client.post("/varukorg/lagg-till/1").status_code == 400


def test_open_redirect_is_blocked():
    assert safe_next("/produkt/1") == "/produkt/1"
    assert safe_next("https://evil.example") is None
    assert safe_next("//evil.example") is None


# ---------- Checkout ----------

def test_checkout_validation(client, post):
    post("/varukorg/lagg-till/1")
    response = post("/kassa", {"email": "inte-en-epost"})
    html = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "giltig e-postadress" in html
    assert "godkänna köpvillkoren" in html


def test_successful_checkout(app, client, post):
    stock_before = query(app, "SELECT stock FROM products WHERE id = 1")[0][0]
    post("/varukorg/lagg-till/1", {"antal": "2"})
    response = post("/kassa", GOOD_CHECKOUT)
    assert response.status_code == 302

    order = query(app, "SELECT * FROM orders")[0]
    assert order["status"] == "ny"                        # test payment marks it as paid
    assert order["total_ore"] == 2 * 24900 + 4900
    assert order["payment_ref"] == f"TEST-{order['id']}"
    assert order["accepted_terms_at"]
    assert query(app, "SELECT stock FROM products WHERE id = 1")[0][0] == stock_before - 2

    with client.session_transaction() as session:
        assert session["cart"] == {}                      # the cart is emptied
    assert "Tack för din beställning" in client.get(response.location).get_data(as_text=True)


def test_other_visitors_cannot_see_an_order(app, client, post):
    post("/varukorg/lagg-till/1")
    post("/kassa", GOOD_CHECKOUT)
    stranger = app.test_client()
    assert stranger.get("/order/1").status_code == 404


def test_overselling_is_prevented(app, client, post):
    post("/varukorg/lagg-till/1", {"antal": "2"})
    # Someone else buys almost everything before this customer pays
    execute(app, "UPDATE products SET stock = 1 WHERE id = 1")
    post("/kassa", GOOD_CHECKOUT)
    order = query(app, "SELECT quantity FROM order_items")
    assert order[0]["quantity"] == 1                      # the cart was capped to stock
    assert query(app, "SELECT stock FROM products WHERE id = 1")[0][0] == 0


def test_price_comes_from_database_not_browser(app, client, post):
    post("/varukorg/lagg-till/1", {"antal": "1", "price_ore": "1"})   # a fake price is ignored
    post("/kassa", GOOD_CHECKOUT)
    assert query(app, "SELECT unit_price_ore FROM order_items")[0][0] == 24900


def test_placeholder_image_rejects_bad_colour():
    svg = placeholder_svg("jar", '"/><script>alert(1)</script>')
    assert "<script>" not in svg


# ---------- Catalogue mode ----------

def test_catalogue_mode_closes_cart_and_checkout(app, client, post):
    app.config["SHOP_OPEN"] = False
    html = client.get("/").get_data(as_text=True)
    assert "öppnar snart" in html
    assert "Köp</button>" not in html
    assert post("/varukorg/lagg-till/1").status_code == 302
    with client.session_transaction() as session:
        assert not session.get("cart")
    assert client.get("/kassa").status_code == 302
    assert client.get("/produkt/1").status_code == 200       # browsing still works


def test_production_with_test_payments_is_always_closed(tmp_path, monkeypatch):
    from app import create_app
    monkeypatch.setenv("FLASK_ENV_PRODUCTION", "1")
    monkeypatch.setenv("SHOP_OPEN", "1")
    app = create_app({"SECRET_KEY": "x", "DATABASE": str(tmp_path / "db"),
                      "UPLOAD_FOLDER": str(tmp_path / "up"), "PAYMENT_PROVIDER": "test"})
    assert app.config["SHOP_OPEN"] is False


# ---------- Added-to-cart panel, undo and comparison price ----------

def test_panel_opens_after_adding(client, post):
    response = post("/varukorg/lagg-till/1", {"next": "/"})
    assert response.location.endswith("/")
    html = client.get("/").get_data(as_text=True)
    assert "Tillagd i varukorgen" in html
    assert "Till kassan" in html and "Fortsätt handla" in html and "Ångra" in html
    # The panel shows once, not on the next page view
    assert "Tillagd i varukorgen" not in client.get("/").get_data(as_text=True)


def test_undo_add(client, post):
    post("/varukorg/lagg-till/1", {"antal": "1"})
    post("/varukorg/lagg-till/1", {"antal": "2"})        # 3 in the cart
    post("/varukorg/angra")                               # undo the last "+2"
    with client.session_transaction() as session:
        assert session["cart"]["1"] == 1


def test_undo_remove(client, post):
    post("/varukorg/lagg-till/1", {"antal": "2"})
    post("/varukorg/uppdatera/1", {"antal": "0"})
    html = client.get("/varukorg").get_data(as_text=True)
    assert "togs bort ur varukorgen" in html
    post("/varukorg/angra")
    with client.session_transaction() as session:
        assert session["cart"]["1"] == 2


def test_stepper_cannot_go_above_stock(app, client, post):
    execute(app, "UPDATE products SET stock = 2 WHERE id = 1")
    post("/varukorg/lagg-till/1")
    post("/varukorg/uppdatera/1", {"antal": "5"})
    with client.session_transaction() as session:
        assert session["cart"]["1"] == 2


def test_comparison_price():
    from app import unit_price
    assert unit_price(24900, "50 ml") == "4\u00a0980 kr/l"
    assert unit_price(34900, "9 x 1 g") == "38\u00a0778 kr/kg"
    assert unit_price(9900, "1 st") == ""


def test_comparison_price_is_shown(client):
    assert "Jämförpris" in client.get("/").get_data(as_text=True)
