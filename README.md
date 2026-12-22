# MOSMOS SHOP 💄

A web shop for beauty products – skin care, makeup, hair care and fragrances – built from scratch with Python, Flask, SQLite and plain HTML/CSS/JavaScript.

> ⚠️ **Status: test mode.** No real payments are taken yet. See [Before launch](#before-launch).

## Features

**For customers**
- Product list with search, category filter, price filter and sorting (popular, newest, price, name)
- Product pages with description, ingredients (INCI) and stock status
- Cart with free-shipping hint, and checkout with validation and acceptance of the terms
- Terms of purchase, privacy policy (GDPR) and contact page
- Works on phones

**For the shop owner (`/admin`)**
- Login with hashed passwords and lockout after 5 failed attempts
- Add and edit products, upload product photos, hide products
- Handle orders: new → packed → shipped → delivered, or cancelled (puts the items back in stock)
- Sales dashboard: revenue, orders, average order, units sold, change vs. the previous period, revenue per day, best sellers, sales per category and low-stock warnings

## Tech

| Part | Choice |
|---|---|
| Backend | Python 3.12, Flask (application factory, blueprints) |
| Database | SQLite, plain SQL – no ORM, so every query is visible |
| Frontend | Jinja templates, CSS, a little JavaScript |
| Tests | pytest, 32 tests, run in GitHub Actions on every push |

```
app/
├── __init__.py     app factory, CSRF protection, security headers
├── schema.sql      tables: products, orders, order_items, admins
├── db.py           database connection + command-line tools
├── shop.py         product list, cart, checkout
├── payments.py     the payment step (test mode now, real provider later)
├── admin.py        login, products, orders, dashboard
├── analytics.py    the SQL behind the dashboard
├── images.py       photo upload + drawn placeholder pictures
├── pages.py        terms, privacy, contact
├── seed.py         example products and optional demo orders
├── templates/      HTML
└── static/         CSS and JavaScript
tests/              pytest
```

## Get started (Windows)

```cmd
pip install -r requirements-dev.txt
flask --app app seed
flask --app app create-admin dittnamn
flask --app app run --debug
```

- `seed` creates the database with 18 example products (it asks before deleting anything).
- `create-admin` asks you to choose a password. Only a hash of it is stored.
- Open http://127.0.0.1:5000 for the shop and http://127.0.0.1:5000/admin for admin.

To try the dashboard with **fake** sales data:

```cmd
flask --app app seed --demo-orders 400
```

Demo orders are marked `is_demo = 1`, hidden from the dashboard once real orders exist, and removed with `flask --app app delete-demo-orders`.

Run the tests:

```cmd
pytest -v
```

## Design decisions

- **Money in öre as whole numbers** (24900 = 249 kr) to avoid rounding errors with decimals.
- **Name and price are copied into each order line**, so old orders stay correct when a product changes.
- **One transaction per checkout**: the order is saved and the stock reduced together, or not at all. The stock update only succeeds if enough is left, which prevents two customers from buying the last item.
- **Prices always come from the database**, never from the browser.
- **Security**: CSRF tokens on every form, parameterised SQL (no SQL injection), hashed passwords, login lockout, uploads checked by file content (not just file name), random file names, no open redirects, security headers, and customers can only see their own orders.
- **The payment step is isolated** in `payments.py`, so a real provider can be added without touching the rest of the shop. Card details never pass through this server.

## Catalogue mode

With `SHOP_OPEN=0` the shop is in **catalogue mode**: customers can browse every product, but the cart and checkout are closed and a banner says the shop opens soon.

As a safety lock, the shop **can never take orders in production while payments are in test mode** – `FLASK_ENV_PRODUCTION=1` together with `PAYMENT_PROVIDER=test` always means catalogue mode.

## Deploy to PythonAnywhere

1. Create an account on pythonanywhere.com. The username becomes the address: `username.pythonanywhere.com`.
2. Open a **Bash console** and run:
   ```bash
   git clone https://github.com/abdulkareem123alatrash-cpu/mosmos-shop.git
   cd mosmos-shop
   pip3.12 install --user -r requirements.txt
   python3.12 -m flask --app app seed
   python3.12 -m flask --app app create-admin yourname
   ```
3. On the **Web** tab: *Add a new web app* → *Manual configuration* → *Python 3.12*.
4. Open the **WSGI configuration file** link, replace everything with [`deploy/pythonanywhere_wsgi.py`](deploy/pythonanywhere_wsgi.py) and put in your username.
5. Under **Static files** add: URL `/static/` → directory `/home/username/mosmos-shop/app/static`
6. Turn on **Force HTTPS** and press **Reload**.

To update the live shop after a `git push`: open a Bash console, run `cd mosmos-shop && git pull`, then press **Reload** on the Web tab.

## Before launch

The shop is **not ready for real customers** until these are done:

- [ ] **Payments:** connect a payment provider (e.g. Stripe Checkout or Klarna Checkout) in `payments.py`, with a webhook that marks orders as paid. Then set `PAYMENT_PROVIDER`.
- [ ] **Order confirmation by e-mail** to the customer (required by law for distance sales).
- [ ] **Fill in every `[FYLL I]`** in the terms, privacy policy, contact page and footer (company name, org. number, address, delivery times). Check them against Konsumentverket's and IMY's guidance.
- [ ] **Real products:** photos, prices and the exact ingredient lists (INCI) from the packaging. Remove the example products.
- [ ] **Hosting with HTTPS**, a production server (e.g. gunicorn or waitress instead of `flask run`), `SECRET_KEY` and `FLASK_ENV_PRODUCTION=1` as environment variables, and daily backups of the `instance/` folder (database and photos).
- [ ] **Company and tax:** registered business (F-skatt), VAT registration, and bookkeeping of sales.
