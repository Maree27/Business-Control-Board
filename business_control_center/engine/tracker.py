"""Core operations on Process Trackers: create, move, close, block, link documents."""

from __future__ import annotations

from collections import Counter

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, now_datetime

from business_control_center.engine import activity, notifications, sla
from business_control_center.engine import business_days as bd

OPEN_STATUSES = ("Open", "On Hold")

# Fields on ERPNext documents copied onto the tracker so the board can show them without joins.
PARTY_FIELDS = {
	"Lead": {"lead": "name", "party_name": "company_name", "company": "company"},
	"Opportunity": {
		"opportunity": "name",
		"party_name": "customer_name",
		"company": "company",
		"expected_value": "opportunity_amount",
		"currency": "currency",
	},
	"Quotation": {
		"quotation": "name",
		"party_name": "customer_name",
		"company": "company",
		"expected_value": "grand_total",
		"currency": "currency",
	},
	"Sales Order": {
		"sales_order": "name",
		"customer": "customer",
		"party_name": "customer_name",
		"company": "company",
		"expected_value": "grand_total",
		"currency": "currency",
	},
	"Project": {"project": "name", "company": "company", "customer": "customer"},
	"Customer": {"customer": "name", "party_name": "customer_name"},
}


def get_board(board_name: str):
	return frappe.get_cached_doc("Control Board", board_name)


def create_tracker(board_name: str, source_doc=None, stage: str | None = None, responsible: str | None = None):
	board = get_board(board_name)
	first = board.get_stage(stage) if stage else board.stages[0]
	if not first:
		frappe.throw(_("Stage {0} does not exist on board {1}").format(stage, board_name))

	tracker = frappe.new_doc("Process Tracker")
	tracker.board = board.name
	tracker.company = board.company
	tracker.status = "Open"
	if source_doc is not None:
		tracker.reference_doctype = source_doc.doctype
		tracker.reference_name = source_doc.name
		sync_party_fields(tracker, source_doc)
	tracker.responsible = responsible or _pick_responsible(board, first, None) or frappe.session.user
	tracker.manager = notifications.get_manager(board, tracker.responsible)
	_enter_stage(tracker, board, first, triggered_by=_describe(source_doc, "created"), responsible=tracker.responsible)
	tracker.insert(ignore_permissions=True)
	if source_doc is not None:
		link_document(tracker, source_doc, save=True)
	return tracker


def sync_party_fields(tracker, doc):
	auto_title = build_title(tracker)
	mapping = PARTY_FIELDS.get(doc.doctype, {})
	for target, source in mapping.items():
		value = doc.get(source) if source != "name" else doc.name
		overwrite = target in ("quotation", "sales_order", "expected_value", "currency", "customer")
		if value and (overwrite or not tracker.get(target)):
			tracker.set(target, value)
	if doc.doctype in ("Opportunity", "Quotation"):
		party_type = doc.get("opportunity_from") or doc.get("quotation_to")
		party = doc.get("party_name")
		if party_type == "Customer" and party:
			tracker.customer = party
		elif party_type == "Lead" and party and not tracker.lead:
			tracker.lead = party
	if doc.doctype == "Lead" and not tracker.party_name:
		tracker.party_name = doc.get("company_name") or doc.get("lead_name")
	# Keep the title in step with the party, unless someone typed their own title.
	if not tracker.title or tracker.title == auto_title or tracker.is_new():
		tracker.title = build_title(tracker)


def build_title(tracker) -> str:
	"""Customer or company name. Document numbers are shown as links on the card instead."""
	return tracker.party_name or tracker.customer or tracker.lead or _("New Request")



