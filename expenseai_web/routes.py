"""Routes for the public and authenticated areas of the site."""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta

from expenseai_models import ContactMessage
from flask import Response, abort, current_app, flash, jsonify, redirect, render_template, request, session, stream_with_context, url_for
from flask_login import current_user, login_required
from sqlalchemy import case, func, text

from expenseai_ai import gemini_client
from expenseai_auth.billing import (
    BillingConfigurationError,
    BillingError,
    OrganizationBillingService,
    PaymentVerificationError,
    PricingBreakdown,
)
from expenseai_auth.services import OrganizationService
from expenseai_ext import auth as auth_ext
from expenseai_ext.db import db
from expenseai_ext.email import send_email
from expenseai_invoices.forms import InvoiceUploadForm
from expenseai_models.invoice import INVOICE_STATUSES, Invoice
from expenseai_models.invoice_event import InvoiceEvent
from expenseai_models.line_item import LineItem
from expenseai_models.risk_score import RiskScore
from expenseai_models.compliance_finding import ComplianceFinding
from expenseai_models.user import User
from expenseai_models.contract_workspace import ContractWorkspace
from expenseai_models.vendor_profile import VendorProfile
from expenseai_web import web_bp
from expenseai_web.forms import ContactForm, OrganizationUpgradeForm, PaymentConfirmationForm, TeamInviteForm


def _is_contractor_user() -> bool:
    return bool(getattr(current_user, "has_role", lambda *_: False)("contractor"))


@web_bp.route("/")
def index() -> str:
    """Landing page that redirects authenticated users to the dashboard."""
    if current_user.is_authenticated:
        return redirect(url_for("expenseai_web.dashboard"))
    return render_template("dashboard/index.html", is_landing=True)


@web_bp.route("/privacy")
def privacy_policy() -> str:
    """Render the public privacy policy page."""
    return render_template("pages/privacy.html")


@web_bp.route("/terms")
def terms_and_conditions() -> str:
    """Render the public terms and conditions page."""
    app_name = current_app.config.get("APP_NAME", "Finvela")
    return render_template("pages/terms.html", app_name=app_name)


@web_bp.route("/about")
def about() -> str:
    """Render the public about page with company story and team highlights."""
    team_members = [
        {"name": "Shah Ram", "role": "Full Stack Developer", "initials": "SR"},
        {"name": "Nisarg Parmar", "role": "Backend Developer", "initials": "NP"},
        {"name": "Milan Gohil", "role": "AI/ML Developer", "initials": "MG"},
        {"name": "Mahir Sanghavi", "role": "Frontend Developer", "initials": "MS"},
    ]
    milestones = [
        {
            "year": "2025",
            "title": "Finvela is born",
            "description": "We set out to remove friction from expense audits with a privacy-first, AI-native platform.",
        },
        {
            "year": "2025",
            "title": "First enterprise rollout",
            "description": "Scaled to thousands of invoices per week while maintaining 99.9% data accuracy.",
        },
        {
            "year": "2025",
            "title": "Global expansion",
            "description": "Opened regional hubs across APAC, EMEA, and North America to support hybrid teams.",
        },
        {
            "year": "2025",
            "title": "Responsible AI milestone",
            "description": "Launched explainable risk scoring and privacy controls that set a new industry benchmark.",
        },
    ]
    return render_template("pages/about.html", team_members=team_members, milestones=milestones)


@web_bp.route("/contact", methods=["GET"])
def contact() -> str:
    """Render the public contact page with support options."""
    form = ContactForm()
    return render_template("pages/contact.html", form=form, categories=ContactForm.CATEGORY_CHOICES)


