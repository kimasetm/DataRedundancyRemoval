"""Equipment pages: inventory list, register, edit and delete."""

from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import Equipment
from ..services import equipment as service

equipment_bp = Blueprint("equipment", __name__, url_prefix="/equipment")

# Suggestions for the department field (users can still type any value).
DEPARTMENT_SUGGESTIONS = [
    "Finance",
    "Human Resources",
    "Information Technology",
    "Marketing",
    "Operations",
    "Sales",
]


def get_equipment_or_404(equipment_id):
    item = db.session.get(Equipment, equipment_id)
    if item is None:
        abort(404, description="That equipment record does not exist or was deleted.")
    return item


def render_form(template, form, errors, status, **extra):
    page = render_template(
        template,
        form=form,
        errors=errors,
        departments=DEPARTMENT_SUGGESTIONS,
        statuses=Equipment.STATUSES,
        today=date.today().isoformat(),
        **extra,
    )
    return page, status


@equipment_bp.route("/")
def inventory():
    filters = {
        "q": request.args.get("q", "").strip(),
        "department": request.args.get("department", ""),
        "status": request.args.get("status", ""),
        "sort": request.args.get("sort", "newest"),
    }
    items = service.search_equipment(
        text=filters["q"],
        department=filters["department"],
        status=filters["status"],
        sort=filters["sort"],
    )
    return render_template(
        "inventory.html",
        items=items,
        filters=filters,
        is_filtered=any([filters["q"], filters["department"], filters["status"]]),
        total=Equipment.query.count(),
        department_options=service.list_departments(),
        statuses=Equipment.STATUSES,
        sort_options={key: label for key, (label, _) in service.SORT_OPTIONS.items()},
    )


@equipment_bp.route("/new", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_form("register.html", {"registration_date": date.today().isoformat()}, {}, 200)

    form, errors = service.clean_form(request.form)
    if errors:
        flash("Please correct the highlighted fields.", "error")
        return render_form("register.html", form, errors, 400)  # Bad Request

    item, problems = service.register_equipment(form)
    if item:
        flash(f"Equipment {item.asset_id} registered successfully.", "success")
        return redirect(url_for("equipment.inventory"))

    return _show_save_problems("register.html", form, problems)


@equipment_bp.route("/<int:equipment_id>/edit", methods=["GET", "POST"])
def edit(equipment_id):
    item = get_equipment_or_404(equipment_id)

    if request.method == "GET":
        form = {
            "asset_id": item.asset_id,
            "equipment_name": item.equipment_name,
            "manufacturer": item.manufacturer,
            "model": item.model,
            "serial_number": item.serial_number,
            "department": item.department,
            "registration_date": item.registration_date.isoformat(),
            "status": item.status,
        }
        return render_form("edit.html", form, {}, 200, item=item)

    form, errors = service.clean_form(request.form, include_status=True)
    if errors:
        flash("Please correct the highlighted fields.", "error")
        return render_form("edit.html", form, errors, 400, item=item)

    problems = service.update_equipment(item, form)
    if not problems:
        flash(f"Equipment {item.asset_id} updated successfully.", "success")
        return redirect(url_for("equipment.inventory"))

    return _show_save_problems("edit.html", form, problems, item=item)


@equipment_bp.route("/<int:equipment_id>/delete", methods=["GET", "POST"])
def delete(equipment_id):
    """GET shows a confirmation page; only the POST from that page deletes."""
    item = get_equipment_or_404(equipment_id)

    if request.method == "GET":
        return render_template("delete.html", item=item)

    asset_id = item.asset_id
    if service.delete_equipment(item):
        flash(f"Equipment {asset_id} was deleted.", "success")
    else:
        flash(service.DATABASE_ERROR, "error")
    return redirect(url_for("equipment.inventory"))


def _show_save_problems(template, form, problems, **extra):
    """Re-show the form after a duplicate (409) or database error (500)."""
    if problems == [service.DATABASE_ERROR]:
        flash(service.DATABASE_ERROR, "error")
        return render_form(template, form, {}, 500, **extra)

    for message in problems:
        flash(f"Duplicate prevented: {message}", "error")
    return render_form(template, form, {}, 409, **extra)  # Conflict
