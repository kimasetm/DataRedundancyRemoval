"""Dashboard (home page) route."""

from flask import Blueprint, render_template

from ..services.equipment import dashboard_stats, department_breakdown, recent_equipment

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
def index():
    return render_template(
        "dashboard.html",
        stats=dashboard_stats(),
        recent=recent_equipment(),
        departments=department_breakdown(),
    )