@web_bp.route("/contact/submit", methods=["POST"])
def submit_contact() -> Response:
    """Handle contact form submissions and trigger notification emails."""

    form = ContactForm()
    if not form.validate_on_submit():
        return jsonify({"status": "error", "errors": form.errors}), 400

    admin_email = (current_app.config.get("ADMIN_EMAIL") or "").strip()
    if not admin_email:
        current_app.logger.error("Contact form submission failed: ADMIN_EMAIL is not configured")
        return jsonify({"status": "error", "message": "Contact routing is temporarily unavailable."}), 500

    category_label = dict(ContactForm.CATEGORY_CHOICES).get(form.category.data, form.category.data.title())

    submission = ContactMessage(
        name=form.full_name.data.strip(),
        email=form.email.data.strip(),
        subject=form.subject.data.strip(),
        category=category_label,
        message=form.message.data.strip(),
    )

    try:
        db.session.add(submission)
        db.session.commit()
    except Exception:  # pragma: no cover - defensive logging
        db.session.rollback()
        current_app.logger.exception("Failed to persist contact submission")
        return jsonify({"status": "error", "message": "We could not save your message. Please try again."}), 500

    context = {
        "submission": submission,
        "app_name": current_app.config.get("APP_NAME", "Finvela"),
    }

    subject = f"New Contact Form Submission – {category_label}"

    try:
        send_email(
            subject=subject,
            recipients=[admin_email],
            html_template="email/contact_notification.html",
            text_template="email/contact_notification.txt",
            context=context,
        )
    except Exception:  # pragma: no cover - email failure handling
        current_app.logger.exception("Failed to dispatch contact notification email")
        return jsonify({"status": "error", "message": "We saved your message but could not notify the team."}), 502

    return jsonify({
        "status": "success",
        "message": "Your message has been sent successfully.",
    }), 201

@web_bp.route("/set-locale/<locale>")
def set_locale(locale):
    session["preferred_locale"] = locale
    next_url = request.referrer or url_for("expenseai_web.index")
    return redirect(next_url)

@web_bp.route("/dashboard")
@login_required
def dashboard() -> str:
    """Render the authenticated dashboard with recent invoices and activity."""
    if _is_contractor_user():
        return redirect(url_for("expenseai_web.list_workspaces_page"))
    upload_form = InvoiceUploadForm()
    org_id = getattr(current_user, "organization_id", None)

    if org_id is None:
        recent_invoices: list[Invoice] = []
        recent_events: list[InvoiceEvent] = []
    else:
        recent_invoices = (
            Invoice.query.filter(Invoice.organization_id == org_id)
            .order_by(Invoice.created_at.desc())
            .limit(6)
            .all()
        )
        recent_events = (
            InvoiceEvent.query.join(Invoice)
            .filter(Invoice.organization_id == org_id)
            .order_by(InvoiceEvent.created_at.desc())
            .limit(12)
            .all()
        )
    last_invoice = recent_invoices[0] if recent_invoices else None
    return render_template(
        "dashboard/index.html",
        is_landing=False,
        upload_form=upload_form,
        recent_invoices=recent_invoices,
        recent_events=recent_events,
        last_invoice=last_invoice,
        statuses=INVOICE_STATUSES,
        max_upload_mb=current_app.config.get("MAX_UPLOAD_MB", 10),
    )


@web_bp.route("/workspaces/new", methods=["GET"])
@login_required
def create_workspace_page() -> str:
    """Render the contract workspace creator UI."""

    if _is_contractor_user():
        abort(403)

    existing = []
    org_id = getattr(current_user, "organization_id", None)
    if org_id is not None:
        existing = (
            ContractWorkspace.query.filter_by(organization_id=org_id)
            .order_by(ContractWorkspace.created_at.desc())
            .limit(12)
            .all()
        )
    return render_template("workspaces/create.html", existing_workspaces=existing)


@web_bp.route("/workspaces", methods=["GET"])
@login_required
def list_workspaces_page() -> str:
    """Render a list of contract workspaces with upload affordances."""

    org_id = getattr(current_user, "organization_id", None)
    if org_id is None:
        return render_template("workspaces/index.html", workspaces=[], upload_form=InvoiceUploadForm())

    query = ContractWorkspace.query.filter_by(organization_id=org_id)
    if _is_contractor_user():
        query = query.filter(ContractWorkspace.contractor_user_id == getattr(current_user, "id", None))
    workspaces = query.order_by(ContractWorkspace.created_at.desc()).all()
    upload_form = InvoiceUploadForm()
    return render_template("workspaces/index.html", workspaces=workspaces, upload_form=upload_form)


