-- MOSMOS SHOP – database schema (SQLite)
-- Prices are stored in öre (1 kr = 100 öre) as whole numbers,
-- because decimal numbers can give rounding errors with money.
-- All prices include VAT (moms), as required for sales to consumers.

DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS admins;

CREATE TABLE products (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL,
    category        TEXT    NOT NULL,
    description     TEXT    NOT NULL DEFAULT '',
    ingredients     TEXT    NOT NULL DEFAULT '',          -- INCI list, shown on the product page
    size            TEXT    NOT NULL DEFAULT '',          -- e.g. "50 ml"
    price_ore       INTEGER NOT NULL CHECK (price_ore >= 0),
    stock           INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    image_filename  TEXT,                                 -- uploaded photo, or NULL
    shape           TEXT    NOT NULL DEFAULT 'bottle',    -- placeholder picture until a photo exists
    color           TEXT    NOT NULL DEFAULT '#d8a7b1',
    active          INTEGER NOT NULL DEFAULT 1,           -- 0 = hidden from the shop
    created_at      TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE orders (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at        TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    customer_name     TEXT    NOT NULL,
    email             TEXT    NOT NULL,
    phone             TEXT    NOT NULL DEFAULT '',
    address           TEXT    NOT NULL,
    postal_code       TEXT    NOT NULL,
    city              TEXT    NOT NULL,
    subtotal_ore      INTEGER NOT NULL,
    shipping_ore      INTEGER NOT NULL,
    total_ore         INTEGER NOT NULL,
    -- obetald = waiting for payment, ny = paid and ready to pack
    status            TEXT    NOT NULL DEFAULT 'obetald'
                      CHECK (status IN ('obetald', 'ny', 'packas', 'skickad', 'levererad', 'avbruten')),
    payment_method    TEXT    NOT NULL DEFAULT 'test',    -- e.g. test, stripe, klarna
    payment_ref       TEXT,                               -- the payment provider's id for the payment
    accepted_terms_at TEXT    NOT NULL,                   -- when the customer accepted the terms
    is_demo           INTEGER NOT NULL DEFAULT 0          -- 1 = generated test data, never real
);

-- One row per product in an order. Name and price are copied at purchase time,
-- so old orders stay correct even if the product is changed later.
CREATE TABLE order_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        INTEGER NOT NULL REFERENCES orders(id),
    product_id      INTEGER NOT NULL REFERENCES products(id),
    product_name    TEXT    NOT NULL,
    unit_price_ore  INTEGER NOT NULL,
    quantity        INTEGER NOT NULL CHECK (quantity > 0)
);

CREATE TABLE admins (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    username       TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL                          -- never the password itself
);

CREATE INDEX idx_products_category ON products (category);
CREATE INDEX idx_orders_created    ON orders (created_at);
CREATE INDEX idx_items_order       ON order_items (order_id);
CREATE INDEX idx_items_product     ON order_items (product_id);
