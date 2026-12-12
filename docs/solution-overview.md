# Business Process Control Center for ERPNext

Evaluation and solution architecture

## 1. Summary

Yes, the Control Center can be built entirely as a **separate Frappe app**
(`business_control_center`) that sits next to ERPNext. ERPNext and Frappe
core code are not touched, so standard ERPNext updates keep working.

Phase 1 delivers the **Sales Process board** end to end. The engine behind it
(stages, SLA rules, alerts, escalation, Kanban, reports) is generic, so the
**Project & Installation** and **Internal Projects** boards reuse it later.

## 2. What ERPNext / Frappe can do natively

| Need | Native feature | Gap |
| --- | --- | --- |
| Records for the sales cycle | Lead, Opportunity, Request for Quotation, Supplier Quotation, Quotation, Sales Order | No record for site survey, engineering or follow-up outcomes |
| Kanban view | Kanban Board on any doctype with a Select field | One doctype per board, no deadlines, no colours by SLA, no cross-document view |
| Workflows | Workflow (states, roles, transitions, approvals) | Approval-oriented. No time limits per state, no automatic transitions from other documents |
| Alerts | Notification (on event, on date field, "days before/after") | Calendar days, no business days or holidays, no "% of SLA used", no escalation levels |
| Assignment | Assignment Rule, ToDo, "Assigned To" | Not tied to process stages |
| Dashboards | Workspace, Number Card, Dashboard Chart, Script/Query Reports | Need data to report on: stage history and SLA status don't exist natively |
| Business days | Holiday List (with weekly offs) on Company / Employee | Not used by Notifications or SLAs outside HR / Support |
| SLA | Service Level Agreement, but only for Issue (support) | Not available for sales or projects |
| Manager hierarchy | Employee "Reports To" | Not used for escalation |

**Conclusion:** native features cover the records, permissions, dashboards and
messaging, but not the *process layer*: stage tracking across several
documents, business-day SLAs, colour indicators, bottlenecks and escalation.
That layer is the custom part.

## 3. What is custom (and what it reuses)

| Custom component | What it is | Reuses |
| --- | --- | --- |
| **Control Board** | Configures a board: stages, SLA (business days), warning %, responsible role/user, WIP limit, escalation user, holiday list | Holiday List, Role, User |
| **Stage Automation Rule** (table in Control Board) | "When *doctype* is *created / updated / submitted / cancelled / changed* and *condition*, then *move to stage / create / won / lost / block*" | Frappe document events, safe expression evaluation |
| **Process Tracker** | One row per sales opportunity: current stage, deadline, SLA status, responsible, manager, blocked/stalled, stage history, links to every related document | Links to Lead, Opportunity, Quotation, Sales Order, Project |
| **Site Survey**, **Engineering Review**, **Sales Follow Up** | Light records for the three steps ERPNext has no document for | Address, Contact, Item, BOM, UOM, Request for Quotation mapping |
| **Process Board** page | Kanban: one column per stage, green/yellow/red cards, drag and drop, filters, KPIs, bottleneck flags, one-click "create next document" | Frappe desk page, realtime updates |
| Scheduler jobs | Every 15 min: SLA refresh, due-soon and overdue alerts, two-level escalation, stalled detection. Daily 07:00: manager digest | Notification Log (bell), Email Queue, ToDo |
| Reports and workspace | *Process SLA Status*, *Stage Bottleneck Analysis*, 6 number cards, 4 charts, workspace | Script Report, Number Card, Dashboard Chart, Workspace |
| ERPNext form banner | On Lead, Opportunity, RFQ, Supplier Quotation, Quotation and Sales Order: current stage, deadline, responsible, "Open on board" | `doctype_js` hook |

Nothing is duplicated: the tracker stores *where the opportunity is in the
process*, while customer, items, prices and documents stay in ERPNext.

## 4. No core modification

The app only uses Frappe's official extension points:

- **New doctypes** in the app's own module.
- **One Custom Field** (`process_tracker`, read only) on six ERPNext doctypes,
  created on install, the same as adding a field in *Customize Form*. It is
  removed on uninstall.
- **`doc_events` hooks** to react to ERPNext documents, and
  **`scheduler_events`** for timed checks.
- **`doctype_js`** to add a banner and buttons on ERPNext forms.
- Standard **Page**, **Report**, **Number Card**, **Dashboard Chart** and
  **Workspace** records.

`bench update` upgrades ERPNext independently. The app can be installed or
uninstalled per site.

## 5. Architecture

