// Copyright (c) 2026, Business Control Center Contributors
// For license information, please see license.txt

frappe.pages["process-board"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Process Control Board"),
		single_column: true,
	});
	wrapper.process_board = new BCCProcessBoard(page, wrapper);
};

frappe.pages["process-board"].on_page_show = function (wrapper) {
	const board = wrapper.process_board;
	if (!board) return;
	const route_board = frappe.get_route()[1];
	if (route_board && route_board !== board.board) {
		board.fields.board.set_value(decodeURIComponent(route_board));
	} else {
		board.refresh();
	}
};

const BCC_SLA = {
	"On Track": { color: "green", label: __("On track") },
	"Due Soon": { color: "yellow", label: __("Due soon") },
	Overdue: { color: "red", label: __("Overdue") },
	"No SLA": { color: "gray", label: __("No deadline") },
	Completed: { color: "blue", label: __("Closed") },
};

const BCC_LINKS = [
	["lead", "Lead"],
	["opportunity", "Opportunity"],
	["quotation", "Quotation"],
	["sales_order", "Sales Order"],
];

class BCCProcessBoard {
	constructor(page, wrapper) {
		this.page = page;
		this.wrapper = $(wrapper);
		this.filters = {};
		this.data = null;
		this.make_filters();
		this.make_actions();
		this.$body = $(`<div class="bcc-board-wrapper">
				<div class="bcc-summary"></div>
				<div class="bcc-columns"></div>
			</div>`).appendTo(this.page.main);
		this.setup_realtime();
		this.set_default_board();
	}

	make_filters() {
		this.fields = {};
		this.fields.board = this.page.add_field({
			fieldname: "board",
			label: __("Board"),
			fieldtype: "Link",
			options: "Control Board",
			get_query: () => ({ filters: { enabled: 1 } }),
			change: () => {
				const value = this.fields.board.get_value();
				if (value && value !== this.board) {
					this.board = value;
					frappe.set_route("process-board", value);
					this.refresh();
				}
			},
		});
		this.fields.search = this.page.add_field({
			fieldname: "search",
			label: __("Search customer / document"),
			fieldtype: "Data",
			change: frappe.utils.debounce(() => this.set_filter("search", this.fields.search.get_value()), 300),
		});
		this.fields.responsible = this.page.add_field({
			fieldname: "responsible",
			label: __("Responsible"),
			fieldtype: "Link",
			options: "User",
			change: () => this.set_filter("responsible", this.fields.responsible.get_value()),
		});
		this.fields.customer = this.page.add_field({
			fieldname: "customer",
			label: __("Customer"),
			fieldtype: "Link",
			options: "Customer",
			change: () => this.set_filter("customer", this.fields.customer.get_value()),
		});
		this.fields.only_mine = this.page.add_field({
			fieldname: "only_mine",
			label: __("My items"),
			fieldtype: "Check",
			change: () => this.set_filter("only_mine", this.fields.only_mine.get_value()),
		});
		this.fields.attention = this.page.add_field({
			fieldname: "attention",
			label: __("Needs attention"),
			fieldtype: "Check",
			change: () => this.set_filter("attention", this.fields.attention.get_value()),
		});
		this.fields.show_closed = this.page.add_field({
			fieldname: "show_closed",
			label: __("Include closed (30 days)"),
			fieldtype: "Check",
			change: () => this.set_filter("show_closed", this.fields.show_closed.get_value()),
		});
	}

	make_actions() {
		this.page.set_primary_action(__("Refresh"), () => this.refresh(), "refresh");
		this.page.add_menu_item(__("SLA Status Report"), () =>
			frappe.set_route("query-report", "Process SLA Status", { board: this.board })
		);
		this.page.add_menu_item(__("Sales Team Scorecard"), () =>
			frappe.set_route("query-report", "Sales Team Scorecard", { board: this.board })
		);
		this.page.add_menu_item(__("Bottleneck Analysis"), () =>
			frappe.set_route("query-report", "Stage Bottleneck Analysis", { board: this.board })
		);
		this.page.add_menu_item(__("Edit Board Rules"), () => frappe.set_route("Form", "Control Board", this.board));
		this.page.add_menu_item(__("All Tracked Items"), () =>
			frappe.set_route("List", "Process Tracker", { board: this.board })
		);
	}

	set_filter(key, value) {
		this.filters[key] = value || undefined;
		this.refresh();
	}

