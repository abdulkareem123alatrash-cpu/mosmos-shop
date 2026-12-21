"""Information pages: terms of purchase, privacy policy, contact."""

from flask import Blueprint, render_template

bp = Blueprint("pages", __name__)


@bp.route("/kopvillkor")
def terms():
    return render_template("pages/terms.html")


@bp.route("/integritetspolicy")
def privacy():
    return render_template("pages/privacy.html")


@bp.route("/kontakt")
def contact():
    return render_template("pages/contact.html")
