# Business Process Control Center for ERPNext

Evaluation and solution architecture

## 1. Summary

Yes, the Control Center can be built entirely as a **separate Frappe app**
(`business_control_center`) that sits next to ERPNext. It targets
**ERPNext / Frappe v16** (tested on Frappe 16.65 and ERPNext 16.63, Python
3.14) and also runs on v15. ERPNext and Frappe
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
| **Site Survey** + **Survey Template** | Technician form: checklist per solution type, devices, equipment and cable with quantities, locations, specifications and photos | Address, Contact, Item, UOM, Geolocation |
| **Engineering Review** | The bill of materials: survey lines priced from a Price List, total, one click to a Quotation or a supplier RFQ | Item Price, Price List, Quotation, Request for Quotation |
| **Sales Follow Up** | Each customer contact with outcome and a mandatory next date | Contact, Quotation, Opportunity |
| **Sales Team Scorecard** | Per salesperson: missed follow ups, items without a next step, follow ups and emails logged, quotations made, stages on time, won / lost, discipline score | Communication, Quotation, stage history |
| **Process Board** page | Kanban: one column per stage, green/yellow/red cards, drag and drop, filters, KPIs, bottleneck flags, one-click "create next document". Clicking a card opens the ERPNext record it is waiting on; chips open every related record; counts and KPI tiles open the filtered list | Frappe desk page, realtime updates |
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

## 7. The client's problems and how they are solved

### 7.1 "Site surveys and engineering are done manually"

Today the survey, the device and cable selection and the bill of materials
happen outside the system, so the quotation is retyped and nobody can see
where it stands.

| Step | Before | With the app |
| --- | --- | --- |
| Survey | Paper or notes | **Site Survey** on a phone or tablet, with customer, address, contact and phone already filled in from the Opportunity. The technician picks a **Survey Template** (CCTV, Access Control, Structured Cabling, or your own) which fills a checklist and the typical devices, equipment and cable. Mandatory checks must be answered before the survey can be completed. Photos per line, site location, contact. |
| Device / equipment selection | Engineer's spreadsheet | **Engineering Review** is created automatically when the survey is completed, already holding every line the technician recorded (category, item, specification e.g. "Cat6 UTP", location, quantity / cable length). The engineer adjusts the selection. |
| Bill of materials and pricing | Retyped | Rates come from the ERPNext **Price List**. Lines with no price are ticked automatically for a supplier quote, and one click creates the supplier **Request for Quotation**. When the Supplier Quotation is submitted, its prices plus the markup are copied in. |
| Quotation | Retyped | As soon as every line has a price, the customer **Quotation** is drafted automatically with the same items, quantities and rates. |
| Visibility | None | Each step moves the card on the board automatically (Site Survey → Engineering → Supplier Quotation → Proposal Preparation) with its own deadline. |

The Survey Templates are where the company's know-how lives: the questions a
good technician asks and the materials a typical job needs. New technicians
follow the same standard.

Mobile: the survey works in the phone browser today (no app to install). A
simplified technician screen or the Frappe mobile app can be added later if
field use shows the need.

### 7.2 "Lack of follow up" and "how can we evidence the salesperson is doing it"

| Control | How it works |
| --- | --- |
| No quotation without a next step | When a deal enters Follow Up, and after every customer contact, the next follow up date is planned automatically (board setting, default every 3 business days). The salesperson can change it but never has to type it. |
| Missed follow up detection | If the planned date passes with nothing logged, the item is flagged **Follow up missed**, shown in red on the board, and the salesperson and their manager are alerted once. |
| Activity evidence, no extra forms | An email sent or a call logged from ERPNext, or a comment written on the Lead / Opportunity / Quotation, **counts as the follow up**. Quotations created and stage moves are recorded with who and when. Items with no activity for N business days are flagged as **No activity**. |
| Proposal deadlines | Each stage has an SLA in business days, e.g. 3 days to prepare a quotation. Late items turn red and escalate to the manager, then to the top escalation user. |
| **Sales Team Scorecard** report | One row per salesperson for any period: open items, overdue, missed follow ups, items without a next follow up, follow ups logged, emails sent, quotations made, % of stages finished on time, won / lost and value, and a **discipline score** (40% stages on time, 35% follow ups kept, 25% activity per open item). Sorted worst first. |
| Daily digest | Every manager gets one email each morning with overdue, due soon, blocked, stalled and missed follow up items. |

This gives management facts instead of impressions: who is keeping
commitments and who is not, without asking anyone to fill in extra reports.

