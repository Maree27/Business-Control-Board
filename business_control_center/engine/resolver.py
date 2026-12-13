"""Find the Process Tracker that an ERPNext document belongs to.

Resolution order:
1. The document's own ``process_tracker`` field (custom field added on install).
2. A doctype-specific resolver that follows ERPNext's native links
   (Quotation -> Opportunity -> Lead, Sales Order Item -> Quotation, ...).
   Other apps can add resolvers with the ``process_tracker_resolvers`` hook.
3. The tracker's own reference fields (lead / opportunity / quotation / ...).
4. The Linked Documents table of any tracker.
"""

from __future__ import annotations

import frappe

from business_control_center.engine.tracker import find_open_tracker

TRACKER_LINK_FIELDS = {
	"Lead": "lead",
	"Opportunity": "opportunity",
	"Quotation": "quotation",
	"Sales Order": "sales_order",
	"Project": "project",
}


def resolve(doc, board: str, depth: int = 0) -> str | None:
	if depth > 4 or doc is None:
		return None

	if doc.doctype == "Process Tracker":
		return doc.name if doc.board == board else None

	own = doc.get("process_tracker")
	if own and frappe.db.get_value("Process Tracker", own, "board") == board:
		return own

	for path in frappe.get_hooks("process_tracker_resolvers", {}).get(doc.doctype, []):
		name = frappe.get_attr(path)(doc, board)
		if name:
			return name

	resolver = RESOLVERS.get(doc.doctype)
	if resolver:
		name = resolver(doc, board, depth)
		if name:
			return name

	field = TRACKER_LINK_FIELDS.get(doc.doctype)
	if field and doc.name:
		name = find_open_tracker({"board": board, field: doc.name})
		if name:
			return name

	if doc.name:
		parent = frappe.db.get_value(
			"Process Linked Document",
			{"link_doctype": doc.doctype, "link_name": doc.name, "parenttype": "Process Tracker"},
			"parent",
		)
		if parent and frappe.db.get_value("Process Tracker", parent, "board") == board:
			return parent
	return None


def _via(doctype, name, board, depth):
	if not name or not frappe.db.exists(doctype, name):
		return None
	return resolve(frappe.get_doc(doctype, name), board, depth + 1)


def _opportunity(doc, board, depth):
	if doc.get("opportunity_from") == "Lead" and doc.get("party_name"):
		return _via("Lead", doc.party_name, board, depth)
	return None


def _quotation(doc, board, depth):
	if doc.get("opportunity"):
		found = _via("Opportunity", doc.opportunity, board, depth)
		if found:
			return found
	if doc.get("amended_from"):
		found = _via("Quotation", doc.amended_from, board, depth)
		if found:
			return found
	if doc.get("quotation_to") == "Lead" and doc.get("party_name"):
		return _via("Lead", doc.party_name, board, depth)
	return None


def _supplier_quotation(doc, board, depth):
	if doc.get("opportunity"):
		found = _via("Opportunity", doc.opportunity, board, depth)
		if found:
			return found
	for item in doc.get("items") or []:
		if item.get("request_for_quotation"):
			found = _via("Request for Quotation", item.request_for_quotation, board, depth)
			if found:
				return found
	return None


def _request_for_quotation(doc, board, depth):
	return _via("Opportunity", doc.get("opportunity"), board, depth)


def _sales_order(doc, board, depth):
	quotations = {i.get("prevdoc_docname") for i in doc.get("items") or [] if i.get("prevdoc_docname")}
	for quotation in quotations:
		found = _via("Quotation", quotation, board, depth)
		if found:
			return found
	return None


def _communication(doc, board, depth):
	if doc.get("reference_doctype") and doc.get("reference_name"):
		return _via(doc.reference_doctype, doc.reference_name, board, depth)
	return None


def _customer(doc, board, depth):
	return _via("Lead", doc.get("lead_name"), board, depth)


def _own_app_doc(doc, board, depth):
	"""Site Survey / Engineering Review / Sales Follow Up: fall back to their opportunity or quotation."""
	for field, doctype in (("quotation", "Quotation"), ("opportunity", "Opportunity"), ("site_survey", "Site Survey")):
		if doc.get(field):
			found = _via(doctype, doc.get(field), board, depth)
			if found:
				return found
	return None


RESOLVERS = {
	"Opportunity": _opportunity,
	"Quotation": _quotation,
	"Supplier Quotation": _supplier_quotation,
	"Request for Quotation": _request_for_quotation,
	"Sales Order": _sales_order,
	"Communication": _communication,
	"Comment": _communication,
	"Customer": _customer,
	"Site Survey": _own_app_doc,
	"Engineering Review": _own_app_doc,
	"Sales Follow Up": _own_app_doc,
}