@web_bp.route("/workspaces/<int:workspace_id>", methods=["GET"])
@login_required
def workspace_detail_page(workspace_id: int) -> str:
    """Display a single workspace with contract context and its invoices."""

    org_id = getattr(current_user, "organization_id", None)
    if org_id is None:
        abort(403)

    workspace = (
        ContractWorkspace.query.filter_by(id=workspace_id, organization_id=org_id)
        .first()
    )
    if workspace is None:
        abort(404)

    if _is_contractor_user() and workspace.contractor_user_id != getattr(current_user, "id", None):
        abort(404)

    invoices = list(workspace.invoices or [])
    if _is_contractor_user():
        invoices = [inv for inv in invoices if getattr(inv, "uploaded_by_id", None) == getattr(current_user, "id", None)]
    invoices.sort(key=lambda inv: inv.created_at or datetime.utcnow(), reverse=True)

    stats = {
        "received_value": 0.0,
        "invoice_count": len(invoices),
        "verified_count": 0,
        "confirmed_count": 0,
        "inquiry_count": 0,
        "pending_count": 0,
    }

    for inv in invoices:
        amount = inv.grand_total or inv.subtotal or 0
        try:
            stats["received_value"] += float(amount)
        except Exception:
            pass

        status = (inv.processing_status or "").upper()
        compliance = (inv.compliance_status or "").upper()

        if status == "READY":
            stats["verified_count"] += 1
        elif status == "ERROR":
            stats["inquiry_count"] += 1
        else:
            stats["pending_count"] += 1

        if compliance == "READY":
            stats["confirmed_count"] += 1
        elif compliance == "ERROR":
            stats["inquiry_count"] += 1

    contact_email = getattr(workspace, "contractor_email", None)
    contact_phone = getattr(workspace, "contractor_phone", None)

    if workspace.contractor_gst:
        vendor_profile = (
            VendorProfile.query.filter_by(organization_id=org_id, vendor_gst=workspace.contractor_gst)
            .first()
        )
        if vendor_profile:
            contact_email = contact_email or getattr(vendor_profile, "vendor_email", None)
            contact_phone = contact_phone or getattr(vendor_profile, "vendor_phone", None)

    overdue = False
    if workspace.end_date:
        overdue = datetime.utcnow().date() > workspace.end_date

    if overdue and getattr(current_user, "email", None):
        context = {
            "workspace": workspace,
            "user": current_user,
            "invoice_count": len(invoices),
        }
        try:
            send_email(
                subject=f"Workspace payment window overdue: {workspace.name}",
                recipients=[current_user.email],
                html_template="email/workspace_overdue.html",
                text_template="email/workspace_overdue.txt",
                context=context,
            )
        except Exception:
            current_app.logger.exception(
                "workspace_overdue_email_failed",
                extra={"workspace_id": workspace.id, "user_id": current_user.get_id()},
            )

    upload_form = InvoiceUploadForm()
    upload_form.workspace_id.data = workspace.id  # type: ignore[attr-defined]

    can_confirm_payment = False
    creator_id = getattr(workspace, "created_by_user_id", None)
    requester_id = getattr(current_user, "id", None)
    if creator_id is None or creator_id == requester_id:
        can_confirm_payment = True

    return render_template(
        "workspaces/detail.html",
        workspace=workspace,
        invoices=invoices,
        upload_form=upload_form,
        overdue=overdue,
        contact_email=contact_email,
        contact_phone=contact_phone,
        stats=stats,
        can_confirm_payment=can_confirm_payment,
    )


@web_bp.route("/admin")
@login_required
@auth_ext.roles_required("admin")
def admin_portal() -> str:
    """Admin-only placeholder route to validate RBAC."""
    return redirect(url_for("expenseai_compliance_admin.hsn_upload"))


@web_bp.route("/admin/analytics")
@login_required
@auth_ext.roles_required("admin")
def admin_analytics() -> str:
    """Enterprise-grade analytics workspace for organization administrators."""

    organization = getattr(current_user, "organization", None)
    if organization is None:
        flash("Your account is not yet linked to an organization. Contact support.", "danger")
        return redirect(url_for("expenseai_web.dashboard"))

    sample_context = {
        "plan": getattr(organization, "plan", "Enterprise"),
        "seats": getattr(organization, "user_limit", 25),
        "active_users": getattr(organization, "user_count", 18),
    }

    return render_template("admin/analytics.html", organization=organization, sample_context=sample_context)


