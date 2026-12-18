"""HTML page routes."""

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..models import Asset
from ..services.assets import clean_form, dashboard_stats, register_asset

main_bp = Blueprint("main", __name__)

# Suggestions for the department field (users can still type any value).
DEPARTMENTS = [
    "Finance",
    "Human Resources",
    "Information Technology",
    "Marketing",
    "Operations",
    "Sales",
]


@main_bp.route("/")
def dashboard():
    recent_assets = Asset.query.order_by(Asset.created_at.desc()).limit(5).all()
    return render_template(
        "dashboard.html", stats=dashboard_stats(), recent_assets=recent_assets
    )


@main_bp.route("/register", methods=["GET", "POST"])
def register():
    form = {"registration_date": date.today().isoformat()}
    errors = {}
    status = 200

    if request.method == "POST":
        form, errors = clean_form(request.form)
        if errors:
            flash("Please correct the highlighted fields.", "error")
            status = 400  # Bad Request: invalid input
        else:
            asset, problems = register_asset(form)
            if asset:
                flash(f"Asset {asset.asset_id} registered successfully.", "success")
                return redirect(url_for("main.inventory"))
            for message in problems:
                flash(f"Duplicate prevented: {message}", "error")
            status = 409  # Conflict: the asset already exists

    page = render_template(
        "register.html",
        form=form,
        errors=errors,
        departments=DEPARTMENTS,
        today=date.today().isoformat(),
    )
    return page, status


@main_bp.route("/inventory")
def inventory():
    assets = Asset.query.order_by(Asset.created_at.desc()).all()
    return render_template("inventory.html", assets=assets)