### 7.3 "We don't have a lot of budget"

- No ERPNext customisation to maintain: one app, standard extension points,
  survives ERPNext upgrades.
- Uses what is already in ERPNext (Lead, Opportunity, Quotation, Price List,
  Holiday List, Employee hierarchy, email) instead of rebuilding it.
- Rules, SLAs, templates and responsibilities are configuration, so changes
  after go-live do not need a developer.
- Phased, so each phase pays for itself before the next starts.

### 7.4 "We don't want too much manual entry"

The rule is: people work in ERPNext as they already do, and the app watches.
Typing is only asked for when the information exists nowhere else.

**Filled in automatically**

| What | From |
| --- | --- |
| Creating the tracked item, its stage, deadline, colour, responsible, manager | Lead / Opportunity / Quotation / Sales Order events, board rules, Employee *Reports To* |
| Customer, party name, value, currency, latest quotation, sales order | The ERPNext documents as they are created; the customer is picked up when the Lead is converted |
| Priority | Set to High automatically when the expected value passes the board's threshold |
| Follow up done | Emails and calls sent from ERPNext, comments on the deal, or the quick follow up button |
| Next follow up date | Planned N business days after each contact (Holiday List aware) |
| Missed follow ups, stalled and overdue items, escalations | Scheduler, every 15 minutes |
| Site Survey: customer, address, contact, phone, date, technician | The Opportunity and the logged-in user |
| Survey checklist and typical items | Survey Template, chosen automatically from the Opportunity type / item groups when it matches |
| Engineering Review | Created automatically when the survey is completed, with every survey line, the engineer from the board and the default price list |
| Prices in the bill of materials | Price List; supplier prices plus markup copied in automatically when a Supplier Quotation is submitted |
| Lines that need a supplier quote | Ticked automatically when an item has no price on file |
| Customer Quotation | Drafted automatically as soon as every line has a price |
| Scorecard | Counted from transactions only (follow ups, emails, calls, comments, quotations, stage history, won / lost) |

**Still needs a person** (each is information only that person has)

| What | Who | Effort |
| --- | --- | --- |
| The Lead or Opportunity itself (customer and request) | Sales | Same as today |
| Survey answers, quantities, cable lengths, photos | Technician on site | Template pre-fills the list; they type numbers |
| Picking the actual item for lines the template only describes (e.g. "IP camera") | Engineer | Once per line; better templates with real items reduce this |
| Approving and submitting the Quotation, emailing it | Sales | Same as today |
| Outcome of a phone call or meeting held outside ERPNext | Sales | One click on the card ("Log follow up", outcome only) |
| Blocked reason, lost reason | Sales | Only when it happens |
| One-time setup: SLA days, responsibles, Holiday List, Survey Templates, markup | Admin | Once, at go-live |

## 8. Phased plan (sales cycle first)

| Phase | Scope | Outcome |
| --- | --- | --- |
| **1. Sales cycle control** (this app) | Lead → Opportunity → Quotation → Sales Order board, SLAs, follow up rules, missed follow up alerts, scorecard, daily digest | Management sees every opportunity, every late quotation and every missed follow up |
| **1b. Survey to quotation** (included, switch on when ready) | Survey Templates, technician survey, Engineering Review as bill of materials, one-click RFQ and Quotation | No retyping between survey and quotation; quotation time measured |
| **Go-live support** | Install on staging, load Holiday List, managers, SLA values, roles and 2 to 3 Survey Templates with real items; train sales and technicians; two weeks of tuning | Team using it daily |
| 2. Project & Installation | Board on Project, Task, Material Request, Purchase Order, Purchase Receipt, Delivery Note, Timesheet, with "materials not received" blocking | Delays visible before they hit the customer |
| 3. Internal Projects | Certifications, training, internal initiatives on Project / Task | Internal commitments tracked like customer ones |

Phase 1 and 1b are delivered in this app. Phases 2 and 3 reuse the same
engine, so they are mostly configuration plus one resolver per board.

**Settings to confirm with the client before go-live**

1. Holiday List and weekend days.
2. SLA days and warning % per stage.
3. Who is responsible per stage (role or user), and who escalations go to.
4. Whether every request starts as a Lead, or some start directly as an Opportunity or Quotation (both are supported).
5. Whether quotations are always emailed from ERPNext (this starts the Follow Up clock automatically) or sometimes sent by other channels (users then click "Mark proposal as sent" on the card).
6. Two or three Survey Templates with their real items (cameras, NVRs, cable types) and price list.