@web_bp.route("/admin/analytics/data")
@login_required
@auth_ext.roles_required("admin")
def admin_analytics_data() -> Response:
    """Return organization-scoped analytics data for the admin dashboard."""

    organization_id = getattr(current_user, "organization_id", None)
    if organization_id is None:
        return jsonify({"error": "No organization"}), 400

    try:
        range_days = int(request.args.get("days", 90))
    except (TypeError, ValueError):
        range_days = 90
    range_days = max(7, min(range_days, 365))

    cadence = (request.args.get("cadence", "week") or "week").lower()
    if cadence not in {"day", "week", "month"}:
        cadence = "week"

    now_dt = datetime.utcnow()
    now_date = now_dt.date()
    lookback_start = now_dt - timedelta(days=range_days)

    def _as_date(value: datetime | date | None) -> date:
        """Normalize a datetime/date value to a date for age calculations."""
        if value is None:
            return now_date
        if isinstance(value, datetime):
            return value.date()
        return value

    base_q = Invoice.query.filter(
        Invoice.organization_id == organization_id,
        Invoice.created_at >= lookback_start,
    )

    # Totals and readiness health
    totals_row = (
        db.session.query(
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.grand_total), 0),
            func.coalesce(func.avg(Invoice.grand_total), 0),
            func.coalesce(func.sum(Invoice.tax_total), 0),
        )
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .one()
    )
    total_count, total_amount, avg_amount, total_tax = totals_row

    ready_count = (
        db.session.query(func.count(Invoice.id))
        .filter(
            Invoice.organization_id == organization_id,
            Invoice.created_at >= lookback_start,
            Invoice.processing_status == "READY",
        )
        .scalar()
        or 0
    )

    # Processing, compliance, and risk distributions
    status_rows = (
        db.session.query(Invoice.processing_status, func.count(Invoice.id))
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .group_by(Invoice.processing_status)
        .all()
    )
    status_counts = [
        {"status": status or "UNKNOWN", "count": count}
        for status, count in status_rows
    ]

    compliance_rows = (
        db.session.query(Invoice.compliance_status, func.count(Invoice.id))
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .group_by(Invoice.compliance_status)
        .all()
    )
    compliance_counts = [
        {"status": status or "PENDING", "count": count}
        for status, count in compliance_rows
    ]

    risk_status_rows = (
        db.session.query(Invoice.risk_status, func.count(Invoice.id))
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .group_by(Invoice.risk_status)
        .all()
    )
    risk_status_counts = [
        {"status": status or "PENDING", "count": count}
        for status, count in risk_status_rows
    ]

    # Trend buckets by cadence
    trend_rows = (
        db.session.query(Invoice.created_at, Invoice.grand_total, Invoice.tax_total, Invoice.processing_status)
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .order_by(Invoice.created_at.asc())
        .all()
    )

    def _bucket_label(dt: datetime) -> str:
        if cadence == "day":
            return dt.strftime("%Y-%m-%d")
        if cadence == "month":
            return dt.strftime("%Y-%m")
        iso_year, iso_week, _ = dt.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"

    trend_map: dict[str, dict[str, float]] = {}
    for created_at, grand_total, tax_total, p_status in trend_rows:
        if not created_at:
            continue
        label = _bucket_label(created_at)
        bucket = trend_map.setdefault(label, {"amount": 0.0, "count": 0, "tax": 0.0, "ready": 0})
        bucket["amount"] += float(grand_total or 0)
        bucket["tax"] += float(tax_total or 0)
        bucket["count"] += 1
        if (p_status or "").upper() == "READY":
            bucket["ready"] += 1

    trend = [
        {
            "bucket": label,
            "amount": round(data["amount"], 2),
            "count": data["count"],
            "tax": round(data["tax"], 2),
            "ready": data["ready"],
        }
        for label, data in sorted(trend_map.items())
    ]

    # Top vendors by spend within window
    vendor_rows = (
        db.session.query(
            Invoice.vendor_gst,
            func.coalesce(func.sum(Invoice.grand_total), 0),
            func.count(Invoice.id),
            func.coalesce(func.sum(case((Invoice.processing_status == "READY", Invoice.grand_total), else_=0)), 0),
        )
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .group_by(Invoice.vendor_gst)
        .order_by(func.coalesce(func.sum(Invoice.grand_total), 0).desc())
        .limit(10)
        .all()
    )
    vendors = [
        {
            "vendor": vendor_gst or "Unknown",
            "amount": float(amount or 0),
            "invoices": int(count),
            "ready_amount": float(ready_amount or 0),
        }
        for vendor_gst, amount, count, ready_amount in vendor_rows
    ]

    # Aging buckets (based on invoice_date if available, else created_at)
    aging_buckets = {"0-30": 0, "31-60": 0, "61-90": 0, "90+": 0}
    aging_amounts = {"0-30": 0.0, "31-60": 0.0, "61-90": 0.0, "90+": 0.0}
    ages: list[int] = []
    for inv in base_q.all():
        ref_date = _as_date(inv.invoice_date or inv.created_at)
        age = (now_date - ref_date).days
        ages.append(age)
        bucket = "0-30" if age <= 30 else "31-60" if age <= 60 else "61-90" if age <= 90 else "90+"
        aging_buckets[bucket] += 1
        aging_amounts[bucket] += float(inv.grand_total or 0)

    avg_age = round(sum(ages) / len(ages), 1) if ages else 0.0

    # Overdue heuristic: age > 45 days and not READY (all time for org)
    overdue_count, overdue_amount = (
        db.session.query(func.count(Invoice.id), func.coalesce(func.sum(Invoice.grand_total), 0))
        .filter(
            Invoice.organization_id == organization_id,
            func.coalesce(Invoice.invoice_date, Invoice.created_at) <= now_dt - timedelta(days=45),
            Invoice.processing_status != "READY",
        )
        .one()
    )

    # Heatmap: activity by weekday/hour over the window
    heatmap_counts = [[0 for _ in range(24)] for _ in range(7)]
    for created_at, _, _, _ in trend_rows:
        if not created_at:
            continue
        wd = created_at.weekday()  # 0=Mon
        hr = created_at.hour
        if 0 <= wd < 7 and 0 <= hr < 24:
            heatmap_counts[wd][hr] += 1

    # Risk scores
    risk_scores = (
        db.session.query(RiskScore.composite)
        .join(Invoice, Invoice.id == RiskScore.invoice_id)
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .all()
    )
    risk_values = [float(row[0]) for row in risk_scores if row[0] is not None]
    risk_buckets = {"low": 0, "medium": 0, "high": 0, "critical": 0}
    for value in risk_values:
        if value < 0.25:
            risk_buckets["low"] += 1
        elif value < 0.5:
            risk_buckets["medium"] += 1
        elif value < 0.75:
            risk_buckets["high"] += 1
        else:
            risk_buckets["critical"] += 1

    # Compliance findings within window
    findings_rows = (
        db.session.query(ComplianceFinding.severity, func.count(ComplianceFinding.id))
        .join(Invoice, Invoice.id == ComplianceFinding.invoice_id)
        .filter(Invoice.organization_id == organization_id, ComplianceFinding.created_at >= lookback_start)
        .group_by(ComplianceFinding.severity)
        .all()
    )
    findings = {severity: count for severity, count in findings_rows}

    # Line item taxonomy (HSN/SAC) spend share
    hsn_rows = (
        db.session.query(
            LineItem.hsn_sac,
            func.coalesce(func.sum(LineItem.line_total), 0),
            func.count(LineItem.id),
        )
        .join(Invoice, LineItem.invoice_id == Invoice.id)
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .group_by(LineItem.hsn_sac)
        .order_by(func.coalesce(func.sum(LineItem.line_total), 0).desc())
        .limit(8)
        .all()
    )
    hsn = [
        {
            "code": hsn_code or "Unspecified",
            "amount": float(amount or 0),
            "count": int(count),
        }
        for hsn_code, amount, count in hsn_rows
    ]

    # Assignment load for collaborators
    assignee_rows = (
        db.session.query(User.full_name, func.count(Invoice.id))
        .join(User, User.id == Invoice.assignee_id)
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start)
        .group_by(User.full_name)
        .order_by(func.count(Invoice.id).desc())
        .limit(6)
        .all()
    )
    assignees = [
        {"name": full_name or "Unassigned", "count": int(count)}
        for full_name, count in assignee_rows
    ]

    # Recent events stream (org scoped)
    events_rows = (
        db.session.query(InvoiceEvent.event_type, InvoiceEvent.created_at, InvoiceEvent.invoice_id)
        .join(Invoice, Invoice.id == InvoiceEvent.invoice_id)
        .filter(Invoice.organization_id == organization_id)
        .order_by(InvoiceEvent.created_at.desc())
        .limit(12)
        .all()
    )
    events = [
        {
            "type": etype,
            "invoice_id": invoice_id,
            "created_at": created_at.isoformat() + "Z" if created_at else None,
        }
        for etype, created_at, invoice_id in events_rows
    ]

    # Processing velocity + model confidence
    extraction_rows = (
        db.session.query(Invoice.created_at, Invoice.extracted_at, Invoice.extraction_confidence)
        .filter(Invoice.organization_id == organization_id, Invoice.created_at >= lookback_start, Invoice.extracted_at.isnot(None))
        .order_by(Invoice.created_at.desc())
        .limit(400)
        .all()
    )
    durations_hours: list[float] = []
    confidences: list[float] = []
    for created_at, extracted_at, conf in extraction_rows:
        if created_at and extracted_at:
            durations_hours.append((extracted_at - created_at).total_seconds() / 3600)
        if conf is not None:
            confidences.append(float(conf))

    avg_processing_hours = round(sum(durations_hours) / len(durations_hours), 2) if durations_hours else 0.0
    avg_confidence = round(sum(confidences) / len(confidences), 3) if confidences else 0.0

    response = {
        "window": {
            "days": range_days,
            "start": lookback_start.isoformat() + "Z",
            "end": now_dt.isoformat() + "Z",
            "cadence": cadence,
        },
        "totals": {
            "count": int(total_count),
            "amount": float(total_amount or 0),
            "avg_amount": float(avg_amount or 0),
            "tax": float(total_tax or 0),
            "ready_ratio": float(ready_count) / float(total_count or 1),
        },
        "overdue": {"count": int(overdue_count), "amount": float(overdue_amount or 0)},
        "aging": {
            "buckets": aging_buckets,
            "amounts": {k: round(v, 2) for k, v in aging_amounts.items()},
            "avg_age_days": avg_age,
        },
        "trend": trend,
        "status": {
            "processing": status_counts,
            "compliance": compliance_counts,
            "risk": risk_status_counts,
        },
        "vendors": vendors,
        "hsn": hsn,
        "heatmap": heatmap_counts,
        "risk": {
            "avg": round(sum(risk_values) / len(risk_values), 3) if risk_values else 0.0,
            "min": min(risk_values) if risk_values else 0.0,
            "max": max(risk_values) if risk_values else 0.0,
            "buckets": risk_buckets,
        },
        "findings": findings,
        "events": events,
        "assignees": assignees,
        "processing": {
            "avg_hours": avg_processing_hours,
            "avg_confidence": avg_confidence,
        },
    }

    return jsonify(response)


