"""Alerts, assignments and manager lookup, built on native Frappe features
(Notification Log bell alerts, email queue, ToDo assignments, Employee hierarchy)."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, get_url_to_form


def get_manager(board, user: str | None) -> str | None:
	"""Manager of ``user``: Employee 'Reports To' when enabled, else the board's default manager."""
	if user and cint(board.get("use_employee_hierarchy")) and frappe.db.table_exists("Employee"):
		reports_to = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "reports_to")
		if reports_to:
			manager_user = frappe.db.get_value("Employee", reports_to, "user_id")
			if manager_user:
				return manager_user
	return board.get("default_manager")


def notify(board, users, subject: str, message: str, tracker, email: bool | None = None):
	users = [u for u in dict.fromkeys(users or []) if u and u not in ("Guest",)]
	if not users:
		return
	link = get_url_to_form("Process Tracker", tracker.name)
	body = f"{message}<br><br><a href='{link}'>{_('Open item')}</a>"
	for user in users:
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": user,
				"type": "Alert",
				"document_type": "Process Tracker",
				"document_name": tracker.name,
				"subject": subject,
				"email_content": body,
				"from_user": "Administrator",
			}
		).insert(ignore_permissions=True)

	send_email = cint(board.get("send_email_alerts")) if email is None else email
	if send_email:
		recipients = [
			e for e in (frappe.db.get_value("User", u, "email") for u in users) if e and "@" in e
		]
		if recipients:
			try:
				frappe.sendmail(
					recipients=recipients,
					subject=subject,
					message=body,
					reference_doctype="Process Tracker",
					reference_name=tracker.name,
					now=False,
				)
			except frappe.OutgoingEmailError:
				# No outgoing email account yet: the bell notification above still reaches the user.
				pass


def sync_assignment(tracker, board):
	"""Keep exactly one open ToDo on the tracker, for the current responsible user."""
	if not cint(board.get("assign_todo")) or not tracker.responsible:
		return
	open_todos = frappe.get_all(
		"ToDo",
		filters={"reference_type": "Process Tracker", "reference_name": tracker.name, "status": "Open"},
		fields=["name", "allocated_to"],
	)
	for todo in open_todos:
		if todo.allocated_to != tracker.responsible or tracker.status not in ("Open", "On Hold"):
			frappe.db.set_value("ToDo", todo.name, "status", "Closed" if tracker.status != "Open" else "Cancelled")

	if tracker.status not in ("Open", "On Hold"):
		return
	if any(t.allocated_to == tracker.responsible for t in open_todos):
		frappe.db.set_value(
			"ToDo",
			{"reference_type": "Process Tracker", "reference_name": tracker.name, "status": "Open"},
			{"date": tracker.stage_due_on and str(tracker.stage_due_on)[:10],
			 "description": _stage_description(tracker)},
		)
		return
	frappe.get_doc(
		{
			"doctype": "ToDo",
			"allocated_to": tracker.responsible,
			"reference_type": "Process Tracker",
			"reference_name": tracker.name,
			"description": _stage_description(tracker),
			"date": tracker.stage_due_on and str(tracker.stage_due_on)[:10],
			"priority": "High" if tracker.priority in ("High", "Urgent") else "Medium",
			"assigned_by": frappe.session.user,
		}
	).insert(ignore_permissions=True)


def _stage_description(tracker) -> str:
	return _("{0}: {1}").format(tracker.current_stage, tracker.title)
