# Business Control Center

A custom Frappe app for ERPNext **v16** (also runs on v15) that turns existing ERPNext
records into a visual, rule-driven **Business Process Control Center**.

The first board shipped is the **Sales Process** board:

```
Customer Request → Site Survey → Engineering → Supplier Quotation → Proposal Preparation
→ Proposal Submission → Follow Up → Negotiation → Order Confirmation (PO received)
```

The engine is generic, so the *Project & Installation* and *Internal Projects*
boards are added later by configuration plus small resolvers, not a rewrite.

![Sales Process board](docs/images/sales-board.png)

## What you get

| Feature | Where |
| --- | --- |
| Kanban board with green / yellow / red cards, drag and drop, filters, KPIs. Everything is clickable: a card opens the record for its current stage (Opportunity, Site Survey, Engineering Review, RFQ, Quotation, Sales Order), chips open every related record, column counts and KPI tiles open the filtered list | `/app/process-board` |
| Configurable stages: SLA in business days, warning %, responsible role/user, WIP limit, escalation user | **Control Board** form |
| Rule engine: "when *document* is *created / submitted / changed* and *condition*, move to *stage*" | **Control Board → Automation Rules** |
| Business-day deadlines using ERPNext **Holiday List** | automatic |
| Alerts when due soon and overdue, escalation to manager, then to top escalation user | scheduler, every 15 min |
| Blocked items (with reason) and stalled items (no activity) | board, reports, alerts |
| Bottleneck detection per stage (WIP limit, late share, avg time vs SLA) | board column badge, *Stage Bottleneck Analysis* report |
| Daily digest email to managers (overdue, blocked, missed follow ups) | scheduler, 07:00 |
| Stage badge and "Open on board" on Lead, Opportunity, Quotation, RFQ, Supplier Quotation, Sales Order | ERPNext forms |
| Workspace with number cards and charts | **Business Control Center** workspace |
| Technician **Site Survey** with **Survey Templates** (checklist + devices, equipment, cable) | mobile browser |
| **Engineering Review** as the bill of materials: priced from the Price List, one click to Quotation or supplier RFQ | app |
| Follow ups detected from emails, calls and comments; next date planned automatically; missed follow up alerts; one-click "Log follow up" | automatic, board |
| Survey auto-filled from the Opportunity; Engineering Review and draft Quotation created automatically; supplier prices + markup copied in | automatic |
| **Sales Team Scorecard**: per salesperson follow ups, emails, missed follow ups, on-time %, won / lost, discipline score | report |

No ERPNext or Frappe core file is modified. The app only adds doctypes, one
custom field (`process_tracker`, read only) on six ERPNext doctypes, document
event hooks, scheduler jobs, a page, reports and a workspace.

## Install

```bash
cd frappe-bench
bench get-app https://github.com/Maree27/Business-Control-Board
bench --site your-site install-app business_control_center
bench --site your-site migrate
```

The install creates the **Sales Process** board with its default stages and
rules. Review it under *Control Board → Sales Process* and set:

1. **Holiday List** (or set a default holiday list on the Company).
2. **Default Manager** and **Top Escalation User**.
3. SLA days and responsible roles/users for each stage.

Make sure the scheduler is enabled (`bench --site your-site enable-scheduler`)
and outgoing email is configured for email alerts.

## How a sales item moves (default rules)

| ERPNext event | Board stage |
| --- | --- |
| Lead or Opportunity created | Customer Request (item is created) |
| Site Survey created / Completed or Not Required | Site Survey / Engineering |
| Engineering Review created / Completed | Engineering / Supplier Quotation (if items need supplier quotes) or Proposal Preparation |
| Request for Quotation or Supplier Quotation created | Supplier Quotation |
| Supplier Quotation submitted | Proposal Preparation |
| Quotation created (draft) | Proposal Preparation |
| Quotation submitted | Proposal Submission |
| Quotation emailed to customer, or a Sales Follow Up logged | Follow Up (deadline = next follow up date) |
| Follow Up outcome Negotiation / Needs Revision / Verbal Approval, or amended Quotation | Negotiation |
| Sales Order submitted (customer PO) | Order Confirmation → **Won** |
| Opportunity or Quotation set to Lost, or Follow Up outcome Lost | **Lost** |

Items only move forward automatically. Users can drag cards on the board; moving
back or skipping a required stage asks for a reason, which is kept in the
item's history.

## Development

```bash
bench --site your-site set-config allow_tests true
bench --site your-site run-tests --module business_control_center.tests.test_sales_flow
python -m pytest business_control_center/tests/test_business_days.py   # pure unit tests, no site needed
```

Tested on Frappe 16.65 / ERPNext 16.63 (Python 3.14) and Frappe 15.130 / ERPNext 15.129.

See [`docs/solution-overview.md`](docs/solution-overview.md) for the
native-vs-custom evaluation and the architecture.

## License

MIT