@web_bp.route("/admin/members", methods=["GET", "POST"])
@login_required
@auth_ext.roles_required("admin")
def manage_members() -> str:
    """Allow admins to generate invites and approve organization members."""

    organization = current_user.organization
    if organization is None:
        flash("Your account is not yet linked to an organization. Contact support.", "danger")
        return redirect(url_for("expenseai_web.dashboard"))

    usage = OrganizationService.member_usage(organization)
    billing_enabled = OrganizationBillingService.is_configured()
    form_name = request.form.get("_form_name") if request.method == "POST" else None

    invite_form = TeamInviteForm(request.form if form_name == "invite" else None, prefix="invite")

    if request.method == "POST" and form_name == "invite":
        if usage.limit_reached:
            flash(OrganizationService.LIMIT_REACHED_MESSAGE, "warning")
            return redirect(url_for("expenseai_web.manage_members"))
        if invite_form.validate_on_submit():
            try:
                invite = OrganizationService.issue_invite(
                    current_user,
                    expires_in_hours=invite_form.expires_in_hours.data,
                    max_uses=invite_form.max_uses.data,
                )
            except ValueError as exc:
                flash(str(exc), "danger")
            else:
                flash(f"Invitation code {invite.code} created.", "success")
        else:
            flash("Please correct the errors in the invite form.", "danger")
        return redirect(url_for("expenseai_web.manage_members"))

    if request.method == "POST" and form_name == "approve":
        user_id_raw = request.form.get("user_id")
        if not user_id_raw:
            flash("Missing member identifier.", "danger")
            return redirect(url_for("expenseai_web.manage_members"))
        try:
            member_id = int(user_id_raw)
        except (TypeError, ValueError):
            flash("Invalid member identifier.", "danger")
            return redirect(url_for("expenseai_web.manage_members"))

        member = OrganizationService.get_member(organization, member_id)
        if not member:
            flash("User not found or not part of your organization.", "danger")
            return redirect(url_for("expenseai_web.manage_members"))
        try:
            OrganizationService.approve_member(current_user, member)
        except ValueError as exc:
            flash(str(exc), "danger")
        else:
            flash(f"{member.full_name} approved successfully.", "success")
        return redirect(url_for("expenseai_web.manage_members"))

    invites = OrganizationService.list_invites(organization)
    pending_users = OrganizationService.list_pending_members(organization)
    active_users = OrganizationService.list_active_members(organization)

    active_contractors = [user for user in active_users if getattr(user, "has_role", lambda *_: False)("contractor")]
    pending_contractors = [user for user in pending_users if getattr(user, "has_role", lambda *_: False)("contractor")]

    return render_template(
        "admin/members.html",
        organization=organization,
        invite_form=invite_form,
        invites=invites,
        pending_users=pending_users,
        active_users=active_users,
        active_contractors=active_contractors,
        pending_contractors=pending_contractors,
        usage=usage,
        billing_enabled=billing_enabled,
        limit_message=OrganizationService.LIMIT_REACHED_MESSAGE,
    )


