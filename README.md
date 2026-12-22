# MOSMOS SHOP 💄

A web shop for beauty products – skin care, makeup, hair care and fragrances – built from scratch with Python, Flask, SQLite and plain HTML/CSS/JavaScript.

> **Status:** payments (Stripe: card, Swish, Klarna) and order e-mails are built and tested. The live shop stays in catalogue mode until Stripe and e-mail are configured. See [Before launch](#before-launch).

## Features

**For customers**
- Product list with search, category filter, price filter and sorting (popular, newest, price, name)
- Product pages with description, ingredients (INCI) and stock status
- Price tags with comparison price (kr/l, kr/kg) calculated from the size
- "Added to cart" panel with *Till kassan*, *Visa varukorgen*, *Fortsätt handla* and *Ångra*
- Cart with − / + buttons, free-shipping meter, and undo after removing a product
- Checkout with validation and acceptance of the terms
- Payment with card, Swish or Klarna through Stripe Checkout
- Order confirmation e-mail with VAT and withdrawal information, plus a notice to the shop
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
| Payments | Stripe Checkout (card, Swish, Klarna) with signed webhooks |
| Tests | pytest, 51 tests (Stripe simulated), run in GitHub Actions on every push |

```
app/
├── __init__.py     app factory, CSRF protection, security headers
├── schema.sql      tables: products, orders, order_items, admins
├── db.py           database connection + command-line tools
├── shop.py         product list, cart, checkout
├── payments.py     Stripe Checkout + webhook (and a test mode)
├── orders.py       mark paid / cancel unpaid (shared by shop, payments, admin)
├── mail.py         order e-mails (SMTP, or saved to instance/outbox/ locally)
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

## Payments

```
Checkout ──> order saved as "obetald", stock reserved
   │
   └──> Stripe's payment page (card / Swish / Klarna)
          ├── paid ──────────> webhook ──> order "ny" + confirmation e-mail
          ├── cancelled ─────> order cancelled, stock released, items back in the cart
          └── 30 min passed ─> webhook ──> order cancelled, stock released
```

- **Only Stripe's signed webhook can mark an order as paid.** The success page alone proves nothing.
- **Idempotent:** Stripe may send the same event twice; the order is marked paid and e-mailed only once.
- **A late "expired" event never cancels a paid order.**
- Locally (`PAYMENT_PROVIDER=test`, the default) every order is marked paid at once, and the e-mails are saved in `instance/outbox/` so you can open them.

## Catalogue mode

With `SHOP_OPEN=0` the shop is in **catalogue mode**: customers can browse every product, but the cart and checkout are closed and a banner says the shop opens soon.

As a safety lock, the shop **can never take orders in production until Stripe is fully set up** – with `FLASK_ENV_PRODUCTION=1` it stays in catalogue mode unless `PAYMENT_PROVIDER=stripe`, `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` are all set.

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

- [x] Payments with Stripe Checkout (card, Swish, Klarna)
- [x] Order confirmation by e-mail, with VAT and withdrawal information
- [ ] **Company:** registered business (F-skatt), VAT registration and bookkeeping
- [ ] **Stripe account:** verify the company, switch on card, Swish and Klarna under *Settings → Payment methods*, and add a webhook to `https://<your-domain>/betalning/stripe-webhook` with the events `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed` and `checkout.session.expired`
- [ ] **E-mail sending:** an SMTP account on your own domain (e.g. order@yourdomain.se)
- [ ] **Hosting** that allows outgoing connections to Stripe and your mail server, with HTTPS
- [ ] Fill in every `[FYLL I]` and the company environment variables
- [ ] Real products: photos, prices and exact ingredient lists (INCI)
- [ ] Test a full purchase with Stripe's **test keys** before switching to live keys
- [ ] Daily backups of the `instance/` folder (database and photos)
