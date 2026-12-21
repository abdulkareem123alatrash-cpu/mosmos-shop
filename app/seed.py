"""
Example products to start with, and optional DEMO orders for local testing.

The products are placeholders: change names, prices and texts, add your
own photos and the real ingredient lists (INCI) in the admin before launch.
Demo orders are marked is_demo = 1 and can be removed with
`flask --app app delete-demo-orders`.
"""

import random
from datetime import datetime, timedelta

# (name, category, size, price in kr, stock, shape, colour, description)
EXAMPLE_PRODUCTS = [
    ("Fuktgivande dagkräm", "Hudvård", "50 ml", 249, 40, "jar", "#f3d9d4",
     "Lätt dagkräm som ger huden fukt hela dagen."),
    ("Återfuktande nattkräm", "Hudvård", "50 ml", 279, 30, "jar", "#e7c6c1",
     "Rik nattkräm för en utvilad hy på morgonen."),
    ("Serum med hyaluronsyra", "Hudvård", "30 ml", 329, 35, "dropper", "#d9e6ec",
     "Fuktbindande serum för alla hudtyper."),
    ("Mild rengöringsgel", "Hudvård", "150 ml", 179, 50, "tube", "#dcebe1",
     "Skonsam rengöring morgon och kväll."),
    ("Ansiktsmask med lera", "Hudvård", "75 ml", 199, 25, "jar", "#e5ddd0",
     "Djuprengörande mask en till två gånger i veckan."),
    ("Solskydd SPF 50", "Hudvård", "50 ml", 229, 30, "tube", "#f6e7b8",
     "Högt solskydd som inte känns kladdigt."),
    ("Mascara Volym", "Makeup", "8 ml", 189, 60, "lipstick", "#2b2b2b",
     "Ger fransarna volym och längd."),
    ("Läppstift Rosenrött", "Makeup", "3,5 g", 159, 45, "lipstick", "#b3475f",
     "Krämigt läppstift med lätt glans."),
    ("Läppglans Nude", "Makeup", "6 ml", 139, 45, "dropper", "#d9a18f",
     "Återfuktande läppglans med naturlig färg."),
    ("Foundation Lätt täckning", "Makeup", "30 ml", 299, 30, "bottle", "#e2b99a",
     "Lätt foundation med naturlig finish."),
    ("Ögonskuggspalett Nude", "Makeup", "9 x 1 g", 349, 20, "palette", "#c99a86",
     "Nio matta och skimrande nyanser."),
    ("Schampo Mjukgörande", "Hår", "250 ml", 169, 40, "bottle", "#cfe0d6",
     "Milt schampo för mjukt och glansigt hår."),
    ("Balsam Reparerande", "Hår", "250 ml", 179, 40, "bottle", "#dcd2e6",
     "Reparerar och skyddar slitet hår."),
    ("Hårolja", "Hår", "50 ml", 219, 25, "dropper", "#f0d9a8",
     "Ger glans och motverkar frizz."),
    ("Eau de Parfum Blomma", "Doft", "50 ml", 549, 15, "perfume", "#f2c6d4",
     "Blommig doft med toner av ros och jasmin."),
    ("Eau de Parfum Vanilj", "Doft", "50 ml", 549, 15, "perfume", "#ead7b9",
     "Varm och mjuk doft med vanilj."),
    ("Body lotion", "Kropp", "200 ml", 159, 50, "bottle", "#f4e3d7",
     "Återfuktande lotion för hela kroppen."),
    ("Handkräm", "Kropp", "75 ml", 99, 70, "tube", "#e9dfee",
     "Snabbt absorberande handkräm."),
]


def seed(db, n_demo_orders: int = 0, rng: random.Random | None = None) -> None:
    for name, category, size, price_kr, stock, shape, color, description in EXAMPLE_PRODUCTS:
        db.execute(
            """INSERT INTO products (name, category, size, price_ore, stock, shape, color, description)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (name, category, size, price_kr * 100, stock, shape, color, description),
        )
    if n_demo_orders:
        generate_demo_orders(db, n_demo_orders, rng or random.Random(42))
    db.commit()


def generate_demo_orders(db, n_orders: int, rng: random.Random) -> None:
    """FAKE orders over the last 90 days, only for trying out the dashboard.
    They are marked is_demo = 1 and use example.com addresses."""
    products = db.execute("SELECT id, name, price_ore FROM products").fetchall()
    weights = [rng.uniform(0.3, 3) for _ in products]          # some products sell more
    now = datetime.now()

    for i in range(n_orders):
        days_ago = int(rng.triangular(0, 90, 0))                 # more orders recently
        created = now - timedelta(days=days_ago, hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
        picked = rng.choices(products, weights=weights, k=rng.choice([1, 1, 2, 2, 3, 4]))
        lines = {}
        for p in picked:
            lines[p[0]] = (p, lines.get(p[0], (p, 0))[1] + 1)
        subtotal = sum(p[2] * q for p, q in lines.values())
        shipping = 0 if subtotal >= 49900 else 4900
        status = "levererad" if days_ago > 7 else rng.choice(["ny", "packas", "skickad"])

        cur = db.execute(
            """INSERT INTO orders (created_at, customer_name, email, address, postal_code, city,
                                   subtotal_ore, shipping_ore, total_ore, status, payment_method,
                                   accepted_terms_at, is_demo)
               VALUES (?, ?, ?, 'Demogatan 1', '111 11', 'Demostad', ?, ?, ?, ?, 'test', ?, 1)""",
            (created.strftime("%Y-%m-%d %H:%M:%S"), f"Demokund {i + 1}", f"demo{i + 1}@example.com",
             subtotal, shipping, subtotal + shipping, status, created.strftime("%Y-%m-%d %H:%M:%S")),
        )
        for p, quantity in lines.values():
            db.execute(
                """INSERT INTO order_items (order_id, product_id, product_name, unit_price_ore, quantity)
                   VALUES (?, ?, ?, ?, ?)""",
                (cur.lastrowid, p[0], p[1], p[2], quantity),
            )