	set_default_board() {
		const from_route = frappe.get_route()[1];
		if (from_route) {
			this.fields.board.set_value(decodeURIComponent(from_route));
			return;
		}
		frappe.xcall("business_control_center.api.get_boards").then((boards) => {
			if (!boards.length) {
				this.$body.find(".bcc-columns").html(
					`<div class="text-muted bcc-empty">${__("No Control Board yet. Create one first.")}</div>`
				);
				return;
			}
			const sales = boards.find((b) => b.board_type === "Sales") || boards[0];
			this.fields.board.set_value(sales.name);
		});
	}

	setup_realtime() {
		this.refresh_soon = frappe.utils.debounce(() => this.refresh(true), 1500);
		frappe.realtime.on("bcc_board_update", (msg) => {
			if (msg && msg.board === this.board && frappe.get_route()[0] === "process-board") {
				this.refresh_soon();
			}
		});
		setInterval(() => {
			if (frappe.get_route()[0] === "process-board" && !document.hidden) this.refresh(true);
		}, 120000);
	}

	refresh(silent) {
		if (!this.board) return;
		if (this.dragging) return;
		const args = { board: this.board, filters: this.filters };
		return frappe
			.xcall("business_control_center.api.get_board_data", args)
			.then((data) => {
				this.data = data;
				this.render();
			})
			.catch(() => {
				if (!silent) frappe.show_alert({ message: __("Could not load the board"), indicator: "red" });
			});
	}

	render() {
		this.page.set_title(this.data.board.name);
		this.render_summary();
		this.render_columns();
	}

	render_summary() {
		const s = this.data.summary;
		const fmt_value = format_currency(s.pipeline_value, frappe.defaults.get_default("currency"), 0);
		const open = { board: this.board, status: "Open" };
		this.kpi_routes = {
			open: () => this.open_list(open),
			on_track: () => this.open_list({ ...open, sla_status: ["in", ["On Track", "No SLA"]] }),
			due_soon: () => this.open_list({ ...open, sla_status: "Due Soon" }),
			overdue: () => this.open_list({ ...open, sla_status: "Overdue" }),
			blocked: () => this.open_list({ ...open, is_blocked: 1 }),
			missed: () => this.open_list({ ...open, follow_up_missed: 1 }),
			stalled: () => this.open_list({ ...open, is_stalled: 1 }),
			value: () => frappe.set_route("query-report", "Process SLA Status", { board: this.board }),
			won: () => this.open_list({ board: this.board, status: "Won" }),
		};
		const chip = (key, label, value, color) => `
			<a class="bcc-kpi bcc-kpi-click" data-key="${key}" title="${__("Open the list")}">
				<div class="bcc-kpi-value text-${color}">${value}</div>
				<div class="bcc-kpi-label">${label}</div>
			</a>`;
		this.$body.find(".bcc-summary").html(`
			${chip("open", __("Open items"), s.open, "default")}
			${chip("on_track", __("On track"), s.on_track, "success")}
			${chip("due_soon", __("Due soon"), s.due_soon, "warning")}
			${chip("overdue", __("Overdue"), s.overdue, "danger")}
			${chip("blocked", __("Blocked"), s.blocked, "danger")}
			${chip("missed", __("Missed follow ups"), s.missed_follow_ups, "danger")}
			${chip("stalled", __("No activity"), s.stalled, "muted")}
			${chip("value", __("Pipeline value"), fmt_value, "default")}
			${chip("won", __("Won (30 days)"), s.won_30_days, "success")}
		`);
		this.$body.find(".bcc-kpi-click").on("click", (e) => {
			e.preventDefault();
			this.kpi_routes[$(e.currentTarget).attr("data-key")]();
		});
	}

	open_list(filters, doctype = "Process Tracker") {
		frappe.route_options = filters;
		frappe.set_route("List", doctype);
	}

