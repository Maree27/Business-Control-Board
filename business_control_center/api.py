"""Whitelisted API used by the Process Board page and the ERPNext form buttons."""

from __future__ import annotations

from collections import Counter

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from business_control_center.engine import resolver, sla
from business_control_center.engine import tracker as engine

CARD_FIELDS = [
	"name",
	"title",
	"board",
	"current_stage",
	"stage_index",
	"status",
	"sla_status",
	"priority",
	"responsible",
	"manager",
	"is_blocked",
	"blocked_reason",
	"is_stalled",
	"stage_started_on",
	"stage_due_on",
	"sla_elapsed_percent",
	"business_days_in_stage",
	"days_overdue",
	"escalation_level",
	"next_follow_up_on",
	"last_follow_up_on",
	"follow_up_missed",
	"customer",
	"party_name",
	"lead",
	"opportunity",
	"quotation",
	"sales_order",
	"expected_value",
	"currency",
	"last_activity_on",
]


@frappe.whitelist()
def get_boards():
	return frappe.get_all(
		"Control Board", filters={"enabled": 1}, fields=["name", "board_type"], order_by="creation asc"
	)


@frappe.whitelist()
def get_board_data(board: str, filters: str | dict | None = None):
	frappe.has_permission("Process Tracker", "read", throw=True)
	doc = frappe.get_cached_doc("Control Board", board)
	filters = frappe.parse_json(filters) if filters else {}

	query_filters = {"board": board}
	show_closed = cint(filters.get("show_closed"))
	if show_closed:
		query_filters["modified"] = (">=", frappe.utils.add_days(now_datetime(), -30))
	else:
		query_filters["status"] = ("in", ("Open", "On Hold"))
	for key in ("responsible", "customer", "priority"):
		if filters.get(key):
			query_filters[key] = filters[key]
	if filters.get("only_mine"):
		query_filters["responsible"] = frappe.session.user
	or_filters = None
	if filters.get("attention"):
		or_filters = {
			"sla_status": ("in", ("Overdue", "Due Soon")),
			"follow_up_missed": 1,
			"is_blocked": 1,
		}
	if filters.get("search"):
		like = f"%{filters['search']}%"
		if or_filters:
			query_filters["title"] = ("like", like)
		or_filters = or_filters or {
			"title": ("like", like),
			"party_name": ("like", like),
			"name": ("like", like),
			"opportunity": ("like", like),
			"quotation": ("like", like),
		}

	cards = frappe.get_list(
		"Process Tracker",
		filters=query_filters,
		or_filters=or_filters,
		fields=CARD_FIELDS,
		order_by="days_overdue desc, stage_due_on asc",
		limit_page_length=2000,
	)

	attach_related_records(cards, doc)

	user_names = {}
	for card in cards:
		for field in ("responsible", "manager"):
			user = card.get(field)
			if user and user not in user_names:
				user_names[user] = frappe.utils.get_fullname(user)

	columns = []
	for stage in doc.stages:
		stage_cards = [c for c in cards if c.current_stage == stage.stage_name]
		open_cards = [c for c in stage_cards if c.status in ("Open", "On Hold")]
		overdue = len([c for c in open_cards if c.sla_status == "Overdue"])
		wip_limit = cint(stage.wip_limit)
		columns.append(
			{
				"stage": stage.stage_name,
				"idx": stage.idx,
				"sla_days": flt(stage.sla_days),
				"color": stage.color,
				"wip_limit": wip_limit,
				"is_final": cint(stage.is_final),
				"is_skippable": cint(stage.is_skippable),
				"action_hint": stage.action_hint,
				"quick_create_doctype": stage.quick_create_doctype,
				"count": len(open_cards),
				"overdue": overdue,
				"value": sum(flt(c.expected_value) for c in open_cards),
				"bottleneck": bool(
					(wip_limit and len(open_cards) > wip_limit)
					or (len(open_cards) >= 3 and overdue / len(open_cards) >= 0.5)
				),
			}
		)

	open_cards = [c for c in cards if c.status in ("Open", "On Hold")]
	summary = {
		"open": len(open_cards),
		"on_track": len([c for c in open_cards if c.sla_status in ("On Track", "No SLA")]),
		"due_soon": len([c for c in open_cards if c.sla_status == "Due Soon"]),
		"overdue": len([c for c in open_cards if c.sla_status == "Overdue"]),
		"blocked": len([c for c in open_cards if c.is_blocked]),
		"stalled": len([c for c in open_cards if c.is_stalled]),
		"missed_follow_ups": len([c for c in open_cards if c.follow_up_missed]),
		"pipeline_value": sum(flt(c.expected_value) for c in open_cards),
		"won_30_days": frappe.db.count(
			"Process Tracker",
			{"board": board, "status": "Won", "modified": (">=", frappe.utils.add_days(now_datetime(), -30))},
		),
	}
	return {
		"board": {"name": doc.name, "board_type": doc.board_type, "description": doc.description},
		"columns": columns,
		"cards": cards,
		"summary": summary,
		"users": user_names,
		"can_move": frappe.has_permission("Process Tracker", "write"),
		"server_time": now_datetime(),
	}


