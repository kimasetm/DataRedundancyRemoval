"""Equipment pages: inventory list, register, edit and delete."""

from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import Equipment
from ..services import detection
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


# HTTP status for each classification when the form is shown again.
STATUS_CODES = {
    detection.INVALID: 400,             # Bad Request
    detection.DUPLICATE: 409,           # Conflict
    detection.CONFLICT: 409,            # Conflict
    detection.POSSIBLE_DUPLICATE: 200,  # needs the user's review
}


def parse_ids(text):
    """"3,7,12" -> [3, 7, 12]; anything that is not a number is ignored."""
    return [int(part) for part in text.split(",") if part.strip().isdigit()]


@equipment_bp.route("/new", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        form = {
            "registration_date": date.today().isoformat(),
            "submission_token": service.new_submission_token(),
        }
        return render_form("register.html", form, {}, 200, classification=None)

    token = request.form.get("submission_token", "")
    if not service.is_valid_token(token):
        flash("This form has expired. Please fill it in again.", "error")
        return redirect(url_for("equipment.register"))

    form, errors = service.clean_form(request.form)
    form["submission_token"] = token
    action = request.form.get("action", "register")
    reviewed_ids = parse_ids(request.form.get("reviewed_ids", ""))

    # The reviewer says the "possible duplicate" IS the same equipment.
    if action == "reject":
        return _reject(form, errors, token)

    wants_confirm = action == "confirm"
    ticked = request.form.get("confirm_different") == "yes"
    result = service.register_equipment(
        form, errors, token, reviewed_ids, confirmed=wants_confirm and ticked
    )

    if result.resubmitted:
        flash("This registration was already submitted, so it was not processed again.", "info")
        return redirect(url_for("equipment.inventory"))

    if result.database_error:
        flash(service.DATABASE_ERROR, "error")
        return render_form("register.html", form, errors, 500, classification=None)

    c = result.classification
    if result.saved:
        if c.matches:
            flash(f"Verified unique: {result.equipment.asset_id} registered. {c.message}", "success")
        else:
            flash(f"Unique data: {result.equipment.asset_id} registered. {c.message}", "success")
        return redirect(url_for("equipment.inventory"))

    if c.category == detection.POSSIBLE_DUPLICATE:
        if wants_confirm and not ticked:
            flash("Tick the confirmation box before registering it as separate equipment.", "error")
        flash(f"{c.label}: {c.message}", "warning")
    else:
        flash(f"{c.label}: {c.message}", "error")
    return render_form(
        "register.html", form, errors, STATUS_CODES[c.category], classification=c
    )


def _reject(form, errors, token):
    try:
        outcome = service.reject_possible_duplicate(form, errors, token)
    except SQLAlchemyError:
        flash(service.DATABASE_ERROR, "error")
        return render_form("register.html", form, errors, 500, classification=None)

    if outcome.resubmitted:
        flash("This decision was already submitted, so it was not recorded again.", "info")
        return redirect(url_for("equipment.inventory"))
    if outcome.rejected:
        flash(
            f"Duplicate data: {form['asset_id']} was not registered because you marked it "
            "as the same equipment as an existing record. The decision was recorded in "
            "the audit log.",
            "info",
        )
        return redirect(url_for("equipment.inventory"))

    # The record is no longer a possible duplicate (e.g. the similar item was
    # deleted, or the data changed): show its real classification instead.
    c = outcome.classification
    if c.category == detection.UNIQUE:
        flash("Nothing to reject: no similar equipment was found. You can register it.", "info")
        return render_form("register.html", form, errors, 200, classification=None)
    flash(f"{c.label}: {c.message}", "error")
    return render_form("register.html", form, errors, STATUS_CODES[c.category], classification=c)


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
        return render_form("edit.html", form, {}, 200, item=item, classification=None)

    form, errors = service.clean_form(request.form, include_status=True)
    if errors:
        flash("Invalid data: please correct the highlighted fields.", "error")
        return render_form("edit.html", form, errors, 400, item=item, classification=None)

    blocked, database_error = service.update_equipment(item, form)
    if database_error:
        flash(service.DATABASE_ERROR, "error")
        return render_form("edit.html", form, {}, 500, item=item, classification=None)
    if blocked:
        flash(f"{blocked.label}: {blocked.message}", "error")
        return render_form("edit.html", form, {}, 409, item=item, classification=blocked)

    flash(f"Equipment {item.asset_id} updated successfully.", "success")
    return redirect(url_for("equipment.inventory"))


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
