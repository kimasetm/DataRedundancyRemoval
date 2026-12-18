"""Audit log page: every duplicate-detection decision, newest first."""

from flask import Blueprint, render_template, request

from ..models import AuditLog
from ..services.equipment import audit_entries, detection_activity

audit_bp = Blueprint("audit", __name__, url_prefix="/audit-log")


@audit_bp.route("/")
def index():
    event = request.args.get("event", "")
    return render_template(
        "audit_log.html",
        entries=audit_entries(event),
        selected_event=event if event in AuditLog.EVENTS else "",
        events=AuditLog.EVENTS,
        activity=detection_activity(),
    )