# Most advanced document first: used when the stage has no document of its own yet.
RECORD_PRIORITY = [
	"Sales Order",
	"Quotation",
	"Supplier Quotation",
	"Request for Quotation",
	"Engineering Review",
	"Site Survey",
	"Opportunity",
	"Lead",
]
# Shown as chips on the card, in process order.
CHIP_ORDER = [
	"Lead",
	"Opportunity",
	"Site Survey",
	"Engineering Review",
	"Request for Quotation",
	"Supplier Quotation",
	"Quotation",
	"Sales Order",
	"Customer",
]
STAGE_DOCTYPE_OVERRIDE = {"Sales Follow Up": "Quotation"}


def attach_related_records(cards, board):
	"""Give every card its related ERPNext records and the record to open for its current stage."""
	if not cards:
		return
	rows = frappe.get_all(
		"Process Linked Document",
		filters={"parenttype": "Process Tracker", "parent": ("in", [c.name for c in cards])},
		fields=["parent", "link_doctype", "link_name", "linked_on"],
		order_by="linked_on asc",
	)
	latest = {}
	counts = {}
	for row in rows:
		latest.setdefault(row.parent, {})[row.link_doctype] = row.link_name
		key = (row.parent, row.link_doctype)
		counts[key] = counts.get(key, 0) + 1
	follow_ups = Counter(
		frappe.get_all(
			"Sales Follow Up",
			filters={"process_tracker": ("in", [c.name for c in cards])},
			pluck="process_tracker",
		)
	)
	stage_doctype = {s.stage_name: s.quick_create_doctype for s in board.stages}

	for card in cards:
		docs = dict(latest.get(card.name, {}))
		for field, doctype in (("lead", "Lead"), ("opportunity", "Opportunity"), ("quotation", "Quotation"),
							   ("sales_order", "Sales Order"), ("customer", "Customer")):
			if card.get(field):
				docs[doctype] = card.get(field)
		card.related = [
			{"doctype": dt, "name": docs[dt], "count": counts.get((card.name, dt), 1)}
			for dt in CHIP_ORDER
			if docs.get(dt)
		]
		card.follow_up_total = follow_ups.get(card.name, 0)

		wanted = stage_doctype.get(card.current_stage)
		wanted = STAGE_DOCTYPE_OVERRIDE.get(wanted, wanted)
		target = None
		if wanted and docs.get(wanted):
			target = (wanted, docs[wanted])
		else:
			target = next(((dt, docs[dt]) for dt in RECORD_PRIORITY if docs.get(dt)), None)
		card.open_doctype, card.open_name = target if target else ("Process Tracker", card.name)


@frappe.whitelist()
def move_tracker(name: str, stage: str, reason: str | None = None):
	tracker = frappe.get_doc("Process Tracker", name)
	tracker.check_permission("write")
	board = frappe.get_cached_doc("Control Board", tracker.board)
	target = board.get_stage(stage)
	if not target:
		frappe.throw(_("Unknown stage {0}").format(stage))
	backward = target.idx < cint(tracker.stage_index)
	skipped = [
		s.stage_name for s in board.stages
		if cint(tracker.stage_index) < s.idx < target.idx and not cint(s.is_skippable)
	]
	if (backward or skipped) and not reason:
		frappe.throw(_("Please give a reason for moving this item back or past required stages."))
	label = _("Moved manually by {0}").format(frappe.utils.get_fullname())
	if reason:
		label += f": {reason}"
	moved = engine.move_to_stage(tracker, stage, label, allow_backward=True)
	if moved and reason:
		tracker.add_comment("Comment", _("Moved to {0}: {1}").format(stage, reason))
	return {"moved": moved, "name": tracker.name}


@frappe.whitelist()
def set_blocked(name: str, blocked: int | str, reason: str | None = None):
	tracker = frappe.get_doc("Process Tracker", name)
	tracker.check_permission("write")
	engine.set_blocked(tracker, bool(cint(blocked)), reason)
	return {"name": tracker.name, "is_blocked": tracker.is_blocked}