	render_columns() {
		const $columns = this.$body.find(".bcc-columns").empty();
		const by_stage = {};
		this.data.cards.forEach((c) => (by_stage[c.current_stage] = by_stage[c.current_stage] || []).push(c));

		this.data.columns.forEach((col) => {
			const cards = by_stage[col.stage] || [];
			const $col = $(`
				<div class="bcc-column ${col.bottleneck ? "bcc-bottleneck" : ""}" data-stage="${frappe.utils.escape_html(col.stage)}">
					<div class="bcc-column-head" style="border-top-color: ${col.color || "var(--gray-400)"}">
						<div class="bcc-column-title">
							<span class="bcc-step">${col.idx}</span>
							<a class="bcc-col-link" data-action="stage" title="${frappe.utils.escape_html(col.action_hint || "")}">${__(col.stage)}</a>
							<a class="bcc-count bcc-col-link" data-action="stage" title="${__("Open the list")}">${col.count}${col.wip_limit ? " / " + col.wip_limit : ""}</a>
						</div>
						<div class="bcc-column-meta">
							${col.sla_days ? __("SLA {0} business days", [col.sla_days]) : col.is_final ? __("Final stage") : __("No time limit")}
							${col.overdue ? `<a class="indicator-pill red bcc-col-link" data-action="overdue">${__("{0} overdue", [col.overdue])}</a>` : ""}
							${col.bottleneck ? `<a class="indicator-pill orange bcc-col-link" data-action="bottleneck" title="${__("Too many items or too many overdue in this stage")}">${__("Bottleneck")}</a>` : ""}
						</div>
					</div>
					<div class="bcc-column-body"></div>
				</div>`);
			$col.find(".bcc-col-link").on("click", (e) => {
				e.preventDefault();
				const action = $(e.currentTarget).attr("data-action");
				const base = { board: this.board, current_stage: col.stage, status: "Open" };
				if (action === "overdue") this.open_list({ ...base, sla_status: "Overdue" });
				else if (action === "bottleneck") frappe.set_route("query-report", "Stage Bottleneck Analysis", { board: this.board });
				else this.open_list(base);
			});
			const $body = $col.find(".bcc-column-body");
			if (!cards.length) $body.append(`<div class="bcc-drop-hint text-muted">${__("No items")}</div>`);
			cards.forEach((card) => $body.append(this.make_card(card, col)));
			$columns.append($col);
		});
		this.bind_drag_and_drop();
	}

	make_card(card, col) {
		const sla = BCC_SLA[card.sla_status] || BCC_SLA["No SLA"];
		const color = card.is_blocked ? "red" : sla.color;
		const users = this.data.users || {};
		const due = this.due_text(card);
		const percent = Math.min(cint(card.sla_elapsed_percent), 100);
		const badges = [];
		if (card.status !== "Open") badges.push(`<span class="indicator-pill ${card.status === "Won" ? "green" : "gray"}">${__(card.status)}</span>`);
		if (card.is_blocked) badges.push(`<span class="indicator-pill red" title="${frappe.utils.escape_html(card.blocked_reason || "")}">${__("Blocked")}</span>`);
		if (card.follow_up_missed) badges.push(`<span class="indicator-pill red">${__("Follow up missed")}</span>`);
		if (card.is_stalled) badges.push(`<span class="indicator-pill gray">${__("No activity")}</span>`);
		if (cint(card.escalation_level) >= 2) badges.push(`<span class="indicator-pill red">${__("Escalated")}</span>`);
		if (["High", "Urgent"].includes(card.priority)) badges.push(`<span class="indicator-pill orange">${__(card.priority)}</span>`);

		const related = card.related || BCC_LINKS.filter(([f]) => card[f]).map(([f, dt]) => ({ doctype: dt, name: card[f], count: 1 }));
		const chip_html = (r) => {
			const many = r.count > 1 && r.doctype !== "Customer";
			const href = many
				? `/app/${frappe.router.slug(r.doctype)}?process_tracker=${encodeURIComponent(card.name)}`
				: `/app/${frappe.router.slug(r.doctype)}/${encodeURIComponent(r.name)}`;
			return `<a class="bcc-doc-link" href="${href}" title="${__(r.doctype)}: ${frappe.utils.escape_html(r.name)}">${__(r.doctype)}${many ? ` (${r.count})` : ""}</a>`;
		};
		let links = related.map(chip_html).join("");
		if (card.follow_up_total) {
			links += `<a class="bcc-doc-link" href="/app/sales-follow-up?process_tracker=${encodeURIComponent(card.name)}">${__("Follow ups")} (${card.follow_up_total})</a>`;
		}

		const party = card.party_name || card.customer || "";
		const subtitle = party && party !== card.title ? party : users[card.responsible] || card.responsible || "";
		const party_doc = card.customer ? ["customer", card.customer] : card.lead ? ["lead", card.lead] : null;
		const party_link = party_doc && party && party !== card.title
			? `<a class="bcc-party" href="/app/${party_doc[0]}/${encodeURIComponent(party_doc[1])}">${frappe.utils.escape_html(party)}</a>`
			: null;
		const value = card.expected_value
			? `<span class="bcc-value">${format_currency(card.expected_value, card.currency, 0)}</span>`
			: "";

		const $card = $(`
			<div class="bcc-card bcc-${color}" title="${__("Click to open {0} {1}", [__(card.open_doctype || "Process Tracker"), card.open_name || card.name])}" draggable="${this.data.can_move && card.status === "Open" ? "true" : "false"}" data-name="${card.name}">
				<div class="bcc-card-top">
					<a class="bcc-card-title" href="/app/process-tracker/${card.name}">${frappe.utils.escape_html(card.title || card.name)}</a>
					<div class="dropdown bcc-card-menu">
						<button class="btn btn-xs btn-default" data-toggle="dropdown">${frappe.utils.icon("dot-horizontal", "xs")}</button>
						<div class="dropdown-menu dropdown-menu-right"></div>
					</div>
				</div>
				<div class="bcc-card-sub text-muted">${party_link || `<span>${frappe.utils.escape_html(subtitle)}</span>`} ${value}</div>
				<div class="bcc-due text-${color === "yellow" ? "warning" : color === "red" ? "danger" : "muted"}">${due}</div>
				${card.sla_status !== "No SLA" && card.status === "Open" ? `<div class="bcc-progress"><div class="bcc-progress-bar bcc-bar-${color}" style="width:${percent}%"></div></div>` : ""}
				<div class="bcc-badges">${badges.join("")}</div>
				<div class="bcc-card-foot">
					<div class="bcc-links">${links}</div>
					<div class="bcc-owner" data-user="${frappe.utils.escape_html(card.responsible || "")}" title="${__("Show only this person's items")} · ${__("Responsible")}: ${frappe.utils.escape_html(users[card.responsible] || card.responsible || "")}">
						${card.responsible ? frappe.avatar(card.responsible, "avatar-xs") : ""}
					</div>
				</div>
			</div>`);
		this.make_card_menu($card.find(".dropdown-menu"), card, col);
		$card.on("click", (e) => {
			if ($(e.target).closest("a, button, .dropdown, .bcc-owner").length) return;
			frappe.set_route("Form", card.open_doctype || "Process Tracker", card.open_name || card.name);
		});
		$card.find(".bcc-owner").on("click", (e) => {
			e.stopPropagation();
			const user = $(e.currentTarget).attr("data-user");
			if (user) this.fields.responsible.set_value(this.filters.responsible === user ? "" : user);
		});
		return $card;
	}