@web_bp.route("/admin/billing", methods=["GET", "POST"])
@login_required
@auth_ext.roles_required("admin")
def manage_billing() -> str:
    """Allow organization admins to upgrade their seat limits via Razorpay checkout."""

    organization = current_user.organization
    if organization is None:
        flash("Your account is not yet linked to an organization. Contact support.", "danger")
        return redirect(url_for("expenseai_web.dashboard"))

    formdata = request.form if request.method == "POST" else None
    upgrade_form = OrganizationUpgradeForm(organization.user_limit, formdata=formdata, prefix="upgrade")
    if upgrade_form.desired_user_limit.data is None:
        upgrade_form.desired_user_limit.data = max(organization.user_limit + 5, organization.user_limit + 1)

    confirm_form = PaymentConfirmationForm(prefix="confirm")
    usage = OrganizationService.member_usage(organization)
    billing_enabled = OrganizationBillingService.is_configured()

    order_context: dict[str, object] | None = None
    if request.method == "POST":
        if not billing_enabled:
            flash("Payment gateway is not configured. Please contact support to enable upgrades.", "danger")
        elif upgrade_form.validate_on_submit():
            desired_limit = upgrade_form.desired_user_limit.data or organization.user_limit
            try:
                order_context = OrganizationBillingService.create_checkout_order(current_user, organization, desired_limit)
            except (BillingConfigurationError, BillingError) as exc:
                flash(str(exc), "danger")
            else:
                if order_context:
                    key_id = current_app.config.get("RAZORPAY_KEY_ID", "")
                    order_context["key_id"] = key_id
                    order_context["organization_name"] = organization.name
                    flash("Checkout initialized. Complete the payment to unlock additional seats.", "info")
        elif upgrade_form.errors:
            flash("Please correct the highlighted errors before continuing to checkout.", "danger")

    selected_limit = upgrade_form.desired_user_limit.data or organization.user_limit
    try:
        pricing_preview = OrganizationBillingService.build_pricing_breakdown(organization, selected_limit)
    except BillingConfigurationError as exc:
        current_app.logger.warning("Billing configuration error when building pricing preview", exc_info=exc)
        pricing_preview = PricingBreakdown(
            currency=OrganizationBillingService.get_currency(),
            current_limit=organization.user_limit,
            desired_limit=organization.user_limit,
            additional_users=0,
            per_user_price_minor=0,
            total_amount_minor=0,
        )

    billing_context = {
        "currency": pricing_preview.currency,
        "per_user_price_minor": pricing_preview.per_user_price_minor,
        "current_limit": pricing_preview.current_limit,
        "desired_limit": pricing_preview.desired_limit,
        "free_limit": OrganizationService.default_user_limit(),
        "member_count": usage.total,
        "active_members": usage.active,
        "pending_members": usage.pending,
        "remaining_slots": usage.remaining,
        "is_payment_configured": billing_enabled,
        "razorpay_key_id": current_app.config.get("RAZORPAY_KEY_ID", ""),
        "order": order_context,
    }

    transactions = organization.subscriptions
    transaction_rows = [
        {
            "created_at": tx.created_at,
            "order_id": tx.order_id,
            "payment_id": tx.payment_id,
            "additional_users": tx.additional_users,
            "purchased_user_limit": tx.purchased_user_limit,
            "amount_label": OrganizationBillingService.format_currency(tx.amount_minor, tx.currency),
        }
        for tx in transactions
    ]

    try:
        per_user_minor = OrganizationBillingService.get_per_user_price_minor()
    except BillingConfigurationError:
        per_user_minor = pricing_preview.per_user_price_minor
    per_user_price_label = OrganizationBillingService.format_currency(per_user_minor, pricing_preview.currency)
    total_amount_label = OrganizationBillingService.format_currency(pricing_preview.total_amount_minor, pricing_preview.currency)
    zero_amount_label = OrganizationBillingService.format_currency(0, pricing_preview.currency)

    return render_template(
        "admin/billing.html",
        organization=organization,
        usage=usage,
        upgrade_form=upgrade_form,
        confirm_form=confirm_form,
        pricing_preview=pricing_preview,
        billing_context=billing_context,
        transactions=transactions,
        per_user_price_label=per_user_price_label,
        transaction_rows=transaction_rows,
        total_amount_label=total_amount_label,
        zero_amount_label=zero_amount_label,
    )


