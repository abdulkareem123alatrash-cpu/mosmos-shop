# WSGI configuration for PythonAnywhere.
#
# Copy this whole file into the WSGI file that PythonAnywhere shows on the
# "Web" tab, and replace DITTANVANDARNAMN with your PythonAnywhere username.

import os
import sys

PROJECT = "/home/DITTANVANDARNAMN/mosmos-shop"
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

# Production settings
os.environ["FLASK_ENV_PRODUCTION"] = "1"   # secure cookies (HTTPS only)
os.environ["SHOP_OPEN"] = "0"              # catalogue mode until real payments are connected

from app import create_app  # noqa: E402

application = create_app()