def link_document(tracker, doc, stage: str | None = None, save: bool = True):
	"""Remember a related ERPNext document on the tracker and stamp the tracker on the document."""
	stage = stage or tracker.current_stage
	status = doc.get("status") or ("Submitted" if doc.get("docstatus") == 1 else "Draft")
	existing = next(
		(row for row in tracker.linked_documents if row.link_doctype == doc.doctype and row.link_name == doc.name),
		None,
	)
	if existing:
		existing.document_status = status
	else:
		tracker.append(
			"linked_documents",
			{
				"link_doctype": doc.doctype,
				"link_name": doc.name,
				"stage": stage,
				"document_status": status,
				"linked_on": now_datetime(),
			},
		)
	sync_party_fields(tracker, doc)
	tracker.last_activity_on = now_datetime()
	tracker.is_stalled = 0

	meta = frappe.get_meta(doc.doctype)
	if meta.has_field("process_tracker") and doc.get("process_tracker") != tracker.name:
		doc.db_set("process_tracker", tracker.name, update_modified=False)
		doc.process_tracker = tracker.name
	if save:
		tracker.save(ignore_permissions=True)


def move_to_stage(
	tracker,
	stage_name: str,
	triggered_by: str | None = None,
	allow_backward: bool = False,
	responsible: str | None = None,
	save: bool = True,
) -> bool:
	"""Move an open tracker to ``stage_name``. Returns True when the stage changed."""
	if tracker.status not in OPEN_STATUSES:
		return False
	board = get_board(tracker.board)
	target = board.get_stage(stage_name)
	if not target:
		frappe.throw(_("Stage {0} does not exist on board {1}").format(stage_name, tracker.board))

	current_index = cint(tracker.stage_index)
	if target.idx == current_index:
		return False
	if target.idx < current_index and not allow_backward:
		return False

	now = now_datetime()
	_close_open_log(tracker, board, now)

	# Record stages that were jumped over, so reports show they were skipped.
	if target.idx > current_index + 1:
		for stage in board.stages:
			if current_index < stage.idx < target.idx:
				tracker.append(
					"stage_history",
					{
						"stage": stage.stage_name,
						"entered_on": now,
						"exited_on": now,
						"result": "Skipped",
						"sla_days": stage.sla_days,
						"triggered_by": triggered_by,
					},
				)

	_enter_stage(tracker, board, target, triggered_by, responsible)
	if cint(target.is_final):
		_close(tracker, "Won", now)
	if save:
		tracker.save(ignore_permissions=True)
	return True


def close_tracker(tracker, status: str, triggered_by: str | None = None, reason: str | None = None, save=True):
	if tracker.status not in OPEN_STATUSES:
		return False
	board = get_board(tracker.board)
	now = now_datetime()
	if status == "Won":
		final = next((s for s in board.stages if cint(s.is_final)), None)
		if final and final.stage_name != tracker.current_stage:
			return move_to_stage(tracker, final.stage_name, triggered_by, allow_backward=True, save=save)
	_close_open_log(tracker, board, now, note=triggered_by)
	_close(tracker, status, now)
	if reason:
		tracker.add_comment("Comment", _("Closed as {0}: {1}").format(status, reason))
	if save:
		tracker.save(ignore_permissions=True)
	return True


def set_blocked(tracker, blocked: bool, reason: str | None = None, save=True):
	if blocked:
		if not reason:
			frappe.throw(_("Please give a reason for blocking this item."))
		tracker.is_blocked = 1
		tracker.blocked_reason = reason
		tracker.blocked_since = now_datetime()
		tracker.blocked_by = frappe.session.user
		tracker.add_comment("Comment", _("Blocked: {0}").format(reason))
		board = get_board(tracker.board)
		notifications.notify(
			board,
			[tracker.manager],
			_("Blocked: {0}").format(tracker.title),
			_("{0} was blocked in stage <b>{1}</b>. Reason: {2}").format(tracker.title, tracker.current_stage, reason),
			tracker,
		)
	else:
		if tracker.is_blocked:
			tracker.add_comment("Comment", _("Unblocked (was: {0})").format(tracker.blocked_reason or ""))
		tracker.is_blocked = 0
		tracker.blocked_reason = None
		tracker.blocked_since = None
		tracker.blocked_by = None
	tracker.last_activity_on = now_datetime()
	if save:
		tracker.save(ignore_permissions=True)


# ---------------------------------------------------------------- internals


