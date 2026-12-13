# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

"""End-to-end test of the Sales Process board on real ERPNext documents."""

from datetime import timedelta

import frappe

try:  # Frappe v16
	from frappe.tests import IntegrationTestCase as FrappeTestCase
except ImportError:  # Frappe v15
	from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate, now_datetime

from business_control_center.engine import scheduler
from business_control_center.engine.automation import clear_rule_cache
from business_control_center.setup.install import SALES_BOARD, create_sales_board

ITEM = "_BCC Test Item"


def company():
	return frappe.defaults.get_global_default("company") or frappe.get_all("Company", pluck="name")[0]


def ensure_fixtures():
	create_sales_board()
	clear_rule_cache()
	if not frappe.db.exists("Item", ITEM):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": ITEM,
				"item_name": ITEM,
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
				"stock_uom": "Nos",
				"is_stock_item": 0,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Customer", "_BCC Test Customer"):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "_BCC Test Customer",
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
				"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
			}
		).insert(ignore_permissions=True)
	for email in ("bcc.sales@example.com", "bcc.manager@example.com"):
		if not frappe.db.exists("User", email):
			user = frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
			).insert(ignore_permissions=True)
			user.add_roles("Sales User", "Sales Manager")
	frappe.db.set_single_value(
		"Business Control Settings",
		{"auto_create_engineering_review": 1, "auto_create_quotation": 1, "default_markup_percent": 25},
	)
	board = frappe.get_doc("Control Board", SALES_BOARD)
	board.default_manager = "bcc.manager@example.com"
	board.escalation_user = "Administrator"
	board.send_email_alerts = 0
	board.save(ignore_permissions=True)


def tracker_of(doctype, name):
	return frappe.get_doc("Process Tracker", frappe.db.get_value(doctype, name, "process_tracker"))