@web_bp.route("/admin/billing/confirm", methods=["POST"])
@login_required
@auth_ext.roles_required("admin")
def confirm_billing() -> Response:
    """Handle Razorpay payment confirmations and persist the upgraded seat limit."""

    organization = current_user.organization
    if organization is None:
        flash("Your account is not yet linked to an organization. Contact support.", "danger")
        return redirect(url_for("expenseai_web.dashboard"))

    if not OrganizationBillingService.is_configured():
        flash("Payment gateway is not configured. Please contact support.", "danger")
        return redirect(url_for("expenseai_web.manage_billing"))

    form = PaymentConfirmationForm(prefix="confirm")
    current_app.logger.debug("Billing confirm payload: %s", request.form.to_dict(flat=False))
    if not form.validate_on_submit():
        flash("Payment confirmation data was incomplete. Please retry the checkout flow.", "danger")
        return redirect(url_for("expenseai_web.manage_billing"))

    try:
        desired_limit = int(form.desired_user_limit.data)
    except (TypeError, ValueError):
        flash("Unable to determine the requested seat limit from the payment confirmation.", "danger")
        return redirect(url_for("expenseai_web.manage_billing"))

    try:
        subscription = OrganizationBillingService.verify_and_record_payment(
            current_user,
            organization,
            order_id=form.razorpay_order_id.data,
            payment_id=form.razorpay_payment_id.data,
            signature=form.razorpay_signature.data,
            desired_limit=desired_limit,
        )
    except (PaymentVerificationError, BillingConfigurationError, BillingError) as exc:
        flash(str(exc), "danger")
        return redirect(url_for("expenseai_web.manage_billing"))

    flash(
        f"Payment confirmed. Your organization can now onboard up to {subscription.purchased_user_limit} users.",
        "success",
    )
    return redirect(url_for("expenseai_web.manage_billing"))


