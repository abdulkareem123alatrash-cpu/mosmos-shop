"""Database connection and command-line tools (init-db, seed, create-admin)."""

import getpass
import sqlite3

import click
from flask import current_app, g
from werkzeug.security import generate_password_hash


def get_db() -> sqlite3.Connection:
    """One database connection per request, reused within that request."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row          # rows behave like dicts: row["name"]
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    with current_app.open_resource("schema.sql") as f:
        get_db().executescript(f.read().decode("utf-8"))


@click.command("init-db")
@click.confirmation_option(prompt="This deletes ALL data in the database. Continue?")
def init_db_command():
    """Create empty tables. WARNING: deletes all existing data."""
    init_db()
    click.echo("Database created (empty).")


@click.command("seed")
@click.option("--demo-orders", default=0,
              help="Also generate this many FAKE orders (only for testing the dashboard locally).")
@click.confirmation_option(prompt="This deletes ALL data in the database. Continue?")
def seed_command(demo_orders):
    """Create tables and add example products (and optionally demo orders)."""
    from .seed import seed

    init_db()
    seed(get_db(), n_demo_orders=demo_orders)
    msg = "Database created with example products"
    if demo_orders:
        msg += f" and {demo_orders} DEMO orders (marked is_demo = 1)"
    click.echo(msg + ".")


@click.command("delete-demo-orders")
def delete_demo_orders_command():
    """Remove all generated demo orders, keep real orders."""
    db = get_db()
    db.execute("DELETE FROM order_items WHERE order_id IN (SELECT id FROM orders WHERE is_demo = 1)")
    deleted = db.execute("DELETE FROM orders WHERE is_demo = 1").rowcount
    db.commit()
    click.echo(f"Deleted {deleted} demo orders.")


@click.command("create-admin")
@click.argument("username")
def create_admin_command(username):
    """Create (or update) an admin user. You type the password yourself."""
    password = getpass.getpass("Choose a password (at least 8 characters): ")
    if len(password) < 8:
        raise click.ClickException("The password must be at least 8 characters.")
    if password != getpass.getpass("Repeat the password: "):
        raise click.ClickException("The passwords do not match.")

    db = get_db()
    db.execute(
        """INSERT INTO admins (username, password_hash) VALUES (?, ?)
           ON CONFLICT (username) DO UPDATE SET password_hash = excluded.password_hash""",
        (username, generate_password_hash(password)),
    )
    db.commit()
    click.echo(f"Admin '{username}' is ready. Log in at /admin")


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    app.cli.add_command(seed_command)
    app.cli.add_command(delete_demo_orders_command)
    app.cli.add_command(create_admin_command)