class TestSalesProcessFlow(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_fixtures()

	def make_opportunity(self, lead=None):
		if lead is None:
			lead = frappe.get_doc(
				{
					"doctype": "Lead",
					"first_name": "BCC",
					"last_name": frappe.generate_hash(length=6),
					"company_name": "BCC Prospect " + frappe.generate_hash(length=4),
					"lead_owner": "bcc.sales@example.com",
					"company": company(),
				}
			).insert(ignore_permissions=True)
		opp = frappe.get_doc(
			{
				"doctype": "Opportunity",
				"opportunity_from": "Lead",
				"party_name": lead.name,
				"company": company(),
				"opportunity_owner": "bcc.sales@example.com",
				"items": [{"item_code": ITEM, "qty": 2, "rate": 100}],
			}
		).insert(ignore_permissions=True)
		return lead, opp

	def make_quotation(self, opp):
		from erpnext.crm.doctype.opportunity.opportunity import make_quotation

		quotation = make_quotation(opp.name)
		quotation.transaction_date = nowdate()
		quotation.valid_till = add_days(nowdate(), 30)
		for item in quotation.items:
			item.rate = 100
		quotation.insert(ignore_permissions=True)
		return quotation

	def test_full_sales_cycle(self):
		lead, opp = self.make_opportunity()
		tracker = tracker_of("Lead", lead.name)
		self.assertEqual(tracker.current_stage, "Customer Request")
		self.assertEqual(tracker.responsible, "bcc.sales@example.com")
		# The opportunity joins the lead's tracker instead of creating a second one.
		self.assertEqual(frappe.db.get_value("Opportunity", opp.name, "process_tracker"), tracker.name)
		self.assertEqual(frappe.db.count("Process Tracker", {"lead": lead.name}), 1)

		survey = frappe.get_doc(
			{"doctype": "Site Survey", "opportunity": opp.name, "status": "Scheduled", "surveyor": "bcc.manager@example.com"}
		).insert(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Site Survey")
		self.assertEqual(tracker.responsible, "bcc.manager@example.com")

		survey.status = "Completed"
		survey.save(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Engineering")

		review = frappe.get_doc(
			{
				"doctype": "Engineering Review",
				"opportunity": opp.name,
				"site_survey": survey.name,
				"items": [{"item_code": ITEM, "qty": 2, "uom": "Nos", "requires_supplier_quote": 1}],
			}
		).insert(ignore_permissions=True)
		review.status = "Completed"
		review.save(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Supplier Quotation")

		quotation = self.make_quotation(opp)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Proposal Preparation")
		self.assertEqual(tracker.quotation, quotation.name)

		quotation.submit()
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Proposal Submission")

		frappe.get_doc(
			{
				"doctype": "Communication",
				"communication_type": "Communication",
				"communication_medium": "Email",
				"sent_or_received": "Sent",
				"subject": "Your quotation",
				"content": "Please find attached",
				"reference_doctype": "Quotation",
				"reference_name": quotation.name,
				"recipients": "buyer@example.com",
			}
		).insert(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Follow Up")

		next_date = add_days(nowdate(), 2)
		frappe.get_doc(
			{
				"doctype": "Sales Follow Up",
				"quotation": quotation.name,
				"outcome": "Interested",
				"next_follow_up_on": next_date,
			}
		).insert(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Follow Up")
		self.assertEqual(str(tracker.next_follow_up_on), next_date)
		self.assertEqual(str(tracker.stage_due_on)[:10], next_date)

		frappe.get_doc(
			{
				"doctype": "Sales Follow Up",
				"process_tracker": tracker.name,
				"outcome": "Negotiation",
				"next_follow_up_on": add_days(nowdate(), 3),
			}
		).insert(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Negotiation")

		from erpnext.selling.doctype.quotation.quotation import make_sales_order

		# PO received: convert the lead into a customer, then create the Sales Order.
		from erpnext.crm.doctype.lead.lead import make_customer

		customer = make_customer(lead.name)
		customer.customer_group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
		customer.territory = frappe.db.get_value("Territory", {"is_group": 0}, "name")
		customer.insert(ignore_permissions=True)
		so = make_sales_order(quotation.name)
		so.delivery_date = add_days(nowdate(), 10)
		so.po_no = "PO-BCC-1"
		so.insert(ignore_permissions=True)
		so.submit()
		tracker.reload()
		self.assertEqual(tracker.status, "Won")
		self.assertEqual(tracker.current_stage, "Order Confirmation")
		self.assertEqual(tracker.sales_order, so.name)
		self.assertEqual(tracker.sla_status, "Completed")

		stages = [row.stage for row in tracker.stage_history]
		self.assertEqual(
			stages,
			[
				"Customer Request",
				"Site Survey",
				"Engineering",
				"Supplier Quotation",
				"Proposal Preparation",
				"Proposal Submission",
				"Follow Up",
				"Negotiation",
				"Order Confirmation",
			],
		)
		self.assertFalse(
			frappe.db.exists("ToDo", {"reference_type": "Process Tracker", "reference_name": tracker.name, "status": "Open"})
		)
		from business_control_center import api

		card = next(
			c for c in api.get_board_data(SALES_BOARD, {"show_closed": 1})["cards"] if c.name == tracker.name
		)
		self.assertEqual((card.open_doctype, card.open_name), ("Sales Order", so.name))
		self.assertIn("Engineering Review", [r["doctype"] for r in card.related])
		self.assertEqual(card.follow_up_total, 2)
		linked = {(r.link_doctype, r.link_name) for r in tracker.linked_documents}
		self.assertIn(("Sales Order", so.name), linked)
		self.assertIn(("Site Survey", survey.name), linked)

	def test_sla_alerts_and_escalation(self):
		lead, opp = self.make_opportunity()
		tracker = tracker_of("Opportunity", opp.name)
		self.assertEqual(tracker.sla_status, "On Track")

		# Pretend the item entered "Customer Request" (SLA 1 business day) ten days ago.
		started = now_datetime() - timedelta(days=10)
		frappe.db.set_value("Process Tracker", tracker.name, {"stage_started_on": started, "last_activity_on": started})
		scheduler.process_tracker(tracker.name)
		tracker.reload()
		self.assertEqual(tracker.sla_status, "Overdue")
		self.assertEqual(tracker.overdue_alert_sent, 1)
		self.assertEqual(tracker.escalation_level, 1)
		self.assertTrue(tracker.is_stalled)
		self.assertTrue(
			frappe.db.exists(
				"Notification Log",
				{"document_name": tracker.name, "for_user": "bcc.manager@example.com", "subject": ("like", "Overdue%")},
			)
		)

		# Next run escalates to the top escalation user, once.
		scheduler.process_tracker(tracker.name)
		tracker.reload()
		self.assertEqual(tracker.escalation_level, 2)
		self.assertTrue(
			frappe.db.exists(
				"Notification Log",
				{"document_name": tracker.name, "for_user": "Administrator", "subject": ("like", "Escalation%")},
			)
		)
		count = frappe.db.count("Notification Log", {"document_name": tracker.name})
		scheduler.process_tracker(tracker.name)
		self.assertEqual(frappe.db.count("Notification Log", {"document_name": tracker.name}), count)

	def test_lost_quotation_closes_item(self):
		lead, opp = self.make_opportunity()
		quotation = self.make_quotation(opp)
		quotation.submit()
		if not frappe.db.exists("Quotation Lost Reason", "BCC Price"):
			frappe.get_doc({"doctype": "Quotation Lost Reason", "order_lost_reason": "BCC Price"}).insert()
		quotation.reload()
		quotation.declare_enquiry_lost([{"lost_reason": "BCC Price"}], [])
		tracker = tracker_of("Quotation", quotation.name)
		self.assertEqual(tracker.status, "Lost")

	def test_manual_move_backward_needs_reason(self):
		from business_control_center import api

		lead, opp = self.make_opportunity()
		tracker = tracker_of("Opportunity", opp.name)
		api.move_tracker(tracker.name, "Proposal Preparation", reason="Customer sent a full spec")
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Proposal Preparation")
		skipped = [r.stage for r in tracker.stage_history if r.result == "Skipped"]
		self.assertEqual(skipped, ["Site Survey", "Engineering", "Supplier Quotation"])
		self.assertRaises(frappe.ValidationError, api.move_tracker, tracker.name, "Customer Request")

	def test_blocked_and_board_data(self):
		from business_control_center import api

		lead, opp = self.make_opportunity()
		tracker = tracker_of("Opportunity", opp.name)
		api.set_blocked(tracker.name, 1, "Waiting for customer drawings")
		data = api.get_board_data(SALES_BOARD)
		card = next(c for c in data["cards"] if c.name == tracker.name)
		self.assertTrue(card.is_blocked)
		# Clicking the card opens the record of its current stage; chips link every related record.
		self.assertEqual((card.open_doctype, card.open_name), ("Opportunity", opp.name))
		self.assertEqual([r["doctype"] for r in card.related], ["Lead", "Opportunity"])
		self.assertGreaterEqual(data["summary"]["blocked"], 1)
		self.assertEqual([c["stage"] for c in data["columns"]][0], "Customer Request")
		from business_control_center.engine.tracker import least_loaded_user

		self.assertTrue(least_loaded_user("Sales User", SALES_BOARD))
		api.set_blocked(tracker.name, 0)
		tracker.reload()
		self.assertFalse(tracker.is_blocked)

	def test_survey_to_bill_of_materials_to_quotation(self):
		from business_control_center.business_control_center.doctype.engineering_review.engineering_review import (
			make_quotation,
		)
		from business_control_center.business_control_center.doctype.site_survey.site_survey import (
			make_engineering_review,
		)
		from business_control_center.setup.install import create_survey_templates

		create_survey_templates()
		price_list = frappe.db.get_value("Price List", {"selling": 1, "enabled": 1}, "name")
		if not frappe.db.exists("Item Price", {"item_code": ITEM, "price_list": price_list}):
			frappe.get_doc(
				{"doctype": "Item Price", "item_code": ITEM, "price_list": price_list, "price_list_rate": 250}
			).insert(ignore_permissions=True)

		lead, opp = self.make_opportunity()
		survey = frappe.get_doc(
			{"doctype": "Site Survey", "opportunity": opp.name, "survey_template": "CCTV"}
		).insert(ignore_permissions=True)
		self.assertTrue(survey.questions and survey.items, "template should fill checklist and items")

		survey.status = "Completed"
		self.assertRaises(frappe.ValidationError, survey.save)  # mandatory checklist answers missing
		survey.reload()
		survey.status = "Completed"
		for q in survey.questions:
			q.answer = "ok"
		for row in survey.items[1:]:
			row.item_code = None  # templates may carry real items; keep the test independent of them
		survey.items[0].item_code = ITEM
		survey.items[0].qty = 8
		survey.save(ignore_permissions=True)

		review = make_engineering_review(survey.name)
		review.price_list = price_list
		review.insert(ignore_permissions=True)
		self.assertEqual(len(review.items), len(survey.items))
		self.assertEqual(review.items[0].rate, 250)
		self.assertEqual(review.total_amount, 2000)

		quotation = make_quotation(review.name)
		quotation.insert(ignore_permissions=True)
		self.assertEqual(len(quotation.items), 1)
		self.assertEqual(quotation.items[0].qty, 8)
		self.assertEqual(quotation.net_total, 2000)
		tracker = tracker_of("Opportunity", opp.name)
		self.assertEqual(tracker.current_stage, "Proposal Preparation")
		# The proposal goes back to the salesperson, not to whoever drafted the Quotation.
		self.assertEqual(tracker.responsible, "bcc.sales@example.com")

	def test_follow_up_accountability(self):
		lead, opp = self.make_opportunity()
		tracker = tracker_of("Opportunity", opp.name)
		other_lead, other_opp = self.make_opportunity()
		follow_up = frappe.get_doc(
			{
				"doctype": "Sales Follow Up",
				"process_tracker": tracker_of("Opportunity", other_opp.name).name,
				"outcome": "Interested",
			}
		).insert(ignore_permissions=True)
		self.assertTrue(follow_up.next_follow_up_on, "next follow up should be planned automatically")

		frappe.get_doc(
			{
				"doctype": "Sales Follow Up",
				"process_tracker": tracker.name,
				"outcome": "Interested",
				"follow_up_date": add_days(nowdate(), -5),
				"next_follow_up_on": add_days(nowdate(), -2),
			}
		).insert(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.current_stage, "Follow Up")

		scheduler.process_tracker(tracker.name)
		tracker.reload()
		self.assertEqual(tracker.follow_up_missed, 1)
		self.assertTrue(
			frappe.db.exists("Notification Log", {"document_name": tracker.name, "subject": ("like", "Missed follow up%")})
		)

		from business_control_center.business_control_center.report.sales_team_scorecard import sales_team_scorecard

		columns, data, *_ = sales_team_scorecard.execute({"board": SALES_BOARD})
		row = next(r for r in data if r.user == "bcc.sales@example.com")
		self.assertGreaterEqual(row.missed_follow_ups, 1)
		self.assertLess(row.score, 100)

		frappe.get_doc(
			{
				"doctype": "Sales Follow Up",
				"process_tracker": tracker.name,
				"outcome": "Interested",
				"next_follow_up_on": add_days(nowdate(), 3),
			}
		).insert(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.follow_up_missed, 0)

	def test_email_and_notes_count_as_follow_up(self):
		lead, opp = self.make_opportunity()
		tracker = tracker_of("Opportunity", opp.name)
		from business_control_center import api

		api.move_tracker(tracker.name, "Follow Up", reason="test")
		tracker.reload()
		self.assertTrue(tracker.next_follow_up_on, "entering Follow Up plans the first follow up")
		frappe.db.set_value("Process Tracker", tracker.name, "next_follow_up_on", add_days(nowdate(), -1))
		scheduler.process_tracker(tracker.name)
		tracker.reload()
		self.assertEqual(tracker.follow_up_missed, 1)

		# The salesperson just emails the customer from the Opportunity: no extra form.
		frappe.get_doc(
			{
				"doctype": "Communication",
				"communication_type": "Communication",
				"communication_medium": "Email",
				"sent_or_received": "Sent",
				"subject": "Checking in",
				"content": "Any news on the proposal?",
				"reference_doctype": "Opportunity",
				"reference_name": opp.name,
			}
		).insert(ignore_permissions=True)
		tracker.reload()
		self.assertEqual(tracker.follow_up_missed, 0)
		self.assertEqual(str(tracker.last_follow_up_on), nowdate())
		self.assertGreater(str(tracker.next_follow_up_on), nowdate())

		before = tracker.last_activity_on
		opp.add_comment("Comment", "Customer asked for a call next week")
		tracker.reload()
		self.assertGreaterEqual(tracker.last_activity_on, before)

	def test_automatic_survey_bom_and_quotation(self):
		from erpnext.crm.doctype.lead.lead import make_customer

		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or frappe.db.get_value(
			"Price List", {"selling": 1}, "name"
		)
		frappe.db.set_single_value("Selling Settings", "selling_price_list", price_list)
		buy_item = "_BCC Test Camera"
		if not frappe.db.exists("Item", buy_item):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": buy_item,
					"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
					"stock_uom": "Nos",
					"is_stock_item": 0,
				}
			).insert(ignore_permissions=True)
		frappe.db.delete("Item Price", {"item_code": buy_item})

		lead, opp = self.make_opportunity()
		survey = frappe.get_doc({"doctype": "Site Survey", "opportunity": opp.name}).insert(ignore_permissions=True)
		self.assertEqual(survey.surveyor, frappe.session.user)
		self.assertTrue(survey.survey_date)
		survey.append("items", {"category": "Device", "item_code": buy_item, "qty": 4})
		for q in survey.questions:
			q.answer = "ok"
		survey.status = "Completed"
		survey.save(ignore_permissions=True)

		review_name = frappe.db.get_value("Engineering Review", {"site_survey": survey.name})
		self.assertTrue(review_name, "completing the survey creates the Engineering Review")
		review = frappe.get_doc("Engineering Review", review_name)
		row = next(r for r in review.items if r.item_code == buy_item)
		self.assertEqual(row.requires_supplier_quote, 1, "unpriced material is flagged for a supplier quote")
		self.assertEqual(review.price_list, price_list)
		for r in review.items:
			if r.item_code != buy_item:
				r.item_code = None
		review.status = "Completed"
		review.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value("Engineering Review", review.name, "quotation"))

		supplier = frappe.db.get_value("Supplier", {}, "name") or frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": "_BCC Supplier", "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")}
		).insert(ignore_permissions=True).name
		sq = frappe.get_doc(
			{
				"doctype": "Supplier Quotation",
				"supplier": supplier,
				"company": company(),
				"opportunity": opp.name,
				"items": [{"item_code": buy_item, "qty": 4, "rate": 100, "uom": "Nos", "conversion_factor": 1}],
			}
		).insert(ignore_permissions=True)
		sq.submit()

		review.reload()
		row = next(r for r in review.items if r.item_code == buy_item)
		self.assertAlmostEqual(row.rate, 100 * (1 + review.markup_percent / 100))
		self.assertEqual(row.rate_source, "Supplier Quotation")
		self.assertTrue(review.quotation, "fully priced BOM drafts the Quotation")
		quotation = frappe.get_doc("Quotation", review.quotation)
		self.assertEqual(quotation.docstatus, 0)
		self.assertEqual(quotation.items[0].qty, 4)

		customer = make_customer(lead.name)
		customer.customer_group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
		customer.territory = frappe.db.get_value("Territory", {"is_group": 0}, "name")
		customer.insert(ignore_permissions=True)
		self.assertEqual(tracker_of("Opportunity", opp.name).customer, customer.name)
