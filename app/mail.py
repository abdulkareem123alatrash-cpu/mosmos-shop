"""
E-mail: order confirmations to customers and a notice to the shop.

If MAIL_SERVER is set, mails are sent through that SMTP server.
Otherwise (on your own computer) every mail is saved as a file in
instance/outbox/ so you can open it and see exactly what the customer gets.

A failed e-mail is logged but never stops an order from being saved.
"""

import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from flask import current_app, render_template, url_for

VAT_RATE = 0.25   # Swedish VAT on cosmetics


def vat_included(total_ore: int) -> int:
    """The VAT part of a price that includes 25 % VAT: total × 0.25 / 1.25."""
    return round(total_ore * VAT_RATE / (1 + VAT_RATE))


def send_email(to: str, subject: str, text: str, html: str | None = None) -> bool:
    config = current_app.config
    msg = EmailMessage()
    msg["From"] = config["MAIL_FROM"]
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="mosmos.shop")
    if config.get("MAIL_REPLY_TO"):
        msg["Reply-To"] = config["MAIL_REPLY_TO"]
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")

    try:
        if not config.get("MAIL_SERVER"):
            outbox = Path(current_app.instance_path) / "outbox"
            outbox.mkdir(parents=True, exist_ok=True)
            name = f"{datetime.now():%Y%m%d-%H%M%S-%f}-{to.replace('@', '_at_')}.eml"
            (outbox / name).write_bytes(bytes(msg))
            current_app.logger.info("Mail saved to outbox/%s", name)
            return True

        port = int(config.get("MAIL_PORT", 587))
        context = ssl.create_default_context()
        if port == 465:
            server = smtplib.SMTP_SSL(config["MAIL_SERVER"], port, context=context, timeout=20)
        else:
            server = smtplib.SMTP(config["MAIL_SERVER"], port, timeout=20)
            server.starttls(context=context)
        with server:
            if config.get("MAIL_USERNAME"):
                server.login(config["MAIL_USERNAME"], config["MAIL_PASSWORD"])
            server.send_message(msg)
        return True
    except Exception:   # noqa: BLE001 – an e-mail problem must never lose an order
        current_app.logger.exception("Could not send e-mail '%s' to %s", subject, to)
        return False


def send_order_emails(order, items) -> None:
    """Confirmation to the customer and a notice to the shop owner."""
    context = {
        "order": order,
        "items": items,
        "vat": vat_included(order["total_ore"]),
        "terms_url": url_for("pages.terms", _external=True),
        "contact_url": url_for("pages.contact", _external=True),
        "company": current_app.config["COMPANY"],
    }
    send_email(
        order["email"],
        f"Orderbekräftelse #{order['id']} från {current_app.config['SHOP_NAME']}",
        render_template("email/order_confirmation.txt", **context),
        render_template("email/order_confirmation.html", **context),
    )
    owner = current_app.config.get("SHOP_OWNER_EMAIL")
    if owner:
        context["admin_url"] = url_for("admin.order_detail", order_id=order["id"], _external=True)
        send_email(owner, f"Ny order #{order['id']}, {order['total_ore'] // 100} kr",
                   render_template("email/new_order_notice.txt", **context))
