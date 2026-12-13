"""Configurable rule engine.

Registered for every doctype (``doc_events["*"]`` in hooks.py) but returns in
microseconds for doctypes that no enabled Control Board has a rule for, using
a cached map {doctype: [rules]} that is cleared whenever a board is saved.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint

from business_control_center.engine import activity, notifications, resolver
from business_control_center.engine import tracker as engine

CACHE_KEY = "bcc_rule_map"

METHOD_TO_EVENTS = {
	"after_insert": ("After Insert",),
	"on_update": ("On Update",),
	"on_submit": ("On Submit",),
	"on_cancel": ("On Cancel",),
	"on_change": ("On Change",),
}

# Documents of these types are activity on an existing item, not items themselves.
NOT_LINKED = {"Communication", "Comment", "ToDo"}

SKIP_DOCTYPES = {
	"Process Tracker",
	"Control Board",
	"Process Stage Log",
	"Process Linked Document",
	"Notification Log",
	"Version",
	"Error Log",
	"Scheduled Job Log",
	"Email Queue",
	"Activity Log",
	"Access Log",
	"Route History",
}


def get_rule_map() -> dict:
	rule_map = frappe.cache.get_value(CACHE_KEY)
	if rule_map is not None:
		return rule_map
	rule_map = {}
	boards = frappe.get_all("Control Board", filters={"enabled": 1}, pluck="name")
	for board in boards:
		for rule in frappe.get_all(
			"Stage Automation Rule",
			filters={"parent": board, "parenttype": "Control Board", "enabled": 1},
			fields=[
				"name",
				"idx",
				"reference_doctype",
				"event",
				"condition",
				"action",
				"target_stage",
				"create_if_missing",
				"allow_backward",
				"responsible_field",
			],
			order_by="idx asc",
		):
			rule["board"] = board
			rule_map.setdefault(rule.reference_doctype, []).append(rule)
	frappe.cache.set_value(CACHE_KEY, rule_map)
	return rule_map


def clear_rule_cache():
	frappe.cache.delete_value(CACHE_KEY)


def handle_event(doc, method=None):
	"""doc_events entry point."""
	if doc.doctype in SKIP_DOCTYPES:
		return
	if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
		return
	events = METHOD_TO_EVENTS.get(method)
	if not events:
		return
	rules = [r for r in get_rule_map().get(doc.doctype, ()) if r.event in events]
	if not rules:
		return
	guard = f"bcc::{doc.doctype}::{doc.name}::{method}"
	if frappe.flags.get(guard):
		return
	frappe.flags[guard] = True
	try:
		for rule in rules:
			_run_rule_safely(doc, rule)
	finally:
		frappe.flags.pop(guard, None)


def _run_rule_safely(doc, rule):
	savepoint = "bcc_rule"
	frappe.db.savepoint(savepoint)
	try:
		apply_rule(doc, rule)
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		frappe.log_error(
			title=_("Business Control Center rule failed for {0} {1}").format(doc.doctype, doc.name),
			reference_doctype=doc.doctype,
			reference_name=doc.name,
		)


def condition_matches(doc, rule) -> bool:
	condition = (rule.condition or "").strip()
	previous = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None

	def has_changed(fieldname):
		if previous is None:
			return True
		return previous.get(fieldname) != doc.get(fieldname)

	context = {"doc": doc, "previous": previous, "has_changed": has_changed}
	if not condition:
		return True
	result = bool(frappe.safe_eval(condition, None, context))
	if result and rule.event in ("On Change", "On Update") and previous is not None:
		# Only fire on the transition, not on every later save.
		try:
			before = bool(frappe.safe_eval(condition, None, {**context, "doc": previous}))
		except Exception:
			before = False
		return not before
	return result


def apply_rule(doc, rule) -> str | None:
	if not condition_matches(doc, rule):
		return None

	responsible = doc.get(rule.responsible_field) if rule.responsible_field else None
	if responsible in ("Administrator", "Guest") or (responsible and not frappe.db.exists("User", responsible)):
		responsible = None
	trigger = _("{0} {1}: {2}").format(_(doc.doctype), doc.name, rule.event.lower())

	name = resolver.resolve(doc, rule.board)
	if not name:
		if rule.action == "Create Tracker" or cint(rule.create_if_missing):
			tracker = engine.create_tracker(rule.board, doc, rule.target_stage or None, responsible)
			return tracker.name
		return None

	tracker = frappe.get_doc("Process Tracker", name)
	if rule.responsible_field == "owner":
		# Whoever typed the document (or the engineer whose review drafted it) is not
		# necessarily the salesperson: on a known deal the stage goes back to the deal owner.
		responsible = None
	if doc.doctype not in NOT_LINKED:
		engine.link_document(tracker, doc, save=False)
	else:
		activity.record_touch(
			tracker,
			engine.get_board(tracker.board),
			counts_as_follow_up=is_customer_contact(doc),
		)

	action = rule.action
	if (
		responsible
		and action in ("Move to Stage", "Create Tracker")
		and rule.target_stage == tracker.current_stage
		and responsible != tracker.responsible
	):
		# e.g. the Opportunity owner takes over the request that started as a Lead.
		tracker.responsible = responsible
		tracker.manager = notifications.get_manager(engine.get_board(tracker.board), responsible) or tracker.manager
	if action in ("Move to Stage", "Create Tracker") and rule.target_stage:
		engine.move_to_stage(
			tracker,
			rule.target_stage,
			trigger,
			allow_backward=cint(rule.allow_backward),
			responsible=responsible,
			save=False,
		)
	elif action == "Mark Won":
		engine.close_tracker(tracker, "Won", trigger, save=False)
	elif action == "Mark Lost":
		engine.close_tracker(tracker, "Lost", trigger, save=False)
	elif action == "Block":
		engine.set_blocked(tracker, True, trigger, save=False)
	elif action == "Unblock":
		engine.set_blocked(tracker, False, save=False)

	activity.ensure_follow_up_planned(tracker, engine.get_board(tracker.board))
	tracker.save(ignore_permissions=True)
	return tracker.name


def is_customer_contact(doc) -> bool:
	"""Outgoing email / call / message, or a note written on the deal, counts as a follow up."""
	if doc.doctype == "Communication":
		return doc.get("sent_or_received") == "Sent" or doc.get("communication_medium") in ("Phone", "Meeting", "Chat")
	if doc.doctype == "Comment":
		return doc.get("comment_type") in ("Comment", "Info") and doc.get("owner") not in ("Administrator", "Guest")
	return False
