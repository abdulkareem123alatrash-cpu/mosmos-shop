# WSGI configuration for PythonAnywhere.
#
# Copy this whole file into the WSGI file that PythonAnywhere shows on the
# "Web" tab, replace DITTANVANDARNAMN with your username, and fill in the
# secrets there. NEVER put real keys or passwords in this file in git –
# only in the copy on PythonAnywhere.

import os
import sys

PROJECT = "/home/DITTANVANDARNAMN/mosmos-shop"
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

os.environ["FLASK_ENV_PRODUCTION"] = "1"   # secure cookies (HTTPS only)

# --- The shop stays in catalogue mode until everything below is filled in ---
os.environ["SHOP_OPEN"] = "0"              # change to "1" to open for orders

# --- Payments (from dashboard.stripe.com -> Developers) ---
# os.environ["PAYMENT_PROVIDER"] = "stripe"
# os.environ["STRIPE_SECRET_KEY"] = "sk_live_..."
# os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_..."

# --- E-mail (from your e-mail provider) ---
# os.environ["MAIL_SERVER"] = "smtp.example.com"
# os.environ["MAIL_PORT"] = "587"
# os.environ["MAIL_USERNAME"] = "order@dindoman.se"
# os.environ["MAIL_PASSWORD"] = "..."
# os.environ["MAIL_FROM"] = "MOSMOS <order@dindoman.se>"
# os.environ["SHOP_OWNER_EMAIL"] = "din.egen@epost.se"

# --- Company details shown in e-mails ---
# os.environ["COMPANY_NAME"] = "Ditt Företag AB"
# os.environ["COMPANY_ORG_NR"] = "559999-9999"
# os.environ["COMPANY_ADDRESS"] = "Gatan 1, 111 22 Stockholm"

from app import create_app  # noqa: E402

application = create_app()
