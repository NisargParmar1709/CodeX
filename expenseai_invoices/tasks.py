"""Celery tasks for workspace payment reminders and notifications."""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

from celery.utils.log import get_task_logger
from flask import url_for
from sqlalchemy import and_

from expenseai.celery_app import celery
from expenseai_ext.db import db
from expenseai_ext.email import send_email
from expenseai_models.contract_workspace import ContractWorkspace

logger = get_task_logger(__name__)


def _creator_email(workspace: ContractWorkspace) -> str | None:
    user = getattr(workspace, "created_by_user", None)
    if user and getattr(user, "email", None):
        return user.email
    return None


def _send_email_safely(*, subject: str, recipients: Iterable[str], html_template: str, text_template: str, context: dict) -> bool:
    recipient_list = [r for r in recipients if r]
    if not recipient_list:
        return False


def _workspace_url(workspace_id: int) -> str:
    try:
        return url_for("expenseai_web.workspace_detail_page", workspace_id=workspace_id, _external=True)
    except Exception:
        return url_for("expenseai_web.workspace_detail_page", workspace_id=workspace_id)
    try:
        send_email(
            subject=subject,
            recipients=recipient_list,
            html_template=html_template,
            text_template=text_template,
            context=context,
        )
        return True
    except Exception:
        logger.exception("workspace_email_send_failed", extra={"subject": subject, "recipients": recipient_list})
        return False


@celery.task(name="expenseai_invoices.send_payment_reminders")
def send_payment_reminders() -> dict[str, int]:
    """Send countdown reminders to workspace creators and final notice to vendors."""

    today = datetime.utcnow().date()
    pending = (
        ContractWorkspace.query.filter(
            and_(
                ContractWorkspace.end_date.isnot(None),
                ContractWorkspace.payment_confirmed.is_(False),
            )
        )
        .all()
    )

    reminder_count = 0
    vendor_notice_count = 0
    for workspace in pending:
        if not workspace.end_date:
            continue

        days_left = (workspace.end_date - today).days
        workspace_url = _workspace_url(workspace.id)
        creator_email = _creator_email(workspace)

        if 1 <= days_left <= 5:
            already_sent = workspace.last_payment_reminder_days_left == days_left
            if not already_sent and creator_email:
                context = {
                    "workspace": workspace,
                    "days_left": days_left,
                    "workspace_url": workspace_url,
                }
                sent = _send_email_safely(
                    subject=f"{days_left} days left to pay {workspace.name}",
                    recipients=[creator_email],
                    html_template="email/workspace_payment_reminder.html",
                    text_template="email/workspace_payment_reminder.txt",
                    context=context,
                )
                if sent:
                    reminder_count += 1
                    workspace.last_payment_reminder_days_left = days_left
                    workspace.last_payment_reminder_at = datetime.utcnow()

        if days_left == 0 and workspace.final_vendor_notice_sent_at is None:
            vendor_email = getattr(workspace, "contractor_email", None)
            recipients = [email for email in {vendor_email, creator_email} if email]
            if recipients:
                context = {
                    "workspace": workspace,
                    "workspace_url": workspace_url,
                }
                sent = _send_email_safely(
                    subject=f"Payment pending for {workspace.name}",
                    recipients=recipients,
                    html_template="email/workspace_payment_vendor_notice.html",
                    text_template="email/workspace_payment_vendor_notice.txt",
                    context=context,
                )
                if sent:
                    vendor_notice_count += 1
                    workspace.final_vendor_notice_sent_at = datetime.utcnow()

        if workspace.payment_confirmed:
            # Skip further reminders for confirmed workspaces processed in the same run
            continue

    db.session.commit()
    return {"reminders_sent": reminder_count, "vendor_notices_sent": vendor_notice_count}