def _enter_stage(tracker, board, stage, triggered_by=None, responsible=None):
	now = now_datetime()
	previous_responsible = tracker.responsible
	tracker.current_stage = stage.stage_name
	tracker.stage_index = stage.idx
	tracker.stage_started_on = now
	tracker.last_activity_on = now
	tracker.warning_sent = 0
	tracker.overdue_alert_sent = 0
	tracker.escalation_level = 0
	tracker.is_stalled = 0
	tracker.responsible = (
		responsible or _pick_responsible(board, stage, tracker.responsible, deal_owner(tracker)) or tracker.responsible
	)
	tracker.manager = notifications.get_manager(board, tracker.responsible) or tracker.manager
	activity.ensure_follow_up_planned(tracker, board)
	due = sla.compute_due(board.name, stage, now, tracker.next_follow_up_on)
	tracker.stage_due_on = due
	tracker.append(
		"stage_history",
		{
			"stage": stage.stage_name,
			"entered_on": now,
			"due_on": due,
			"result": "In Progress",
			"responsible": tracker.responsible,
			"sla_days": stage.sla_days,
			"triggered_by": triggered_by,
		},
	)
	tracker.flags.stage_changed = True
	tracker.flags.previous_responsible = previous_responsible


def _close_open_log(tracker, board, now, note=None):
	holidays = sla.get_holidays(board.name)
	for row in tracker.stage_history:
		if row.result == "In Progress":
			row.exited_on = now
			row.business_days_taken = bd.business_days_between(get_datetime(row.entered_on), now, holidays)
			row.result = "Late" if row.due_on and now > get_datetime(row.due_on) else "On Time"
			row.escalation_level = max(cint(row.escalation_level), cint(tracker.escalation_level))
			if note and not row.triggered_by:
				row.triggered_by = note


def _close(tracker, status, now):
	tracker.status = status
	tracker.sla_status = "Completed"
	tracker.is_blocked = 0
	tracker.is_stalled = 0
	tracker.days_overdue = 0
	tracker.last_activity_on = now
	tracker.flags.closed = True


def _pick_responsible(board, stage, current: str | None, owner: str | None = None) -> str | None:
	"""Stage default, else the deal owner (the salesperson), else whoever has it now."""
	if stage.default_responsible:
		return stage.default_responsible
	if not stage.responsible_role:
		return owner or current
	for user in (owner, current):
		if user and stage.responsible_role in frappe.get_roles(user):
			return user
	return least_loaded_user(stage.responsible_role, board.name) or current


def deal_owner(tracker) -> str | None:
	"""The salesperson who owns the deal: Opportunity owner, else Lead owner."""
	candidates = []
	if tracker.get("opportunity"):
		candidates.append(frappe.db.get_value("Opportunity", tracker.opportunity, "opportunity_owner"))
	if tracker.get("lead"):
		candidates.append(frappe.db.get_value("Lead", tracker.lead, "lead_owner"))
	for user in candidates:
		if user and user not in ("Administrator", "Guest") and frappe.db.get_value("User", user, "enabled"):
			return user
	return None


def least_loaded_user(role: str, board_name: str) -> str | None:
	users = frappe.get_all(
		"Has Role",
		filters={"role": role, "parenttype": "User", "parent": ("not in", ("Administrator", "Guest"))},
		pluck="parent",
		distinct=True,
	)
	users = [u for u in users if frappe.db.get_value("User", u, "enabled")]
	if not users:
		return None
	load = Counter(
		frappe.get_all(
			"Process Tracker",
			filters={"board": board_name, "status": ("in", OPEN_STATUSES), "responsible": ("in", users)},
			pluck="responsible",
		)
	)
	return sorted(users, key=lambda u: (load.get(u, 0), u))[0]


def _describe(doc, verb: str) -> str | None:
	if doc is None:
		return None
	return f"{doc.doctype} {doc.name} {verb}"


def find_open_tracker(filters: dict) -> str | None:
	filters = dict(filters)
	filters["status"] = ("in", OPEN_STATUSES)
	name = frappe.db.get_value("Process Tracker", filters, "name", order_by="creation desc")
	if name:
		return name
	filters.pop("status")
	return frappe.db.get_value("Process Tracker", filters, "name", order_by="creation desc")


def refresh_sla(tracker, board=None):
	return sla.evaluate(tracker, board)