```
 ERPNext documents                      Business Control Center app
 ─────────────────                      ───────────────────────────
 Lead, Opportunity,        doc_events   ┌───────────────────────┐
 RFQ, Supplier Quotation, ────────────▶ │ Rule engine           │ reads rules from Control Board
 Quotation, Sales Order,                │  1. match rule        │
 Communication, Site Survey,            │  2. find tracker      │──▶ Process Tracker
 Engineering Review,                    │  3. move / close /    │     (stage, deadline, history,
 Sales Follow Up                        │     block, link doc   │      linked documents)
                                        └───────────────────────┘           │
                                                                            ▼
 Holiday List ──▶ business-day SLA ──▶ green / yellow / red  ──▶  Kanban page, reports, number cards
                                                                            │
                       Scheduler (15 min) ──▶ alerts, escalation, stalled ──┘──▶ bell + email + ToDo
```

**Finding the tracker for a document** follows ERPNext's own links:
Quotation → Opportunity → Lead, Supplier Quotation → RFQ → Opportunity,
Sales Order item → Quotation, Email → the document it was sent from. Other
apps can register extra resolvers through a hook, which is how Project boards
will plug in.

**Colours**

- Green: less than the warning share (default 70%) of the stage's business
  days used.
- Yellow: warning share reached, deadline not passed.
- Red: deadline passed, or the item is blocked.

**Escalation**

1. Due soon: the responsible user gets an alert.
2. Overdue: the responsible user and their manager (Employee *Reports To*,
   or the board's default manager) get an alert.
3. Still overdue after N business days (per stage): the stage's or board's
   top escalation user gets an alert.
4. No activity for N business days: the item is flagged as stalled.

Each alert is sent once per stage, so nobody gets spammed.

**Bottlenecks** are flagged per stage when open items exceed the WIP limit,
when half or more of the open items are overdue, or (in the report) when the
average time is above the SLA or 30% or more of items finished late.

## 6. Sales Process board (delivered)

| # | Stage | Default SLA | Moves here automatically when |
| --- | --- | --- | --- |
| 1 | Customer Request | 1 day | Lead or Opportunity is created |
| 2 | Site Survey | 3 days (optional stage) | Site Survey is created |
| 3 | Engineering | 3 days (optional) | Site Survey is completed or marked not required, or an Engineering Review is created |
| 4 | Supplier Quotation | 5 days (optional) | Engineering Review is completed with items needing supplier quotes, or an RFQ / Supplier Quotation is created |
| 5 | Proposal Preparation | 3 days | Supplier Quotation is submitted, or a Quotation is drafted |
| 6 | Proposal Submission | 1 day | Quotation is submitted |
| 7 | Follow Up | Next follow-up date, else 3 days | Quotation is emailed to the customer, or a Follow Up is logged |
| 8 | Negotiation | 5 days | Follow Up outcome is Negotiation / Needs Revision / Verbal Approval, or the Quotation is amended |
| 9 | Order Confirmation | Final | Sales Order is submitted (customer PO). Item closes as **Won** |

Opportunity or Quotation marked Lost, or a Follow Up with outcome Lost, closes
the item as **Lost**. All values and rules can be changed on the *Sales
Process* Control Board without code.

Example from the brief: "a quotation must be prepared within 3 business
days". Proposal Preparation has SLA = 3. The card is green, turns yellow after
2.1 business days, turns red and alerts the responsible user and manager once
the 3 business days pass (weekends and holidays from the Holiday List are not
counted), and escalates if it stays red.

## 7. Implementation plan

| Phase | Scope | Status |
| --- | --- | --- |
| 1. Sales Process | Engine, Sales board, Site Survey / Engineering Review / Follow Up, Kanban, alerts, escalation, reports, workspace | **Done in this app** |
| 1b. Go-live | Install on staging, set Holiday List, managers, SLA values, roles. Two weeks of user feedback, then tune rules | Next |
| 2. Project & Installation | New board on Project / Task / Material Request / Purchase Order / Purchase Receipt / Delivery Note / Timesheet. Resolver for Project-linked documents, dependency-aware blocking (e.g. "materials not received") | Planned |
| 3. Internal Projects | Board on Project / Task / Training Event / Employee Skill Map / custom "Initiative". Mostly configuration | Planned |
| 4. Cross-board management view | One management dashboard across boards, trend reports, weekly digest | Planned |

**Settings to confirm with the client before go-live**

1. Holiday List and weekend days.
2. SLA days and warning % per stage.
3. Who is responsible per stage (role or user), and who escalations go to.
4. Whether every request starts as a Lead, or some start directly as an Opportunity or Quotation (both are supported).
5. Whether quotations are always emailed from ERPNext (this starts the Follow Up clock automatically) or sometimes sent by other channels (users then click "Mark proposal as sent" on the card).