@frappe.whitelist()
def close_tracker(name: str, status: str, reason: str | None = None):
	if status not in ("Won", "Lost", "Cancelled", "On Hold", "Open"):
		frappe.throw(_("Invalid status"))
	tracker = frappe.get_doc("Process Tracker", name)
	tracker.check_permission("write")
	if status in ("On Hold", "Open"):
		tracker.status = status
		tracker.last_activity_on = now_datetime()
		if reason:
			tracker.add_comment("Comment", _("{0}: {1}").format(status, reason))
		tracker.save()
	else:
		engine.close_tracker(tracker, status, _("Closed manually by {0}").format(frappe.utils.get_fullname()), reason)
	return tracker.status


@frappe.whitelist()
def get_tracker_for(doctype: str, name: str):
	"""Used by ERPNext form scripts to show the item's stage and deadline."""
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")
	for board in frappe.get_all("Control Board", filters={"enabled": 1}, pluck="name"):
		tracker_name = resolver.resolve(doc, board)
		if tracker_name:
			t = frappe.get_doc("Process Tracker", tracker_name)
			if not frappe.has_permission("Process Tracker", "read", t):
				return None
			return {
				"name": t.name,
				"board": t.board,
				"title": t.title,
				"status": t.status,
				"current_stage": t.current_stage,
				"sla_status": t.sla_status,
				"stage_due_on": t.stage_due_on,
				"responsible": t.responsible,
				"responsible_name": frappe.utils.get_fullname(t.responsible) if t.responsible else None,
				"is_blocked": t.is_blocked,
				"blocked_reason": t.blocked_reason,
				"color": sla.INDICATOR_COLORS.get(t.sla_status, "gray"),
			}
	return None


@frappe.whitelist()
def start_tracking(doctype: str, name: str, board: str):
	"""Start tracking an existing ERPNext document that was created before the app was installed."""
	frappe.has_permission("Process Tracker", "create", throw=True)
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")
	existing = resolver.resolve(doc, board)
	if existing:
		return existing
	return engine.create_tracker(board, doc).name


@frappe.whitelist()
def get_quick_create_defaults(name: str, doctype: str):
	"""Prefill values for the 'next document' button on a board card."""
	t = frappe.get_doc("Process Tracker", name)
	t.check_permission("read")
	values = {}
	meta = frappe.get_meta(doctype)
	if meta.has_field("process_tracker"):
		values["process_tracker"] = t.name
	if doctype == "Opportunity":
		if t.lead:
			values.update(opportunity_from="Lead", party_name=t.lead)
		elif t.customer:
			values.update(opportunity_from="Customer", party_name=t.customer)
	elif doctype == "Quotation":
		if t.opportunity:
			return {"__map_from": "erpnext.crm.doctype.opportunity.opportunity.make_quotation", "source_name": t.opportunity}
		if t.customer:
			values.update(quotation_to="Customer", party_name=t.customer)
		elif t.lead:
			values.update(quotation_to="Lead", party_name=t.lead)
	elif doctype == "Request for Quotation" and t.opportunity:
		if frappe.db.exists("Engineering Review", {"process_tracker": t.name}):
			review = frappe.db.get_value("Engineering Review", {"process_tracker": t.name}, "name", order_by="creation desc")
			return {
				"__map_from": "business_control_center.business_control_center.doctype.engineering_review.engineering_review.make_request_for_quotation",
				"source_name": review,
			}
		values["opportunity"] = t.opportunity
	elif doctype == "Supplier Quotation" and t.opportunity:
		values["opportunity"] = t.opportunity
	elif doctype == "Sales Order" and t.quotation:
		return {"__map_from": "erpnext.selling.doctype.quotation.quotation.make_sales_order", "source_name": t.quotation}
	elif doctype in ("Site Survey", "Engineering Review", "Sales Follow Up"):
		values.update(opportunity=t.opportunity, party_name=t.party_name)
		if doctype == "Sales Follow Up":
			values["quotation"] = t.quotation
	return values



@frappe.whitelist()
def log_follow_up(
	name: str,
	outcome: str,
	summary: str | None = None,
	follow_up_type: str = "Call",
	next_follow_up_on: str | None = None,
):
	"""One-click follow up from the board: only the outcome is needed, the rest is filled in."""
	tracker = frappe.get_doc("Process Tracker", name)
	tracker.check_permission("write")
	follow_up = frappe.get_doc(
		{
			"doctype": "Sales Follow Up",
			"process_tracker": tracker.name,
			"outcome": outcome,
			"follow_up_type": follow_up_type or "Call",
			"summary": summary,
			"next_follow_up_on": next_follow_up_on or None,
		}
	)
	follow_up.insert()
	return follow_up.name