	due_text(card) {
		if (card.status !== "Open") return card.status === "On Hold" ? __("On hold") : "";
		if (card.sla_status === "Overdue") {
			return __("Overdue by {0} business days", [flt(card.days_overdue, 1)]);
		}
		if (!card.stage_due_on) return __("In stage {0} business days", [flt(card.business_days_in_stage, 1)]);
		const due = moment(card.stage_due_on);
		return __("Due {0}", [due.fromNow()]) + ` <span class="text-muted">· ${due.format("ddd D MMM, HH:mm")}</span>`;
	}

	make_card_menu($menu, card, col) {
		const add = (label, action) => {
			$(`<a class="dropdown-item">${label}</a>`).on("click", (e) => {
				e.preventDefault();
				action();
			}).appendTo($menu);
		};
		if (card.open_doctype && card.open_doctype !== "Process Tracker") {
			add(__("Open {0}", [__(card.open_doctype)]), () => frappe.set_route("Form", card.open_doctype, card.open_name));
		}
		add(__("Open tracked item"), () => frappe.set_route("Form", "Process Tracker", card.name));
		if (card.status !== "Open") return;
		// Offer the document this stage needs and the one that starts the next stage, unless it exists already.
		const has = (dt) => (card.related || []).some((r) => r.doctype === dt);
		const next_col = this.data.columns.find((c) => c.idx === cint(card.stage_index) + 1);
		[col.quick_create_doctype, next_col && next_col.quick_create_doctype]
			.filter((dt, i, arr) => dt && arr.indexOf(dt) === i && (dt === "Sales Follow Up" || !has(dt)))
			.forEach((dt) => add(__("Create {0}", [__(dt)]), () => this.quick_create(card, dt)));
		if (["Follow Up", "Negotiation", "Proposal Submission"].includes(col.stage)) {
			add(__("Log follow up"), () => this.quick_follow_up(card));
		}
		if (col.stage === "Proposal Submission") {
			add(__("Mark proposal as sent"), () => this.move(card, "Follow Up", __("Proposal sent outside ERPNext")));
		}
		const next = this.data.columns.find((c) => c.idx === cint(card.stage_index) + 1);
		if (next && this.data.can_move) {
			add(__("Move to {0}", [__(next.stage)]), () => this.move(card, next.stage));
		}
		if (card.is_blocked) {
			add(__("Unblock"), () => this.call("set_blocked", { name: card.name, blocked: 0 }));
		} else {
			add(__("Mark as blocked"), () => frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("What is blocking it?"), reqd: 1 },
				(v) => this.call("set_blocked", { name: card.name, blocked: 1, reason: v.reason }),
				__("Block item"), __("Block")
			));
		}
		add(__("Mark as lost"), () => frappe.prompt(
			{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
			(v) => this.call("close_tracker", { name: card.name, status: "Lost", reason: v.reason }),
			__("Mark as lost"), __("Mark lost")
		));
	}

	quick_follow_up(card) {
		const d = new frappe.ui.Dialog({
			title: __("Follow up: {0}", [card.title]),
			fields: [
				{ fieldname: "outcome", fieldtype: "Select", label: __("Outcome"), reqd: 1, default: "Interested",
				  options: ["No Response", "Interested", "Needs Revision", "Negotiation", "Verbal Approval", "On Hold", "Lost"] },
				{ fieldname: "follow_up_type", fieldtype: "Select", label: __("By"), default: "Call",
				  options: ["Call", "Email", "Meeting", "Site Visit", "WhatsApp", "Other"] },
				{ fieldname: "summary", fieldtype: "Small Text", label: __("Note (optional)") },
				{ fieldname: "next_follow_up_on", fieldtype: "Date", label: __("Next follow up (optional)"),
				  description: __("Leave empty to plan it automatically") },
			],
			primary_action_label: __("Save"),
			primary_action: (v) => {
				d.hide();
				this.call("log_follow_up", Object.assign({ name: card.name }, v));
			},
		});
		d.show();
	}

	quick_create(card, doctype) {
		frappe.xcall("business_control_center.api.get_quick_create_defaults", { name: card.name, doctype }).then((values) => {
			if (values && values.__map_from) {
				frappe.model.open_mapped_doc({ method: values.__map_from, source_name: values.source_name });
			} else {
				frappe.new_doc(doctype, values || {});
			}
		});
	}

	call(method, args) {
		return frappe.xcall(`business_control_center.api.${method}`, args).then(() => this.refresh());
	}

	move(card, stage, reason) {
		const target = this.data.columns.find((c) => c.stage === stage);
		const backward = target.idx < cint(card.stage_index);
		const skips_required = this.data.columns.some(
			(c) => c.idx > cint(card.stage_index) && c.idx < target.idx && !c.is_skippable
		);
		const go = (why) => frappe
			.xcall("business_control_center.api.move_tracker", { name: card.name, stage, reason: why })
			.then((r) => {
				if (r && r.moved) frappe.show_alert({ message: __("Moved to {0}", [__(stage)]), indicator: "green" });
				this.refresh();
			})
			.catch(() => this.refresh());
		if ((backward || skips_required) && !reason) {
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", reqd: 1,
				  label: backward ? __("Why is it moving back?") : __("Why are required stages skipped?") },
				(v) => go(v.reason),
				__("Move to {0}", [__(stage)]),
				__("Move")
			);
			this.refresh();
		} else {
			go(reason);
		}
	}

	bind_drag_and_drop() {
		const me = this;
		const $cols = this.$body.find(".bcc-column");
		this.$body.find('.bcc-card[draggable="true"]').on("dragstart", function (e) {
			me.dragging = $(this).attr("data-name");
			e.originalEvent.dataTransfer.setData("text/plain", me.dragging);
			$(this).addClass("bcc-dragging");
		}).on("dragend", function () {
			$(this).removeClass("bcc-dragging");
			$cols.removeClass("bcc-drop-target");
			setTimeout(() => (me.dragging = null), 50);
		});
		$cols.on("dragover", function (e) {
			if (!me.dragging) return;
			e.preventDefault();
			$cols.removeClass("bcc-drop-target");
			$(this).addClass("bcc-drop-target");
		}).on("drop", function (e) {
			e.preventDefault();
			const name = me.dragging;
			me.dragging = null;
			$cols.removeClass("bcc-drop-target");
			const card = me.data.cards.find((c) => c.name === name);
			const stage = $(this).attr("data-stage");
			if (card && stage && stage !== card.current_stage) me.move(card, stage);
		});
	}
}