@web_bp.route("/health")
def health() -> Response:
    """Expose a simple health-check endpoint for orchestration systems."""
    db_ok = True
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover - defensive only
        current_app.logger.exception("Database health check failed")
        db_ok = False
    payload = {
        "app": current_app.config.get("APP_NAME", "expenseai"),
        "version": current_app.config.get("VERSION", "unknown"),
        "environment": current_app.config.get("ENV", "development"),
        "database": db_ok,
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }
    return jsonify(payload)


@web_bp.route("/health/ai")
def health_ai() -> Response:
    """Return status about the Finvela API client plumbing."""
    status = gemini_client.healthcheck(current_app)
    return jsonify(status)


@web_bp.route("/events/stream")
@login_required
def events_stream() -> Response:
    """Stream invoice events to connected clients using SSE."""

    org_id = getattr(current_user, "organization_id", None)
    if org_id is None:
        abort(403)

    def generate(last_seen: int | None):
        current_last = last_seen or 0
        try:
            yield "retry: 3000\n\n"
            while True:
                events = (
                    InvoiceEvent.query.join(Invoice)
                    .filter(
                        InvoiceEvent.id > current_last,
                        Invoice.organization_id == org_id,
                    )
                    .order_by(InvoiceEvent.id.asc())
                    .limit(50)
                    .all()
                )
                if events:
                    for event in events:
                        current_last = event.id
                        payload = json.dumps(event.as_dict())
                        yield f"id: {event.id}\n"
                        yield "event: invoice\n"
                        yield f"data: {payload}\n\n"
                time.sleep(1)
        except GeneratorExit:  # pragma: no cover - connection closed
            current_app.logger.debug("SSE client disconnected")
        finally:
            db.session.remove()

    last_event_id = request.headers.get("Last-Event-ID")
    last_seen_int = None
    if last_event_id:
        try:
            last_seen_int = int(last_event_id)
        except ValueError:
            last_seen_int = None

    response = Response(stream_with_context(generate(last_seen_int)), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response


@web_bp.app_context_processor
def inject_template_globals() -> dict[str, object]:
    """Share metadata with templates such as app version and AI status."""
    ai_status = gemini_client.healthcheck(current_app)
    return {
        "app_version": current_app.config.get("VERSION", "dev"),
        "app_name": current_app.config.get("APP_NAME", "Finvela"),
        "ai_status": ai_status,
        "has_vendor_module": "expenseai_vendor" in current_app.blueprints,
        "now": datetime.utcnow,
    }
